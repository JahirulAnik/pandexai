import base64
import binascii
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time

from discovery import DATA_EXTENSIONS, discover_data_files, is_data_file, split_sheet

# One folder with data files, as the app shows it: the files, what was made from them, the reports
# and the dashboards. The work itself is done by the same scripts the command line runs, each in a
# process of its own, so a problem with one file can't take the app down and a run can be stopped.

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
# How many files a command takes at least and at most.
COMMANDS = {
    "clean": (1, 1), "gather": (1, 50), "profile": (1, 1), "analyze": (1, 1), "validate": (1, 1), "compare": (1, 2),
    "anomalies": (1, 50),
}
# Results that are data again, and can be used as the next input.
REUSABLE = {"cleaned": "cleaned.xlsx", "gathered": "gathered.xlsx"}
RULES_FILE = "pandex-rules.txt"
MAX_UPLOAD = 1_000_000_000
MAX_REPORTS = 100
PREVIEW_ROWS, PREVIEW_COLUMNS = 60, 80
LOGO = re.compile(r"data:image/(png|jpeg|gif|webp|svg\+xml);base64,([A-Za-z0-9+/=]+)")
MAX_LOGO = 700_000
# Spruce, as in the app itself. A company that has chosen its own color gets that one.
USUAL_COLOR = "#0c7a74"


class Problem(ValueError):
    """Something the person can understand and act on. The message is shown as it is."""


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write(path, content):
    """Written next to the old version first, so that a crash can't leave half a file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = content if isinstance(content, bytes) else content.encode("utf-8")
    temporary = f"{path}.{secrets.token_hex(4)}"
    with open(temporary, "wb") as f:
        f.write(data)
    os.replace(temporary, path)


def _write_json(path, value):
    _write(path, json.dumps(value, ensure_ascii=False, indent=1))


def _one_line(text, limit=200):
    return re.sub(r"\s+", " ", str(text)).strip()[:limit]


def safe_name(name):
    """The name a file gets when it is added: no folders, and nothing Windows can't store."""
    name = os.path.basename(str(name).replace("\\", "/"))
    name = re.sub(r'[\x00-\x1f<>:"/|?*]', "_", name).strip(" .")
    stem, extension = os.path.splitext(name)
    if extension.lower() not in DATA_EXTENSIONS:
        raise Problem(f"PandexAI reads CSV, Excel (.xlsx) and JSON files. '{name or 'This file'}' is something else.")
    if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", stem) or not is_data_file(name):
        raise Problem(f"'{name}' is a name that is used for something else. Rename the file and add it again.")
    return stem[:120] + extension


def command_line(command, options):
    """The options of the app's forms as the script expects them. They are written "--name=value",
    so that a value starting with a dash can't turn into an option of its own."""
    line = []
    if command == "clean":
        for rule in options.get("fill", []):
            how, column = _one_line(rule["how"]), rule.get("column")
            line.append(f"--fill={column}={how}" if column else f"--fill={how}")
        if options.get("day_first"):
            line.append("--day-first")
    elif command == "gather":
        line += [f"--on={_one_line(link)}" for link in options.get("on", []) if str(link).strip()]
    elif command == "validate":
        line += [f"--rule={_one_line(rule, 500)}" for rule in options.get("rules", []) if str(rule).strip()]
    elif command == "compare":
        if options.get("key"):
            line.append(f"--key={_one_line(options['key'])}")
        if options.get("date"):
            line.append(f"--date={_one_line(options['date'])}")
        if options.get("between"):
            periods = [_one_line(period) for period in options["between"]]
            if len(periods) != 2 or not all(re.fullmatch(r"\d{4}[\dQ-]*", period) for period in periods):
                raise Problem("Write the two periods like 2024 and 2025, or 2024-03 and 2024-04.")
            line += ["--between", *periods]
    if command in ("compare", "anomalies") and options.get("period"):
        line.append(f"--period={_one_line(options['period'])}")
    return line


class Workspace:
    def __init__(self, folder):
        self.folder = os.path.abspath(folder)
        self.store = os.path.join(self.folder, ".pandex", "app")
        self.lock = threading.RLock()  # one run at a time: two could write the same results folder
        self.running = {}
        self.stopped = set()
        self.previews = {}
        self.undoable = {}

    # ---------------------------------------------------------------- files

    def files(self):
        """The data files in the folder, and the cleaned and combined versions made from them. A
        file is known by its path inside the folder, written with "/" on every system."""
        found = [self._describe(name, []) for name in discover_data_files(self.folder)]
        self._find_results("", [], found)
        return found

    def _find_results(self, parent, steps, found):
        with os.scandir(os.path.join(self.folder, parent)) as entries:
            folders = sorted(e.name for e in entries if e.is_dir() and e.name.endswith("_results"))
        for name in folders:
            for step, result in REUSABLE.items():
                path = "/".join(filter(None, [parent, name, result]))
                if name.endswith(f"_{step}_results") and os.path.isfile(os.path.join(self.folder, path)):
                    made = [*steps, step]
                    found.append(self._describe(path, made))
                    if len(made) < 4:
                        self._find_results(f"{parent}/{name}" if parent else name, made, found)

    def _describe(self, file_id, steps):
        stat = os.stat(os.path.join(self.folder, file_id))
        first = file_id.split("/")[0]
        name = re.sub(r"_(cleaned|gathered)_results$", "", first) if steps else file_id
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
        is_result = len(inside) > 1 and inside[0].endswith("_results") and os.path.splitext(full)[1] in (".xlsx", ".html")
        if inside[0] == ".." or not (is_result or file_id in {f["id"] for f in self.files()}) or not os.path.isfile(full):
            raise Problem(f"'{file_id}' isn't in the folder any more.")
        return full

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
                        undo = self._put_aside(name)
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

    def _put_aside(self, file_id):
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
            return {"undo": self._put_aside(file_id)}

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
        file, sheet = split_sheet(path)
        self.refresh(file_id)
        key = (path, *self.mark(file_id))
        if key not in self.previews:
            import pandas as pd
            from checks import count_blank_like
            from clean import json_safe, open_table
            from cleaner import is_id_column, read_date_column, typed_view
            from loaders import sheets_with_data, source_row_numbers

            full = os.path.join(self.folder, path)
            sheets = sheets_with_data(os.path.join(self.folder, file)) if file.lower().endswith((".xlsx", ".xls")) else []
            try:
                df, _duplicate_names, notes = open_table(full)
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
                columns.append({"name": str(column), "kind": kind, "missing": int(values.isna().sum()) + blank})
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
        return {"id": file_id, **self.previews[key]}

    # ---------------------------------------------------------------- running a command

    def _execute(self, script, line, paths, run_id):
        """Runs one script and returns its report. A refused run becomes a Problem."""
        settings = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
        process = subprocess.Popen(
            [sys.executable, "-X", "utf8", os.path.join(SCRIPTS, f"{script}.py"), *line, "--", *paths], cwd=self.folder,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **settings,
        )
        self.running[run_id] = process
        try:
            output, _nothing = process.communicate()
        finally:
            self.running.pop(run_id, None)
        if run_id in self.stopped:
            self.stopped.discard(run_id)
            raise Problem("Stopped. Nothing was changed in your file.")
        try:
            report = json.loads(output)
        except ValueError as e:
            raise Problem("PandexAI had to give up on this file. It may be too big for the memory of this computer.") from e
        if "error" in report:
            raise Problem(report["error"])
        return report

    def stop(self, run_id):
        process = self.running.get(run_id)
        if process:
            self.stopped.add(run_id)
            process.kill()
        return {"stopped": bool(process)}

    def run(self, command, files, options=None, run_id=None):
        """Runs a command, and remembers its report and how its result was made."""
        options = options or {}
        fewest, most = COMMANDS.get(command, (1, 0))
        if not fewest <= len(files) <= most:
            raise Problem("This doesn't work with these files.")
        line = command_line(command, options)
        with self.lock:
            paths, started = [self.path(f) for f in files], time.time()
            marks = {f: self.mark(f) for f in files}
            report = _with_slashes(self._execute(command, line, paths, run_id or secrets.token_hex(4)))
            if command == "compare":
                from visuals import usual_measure
                # Ages and prices are averaged, amounts are added up. The report has both.
                report["usually"] = {n["column"]: usual_measure(n["column"]) for n in report.get("numbers", [])}
            entry = {
                "id": f"{int(started * 1000):011x}{secrets.token_hex(2)}", "command": command, "files": files, "options": options,
                "made": started, "seconds": round(time.time() - started, 1), "report": report,
            }
            _write_json(os.path.join(self.store, "reports", f"{entry['id']}.json"), entry)
            for old in self._report_names()[MAX_REPORTS:]:
                os.remove(os.path.join(self.store, "reports", old))
            made = report.get("cleaned_file") or report.get("gathered_file")
            if made:
                recipes = self._recipes()
                recipes[made] = {"command": command, "files": files, "options": options, "marks": marks, "made": self.mark(made)}
                _write_json(os.path.join(self.store, "recipes.json"), recipes)
            return entry

    def _report_names(self):
        folder = os.path.join(self.store, "reports")
        return sorted((n for n in os.listdir(folder) if n.endswith(".json")), reverse=True) if os.path.isdir(folder) else []

    def reports(self):
        entries = [_read_json(os.path.join(self.store, "reports", name), None) for name in self._report_names()]
        return [entry for entry in entries if entry]

    def save_rules(self, rules):
        """The rules file the command line uses too. An empty list goes back to the automatic checks."""
        path = os.path.join(self.folder, RULES_FILE)
        rules = [_one_line(rule, 500) for rule in rules if str(rule).strip()]
        if rules:
            _write(path, "\n".join(["# Rules for PandexAI, one per line.", *rules, ""]))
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
        return _read_json(os.path.join(self.store, "recipes.json"), {})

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

    # ---------------------------------------------------------------- dashboards

    def _dashboard_folder(self, dashboard_id):
        folder = os.path.join(self.store, "dashboards", str(dashboard_id))
        if not re.fullmatch(r"[0-9a-f]{12}", str(dashboard_id)) or not os.path.isfile(os.path.join(folder, "info.json")):
            raise Problem("This dashboard doesn't exist any more.")
        return folder

    def dashboard(self, dashboard_id):
        return _read_json(os.path.join(self._dashboard_folder(dashboard_id), "info.json"), {})

    def dashboards(self):
        folder = os.path.join(self.store, "dashboards")
        names = os.listdir(folder) if os.path.isdir(folder) else []
        found = [_read_json(os.path.join(folder, name, "info.json"), None) for name in names]
        return sorted((info for info in found if info), key=lambda info: info["title"].lower())

    def page(self, dashboard_id, shared=False):
        """The finished page. Colleagues get their own version, which has no editor and holds only
        the columns its charts use."""
        folder = self._dashboard_folder(dashboard_id)
        with open(os.path.join(folder, "shared.html" if shared else "page.html"), "rb") as f:
            return f.read()

    def make_dashboard(self, file_id, title, run_id=None):
        """A new dashboard with visuals that suit the data. They are written down as its layout, so
        that it can be changed, and built again from newer numbers."""
        settings, dashboard_id = self.settings(), secrets.token_hex(6)
        folder = os.path.join(self.store, "dashboards", dashboard_id)
        info = {"id": dashboard_id, "title": _one_line(title, 80) or "Dashboard", "file": file_id, "shared": False}
        look = {"title": info["title"], "color": settings["color"] or USUAL_COLOR}
        with self.lock:
            os.makedirs(folder)
            try:
                self._store_logo(folder, settings["logo"])
                report = self._build_page(folder, info, [f"--{k}={v}" for k, v in look.items()], "page.html", run_id)
                if report["filters"]:
                    look["filter"] = ", ".join(report["filters"])
                lines = [*(f"{k}: {v}" for k, v in look.items()), "", *(v["visual"] for v in report["visuals"]), ""]
                _write(os.path.join(folder, "layout.txt"), "\n".join(lines))
                return self._finish(folder, info, report)
            except BaseException:
                shutil.rmtree(folder, ignore_errors=True)
                raise

    def _store_logo(self, folder, logo):
        for name in os.listdir(folder):
            if name.startswith("logo."):
                os.remove(os.path.join(folder, name))
        if logo:
            extension, picture = read_picture(logo)
            _write(os.path.join(folder, f"logo.{extension}"), picture)

    def _build_page(self, folder, info, line, name, run_id=None):
        logo = [f"--logo={os.path.join(folder, n)}" for n in os.listdir(folder) if n.startswith("logo.")]
        info["mark"] = self.mark(info["file"])
        report = self._execute("dashboard", [*line, *logo], [self.path(info["file"])], run_id or secrets.token_hex(4))
        if "warning" in report:
            raise Problem(report["warning"])
        with open(os.path.join(self.folder, report["dashboard_file"]), "rb") as f:
            _write(os.path.join(folder, name), f.read())
        return report

    def _finish(self, folder, info, report):
        info.update(
            title=report["title"], built=time.time(), rows=report["row_count"], columns=report["columns_in_the_page"],
            left_out=[entry["visual"] for entry in report.get("visuals_left_out", [])],
        )
        _write_json(os.path.join(folder, "info.json"), info)
        return info

    def _build(self, dashboard_id):
        """Builds the page from the layout and the newest numbers. If it is shared, the colleagues'
        version comes first, so that the description is about the complete one."""
        folder, info = self._dashboard_folder(dashboard_id), self.dashboard(dashboard_id)
        layout, shared = f"--layout={os.path.join(folder, 'layout.txt')}", os.path.join(folder, "shared.html")
        if info["shared"]:
            seen = self._build_page(folder, info, [layout, "--locked"], "shared.html")["columns_in_the_page"]
            info["shared_columns"] = seen
        elif os.path.exists(shared):
            os.remove(shared)
        return self._finish(folder, info, self._build_page(folder, info, [layout], "page.html"))

    def refresh_dashboard(self, dashboard_id, always=False):
        """Builds a dashboard again if its data has changed since. Returns its description, with
        the reason in "problem" if that didn't work and the old numbers are still shown."""
        info = self.dashboard(dashboard_id)
        try:
            # Usually nothing has changed. Then nobody has to wait for a run that is going on.
            if not always and not self._outdated(info["file"]) and self.mark(info["file"]) == info.get("mark"):
                return info
            with self.lock:
                self.refresh(info["file"])
                info = self.dashboard(dashboard_id)
                if always or self.mark(info["file"]) != info.get("mark"):
                    info = self._build(dashboard_id)
        except (Problem, OSError) as e:
            missing = isinstance(e, FileNotFoundError)
            info["problem"] = f"'{split_sheet(info['file'])[0]}' isn't in the folder any more." if missing else str(e)
        return info

    def save_dashboard(self, dashboard_id, layout, logo=None):
        """Keeps what was changed in the dashboard's editor. If the changed layout doesn't work, the
        old one stays."""
        with self.lock:
            folder = self._dashboard_folder(dashboard_id)
            before = {}
            for name in os.listdir(folder):
                if name.startswith(("layout.", "logo.")):
                    with open(os.path.join(folder, name), "rb") as f:
                        before[name] = f.read()
            try:
                self._store_logo(folder, logo)
                _write(os.path.join(folder, "layout.txt"), str(layout)[:200_000])
                return self._build(dashboard_id)
            except Problem:
                self._store_logo(folder, None)
                for name, content in before.items():
                    _write(os.path.join(folder, name), content)
                raise

    def share_dashboard(self, dashboard_id, shared):
        with self.lock:
            folder, info = self._dashboard_folder(dashboard_id), self.dashboard(dashboard_id)
            info["shared"] = bool(shared)
            _write_json(os.path.join(folder, "info.json"), info)
            return self._build(dashboard_id)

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
        return {"company": "", "color": None, "logo": None, **_read_json(os.path.join(self.store, "settings.json"), {})}

    def save_settings(self, changes):
        settings = self.settings()
        if "company" in changes:
            settings["company"] = _one_line(changes["company"], 80)
        if "color" in changes:
            color = changes["color"]
            if color and not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                raise Problem("Pick the color again, it didn't arrive as a color code.")
            settings["color"] = color or None
        if "logo" in changes:
            if changes["logo"]:
                read_picture(changes["logo"])
            settings["logo"] = changes["logo"] or None
        _write_json(os.path.join(self.store, "settings.json"), settings)
        return settings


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
