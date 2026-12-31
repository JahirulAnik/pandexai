import os

import meanings
from app_workspace import Problem, one_line
from discovery import split_sheet
from storage import write_file

# The page on which somebody writes down what the columns of a file mean.


class Columns:
    def __init__(self, workspace):
        self.workspace, self.file = workspace, os.path.join(workspace.folder, meanings.FILE)

    def _entries(self):
        try:
            with open(self.file, encoding="utf-8-sig") as f:
                return meanings.read(f.read())
        except (OSError, UnicodeDecodeError):
            return []

    def _name(self, file_id):
        """The file that a column belongs to: the original, also for its clean version."""
        origins = self.workspace.origins(file_id)
        return origins[0] if len(origins) == 1 else split_sheet(file_id)[0]

    def of(self, file_id, names):
        """{column: meaning} for the columns that have one."""
        name = self._name(file_id)
        found = {n: meanings.meaning_of(n, name, self.workspace.folder) for n in names}
        return {n: m for n, m in found.items() if m}

    def look(self, message):
        shown = self.workspace.preview(message["file"])
        known, examples = self.of(message["file"], [c["name"] for c in shown["columns"]]), {}
        for i, column in enumerate(shown["columns"]):
            values = [str(row[i]) for row in shown["rows"] if row[i] not in (None, "")]
            examples[column["name"]] = list(dict.fromkeys(v[:40] for v in values))[:3]
        return {"file": message["file"], "columns": [{"name": c["name"], "kind": c["kind"], "examples": examples[c["name"]], "meaning": known.get(c["name"], "")} for c in shown["columns"]]}

    def keep(self, message):
        """Writes down one meaning. A column of the same name in another file means the same, until somebody
        writes something else there."""
        column, meaning, file = str(message["column"]).strip(), one_line(message.get("meaning") or "", meanings.LONGEST), self._name(message["file"])
        if not column or '"' in column:
            raise Problem("This column can't be described, because of the quotes in its name.")
        with self.workspace.lock:
            entries = self._entries()
            same = [e for e in entries if e["column"].lower() == column.lower()]
            own, general = next((e for e in same if e["file"] and e["file"].lower() == file.lower()), None), next((e for e in same if not e["file"]), None)
            elsewhere = [f["id"] for f in self.workspace.files() if not f["steps"] and f["id"] != file] if general else []
            entries = [e for e in entries if e is not own]
            if general and elsewhere and general["meaning"] != meaning:
                if meaning:
                    entries.append({"file": file, "column": column, "meaning": meaning})
                else:
                    entries.remove(general)
            elif not general or general["meaning"] != meaning:
                entries = [e for e in entries if e is not general]
                if meaning:
                    entries.append({"file": None, "column": column, "meaning": meaning})
            if entries:
                write_file(self.file, meanings.written(entries))
            elif os.path.exists(self.file):
                os.remove(self.file)
        return self.look({"file": message["file"]})
