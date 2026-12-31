import gzip
import hashlib
import os
import re
import secrets
import shutil
import threading
import time

from app_workspace import Problem
from discovery import split_sheet
from storage import read_json, write_file, write_json

# Older versions of the files. Whenever a file has changed, whoever did it, a copy is put into the project's own
# folder, so that somebody can look at last week's table, compare it with the one of now, or bring it back.

MOST_PER_FILE = 40
MOST_BYTES = 2_000_000_000  # all copies together
BIGGEST = 300_000_000  # a file above this would fill the disk soon
PACKED = (".csv", ".tsv", ".tab", ".json", ".jsonl", ".ndjson", ".xml")  # the others are packed already


class Versions:
    def __init__(self, workspace, clock=time.time):
        self.workspace, self.clock, self.lock = workspace, clock, threading.RLock()
        self.folder = os.path.join(workspace.folder, ".pandex", "versions")
        workspace.versions = self

    def _place(self, file_id):
        """The folder with the copies of one file. The name says which, and the number tells a/b and a_b apart."""
        name = re.sub(r"[^\w.-]+", "_", file_id)[-60:]
        return os.path.join(self.folder, f"{name}-{hashlib.sha256(file_id.encode()).hexdigest()[:10]}")

    def _index(self, file_id):
        return read_json(os.path.join(self._place(file_id), "versions.json"), {"file": file_id, "mark": None, "versions": []})

    # ---------------------------------------------------------------- keeping them

    def look_after(self):
        """Called every half minute. Most of the time nothing has changed, which only takes a glance."""
        kept = 0
        for file in self.workspace.files():
            try:
                kept += self.keep(file["id"])
            except (OSError, Problem):
                continue  # it is open in a program that doesn't share it, or gone. The next look will do
        if kept:
            self._make_room()
        return kept

    def keep(self, file_id, why=None):
        """Copies a file if it is different from the newest copy. Returns whether it was."""
        file_id = split_sheet(file_id)[0]
        full = os.path.join(self.workspace.folder, file_id)
        with self.lock:
            index, mark = self._index(file_id), self.workspace.mark(file_id)
            if index["mark"] == mark or mark[1] > BIGGEST:
                return False
            place, versions = self._place(file_id), index["versions"]
            os.makedirs(place, exist_ok=True)
            is_packed = os.path.splitext(file_id)[1].lower() in PACKED
            number = f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(self.clock()))}-{secrets.token_hex(2)}"
            target, digest = os.path.join(place, number + (".gz" if is_packed else ".copy")), hashlib.sha256()
            with open(full, "rb") as source, (gzip.open(target, "wb", compresslevel=5) if is_packed else open(target, "wb")) as copy:
                while part := source.read(1 << 20):
                    digest.update(part)
                    copy.write(part)
            if self.workspace.mark(file_id) != mark:  # somebody was still writing
                os.remove(target)
                return False
            index["mark"], fingerprint = mark, digest.hexdigest()
            if versions and versions[0]["hash"] == fingerprint:
                os.remove(target)
                write_json(os.path.join(place, "versions.json"), index)
                return False
            versions.insert(0, {"id": number, "when": mark[0] / 1e9, "size": mark[1], "stored": os.path.getsize(target), "hash": fingerprint, "copy": os.path.basename(target), **({"why": why} if why else {})})
            for old in _thin_out(versions, MOST_PER_FILE):
                self._forget(place, old)
            write_json(os.path.join(place, "versions.json"), index)
            return True

    def _forget(self, place, version):
        path = os.path.join(place, version["copy"])
        if os.path.exists(path):
            os.remove(path)

    def _make_room(self):
        """If all copies together get too big, the oldest ones go first, but never the newest two of a file."""
        with self.lock:
            everything = [(v["when"], v["stored"], file_id, v["id"]) for file_id in self._known() for v in self._index(file_id)["versions"][2:]]
            total = sum(v["stored"] for file_id in self._known() for v in self._index(file_id)["versions"])
            for _when, size, file_id, number in sorted(everything):
                if total <= MOST_BYTES:
                    return
                index, place = self._index(file_id), self._place(file_id)
                self._forget(place, next(v for v in index["versions"] if v["id"] == number))
                index["versions"] = [v for v in index["versions"] if v["id"] != number]
                write_json(os.path.join(place, "versions.json"), index)
                total -= size

    def _known(self):
        if not os.path.isdir(self.folder):
            return []
        found = [read_json(os.path.join(self.folder, name, "versions.json"), None) for name in os.listdir(self.folder)]
        return [index["file"] for index in found if index]

    # ---------------------------------------------------------------- using them

    def public(self, file_id):
        """The versions of a file, the newest first. The first one is how it is now."""
        file_id = split_sheet(file_id)[0]
        there = file_id in {f["id"] for f in self.workspace.files()}
        if there:
            try:
                self.keep(file_id)
            except OSError:
                pass
        index = self._index(file_id)
        now = self.workspace.mark(file_id) if there else None
        too_big = bool(now and now[1] > BIGGEST)
        return {"file": file_id, "exists": there, "too_big": too_big, "versions": [{**{k: v[k] for k in ("id", "when", "size")}, "why": v.get("why"), "is_now": bool(there and i == 0 and index["mark"] == now)} for i, v in enumerate(index["versions"])]}

    def lost(self):
        """Files that aren't in the folder any more, but of which there are copies."""
        there = {f["id"] for f in self.workspace.files()}
        return [{"file": f, "when": self._index(f)["versions"][0]["when"]} for f in self._known() if f not in there and "/" not in f and self._index(f)["versions"]]

    def _version(self, file_id, number):
        found = next((v for v in self._index(file_id)["versions"] if v["id"] == number), None)
        if found is None or not os.path.exists(os.path.join(self._place(file_id), found["copy"])):
            raise Problem("This version isn't there any more.")
        return found

    def unpack(self, file_id, number):
        """Puts an old version where the commands can read it, under a name that says what it is. Returns its path
        inside the folder."""
        with self.lock:
            version, (stem, kind) = self._version(file_id, number), os.path.splitext(os.path.basename(file_id))
            place = os.path.join(self.workspace.store, "old")
            os.makedirs(place, exist_ok=True)
            for name in os.listdir(place):  # only the ones that are looked at right now are needed
                if time.time() - os.path.getmtime(os.path.join(place, name)) > 3600:
                    os.remove(os.path.join(place, name))
            then = time.localtime(version["when"])
            name = f"{stem} ({then.tm_mday} {time.strftime('%b %Y, %H.%M', then)}){kind}"
            self._copy_out(file_id, version, os.path.join(place, name))
            return os.path.relpath(os.path.join(place, name), self.workspace.folder).replace(os.sep, "/")

    def _copy_out(self, file_id, version, target):
        source = os.path.join(self._place(file_id), version["copy"])
        with (gzip.open(source, "rb") if source.endswith(".gz") else open(source, "rb")) as old, open(target, "wb") as copy:
            shutil.copyfileobj(old, copy, 1 << 20)

    def look(self, message):
        """The first rows of an old version, like those of any file."""
        path = self.unpack(message["file"], message["id"])
        return {**self.workspace.look_into(path), "when": self._version(message["file"], message["id"])["when"]}

    def compare(self, message):
        """What has changed since then, as the report of the command compare."""
        file_id = message["file"]
        self.workspace.path(file_id)  # it has to be there
        return self.workspace.compare_with_old(self.unpack(file_id, message["id"]), file_id, message.get("run"))

    def bring_back(self, message):
        """Puts an old version in the place of the file. The one that is there now becomes a version, so
        nothing is lost."""
        file_id, workspace = message["file"], self.workspace
        with workspace.lock, self.lock:
            version = self._version(file_id, message["id"])
            full, before = os.path.join(workspace.folder, file_id), None
            if os.path.dirname(file_id) and not os.path.isdir(os.path.dirname(full)):
                raise Problem("The folder of this file isn't there any more.")
            if os.path.exists(full):
                self.keep(file_id)
                before = self._index(file_id)["versions"][0]["id"]
            waiting = f"{full}.{secrets.token_hex(4)}"
            try:
                self._copy_out(file_id, version, waiting)
                os.replace(waiting, full)
            except PermissionError as e:
                raise Problem(f"'{file_id}' is open in another program, such as Excel. Close it there and try again.") from e
            finally:
                if os.path.exists(waiting):
                    os.remove(waiting)
            self.keep(file_id, "brought back")
        return {**self.public(file_id), "undo": before}

    def save_as(self, message):
        """An old version as a file of its own, next to the one of now."""
        path = self.unpack(message["file"], message["id"])
        name = os.path.basename(path)
        with self.workspace.lock:
            target = os.path.join(self.workspace.folder, name)
            if os.path.exists(target):
                raise Problem(f"'{name}' is there already.")
            with open(os.path.join(self.workspace.folder, path), "rb") as old:
                write_file(target, old.read())
        return {"id": name}


def _thin_out(versions, most):
    """The ones to forget if there are too many: the newest ten stay, and of the older ones those that are
    closest to each other in time go first. Takes them out of the list."""
    gone = []
    while len(versions) > most:
        gaps = [(versions[i - 1]["when"] - versions[i + 1]["when"], i) for i in range(10, len(versions) - 1)]
        gone.append(versions.pop(min(gaps)[1] if gaps else len(versions) - 1))
    return gone
