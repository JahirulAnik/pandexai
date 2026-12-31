import os
import re
import secrets
import threading
import time

from app_workspace import Problem, one_line
from storage import read_json, write_json

# What people say about a dashboard, on the page of the app and on the one for colleagues. Everybody who can open
# the dashboard can read it. It is only ever shown as text.

LONGEST, MOST = 2000, 1000
PER_HOUR = 40


class Comments:
    def __init__(self, workspace, clock=time.time):
        self.workspace, self.clock, self.lock, self.written = workspace, clock, threading.Lock(), {}

    def _file(self, dashboard_id):
        return os.path.join(self.workspace._dashboard_folder(dashboard_id), "comments.json")

    def all(self, dashboard_id, who=None):
        """The comments of a dashboard, the oldest first. who is the colleague that asks, or None for the owner."""
        saved = read_json(self._file(dashboard_id), {"comments": [], "read": 0})
        return [{**{k: c[k] for k in ("id", "name", "text", "when", "about", "done")}, "mine": c["from"] == (who or "owner")} for c in saved["comments"]]

    def add(self, dashboard_id, message, name, who=None, address="here"):
        """who is what tells somebody's own comments apart from others: a person, or a browser."""
        text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", str(message.get("text") or "").replace("\r\n", "\n")).strip()[:LONGEST]
        name = one_line(name, 60)
        if not text:
            raise Problem("Write something first.")
        if not name:
            raise Problem("Type your name, so that others know who says it.")
        with self.lock:
            now = self.clock()
            recent = [t for t in self.written.get(address, []) if now - t < 3600]
            if who is not None and len(recent) >= PER_HOUR:
                raise Problem("That was a lot at once. Wait a while before you write more.")
            self.written[address] = [*recent, now]
            if len(self.written) > 5000:
                self.written.pop(next(iter(self.written)))
            saved = read_json(self._file(dashboard_id), {"comments": [], "read": 0})
            if len(saved["comments"]) >= MOST:
                raise Problem(f"There are {MOST:,} comments already. Remove old ones first.")
            saved["comments"].append({"id": secrets.token_hex(6), "from": who or "owner", "name": name, "text": text, "when": now, "about": one_line(message.get("about") or "", 160), "done": False})
            if who is None:
                saved["read"] = now
            write_json(self._file(dashboard_id), saved)
        return self.all(dashboard_id, who)

    def change(self, dashboard_id, comment_id, who=None, done=None):
        """Ticks a comment off, or removes it if done is None. Colleagues can only do that with their own ones."""
        with self.lock:
            saved = read_json(self._file(dashboard_id), {"comments": [], "read": 0})
            found = next((c for c in saved["comments"] if c["id"] == comment_id), None)
            if found is None:
                raise Problem("This comment isn't there any more.")
            if who is not None and found["from"] != who:
                raise Problem("Only whoever wrote it can do that.")
            if done is None:
                saved["comments"].remove(found)
            else:
                found["done"] = bool(done)
            write_json(self._file(dashboard_id), saved)
        return self.all(dashboard_id, who)

    def read(self, dashboard_id):
        """The owner has seen them."""
        with self.lock:
            saved = read_json(self._file(dashboard_id), {"comments": [], "read": 0})
            if saved["comments"] and saved["comments"][-1]["when"] > saved["read"]:
                write_json(self._file(dashboard_id), {**saved, "read": self.clock()})
        return self.all(dashboard_id)

    def counts(self):
        """{dashboard: {"open", "new"}} for the side of the window."""
        found = {}
        for info in self.workspace.dashboards():
            try:
                saved = read_json(self._file(info["id"]), None)
            except Problem:
                continue
            if saved and saved["comments"]:
                found[info["id"]] = {"open": sum(not c["done"] for c in saved["comments"]), "new": sum(c["from"] != "owner" and c["when"] > saved["read"] for c in saved["comments"])}
        return found
