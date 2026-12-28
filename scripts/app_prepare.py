from app_workspace import Problem, one_line
from discovery import split_sheet
from formula import FUNCTIONS
from preparer import files_in

# The page on which a table is changed step by step. A helper keeps the table after every step, so
# that one more step is shown at once. Saving does all the steps again with the whole file, and they
# are done again whenever the file, or one that columns are taken from, has changed.


class Prepare:
    def __init__(self, workspace):
        self.workspace = workspace

    def open(self, message):
        """The steps a file has had so far. A prepared version leads back to the file it was made from."""
        file, recipes = str(message["file"]), self.workspace.prepared()
        if file in recipes:
            return {"file": recipes[file]["files"][0], "steps": recipes[file]["options"]["steps"], "made": file}
        made = next((m for m, r in recipes.items() if r["files"][0] == file), None)
        return {"file": file, "steps": recipes[made]["options"]["steps"] if made else [], "made": made}

    def _others(self, steps):
        """The other files that the steps use, as far as they are in the folder."""
        known = {f["id"] for f in self.workspace.files()}
        return [f for f in files_in(steps) if split_sheet(f)[0] in known]

    def look(self, message):
        """The first rows after some steps, and what each step has done."""
        steps, file = _clean(message["steps"]), message["file"]
        self.workspace.path(file)
        self.workspace.refresh(file)
        others = self._others(steps)
        marks = [self.workspace.mark(f) for f in [file, *others]]
        return self.workspace.ask("prepare", {"do": "prepare", "file": file, "steps": steps, "until": message.get("until"), "others": others, "marks": marks}, message.get("run"))

    def column(self, message):
        return self.workspace.ask("prepare", {"do": "prepared column", "until": message.get("until"), "column": message["column"]})

    def save(self, message):
        steps, file = _clean(message["steps"]), message["file"]
        if not steps:
            raise Problem("Add a step first.")
        made = self.open({"file": file})["made"]
        if made and self.workspace.mark(made) != self.workspace.recipe(made)["made"] and not message.get("replace"):
            return {"id": made, "changed_by_hand": True}
        report = self.workspace.run("prepare", [file, *self._others(steps)], {"steps": steps}, message.get("run"))["report"]
        return {"id": report["prepared_file"], "row_count": report["row_count"]}

    @staticmethod
    def functions():
        return {"functions": [{"name": name, "example": example} for name, (_work, _fewest, _most, example) in FUNCTIONS.items()]}


def _clean(steps):
    if not isinstance(steps, list):
        raise Problem("The steps didn't arrive.")
    return [one_line(step, 2000) for step in steps if str(step).strip()]

