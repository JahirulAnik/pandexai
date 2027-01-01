import base64
import binascii
import functools
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from app_helper import Helper
from discovery import BOOK_EXTENSIONS, DATA_EXTENSIONS, discover_data_files, discover_results, is_data_file, split_sheet
from figures import FILE as FIGURES_FILE
from storage import read_json, write_file, write_json

# One folder with data files, as the app shows it: the files, what was made from them, the reports
# and the dashboards. The work itself is done by the same scripts the command line runs, each in a
# process of its own, so a problem with one file can't take the app down and a run can be stopped.

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
# How many files a command takes at least and at most.
COMMANDS = {
    "clean": (1, 1), "gather": (1, 50), "profile": (1, 1), "analyze": (1, 1), "calculate": (1, 1), "validate": (1, 1),
    "compare": (1, 2), "anomalies": (1, 50), "forecast": (1, 1),
    "difference": (1, 1), "influences": (1, 1), "customers": (1, 1),
}
# These are made on pages of their own: from the files a query mentions, from one file with steps, and by dragging.
MADE_ELSEWHERE = {"sql": (0, 50), "prepare": (1, 50), "pivot": (1, 1)}
OPTIONS_OF = {"forecast": ("what", "per"), "difference": ("what", "between", "value"), "influences": ("what", "value"), "customers": ("customer", "date", "amount", "product")}
RULES_FILE = "pandex-rules.txt"
MAX_UPLOAD = 1_000_000_000
MAX_REPORTS = 100
PREVIEW_ROWS, PREVIEW_COLUMNS = 60, 80
LOGO = re.compile(r"data:image/(png|jpeg|gif|webp|svg\+xml);base64,([A-Za-z0-9+/=]+)")
MAX_LOGO = 700_000
# Spruce, as in the app itself. A company that has chosen its own color gets that one.
USUAL_COLOR = "#0c7a74"
KEEP = object()


class Problem(ValueError):
    """Something the person can understand and act on. The message is shown as it is."""


def one_line(text, limit=200):
    return re.sub(r"\s+", " ", str(text)).strip()[:limit]


def _with_extras(work):
    """Does something in this process that may need a package which isn't there yet."""
    from clean import missing_package

    try:
        return work()
    except ValueError as e:
        needed = missing_package(e).get("needs")
        if not needed:
            raise
    _install(needed)
    return work()


def _install(module):
    from extras import install

    try:
        install(module)
    except ValueError as e:
        raise Problem(str(e)) from e


@functools.lru_cache(maxsize=1)
def page_mark():
    """Changes with every new version of the page of a dashboard, so that those which were made before get it too."""
    parts = [os.path.join(SCRIPTS, f"dashboard_page.{end}") for end in ("html", "css", "js")]
    return hashlib.sha256(b"".join(Path(p).read_bytes() for p in parts)).hexdigest()[:12]


def safe_name(name):
    """The name a file gets when it is added: no folders, and nothing Windows can't store."""
    name = os.path.basename(str(name).replace("\\", "/"))
    name = re.sub(r'[\x00-\x1f<>:"/|?*]', "_", name).strip(" .")
    stem, extension = os.path.splitext(name)
    if extension.lower() == ".txt":
        # Exports with this ending are lists too, but a folder is full of other texts.
        extension, name = ".csv", f"{stem}.csv"
    if extension.lower() not in DATA_EXTENSIONS:
        raise Problem(f"PandexAI reads Excel, CSV, JSON and other tables. '{name or 'This file'}' is something else.")
    if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", stem) or not is_data_file(name):
        raise Problem(f"'{name}' is a name that is used for something else. Rename the file and add it again.")
    return stem[:120] + extension


def command_line(command, options):
    """The options of the app's forms as the script expects them. They are written "--name=value",
    so that a value starting with a dash can't turn into an option of its own."""
    line = []
    if command == "clean":
        for rule in options.get("fill", []):
            how, column = one_line(rule["how"]), rule.get("column")
            line.append(f"--fill={column}={how}" if column else f"--fill={how}")
        if options.get("day_first"):
            line.append("--day-first")
    elif command == "gather":
        line += [f"--on={one_line(link)}" for link in options.get("on", []) if str(link).strip()]
    elif command == "calculate":
        for option in ("what", "by", "only"):
            line += [f"--{option}={one_line(text, 500)}" for text in options.get(option) or [] if str(text).strip()]
        line += [f"--{option}={int(options[option])}" for option in ("top", "bottom") if options.get(option)]
        line += ["--rows"] if options.get("rows") else []
        line += [f"--{option}={one_line(options[option])}" for option in ("sort", "save") if options.get(option)]
    elif command in ("forecast", "difference", "influences", "customers"):
        line += [f"--{option}={one_line(options[option], 500)}" for option in OPTIONS_OF[command] if options.get(option)]
        line += [f"--steps={int(options['steps'])}"] if command == "forecast" and options.get("steps") else []
        for option in ("only", "without"):
            line += [f"--{option}={one_line(text, 500)}" for text in options.get(option) or [] if str(text).strip()]
    elif command == "sql":
        line += [f"--save={one_line(options['name'])}", "--replace"]
    elif command == "validate":
        line += [f"--rule={one_line(rule, 500)}" for rule in options.get("rules", []) if str(rule).strip()]
    elif command == "compare":
        if options.get("key"):
            line.append(f"--key={one_line(options['key'])}")
        if options.get("date"):
            line.append(f"--date={one_line(options['date'])}")
        if options.get("between"):
            periods = [one_line(period) for period in options["between"]]
            if len(periods) != 2 or not all(re.fullmatch(r"\d{4}[\dQ-]*", period) for period in periods):
                raise Problem("Write the two periods like 2024 and 2025, or 2024-03 and 2024-04.")
            line += ["--between", *periods]
    if command in ("compare", "anomalies") and options.get("period"):
        line.append(f"--period={one_line(options['period'])}")
    return line


class Workspace:
    def __init__(self, folder):
        self.folder = os.path.abspath(folder)
        self.store = os.path.join(self.folder, ".pandex", "app")
        self.lock = threading.RLock()  # one run at a time: two could write the same results folder
        self.running = {}
        self.helpers = {}
        self.stopped = set()
        self.previews, self.sheet_names = {}, {}
        self.undoable, self.kept_pages, self.versions = {}, {}, None
        from app_links import Links  # it needs Problem from here

        self.links = Links(self)

    # ---------------------------------------------------------------- files

    def files(self):
        """The data files in the folder, and the cleaned, combined and prepared versions made from them.
        A file is known by its path inside the folder, written with "/" on every system."""
        found = [(name, name, []) for name in discover_data_files(self.folder, DATA_EXTENSIONS)]
        return [self._describe(*entry) for entry in found + discover_results(self.folder)]

    def _describe(self, file_id, name, steps):
        stat = os.stat(os.path.join(self.folder, file_id))
        return {"id": file_id, "name": name, "steps": steps, "size": stat.st_size, "changed": stat.st_mtime}

    def path(self, file_id):
        """The path a script gets. Only files the app lists can be used, so an address can never
        reach outside the folder."""
        file, sheet = split_sheet(str(file_id))
        if file not in {f["id"] for f in self.files()}:
            raise Problem(f"'{file}' isn't in the folder any more.")
        return file.replace("/", os.sep) + (f"::{sheet}" if sheet else "")

    def result_path(self, file_id):
        """The full path of a file the app may open: a listed one, or anything in a results folder."""
        full = os.path.realpath(os.path.join(self.folder, str(file_id)))
        inside = os.path.relpath(full, os.path.realpath(self.folder)).replace(os.sep, "/").split("/")
        is_result = len(inside) > 1 and inside[0].endswith("_results") and os.path.splitext(full)[1] in (".xlsx", ".csv", ".html", ".pptx", ".docx", ".pdf")
        if inside[0] == ".." or not (is_result or file_id in {f["id"] for f in self.files()}) or not os.path.isfile(full):
            raise Problem(f"'{file_id}' isn't in the folder any more.")
        return full

    def result_page(self, file_id):
        """A finished page that a command has made, such as the chart of a forecast."""
        path = self.result_path(file_id)
        if not path.endswith(".html"):
            raise Problem("This isn't a page.")
        with open(path, "rb") as f:
            return f.read()

    def sheets(self, file_id):
        """The sheets of a workbook that have data, remembered until it changes."""
        mark = self.mark(file_id)
        if self.sheet_names.get(file_id, (None,))[0] != mark:
            from loaders import sheets_with_data

            self.sheet_names[file_id] = (mark, _with_extras(lambda: sheets_with_data(os.path.join(self.folder, file_id))))
        return self.sheet_names[file_id][1]

    def mark(self, file_id):
        """Changes whenever the file does."""
        stat = os.stat(os.path.join(self.folder, split_sheet(file_id)[0]))
        return [stat.st_mtime_ns, stat.st_size]

    def add(self, name, source, length, if_exists="ask"):
        """Saves an added file in the folder. If the name is taken: "ask" refuses, "keep" picks
        another name, and "replace" puts the old one aside, so that it can be brought back."""
        name = safe_name(name)
        if length > MAX_UPLOAD:
            raise Problem(f"This file is bigger than {MAX_UPLOAD // 1_000_000_000} GB. Split it into smaller ones first.")
        incoming = os.path.join(self.store, "incoming", secrets.token_hex(8))
        os.makedirs(os.path.dirname(incoming), exist_ok=True)
        try:
            with open(incoming, "wb") as f:
                left = length
                while left:
                    part = source.read(min(left, 1 << 20))
                    if not part:
                        raise Problem("The file didn't arrive completely. Add it again.")
                    f.write(part)
                    left -= len(part)
            with self.lock:
                target, undo = os.path.join(self.folder, name), None
                if os.path.exists(target):
                    if _same_content(target, incoming):
                        return {"id": name}
                    if if_exists == "ask":
                        return {"id": name, "exists": True}
                    if if_exists == "replace":
                        undo = self.put_aside(name)
                    else:
                        stem, extension = os.path.splitext(name)
                        number = 2
                        while os.path.exists(os.path.join(self.folder, f"{stem} ({number}){extension}")):
                            number += 1
                        name = f"{stem} ({number}){extension}"
                        target = os.path.join(self.folder, name)
                os.replace(incoming, target)
                return {"id": name, "undo": undo}
        finally:
            if os.path.exists(incoming):
                os.remove(incoming)

    def keep_version(self, file_id):
        """Whatever is about to be replaced is kept as an older version, if the app looks after them."""
        if self.versions:
            try:
                self.versions.keep(file_id)
            except OSError:
                pass  # it is put aside in any case

    def put_aside(self, file_id):
        self.keep_version(file_id)
        backup = os.path.join(self.folder, ".pandex", "backup", time.strftime("%Y-%m-%d-%H%M%S-") + secrets.token_hex(2), file_id)
        os.makedirs(os.path.dirname(backup), exist_ok=True)
        try:
            os.replace(os.path.join(self.folder, file_id), backup)
        except PermissionError as e:
            raise Problem(f"'{file_id}' is open in another program, such as Excel. Close it there and try again.") from e
        token = secrets.token_hex(8)
        self.undoable[token] = (backup, file_id)
        return token

    def remove(self, file_id):
        with self.lock:
            self.path(file_id)
            return {"undo": self.put_aside(file_id)}

    def undo(self, token):
        with self.lock:
            backup, file_id = self.undoable.pop(token, (None, None))
            if backup is None or not os.path.exists(backup):
                raise Problem("This can't be undone any more.")
            os.replace(backup, os.path.join(self.folder, file_id))
            return {"id": file_id}

    def add_examples(self):
        source = os.path.join(SCRIPTS, "web", "example")
        for name in sorted(os.listdir(source)):
            if not os.path.exists(os.path.join(self.folder, name)):
                shutil.copyfile(os.path.join(source, name), os.path.join(self.folder, name))
        return {"id": "example_orders.csv"}

    def preview(self, file_id):
        """The first rows, and for every column what it holds and how much of it is missing."""
        path = self.path(file_id)
        self.refresh(file_id)
        return {**self.look_into(path), "id": file_id}

    def look_into(self, path):
        """A preview of any file in the folder, by its path."""
        file, sheet = split_sheet(path)
        key = (path, *self.mark(path))
        if key not in self.previews:
            import pandas as pd
            from checks import count_blank_like
            from clean import json_safe, open_table
            from cleaner import is_id_column, read_date_column, typed_view
            from loaders import sheets_with_data, source_row_numbers

            full = os.path.join(self.folder, path)
            try:
                sheets, (df, _duplicate_names, notes) = _with_extras(lambda: (
                    sheets_with_data(os.path.join(self.folder, file)) if file.lower().endswith(BOOK_EXTENSIONS) else [], open_table(full)))
            except ValueError as e:
                raise Problem(str(e).replace(self.folder + os.sep, "")) from e
            typed, columns = typed_view(df.head(5000)), []
            for column in df.columns[:PREVIEW_COLUMNS]:
                values = df[column]
                if pd.api.types.is_bool_dtype(typed[column]):
                    kind = "yes or no"
                elif is_id_column(column):
                    kind = "ID"
                elif pd.api.types.is_numeric_dtype(typed[column]):
                    kind = "number"
                else:
                    kind = "date" if read_date_column(typed[column], column) is not None else "text"
                blank = 0 if pd.api.types.is_numeric_dtype(values) else count_blank_like(values)
                columns.append({"name": str(column), "kind": kind, "missing": int(values.isna().sum()) + blank, "different": int(typed[column].astype("string").nunique())})
            notes.pop("sheet_note", None)  # the app shows the sheets themselves
            shown = df[df.columns[:PREVIEW_COLUMNS]].head(PREVIEW_ROWS)
            self.previews[key] = json_safe({
                "columns": columns, "rows": shown.astype(object).to_numpy().tolist(), "row_count": len(df),
                "row_numbers": source_row_numbers(full, len(df))[:PREVIEW_ROWS],
                "column_count": len(df.columns), "notes": notes, "sheets": sheets,
                "sheet": sheet or (sheets[0] if len(sheets) > 1 else None),
            })
            while len(self.previews) > 30:
                self.previews.pop(next(iter(self.previews)))
        return dict(self.previews[key])

    # ---------------------------------------------------------------- running a command

    def execute(self, script, line, paths, run_id):
        """Runs one script and returns its report. A refused run becomes a Problem. If a package is
        missing that only some people need, it is installed, and the script gets a second chance."""
        report = self._execute(script, line, paths, run_id)
        for _package in range(3):
            if "needs" in report:
                _install(report["needs"])
                report = self._execute(script, line, paths, run_id)
        if "error" in report:
            raise Problem(report["error"])
        return report

    def _execute(self, script, line, paths, run_id):
        settings = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
        process = subprocess.Popen(
            [sys.executable, "-X", "utf8", os.path.join(SCRIPTS, f"{script}.py"), *line, "--", *paths], cwd=self.folder,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **settings,
        )
        self.running[run_id] = process
        if run_id in self.stopped:
            process.kill()
        try:
            output, _nothing = process.communicate()
        finally:
            self.running.pop(run_id, None)
        if run_id in self.stopped:
            self.stopped.discard(run_id)
            raise Problem("Stopped. Nothing was changed in your file.")
        try:
            return json.loads(output)
        except ValueError as e:
            raise Problem("PandexAI had to give up on this file. It may be too big for the memory of this computer.") from e

    def ask(self, name, job, run_id=None):
        """Lets a helper do a job. It stays there for the next one, with everything it has opened."""
        run_id = run_id or secrets.token_hex(4)
        answer = self._ask(name, job, run_id)
        if "needs" in answer:
            _install(answer["needs"])
            answer = self._ask(name, job, run_id)
        if "error" in answer:
            raise Problem(answer["error"])
        return answer

    def _ask(self, name, job, run_id):
        def started(process):
            self.running[run_id] = process
            if run_id in self.stopped:
                process.kill()

        try:
            answer = self.helpers.setdefault(name, Helper(self.folder, name.startswith("python "))).ask(job, started)
        finally:
            self.running.pop(run_id, None)
        if run_id in self.stopped:
            self.stopped.discard(run_id)
            raise Problem("Stopped.")
        if answer is None:
            raise Problem("PandexAI had to give up on this. It may be too big for the memory of this computer.")
        return answer

    def keep_page(self, html):
        """A page that was made for one look, such as a chart. It is fetched by its id, because it has
        rules of its own, unlike the app's window."""
        page_id = secrets.token_hex(8)
        self.kept_pages[page_id] = html.encode("utf-8")
        while len(self.kept_pages) > 16:
            self.kept_pages.pop(next(iter(self.kept_pages)))
        return page_id

    def kept_page(self, page_id):
        if page_id not in self.kept_pages:
            raise Problem("This chart isn't here any more. Draw it again.")
        return self.kept_pages[page_id]

    def rest(self, everything=False):
        """Closes the helpers that nobody has needed for a while."""
        for helper in list(self.helpers.values()):
            if everything:
                helper.close()
            else:
                helper.rest()

    def stop(self, run_id):
        """Also works for a run that still waits for another one to finish."""
        if run_id:
            self.stopped.add(run_id)
        process = self.running.get(run_id)
        if process:
            process.kill()
        return {"stopped": bool(process)}

    def run(self, command, files, options=None, run_id=None, aside=False):
        """Runs a command, and remembers its report and how its result was made. aside is for the
        small steps of the chat, which would only be in the way in the list of reports."""
        options, aside = options or {}, aside or command in MADE_ELSEWHERE
        fewest, most = {**COMMANDS, **MADE_ELSEWHERE}.get(command, (1, 0))
        if not fewest <= len(files) <= most:
            raise Problem(f"This works with {fewest} to {most} files, not with {len(files)}." if most else "PandexAI doesn't know this command.")
        line = command_line(command, options)
        with self.lock:
            paths, started = [self.path(f) for f in files], time.time()
            marks = {f: self.mark(f) for f in files}
            run_id, steps, helping = run_id or secrets.token_hex(4), None, []
            if command == "sql":
                paths = [options["query"]]
            elif command == "prepare":
                # The other files are named in the steps. There can be more steps than fit on a command line.
                paths, steps = paths[:1], os.path.join(self.store, "incoming", f"{run_id}.txt")
                write_file(steps, "\n".join(options["steps"]))
                line = [f"--steps={steps}"]
            elif command in ("pivot", "customers"):
                line = [f"--show={one_line(options['line'], 2000)}"] if command == "pivot" else line
                for option, value in (("model", self.with_links(files[0])), ("picks", options.get("picks") if command == "pivot" else None)):
                    if value:
                        helping.append(os.path.join(self.store, "incoming", f"{run_id}-{option}.json"))
                        write_json(helping[-1], value)
                        line.append(f"--{option}={helping[-1]}")
            try:
                report = _with_slashes(self.execute(command, line, paths, run_id))
            finally:
                for path in [*([steps] if steps else []), *helping]:
                    os.remove(path)
            if command == "compare":
                from visuals import usual_measure
                # Ages and prices are averaged, amounts are added up. The report has both.
                report["usually"] = {n["column"]: usual_measure(n["column"]) for n in report.get("numbers", [])}
            entry = {
                "id": f"{int(started * 1000):011x}{secrets.token_hex(2)}", "command": command, "files": files, "options": options,
                "made": started, "seconds": round(time.time() - started, 1), "report": report, **({"aside": True} if aside else {}),
            }
            place = "steps" if aside else "reports"
            write_json(os.path.join(self.store, place, f"{entry['id']}.json"), entry)
            for old in self._report_names(place)[MAX_REPORTS:]:
                os.remove(os.path.join(self.store, place, old))
            made = report.get("cleaned_file") or report.get("gathered_file") or report.get("prepared_file") or command == "sql" and report.get("saved_file")
            if made:
                recipes = self._recipes()
                self._follow_kind(made, recipes)
                recipes[made] = {"command": command, "files": files, "options": options, "marks": marks, "made": self.mark(made)}
                write_json(os.path.join(self.store, "recipes.json"), recipes)
            return entry

    def compare_with_old(self, old, file_id, run_id=None):
        """An older version against the one of now. The report is kept like every other one."""
        with self.lock:
            started = time.time()
            report = _with_slashes(self.execute("compare", [], [old.replace("/", os.sep), self.path(file_id)], run_id or secrets.token_hex(4)))
            entry = {"id": f"{int(started * 1000):011x}{secrets.token_hex(2)}", "command": "compare", "files": [old, file_id], "options": {}, "made": started, "seconds": round(time.time() - started, 1), "report": report}
            write_json(os.path.join(self.store, "reports", f"{entry['id']}.json"), entry)
            return entry

    def _report_names(self, place="reports"):
        folder = os.path.join(self.store, place)
        return sorted((n for n in os.listdir(folder) if n.endswith(".json")), reverse=True) if os.path.isdir(folder) else []

    def report(self, report_id):
        """One report again, or None if it is too old to be there still."""
        if not re.fullmatch(r"[0-9a-f]{15}", str(report_id)):
            return None
        found = (read_json(os.path.join(self.store, place, f"{report_id}.json"), None) for place in ("reports", "steps"))
        return next(filter(None, found), None)

    def reports(self):
        entries = [read_json(os.path.join(self.store, "reports", name), None) for name in self._report_names()]
        return [entry for entry in entries if entry]

    def save_rules(self, rules):
        """The rules file the command line uses too. An empty list goes back to the automatic checks."""
        path = os.path.join(self.folder, RULES_FILE)
        rules = [one_line(rule, 500) for rule in rules if str(rule).strip()]
        if rules:
            write_file(path, "\n".join(["# Rules for PandexAI, one per line.", *rules, ""]))
        elif os.path.exists(path):
            os.remove(path)
        return {"rules": rules}

    def rules(self):
        try:
            with open(os.path.join(self.folder, RULES_FILE), encoding="utf-8-sig") as f:
                return [line.strip() for line in f if line.strip() and not line.strip().startswith("#")]
        except (OSError, UnicodeDecodeError):
            return []

    # ---------------------------------------------------------------- keeping results up to date

    def _recipes(self):
        return read_json(os.path.join(self.store, "recipes.json"), {})

    def _outdated(self, file_id):
        """The recipe of a cleaned or combined file, if the files it was made from have changed
        since. A result that was changed by hand, for example in Excel, is never outdated: that
        work must not get lost."""
        file, _sheet = split_sheet(file_id)
        recipe = self._recipes().get(file)
        paths = [file, *(split_sheet(f)[0] for f in recipe["files"])] if recipe else []
        if not recipe or not all(os.path.exists(os.path.join(self.folder, p)) for p in paths) or self.mark(file) != recipe["made"]:
            return None
        changed = any(self._outdated(f) or self.mark(f) != recipe["marks"][f] for f in recipe["files"])
        return recipe if changed else None

    def recipe(self, file_id):
        """How a file was made, if PandexAI has made it: {"command", "files", "options", "made", ...}."""
        return self._recipes().get(split_sheet(file_id)[0], {})

    def recipe_report(self, file_id):
        """What the command said when it made a file."""
        for name in self._report_names("steps") + self._report_names():
            entry = self.report(name.removesuffix(".json"))
            if entry and file_id in (entry["report"].get("prepared_file"), entry["report"].get("saved_file")):
                return entry["report"]
        return {}

    def _follow_kind(self, made, recipes):
        """A result that has become too long for Excel is a CSV file from then on. Whatever goes by the name
        of the Excel file gets the new one."""
        stem, kind = os.path.splitext(made)
        before = stem + {".xlsx": ".csv", ".csv": ".xlsx"}.get(kind, kind)
        if before == made or before not in recipes or os.path.exists(os.path.join(self.folder, before)):
            return

        def renamed(value):
            if isinstance(value, dict):
                return {renamed(k): renamed(v) for k, v in value.items()}
            if isinstance(value, list):
                return [renamed(v) for v in value]
            return made + value[len(before):] if isinstance(value, str) and (value == before or value.startswith(f"{before}::")) else value

        del recipes[before]
        recipes.update(renamed(recipes))
        for path in [*(os.path.join(self.store, name) for name in ("links.json", "alerts.json", "stored.json")), *(os.path.join(self._dashboard_folder(d["id"]), "info.json") for d in self.dashboards())]:
            known = read_json(path, None)
            if known is not None and renamed(known) != known:
                write_json(path, renamed(known))

    def _made_with(self, command):
        return {f: r for f, r in self._recipes().items() if r["command"] == command and os.path.exists(os.path.join(self.folder, f))}

    def answers(self):
        """The files that are answers to a question in SQL, with their recipes."""
        return self._made_with("sql")

    def prepared(self):
        """The files that were prepared step by step, with their recipes."""
        return self._made_with("prepare")

    def is_made_from(self, file_id, other):
        """Whether a file, or one that it was made from, was made from the other one."""
        sources = [split_sheet(f)[0] for f in self.recipe(file_id).get("files", [])]
        return other in sources or any(self.is_made_from(f, other) for f in sources)

    def changed_by_hand(self, command, file_id):
        """Whether doing this again would overwrite a result that somebody has corrected since."""
        return any(
            recipe["command"] == command and recipe["files"][:1] == [file_id] and os.path.isfile(os.path.join(self.folder, made))
            and self.mark(made) != recipe["made"] for made, recipe in self._recipes().items())

    def refresh(self, file_id):
        """Makes a cleaned or combined file again if it is outdated, and before that the ones it was
        made from. So new numbers in the original reach everything that was built on it."""
        if self._outdated(file_id):
            with self.lock:
                recipe = self._outdated(file_id)  # somebody else may have done it in the meantime
                if recipe:
                    for source in recipe["files"]:
                        self.refresh(source)
                    self.run(recipe["command"], recipe["files"], recipe["options"])

    def with_links(self, file_id):
        """The tables that are linked with a file, for a helper that uses them together with it, or None. All
        of them have the newest numbers then."""
        model = self.links.around(file_id)
        for known in [file_id, *(t["file"] for t in (model or {"tables": []})["tables"])]:
            self.refresh(known)
        return {**model, "tables": [{**t, "file": self.path(t["file"])} for t in model["tables"]]} if model else None

    # ---------------------------------------------------------------- dashboards

    def _dashboard_folder(self, dashboard_id):
        folder = os.path.join(self.store, "dashboards", str(dashboard_id))
        if not re.fullmatch(r"[0-9a-f]{12}", str(dashboard_id)) or not os.path.isfile(os.path.join(folder, "info.json")):
            raise Problem("This dashboard doesn't exist any more.")
        return folder

    def dashboard(self, dashboard_id):
        return read_json(os.path.join(self._dashboard_folder(dashboard_id), "info.json"), {})

    def dashboards(self):
        folder = os.path.join(self.store, "dashboards")
        names = os.listdir(folder) if os.path.isdir(folder) else []
        found = [read_json(os.path.join(folder, name, "info.json"), None) for name in names]
        return sorted((info for info in found if info), key=lambda info: info["title"].lower())

    def page(self, dashboard_id, shared=False):
        """The finished page. Colleagues get their own version, which has no editor and holds only
        the columns its charts use."""
        folder = self._dashboard_folder(dashboard_id)
        with open(os.path.join(folder, "shared.html" if shared else "page.html"), "rb") as f:
            return f.read()

    def private_page(self, dashboard_id, rows, hides=()):
        """The page for somebody who may only see some rows, {"column", "values"}, or not all columns. It holds
        nothing else, and it is made anew when the dashboard is. A dashboard that doesn't have the column of
        the rows, or nothing but hidden ones, is not for them."""
        folder, info = self._dashboard_folder(dashboard_id), self.dashboard(dashboard_id)

        def read(known):
            if "problem" in known:
                raise Problem(known["problem"])
            with open(page, "rb") as f:
                return f.read()

        name = f"private-{hashlib.sha256(json.dumps([rows, sorted(hides)], sort_keys=True).encode()).hexdigest()[:20]}"
        page, note = os.path.join(folder, f"{name}.html"), os.path.join(folder, f"{name}.json")
        known = read_json(note, {})
        if known.get("built") == info["built"]:
            try:
                return read(known)  # nobody has to wait for a run that is going on
            except OSError:
                pass
        with self.lock:
            info, known = self.dashboard(dashboard_id), read_json(note, {})
            if known.get("built") != info["built"]:
                rows_file = os.path.join(folder, f"{name}.rows")
                write_json(rows_file, [rows] if rows else [])
                try:
                    self._build_page(folder, dict(info), [f"--layout={os.path.join(folder, 'layout.txt')}", "--locked", f"--rows={rows_file}", *(f"--hide={column}" for column in hides)], f"{name}.html")
                    known = {"built": info["built"]}
                except Problem as e:
                    known = {"built": info["built"], "problem": str(e)}
                finally:
                    os.remove(rows_file)
                write_json(note, known)
            return read(known)

    def choices(self):
        """The columns of the shared dashboards by which rows can be kept private, with their values."""
        found = {}
        for info in self.dashboards():
            if info["shared"]:
                path = os.path.join(self._dashboard_folder(info["id"]), "choices.json")
                if not os.path.exists(path):  # it was shared with an older version
                    try:
                        with self.lock:
                            self._build(info["id"])
                    except (Problem, OSError):
                        continue
                for entry in read_json(path, []):
                    known = found.setdefault(entry["column"], {"column": entry["column"], "values": [], "dashboards": []})
                    known["values"] = sorted({*known["values"], *entry["values"]}, key=lambda v: (v.lower(), v))
                    known["dashboards"].append(info["title"])
        return sorted(found.values(), key=lambda e: (-len(e["dashboards"]), len(e["values"]) > 40, e["column"].lower()))

    def shared_columns(self):
        """All columns that the shared dashboards use, for hiding some of them from somebody."""
        found = {}
        for info in self.dashboards():
            if info["shared"]:
                for column in info.get("shared_columns", []):
                    found.setdefault(column.lower(), column)
        return sorted(found.values(), key=str.lower)

    def layout(self, dashboard_id):
        """What a dashboard shows, as it is written down: {"charts", "filters", "settings"}."""
        from dashboard import read_layout

        layout = read_layout(os.path.join(self._dashboard_folder(dashboard_id), "layout.txt"))
        return {"charts": layout.pop("visuals"), "filters": layout.pop("filters"), "settings": {k: v for k, v in layout.items() if k not in ("with", "links")}}

    def dashboard_facts(self, dashboard_id):
        """The main numbers of its charts."""
        facts = read_json(os.path.join(self._dashboard_folder(dashboard_id), "facts.json"), None)
        if facts is None or "key_figures" not in facts:  # made by an older version
            with self.lock:
                facts = self._build(dashboard_id)[1]
        return facts

    def report_on(self, dashboard_id, kinds, run_id=None):
        """A dashboard as files for PowerPoint, Word, Excel or as a PDF. They stand in the results folder of its
        table, under the title of the dashboard."""
        with self.lock:
            folder, info = self._dashboard_folder(dashboard_id), self.dashboard(dashboard_id)
            line = [f"--as={kind}" for kind in kinds] + [f"--layout={os.path.join(folder, 'layout.txt')}"] + [f"--logo={os.path.join(folder, n)}" for n in os.listdir(folder) if n.startswith("logo.")]
            if info.get("model"):
                line.append(f"--model={os.path.join(folder, 'model.json')}")
            report = _with_slashes(self.execute("report", line, [self.path(info["file"])], run_id or secrets.token_hex(4)))
        if "warning" in report:
            raise Problem(report["warning"])
        return report

    def origins(self, file_id):
        """The files in the folder that a file goes back to: itself, or the ones it was made from."""
        sources = self.recipe(file_id).get("files", [])
        return list(dict.fromkeys(o for f in sources for o in self.origins(split_sheet(f)[0]))) if sources else [split_sheet(file_id)[0]]

    def figures(self, dashboard_id):
        """The key figures of a dashboard, for an alert about one of them: [{"title", "what", "unit"}]."""
        found = []
        for visual in self.dashboard_facts(dashboard_id)["visuals"]:
            match = re.fullmatch(r"(?:([^:\"]+):\s+)?(.+?)(?:\s+(?:vs|versus|compared|goal|target|running)\b.*?)?(?:\s+in\s+(\S+))?(?:\s+(?:narrow|half|wide|full))?", visual["visual"]) if visual["shown_as"] == "card" else None
            if match:
                what = re.sub(r"\s+(?:vs|versus|compared|goal|target|running)\b.*$", "", match[2])
                found.append({"title": match[1] or what[:1].upper() + what[1:], "what": what, "unit": match[3]})
        return {"file": self.dashboard(dashboard_id)["file"], "figures": found}

    def make_dashboard(self, file_id, title, run_id=None):
        return self.build_dashboard(file_id, title, run_id)[0]

    def build_dashboard(self, file_id, title, run_id=None, charts=(), filters=(), also=()):
        """A new dashboard with the given charts, or with ones that suit the data. They are written
        down as its layout, so that it can be changed, and built again from newer numbers. "also" are
        tables that it uses without a link. Returns its description and the report."""
        settings, dashboard_id = self.settings(), secrets.token_hex(6)
        folder = os.path.join(self.store, "dashboards", dashboard_id)
        info = {"id": dashboard_id, "title": one_line(title, 80) or "Dashboard", "file": file_id, "shared": False, **({"also": list(also)} if also else {})}
        look = {"title": info["title"], "color": settings["color"] or USUAL_COLOR}
        with self.lock:
            os.makedirs(folder)
            try:
                self._store_logo(folder, settings["logo"])
                line = [f"--{k}={v}" for k, v in look.items()]
                if charts:
                    write_file(os.path.join(folder, "layout.txt"), _layout_text(look, charts, filters))
                    line = [f"--layout={os.path.join(folder, 'layout.txt')}"]
                else:
                    line += [f"--filter={one_line(name)}" for name in filters]
                report = self._build_page(folder, info, line, "page.html", run_id)
                _all_charts_or_none(report)
                if not charts:
                    write_file(os.path.join(folder, "layout.txt"), _layout_text(look, [v["visual"] for v in report["visuals"]], report["filters"]))
                return self._finish(folder, info, report), report
            except BaseException:
                shutil.rmtree(folder, ignore_errors=True)
                raise

    def _store_logo(self, folder, logo):
        for name in os.listdir(folder):
            if name.startswith("logo."):
                os.remove(os.path.join(folder, name))
        if logo:
            extension, picture = read_picture(logo)
            write_file(os.path.join(folder, f"logo.{extension}"), picture)

    def _build_page(self, folder, info, line, name, run_id=None):
        logo = [f"--logo={os.path.join(folder, n)}" for n in os.listdir(folder) if n.startswith("logo.")]
        info["mark"], model = self.mark(info["file"]), self.links.around(info["file"], info.get("also", ()))
        info["defined"], info["page"] = self.defined(), page_mark()
        info.pop("model", None)
        if model:
            info["model"], info["marks"] = model, {t["file"]: self.mark(t["file"]) for t in model["tables"]}
            write_json(os.path.join(folder, "model.json"), {**model, "tables": [{**t, "file": self.path(t["file"])} for t in model["tables"]]})
            line = [*line, f"--model={os.path.join(folder, 'model.json')}"]
        report = self.execute("dashboard", [*line, *logo], [self.path(info["file"])], run_id or secrets.token_hex(4))
        if "warning" in report:
            raise Problem(report["warning"])
        with open(os.path.join(self.folder, report["dashboard_file"]), "rb") as f:
            write_file(os.path.join(folder, name), f.read())
        return report

    def _finish(self, folder, info, report):
        info.update(
            title=report["title"], built=time.time(), rows=report["row_count"], columns=report["columns_in_the_page"],
            left_out=[entry["visual"] for entry in report.get("visuals_left_out", [])],
        )
        write_json(os.path.join(folder, "facts.json"), {k: report.get(k) for k in ("row_count", "visuals", "visuals_left_out", "filters", "key_figures")})
        write_json(os.path.join(folder, "info.json"), info)
        return info

    def _build(self, dashboard_id, run_id=None):
        """Builds the page from the layout and the newest numbers. If it is shared, the colleagues'
        version comes first, so that the description is about the complete one."""
        folder, info = self._dashboard_folder(dashboard_id), self.dashboard(dashboard_id)
        layout, shared = f"--layout={os.path.join(folder, 'layout.txt')}", os.path.join(folder, "shared.html")
        if info["shared"]:
            choices = f"--choices={os.path.join(folder, 'choices.json')}"
            seen = self._build_page(folder, info, [layout, "--locked", choices], "shared.html", run_id)["columns_in_the_page"]
            info["shared_columns"] = seen
        elif os.path.exists(shared):
            os.remove(shared)
        for name in os.listdir(folder):  # they were made from older numbers
            if name.startswith("private-"):
                os.remove(os.path.join(folder, name))
        report = self._build_page(folder, info, [layout], "page.html", run_id)
        return self._finish(folder, info, report), report

    def defined(self):
        """Changes whenever a key figure does, or None if the project has none."""
        try:
            stat = os.stat(os.path.join(self.folder, FIGURES_FILE))
        except OSError:
            return None
        return [stat.st_mtime_ns, stat.st_size]

    def refresh_dashboard(self, dashboard_id, always=False):
        """Builds a dashboard again if its data has changed since. Returns its description, with
        the reason in "problem" if that didn't work and the old numbers are still shown."""
        info = self.dashboard(dashboard_id)
        try:
            # Usually nothing has changed. Then nobody has to wait for a run that is going on.
            if not always and self._is_current(info):
                return info
            with self.lock:
                for file_id in [info["file"], *(t["file"] for t in (self.links.around(info["file"], info.get("also", ())) or {"tables": []})["tables"])]:
                    self.refresh(file_id)
                info = self.dashboard(dashboard_id)
                if always or not self._is_current(info):
                    info, _report = self._build(dashboard_id)
        except (Problem, OSError) as e:
            missing = isinstance(e, FileNotFoundError)
            info["problem"] = f"'{split_sheet(info['file'])[0]}' isn't in the folder any more." if missing else str(e)
        return info

    def _is_current(self, info):
        """Whether a dashboard shows the newest numbers of its file, and of the ones that are linked with it."""
        model = self.links.around(info["file"], info.get("also", ()))
        marks = {info["file"]: info.get("mark"), **(info.get("marks", {}) if model else {})}
        return model == info.get("model") and self.defined() == info.get("defined") and page_mark() == info.get("page") and all(not self._outdated(f) and self.mark(f) == mark for f, mark in marks.items())

    def change_dashboard(self, dashboard_id, charts, title=None, filters=None, run_id=None):
        """Gives a dashboard other charts and keeps the rest of it. Returns its description and the report."""
        before = self.layout(dashboard_id)
        settings = {k: v for k, v in before["settings"].items() if k != "logo"} | ({"title": one_line(title, 80)} if title else {})
        return self._change(dashboard_id, _layout_text(settings, charts, before["filters"] if filters is None else filters), KEEP, _all_charts_or_none, run_id)

    def add_chart(self, dashboard_id, file_id, line, line_alone):
        """Puts one more chart on a dashboard, about its own file or about another one."""
        with self.lock:
            folder, before = self._dashboard_folder(dashboard_id), self.dashboard(dashboard_id)
            known = {before["file"], *(t["file"] for t in (self.links.around(before["file"], before.get("also", ())) or {"tables": []})["tables"])}
            if file_id not in known:
                write_json(os.path.join(folder, "info.json"), {**before, "also": [*before.get("also", []), file_id]})
            layout, chart = self.layout(dashboard_id), line_alone if file_id == before["file"] else line

            def check(report):
                for lost in report.get("visuals_left_out", []):
                    if lost["visual"] == chart:
                        raise Problem(f"This chart can't be put on “{before['title']}”. {lost['why']}")

            try:
                settings = {k: v for k, v in layout["settings"].items() if k != "logo"}
                return self._change(dashboard_id, _layout_text(settings, [*layout["charts"], chart], layout["filters"]), KEEP, check)
            except Problem:
                write_json(os.path.join(folder, "info.json"), before)
                self._build(dashboard_id)
                raise

    def save_dashboard(self, dashboard_id, layout, logo=None):
        """Keeps what was changed in the dashboard's editor."""
        return self._change(dashboard_id, str(layout)[:200_000], logo)[0]

    def _change(self, dashboard_id, layout, logo, check=None, run_id=None):
        """If the changed layout doesn't work, the old one stays."""
        with self.lock:
            folder = self._dashboard_folder(dashboard_id)
            before = {}
            for name in os.listdir(folder):
                if name.startswith(("layout.", "logo.")):
                    with open(os.path.join(folder, name), "rb") as f:
                        before[name] = f.read()
            try:
                if logo is not KEEP:
                    self._store_logo(folder, logo)
                write_file(os.path.join(folder, "layout.txt"), layout)
                info, report = self._build(dashboard_id, run_id)
                if check:
                    check(report)
                return info, report
            except Problem:
                self._store_logo(folder, None)
                for name, content in before.items():
                    write_file(os.path.join(folder, name), content)
                if check:
                    self._build(dashboard_id)  # the page may be the new one already
                raise

    def share_dashboard(self, dashboard_id, shared):
        with self.lock:
            folder, info = self._dashboard_folder(dashboard_id), self.dashboard(dashboard_id)
            info["shared"] = bool(shared)
            write_json(os.path.join(folder, "info.json"), info)
            return self._build(dashboard_id)[0]

    def remove_dashboard(self, dashboard_id):
        with self.lock:
            folder = self._dashboard_folder(dashboard_id)
            token = secrets.token_hex(8)
            backup = os.path.join(self.folder, ".pandex", "backup", "dashboards", token)
            os.makedirs(os.path.dirname(backup), exist_ok=True)
            os.replace(folder, backup)
            self.undoable[token] = (backup, os.path.relpath(folder, self.folder))
            return {"undo": token}

    # ---------------------------------------------------------------- the company's look

    def settings(self):
        return {"company": "", "color": None, "logo": None, **read_json(os.path.join(self.store, "settings.json"), {})}

    def save_settings(self, changes):
        settings = self.settings()
        if "company" in changes:
            settings["company"] = one_line(changes["company"], 80)
        if "color" in changes:
            color = changes["color"]
            if color and not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                raise Problem("Pick the color again, it didn't arrive as a color code.")
            settings["color"] = color or None
        if "logo" in changes:
            if changes["logo"]:
                read_picture(changes["logo"])
            settings["logo"] = changes["logo"] or None
        write_json(os.path.join(self.store, "settings.json"), settings)
        return settings


def _layout_text(settings, charts, filters):
    """A dashboard written down, one chart per line, as "--layout" reads it."""
    lines = [one_line(chart, 300) for chart in charts if str(chart).strip()]
    for line in lines:
        # Such a line would be a setting or a comment instead. A logo, for example, would name a file.
        if re.match(r"#|(title|color|logo|filters?|with|link)\s*:", line, re.IGNORECASE):
            raise Problem(f"'{line}' isn't a chart.")
    if not lines:
        raise Problem("A dashboard needs at least one chart.")
    top = [f"{name}: {value}" for name, value in settings.items()]
    return "\n".join([*top, *([f"filter: {', '.join(map(one_line, filters))}"] if filters else []), "", *lines, ""])


def _all_charts_or_none(report):
    """Somebody who sees the dashboard would wonder about a chart that is missing. Whoever asked for
    it can correct it."""
    if report.get("visuals_left_out"):
        raise Problem(" ".join(f"'{v['visual']}' can't be shown. {v['why']}" for v in report["visuals_left_out"]))


def read_picture(text):
    """A logo as the browser sends it, "data:image/png;base64,...", as (extension, bytes)."""
    match = LOGO.fullmatch(text or "")
    if not match or len(text) > MAX_LOGO:
        raise Problem("Use a PNG, JPG, SVG, GIF or WebP picture under 500 KB as the logo.")
    try:
        return {"jpeg": "jpg", "svg+xml": "svg"}.get(match[1], match[1]), base64.b64decode(match[2], validate=True)
    except binascii.Error as e:
        raise Problem("This picture can't be read. Try another one.") from e


def _same_content(a, b):
    if os.path.getsize(a) != os.path.getsize(b):
        return False
    with open(a, "rb") as x, open(b, "rb") as y:
        while True:
            part = x.read(1 << 20)
            if part != y.read(1 << 20):
                return False
            if not part:
                return True


def _with_slashes(report):
    """Paths in a report the way the app knows files, whatever system it runs on."""
    if isinstance(report, dict):
        return {k: v.replace(os.sep, "/") if isinstance(v, str) and re.search(r"(^|_)(file|folder)$", k) else _with_slashes(v)
                for k, v in report.items()}
    return [_with_slashes(v) for v in report] if isinstance(report, list) else report
