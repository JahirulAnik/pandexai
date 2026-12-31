import os
import re
import secrets
import threading

from app_workspace import USUAL_COLOR, Problem, one_line
from storage import read_json, write_json

# The pivot tables of the app. The page adds up by itself while columns are dragged around. What it shows is
# written down here after every change, as the same line that the command and a dashboard understand.

MOST = 100
KINDS = ("total", "average", "lowest", "highest", "different", "rows")
UNITS = ("day", "week", "month", "quarter", "year", "weekday")


class Pivots:
    def __init__(self, workspace):
        self.workspace, self.file, self.lock = workspace, os.path.join(workspace.store, "pivots.json"), threading.RLock()

    def public(self):
        return {"pivots": read_json(self.file, [])}

    def _find(self, pivot_id):
        found = next((p for p in read_json(self.file, []) if p["id"] == pivot_id), None)
        if found is None:
            raise Problem("This pivot table doesn't exist any more.")
        return found

    def _write(self, pivot):
        with self.lock:
            saved = read_json(self.file, [])
            if any(p["id"] == pivot["id"] for p in saved):
                saved = [pivot if p["id"] == pivot["id"] else p for p in saved]
            elif len(saved) >= MOST:
                raise Problem(f"{MOST} pivot tables are the most. Remove one that you don't need any more.")
            else:
                saved = [*saved, pivot]
            write_json(self.file, saved)
        return pivot

    def open(self, message):
        """The page of one that is there, or of a new one for a file."""
        pivot = self._find(message["id"]) if message.get("id") else {"id": secrets.token_hex(6), "name": "", "file": message["file"], "line": None, "filters": []}
        job = {"do": "pivot", "file": self.workspace.path(pivot["file"]), "line": pivot["line"], "filters": pivot["filters"], "given": self.workspace.with_links(pivot["file"]), "color": self.workspace.settings()["color"] or USUAL_COLOR}
        try:
            made = self.workspace.ask("pivots", job, message.get("run"))
        except Problem:
            if not pivot["line"] or not message.get("anew"):
                raise
            pivot = {**pivot, "line": None, "filters": []}  # the file has other columns now
            made = self.workspace.ask("pivots", {**job, "line": None, "filters": []}, message.get("run"))
        pivot = self._write({**pivot, "line": made["line"], "filters": made["wish"]["filters"]})
        return {**{k: v for k, v in made.items() if k != "page"}, "pivot": pivot, "page": self.workspace.keep_page(made["page"])}

    def keep(self, message):
        """Writes down what was changed: its name, or what it shows."""
        with self.lock:
            pivot = self._find(message["id"])
            if "name" in message:
                pivot["name"] = one_line(message["name"], 80)
            if "wish" in message:
                pivot.update(line=line_of(message["wish"]), filters=[str(name) for name in message["wish"].get("filters", [])])
            return {"pivot": self._write(pivot)}

    def remove(self, pivot_id):
        with self.lock:
            gone = self._find(pivot_id)
            write_json(self.file, [p for p in read_json(self.file, []) if p["id"] != pivot_id])
            return {"removed": gone}

    def put_back(self, message):
        self._write({k: message[k] for k in ("id", "name", "file", "line", "filters")})
        return self.public()

    def save(self, message):
        """As an Excel file, with only the rows that the filters let through."""
        pivot = self._find(message["id"])
        self.workspace.refresh(pivot["file"])
        report = self.workspace.run("pivot", [pivot["file"]], {"line": pivot["line"], "picks": message.get("picks") or []}, message.get("run"), aside=True)["report"]
        return {"file": report["pivot_file"], "lines": report["line_count"]}

    def behind(self, message):
        """The rows that one of its numbers was calculated from. With "save", as an Excel file too."""
        pivot = self._find(message["id"])
        job = {"do": "behind", "file": self.workspace.path(pivot["file"]), "measure": str(message["measure"]), "conditions": message["conditions"], "given": self.workspace.with_links(pivot["file"]), "save": one_line(message.get("save") or "", 80) or None}
        found = self.workspace.ask("pivots", job, message.get("run"))
        return {**found, **({"saved_file": found["saved_file"].replace(os.sep, "/")} if found.get("saved_file") else {}), "file": found["file"].replace(os.sep, "/")}

    def put_on_dashboard(self, message):
        """Adds it to a dashboard, or begins a new one with it."""
        pivot, wanted = self._find(message["id"]), message.get("dashboard")
        title = re.sub('[:"]', " ", pivot["name"])
        line = f"{title}: {pivot['line']}" if title.strip() else pivot["line"]
        if not wanted:
            info, _report = self.workspace.build_dashboard(pivot["file"], message.get("title") or pivot["name"] or "Pivot table", charts=[line], filters=pivot["filters"])
            return {"dashboard": info["id"]}
        if self.workspace.dashboard(wanted)["file"] != pivot["file"]:
            raise Problem("This dashboard is about another file. A pivot table can be added to dashboards that are about its own one.")
        self.workspace.add_chart(wanted, pivot["file"], line, line)
        return {"dashboard": wanted}


def _quoted(name):
    text = str(name).replace('"', "")
    return text if re.fullmatch(r"\w+", text) else f'"{text}"'


def line_of(wish):
    """What the page shows, as the line that visuals.py reads."""
    def dimension(d):
        unit = d.get("unit")
        if unit is not None and unit not in (*UNITS, "auto"):
            raise Problem("Choose a day, week, month, quarter or year.")
        return f"{unit} of {_quoted(d['name'])}" if unit and unit != "auto" else _quoted(d["name"])

    def value(v):
        if v.get("figure") or v.get("formula"):
            return str(v.get("figure") or v["formula"])
        if v["kind"] not in KINDS:
            raise Problem("PandexAI doesn't know this kind of number.")
        if v["kind"] == "rows":
            return "number of rows" + (f" in {_quoted(v['table'])}" if v.get("table") else "")
        return f"{'number of different' if v['kind'] == 'different' else v['kind']} {_quoted(v['name'])}"

    if not wish.get("values"):
        raise Problem("A pivot table needs at least one number.")
    line = f"pivot of {', '.join(map(value, wish['values']))}"
    line += f" by {', '.join(map(dimension, wish['rows']))}" if wish.get("rows") else ""
    line += f" across {', '.join(map(dimension, wish['columns']))}" if wish.get("columns") else ""
    line += f" as share of {wish['part']}" if wish.get("part") in ("all", "row", "column") else ""
    line += {"high": " highest first", "low": " lowest first"}.get(wish.get("order"), "")
    return line + (f" top {int(wish['top'])}" if wish.get("top") else "")
