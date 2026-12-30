import os
import threading
import time

from app_workspace import Problem, one_line
from storage import read_json, write_json

# Tables that are also kept in a database, such as Snowflake, where other programs find them. With
# "follow" the table there is written anew whenever the file here has changed.

WAYS = ("new", "replace", "add")


class Stores:
    def __init__(self, workspace, sources):
        self.workspace, self.sources = workspace, sources
        self.file = os.path.join(workspace.store, "stored.json")
        self.lock, self.is_working = threading.Lock(), False

    def _known(self):
        return read_json(self.file, {})

    def _remember(self, file_id, entry):
        with self.lock:
            known = self._known()
            if entry is None:
                known.pop(file_id, None)
            else:
                known[file_id] = entry
            write_json(self.file, known)

    def public(self):
        """For the page of a file: where it is besides here."""
        names = {c["id"]: c["name"] for c in self.sources.connections.public()}
        return {file_id: {"connection": e["connection"], "in": names.get(e["connection"], "a database that isn't connected any more"), "table": ".".join(filter(None, [e["schema"], e["table"]])), "follow": e["follow"], "when": e["when"], "rows": e["rows"], "problem": e.get("problem"), "rights_are_lost": e.get("rights_are_lost", False)}
                for file_id, e in self._known().items()}

    def save(self, message):
        """Writes a file into a database now, and again after every change if that is wanted."""
        file_id, how = str(message["file"]), message.get("how") or "new"
        if how not in WAYS:
            raise Problem("Choose what happens if the table is there already.")
        entry = {"connection": str(message.get("connection") or ""), "schema": one_line(message.get("schema") or "", 200), "table": one_line(message.get("table") or "", 100), "follow": bool(message.get("follow")) and how != "add"}
        if not entry["connection"]:
            raise Problem("Choose a database first.")
        if not entry["table"]:
            raise Problem("Type a name for the table.")
        report = self._write(file_id, entry, how, message.get("run"))
        self._remember(file_id, {**entry, "schema": report["schema"], "table": report["table"], "rows": report["rows"], "rights_are_lost": report.get("rights_are_lost", False), "when": time.time(), "mark": self.workspace.mark(file_id)})
        return {"stored": self.public(), "report": report}

    def _write(self, file_id, entry, how, run_id=None):
        self.workspace.refresh(file_id)
        path = self.workspace.path(file_id)
        connection, secret = self.sources.connections.get(entry["connection"])
        # Not the helper that reads from this database: it may be busy, and it can only read.
        job = {"do": "store", "file": path, "connection": connection, "secret": secret, "schema": entry["schema"], "table": entry["table"], "how": how}
        return self.workspace.ask(f"store {entry['connection']}", job, run_id)

    def change(self, message):
        """Writes it again now, or stops doing it by itself. The table there stays as it is."""
        file_id = str(message["file"])
        entry = self._known().get(file_id)
        if entry is None:
            raise Problem("This file isn't in a database.")
        if message.get("do") == "forget":
            self._remember(file_id, None)
        elif message.get("do") == "follow":
            self._remember(file_id, {**entry, "follow": bool(message.get("on"))})
        else:
            self._again(file_id, entry, message.get("run"))
        return {"stored": self.public()}

    def _again(self, file_id, entry, run_id=None):
        try:
            report = self._write(file_id, entry, "replace", run_id)
        except Problem as e:
            self._remember(file_id, {**entry, "problem": str(e), "tried": self.workspace.mark(file_id)})
            raise
        self._remember(file_id, {**{k: v for k, v in entry.items() if k not in ("problem", "tried")}, "rows": report["rows"], "rights_are_lost": report.get("rights_are_lost", False), "when": time.time(), "mark": self.workspace.mark(file_id)})

    def look_after(self):
        """Called every half minute. A change that didn't work is tried again with the next one."""
        if self.is_working:
            return
        self.is_working = True
        try:
            for file_id, entry in self._known().items():
                try:
                    if entry["follow"] and (self.workspace._outdated(file_id) or self.workspace.mark(file_id) not in (entry["mark"], entry.get("tried"))):
                        self._again(file_id, entry)
                except (Problem, OSError):
                    pass  # it is written down, and the page of the file shows it
        finally:
            self.is_working = False
