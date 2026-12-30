import os
import re
import secrets
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit

from app_workspace import Problem, one_line
from storage import Drawer, lock_up, read_json, unlock, write_json

# Data that comes from somewhere else: a web address, a folder, a database, or a table somebody
# pasted. It becomes a file in the folder, and this file remembers where it is from, so that it can be
# fetched again. Everything that was made from it follows by itself, as with every other file.

ENGINES = {
    "postgresql": {"name": "PostgreSQL", "port": 5432}, "mysql": {"name": "MySQL or MariaDB", "port": 3306}, "sqlserver": {"name": "SQL Server", "port": 1433},
    "snowflake": {"name": "Snowflake", "port": None}, "odbc": {"name": "Another database", "port": None},
}
DETAILS = ("host", "port", "database", "user", "sign_in", "warehouse", "role", "trust")
OFTEN = (0, 15, 60, 24 * 60)  # minutes. 0 means by hand


class Connections:
    """The databases a person has connected. Passwords are kept like the key of the chat, and never
    reach the page again."""

    def __init__(self, home=None):
        self.drawer = Drawer("connections.json", home)

    def public(self):
        return [{"id": key, **{k: v for k, v in c.items() if k != "secret"}} for key, c in sorted(self.drawer.read().items(), key=lambda e: e[1]["name"].lower())]

    def get(self, key):
        found = self.drawer.read().get(str(key))
        if found is None:
            raise Problem("This connection doesn't exist any more. Connect the database again.")
        return {k: v for k, v in found.items() if k != "secret"}, unlock(found.get("secret")) if found.get("secret") else None

    @staticmethod
    def read_form(form):
        """Returns (connection, password) from what the person typed."""
        engine = form.get("engine")
        if engine not in ENGINES:
            raise Problem("Choose the kind of database.")
        connection = {"engine": engine, **{k: form[k] for k in DETAILS if form.get(k) not in (None, "", False)}}
        for name, value in connection.items():
            connection[name] = one_line(value, 2000) if isinstance(value, str) else value
        if not connection.get("host"):
            raise Problem({"snowflake": "Type the name of your account, such as myorg-account1.", "odbc": "Paste the connection string."}.get(engine, "Type the name or address of the server."))
        if engine in ("postgresql", "mysql") and not connection.get("database"):
            raise Problem("Type the name of the database.")
        if connection.get("port") and not re.fullmatch(r"\d{2,5}", str(connection["port"])):
            raise Problem("The port is a number, such as 5432.")
        where = connection.get("database") or connection["host"]
        connection["name"] = one_line(form.get("name") or (where if engine != "odbc" else "ODBC"), 60)
        return connection, str(form.get("secret") or "") or None

    def save(self, connection, secret):
        known = self.drawer.read()
        same = next((k for k, c in known.items() if all(c.get(d) == connection.get(d) for d in ("engine", "host", "port", "database", "user"))), None)
        key = same or secrets.token_hex(4)
        names = {c["name"] for k, c in known.items() if k != key}
        name, number = connection["name"], 2
        while name in names:
            name, number = f"{connection['name']} {number}", number + 1
        self.drawer.change(**{key: {**connection, "name": name, "secret": lock_up(secret) if secret else None}})
        return key

    def remove(self, key):
        known = self.drawer.read()
        known.pop(str(key), None)
        self.drawer.write(known)
        return self.public()


class Sources:
    def __init__(self, workspace, home=None):
        self.workspace, self.connections = workspace, Connections(home)
        self.file = os.path.join(workspace.store, "sources.json")
        self.lock = threading.Lock()
        self.stamp = 0  # goes up when a file was fetched without anybody asking for it
        self.is_working = False

    def _known(self):
        return read_json(self.file, {})

    def _remember(self, file_id, entry):
        with self.lock:
            known = {k: v for k, v in self._known().items() if os.path.exists(os.path.join(self.workspace.folder, k))}
            if entry is None:
                known.pop(file_id, None)
            else:
                known[file_id] = entry
            write_json(self.file, known)

    def public(self):
        """For the page: where each file is from, in words, and how fresh it is."""
        names = {c["id"]: c["name"] for c in self.connections.public()}
        made = {f: {"kind": "sql", "from": r["files"], "query": r["options"]["query"], "fetched": r["made"][0] / 1e9} for f, r in self.workspace.answers().items()}
        made |= {f: {"kind": "prepared", "from": r["files"], "steps": len(r["options"]["steps"]), "fetched": r["made"][0] / 1e9} for f, r in self.workspace.prepared().items()}
        return made | {
            file_id: {"from": _where(e["source"], names), "kind": e["source"]["kind"], "fetched": e["fetched"], "every": e.get("every", 0), "problem": e.get("problem"),
                      "address": e["source"].get("address"), "query": e["source"].get("query"), "sums": bool(e["source"].get("sums")), "limited_to": e.get("limited_to")}
            for file_id, e in self._known().items() if os.path.exists(os.path.join(self.workspace.folder, file_id))
        }

    # ---------------------------------------------------------------- fetching

    def _job(self, what, source, run_id, **more):
        """Lets a helper do the work. Every database has its own one, which stays signed in."""
        job, helper = {"do": what, "source": source, **more}, "sources"
        if source["kind"] == "database":
            if "connection" not in job:
                job["connection"], job["secret"] = self.connections.get(source["connection"])
            helper = f"database {source.get('connection', 'to try out')}"
        return self.workspace.ask(helper, job, run_id)

    def look(self, message):
        return self._job("look", _read_source(message["source"]), message.get("run"))

    def connect(self, message):
        """Tries a new connection out. Only one that works is kept."""
        connection, secret = Connections.read_form(message)
        found = self._job("look", {"kind": "database"}, message.get("run"), connection=connection, secret=secret)
        key, helpers = self.connections.save(connection, secret), self.workspace.helpers
        if "database to try out" in helpers:  # it is signed in already
            helpers[f"database {key}"] = helpers.pop("database to try out")
        return {"id": key, "tables": found["tables"], "connections": self.connections.public()}

    def add(self, message):
        """Fetches something for the first time. Returns the id of the new file, with the sheet that was
        chosen if it holds several."""
        source = _read_source(message["source"])
        name = _file_name(message.get("name") or source.get("table") or "data")
        report = self._bring(source, message.get("run"))
        ending = os.path.splitext(report["path"])[1]
        with self.workspace.lock:
            stem, number = name, 2
            taken = {os.path.splitext(n)[0].lower() for n in os.listdir(self.workspace.folder)}
            while stem.lower() in taken:
                stem, number = f"{name} {number}", number + 1
            file_id = f"{stem}{ending}"
            os.replace(report["path"], os.path.join(self.workspace.folder, file_id))
        self._keep(file_id, source, report, _how_often(message.get("every")))
        is_book = report.get("kind") in ("xlsx", "xls", "xlsb", "ods", "db")
        return {"id": f"{file_id}::{source['table']}" if is_book and source.get("table") else file_id, "limited_to": report.get("limited_to")}

    def _bring(self, source, run_id):
        """Into a place next to the folder first, so that a fetch that breaks off changes nothing."""
        place = os.path.join(self.workspace.store, "incoming")
        os.makedirs(place, exist_ok=True)
        return self._job("fetch", source, run_id, to=os.path.join(place, secrets.token_hex(8)))

    def _keep(self, file_id, source, report, every):
        if report.get("columns"):  # a web page: the table is found again by its columns
            source = {**source, "columns": report["columns"]}
        entry = {"source": source, "fetched": time.time(), "every": every, "mark": self.workspace.mark(file_id)}
        self._remember(file_id, {**entry, **({"limited_to": report["limited_to"]} if report.get("limited_to") else {})})

    def refresh(self, file_id, run_id=None):
        """Fetches a file again. If somebody changed it by hand since, that version is put aside first
        and can be brought back."""
        file_id = str(file_id).partition("::")[0]
        entry = self._known().get(file_id)
        if entry is None:
            raise Problem("This file doesn't come from a source that can be asked again.")
        try:
            source = {**entry["source"], **({"as": "parquet"} if entry["source"]["kind"] == "database" and file_id.endswith(".parquet") else {})}
            report = self._bring(source, run_id)
            if os.path.splitext(report["path"])[1] != os.path.splitext(file_id)[1]:
                os.remove(report["path"])
                raise Problem("There is a different kind of file at this source now. Add it again.")
        except Problem as e:
            self._remember(file_id, {**entry, "problem": str(e), "tried": time.time()})
            raise
        undo = None
        with self.workspace.lock:
            target = os.path.join(self.workspace.folder, file_id)
            if os.path.exists(target) and self.workspace.mark(file_id) != entry["mark"]:
                undo = self.workspace.put_aside(file_id)
            try:
                os.replace(report["path"], target)
            except PermissionError as e:
                raise Problem(f"'{file_id}' is open in another program, such as Excel. Close it there and try again.") from e
        self._keep(file_id, entry["source"], report, entry.get("every", 0))
        return {"id": file_id, "undo": undo, "row_count": report["row_count"]}

    def set_every(self, file_id, minutes):
        file_id = str(file_id).partition("::")[0]
        entry = self._known().get(file_id)
        if entry is None:
            raise Problem("This file doesn't come from a source that can be asked again.")
        self._remember(file_id, {**entry, "every": _how_often(minutes)})
        return self.public()

    def forget(self, file_id):
        """The file stays as it is, and is never fetched again."""
        self._remember(str(file_id).partition("::")[0], None)
        return self.public()

    def refresh_what_is_due(self):
        """Called every half minute. A source that didn't answer gets its next chance when its time
        has come again."""
        now = time.time()
        for file_id, entry in self._known().items():
            last = max(entry["fetched"], entry.get("tried", 0))
            if entry.get("every") and now - last >= entry["every"] * 60:
                self.is_working = True
                try:
                    self.refresh(file_id)
                except (Problem, OSError):
                    pass  # it is written down, and the page of the file shows it
                finally:
                    self.is_working = False
                    self.stamp += 1

    # ---------------------------------------------------------------- pasted tables

    def paste(self, message):
        """A table that was copied somewhere. Returns what was understood, and keeps it if "keep" is set."""
        import pandas as pd
        from readers import frame_from_rows, html_tables, with_numbers

        text, html = str(message.get("text") or ""), str(message.get("html") or "")
        tables = html_tables(html) if "<table" in html.lower() else []
        if tables:
            df = max(tables, key=lambda t: t.size)
            rows = [list(df.columns), *df.astype(object).where(df.notna(), None).to_numpy().tolist()]
        else:
            rows = _rows_of(text)
        if not rows or max(map(len, rows)) < 1:
            raise Problem("There is no table in this. Copy the cells with their column names, and paste them here.")
        if not message.get("header", True):
            rows = [[f"Column {i + 1}" for i in range(max(map(len, rows)))], *rows]
        df = with_numbers(frame_from_rows(rows))
        if message.get("keep"):
            name = _file_name(message.get("name") or "Pasted table")
            with self.workspace.lock:
                stem, number = name, 2
                while os.path.exists(os.path.join(self.workspace.folder, f"{stem}.csv")):
                    stem, number = f"{name} {number}", number + 1
                df.to_csv(os.path.join(self.workspace.folder, f"{stem}.csv"), index=False, encoding="utf-8")
            return {"id": f"{stem}.csv"}
        shown = df.head(20).astype(object)
        return {"columns": [str(c) for c in df.columns], "rows": shown.where(pd.notna(shown), None).to_numpy().tolist(), "row_count": len(df)}


def _rows_of(text):
    """Cells from Excel and web pages are separated by tabs. Otherwise it is written like a CSV file, or
    as a table with vertical bars."""
    import csv

    lines = [line for line in text.replace("\r\n", "\n").replace("\r", "\n").strip("\n").split("\n")]
    if not any(line.strip() for line in lines):
        return []
    if any("\t" in line for line in lines):
        return [[cell.strip() or None for cell in row] for row in csv.reader(lines, delimiter="\t")]
    if sum(line.strip().startswith("|") for line in lines) > len(lines) / 2:
        rows = [[cell.strip() or None for cell in line.strip().strip("|").split("|")] for line in lines if line.strip()]
        return [row for row in rows if not all(re.fullmatch(r":?-+:?", cell or "") for cell in row)]
    separator = max(",;", key=lines[0].count)
    return [[cell.strip() or None for cell in row] for row in csv.reader(lines, delimiter=separator) if row]


def _read_source(given):
    """Only what belongs to a source, whatever else the page sends."""
    kind = given.get("kind")
    fields = {"web": ("address", "table"), "folder": ("path", "files"), "database": ("connection", "schema", "table", "query", "limit", "sums")}.get(kind)
    if fields is None:
        raise Problem("Choose where the data is.")
    source = {"kind": kind, **{f: given[f] for f in fields if given.get(f) not in (None, "")}}
    if kind == "web" and not source.get("address"):
        raise Problem("Paste the address first.")
    if kind == "folder" and not source.get("path"):
        raise Problem("Choose the folder first.")
    if kind == "database" and not source.get("connection"):
        raise Problem("Connect the database first.")
    if sums := source.get("sums"):
        source["sums"] = {"date": sums.get("date") or None, "unit": sums.get("unit") or "day", **{k: [str(c) for c in sums.get(k) or []] for k in ("groups", "amounts")}}
    return source


def _how_often(minutes):
    return minutes if minutes in OFTEN else 0


def _file_name(name):
    name = re.sub(r'[\x00-\x1f<>:"/\\|?*]', " ", str(name))
    name = re.sub(r"\s+", " ", name).strip(" .")[:80]
    return name if name and not re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", name) else "data"


def _where(source, connections):
    if source["kind"] == "web":
        return urlsplit(source["address"] if "://" in source["address"] else f"https://{source['address']}").hostname or source["address"]
    if source["kind"] == "folder":
        return source["path"]
    name = connections.get(source["connection"], "a database that isn't connected any more")
    return f"{'the sums of ' if source.get('sums') else ''}{source['table']} in {name}" if source.get("table") else f"a query on {name}"


def choose_folder():
    """The window of the system for choosing a folder. It needs a process of its own, because windows
    don't get along with a server's threads. None if there is no such window or nothing was chosen."""
    code = "import tkinter as t, tkinter.filedialog as d; r = t.Tk(); r.withdraw(); r.attributes('-topmost', True); print(d.askdirectory(parent=r, title='PandexAI') or '')"
    settings = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    try:
        done = subprocess.run([sys.executable, "-X", "utf8", "-c", code], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=300, **settings)
    except (subprocess.TimeoutExpired, OSError):
        return {"path": None}
    path = done.stdout.strip()
    return {"path": os.path.normpath(path) if path else None, "works": done.returncode == 0}
