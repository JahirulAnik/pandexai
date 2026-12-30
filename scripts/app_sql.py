import os
import re
import secrets
import time

from app_sources import _file_name as file_name
from app_workspace import USUAL_COLOR, Problem, one_line
from storage import read_json, write_json

# The worksheets for SQL. A question goes to the files in the folder or to a connected database. The
# answer can become a file, which is made again whenever the files it is from have changed.

FILES = None  # what a worksheet is about, unless it is about the database with this id
MAX_HISTORY = 100
MAX_QUERY = 20_000
SHOWN = 200
CREATE = re.compile(r"\s*create\s+(?:or\s+replace\s+)?(?:temp(?:orary)?\s+|transient\s+)?(?:table|view)\s+(?:if\s+not\s+exists\s+)?(\"[^\"]+\"|[\w.]+)\s+as\s+(.+)", re.IGNORECASE | re.DOTALL)


class Worksheets:
    def __init__(self, workspace, sources):
        self.workspace, self.sources = workspace, sources
        self.charts = {}
        self.file, self.past = (os.path.join(workspace.store, name) for name in ("worksheets.json", "queries.json"))

    # ---------------------------------------------------------------- the sheets themselves

    def all(self):
        return {"worksheets": read_json(self.file, []), "history": read_json(self.past, [])}

    def keep(self, message):
        """Saves a worksheet, or makes a new one if it has no id yet."""
        with self.workspace.lock:
            sheets = read_json(self.file, [])
            sheet = next((s for s in sheets if s["id"] == message.get("id")), None)
            if sheet is None:
                numbers = [int(m[1]) for s in sheets if (m := re.fullmatch(r"Worksheet (\d+)", s["name"]))]
                sheet = {"id": secrets.token_hex(4), "name": f"Worksheet {max(numbers, default=0) + 1}", "query": "", "on": FILES}
                sheets.append(sheet)
            if one_line(message.get("name", "")):
                sheet["name"] = one_line(message["name"], 60)
            if "query" in message:
                sheet["query"] = str(message["query"])[:MAX_QUERY * 10]
            if "on" in message:
                sheet["on"] = message["on"] or FILES
            write_json(self.file, sheets)
            return sheet

    def remove(self, sheet_id):
        with self.workspace.lock:
            sheets = read_json(self.file, [])
            write_json(self.file, [s for s in sheets if s["id"] != sheet_id])
            return {"removed": next((s for s in sheets if s["id"] == sheet_id), None)}

    def put_back(self, sheet):
        with self.workspace.lock:
            write_json(self.file, [*read_json(self.file, []), {k: sheet[k] for k in ("id", "name", "query", "on")}])
            return {}

    # ---------------------------------------------------------------- asking

    def _ask(self, what, on, run_id=None, **more):
        """Lets the helper do it that holds the files, or the one that is signed in to the database."""
        job, helper = {"do": what, **more}, "sql"
        if on:
            job["connection"], job["secret"] = self.sources.connections.get(on)
            helper = f"database {on}"
        return self.workspace.ask(helper, job, run_id)

    def tables(self):
        return self._ask("tables", FILES)

    def columns(self, message):
        return self._ask("columns", FILES, table=message["table"])

    def run(self, message):
        """Runs a query. "create table x as select ..." saves the answer as a file, as people who know
        databases expect it."""
        query, on = str(message["query"]).strip(), message.get("on")
        if not query:
            raise Problem("Write a question first, such as: select * from " + ("a_table" if on else "example_orders"))
        if len(query) > MAX_QUERY:
            raise Problem("This query is too long.")
        made = CREATE.fullmatch(query)
        started, entry = time.time(), {"query": query, "on": on, "when": time.time()}
        try:
            for file_id in [] if on else self._files_in(made[2] if made else query):
                self.workspace.refresh(file_id)  # a clean version follows its original first
            answer = self._ask("query", on, message.get("run"), sheet=message.get("sheet"), query=made[2] if made else query)
            if made:
                answer["saved"] = self.save({"query": made[2], "on": on, "name": made[1].strip('"').split(".")[-1], "replace": True})["id"]
        except Problem as e:
            if str(e) != "Stopped.":
                self._note({**entry, "problem": str(e)[:300]})
            raise
        self._note({**entry, "seconds": round(time.time() - started, 2), "rows": answer["row_count"]})
        return answer

    def _note(self, entry):
        """The newest first, and a query that is run again and again only once."""
        with self.workspace.lock:
            past = [e for e in read_json(self.past, []) if e["query"] != entry["query"] or e["on"] != entry["on"]]
            write_json(self.past, [entry, *past][:MAX_HISTORY])

    def rows(self, message):
        return self._ask("rows", message.get("on"), **{k: message.get(k) for k in ("sheet", "sort", "descending", "first")})

    def column(self, message):
        return self._ask("column", message.get("on"), sheet=message.get("sheet"), column=message["column"])

    # ---------------------------------------------------------------- the answer as a chart

    def chart(self, message):
        """Draws the last answer of a worksheet. The page is fetched by its id, because it has rules of its own."""
        color = self.workspace.settings()["color"] or USUAL_COLOR
        made = self._ask("chart", message.get("on"), sheet=message.get("sheet"), chart=one_line(message.get("chart") or "", 500) or None, color=color)
        chart_id = secrets.token_hex(8)
        self.charts[chart_id] = made["page"].encode("utf-8")
        while len(self.charts) > 12:
            self.charts.pop(next(iter(self.charts)))
        return {"id": chart_id, "chart": made["chart"]}

    def chart_page(self, chart_id):
        if chart_id not in self.charts:
            raise Problem("This chart isn't here any more. Draw it again.")
        return self.charts[chart_id]

    def put_on_dashboard(self, message):
        """Saves the answer as a file, and adds its chart to a dashboard, or begins a new one with it."""
        chart, wanted = one_line(message["chart"], 500), message.get("dashboard")
        saved = self.save({**message, "replace": message.get("replace")})
        if saved.get("exists"):
            return saved
        if not wanted:
            return {"dashboard": self.workspace.build_dashboard(saved["id"], message.get("title") or os.path.splitext(saved["id"])[0], charts=[chart])[0]["id"]}
        name = os.path.splitext(saved["id"].split("/")[-1])[0]
        line = self._ask("qualified", message.get("on"), sheet=message.get("sheet"), chart=chart, name=name)["line"]
        self.workspace.add_chart(wanted, saved["id"], line, chart)
        return {"dashboard": wanted}

    # ---------------------------------------------------------------- the answer as a file

    def _files_in(self, query):
        """The files whose tables a query mentions."""
        words = {word.lower() for word in re.findall(r"\w+", query)}
        return sorted({t["file"].split("::")[0] for t in self.tables()["tables"] if t["name"].lower() in words})

    def save(self, message):
        query, on, name = str(message["query"]).strip().rstrip("; \n\t"), message.get("on"), file_name(message.get("name") or "Answer")
        if on:
            return self.sources.add({"source": {"kind": "database", "connection": on, "query": query}, "name": name, "every": message.get("every")})
        file_id, used = f"{name}.csv", self._files_in(query)
        if file_id.lower() in (f.lower() for f in used) or any(self.workspace.is_made_from(f, file_id) for f in used):
            raise Problem(f"This query reads '{name}', so its answer needs another name.")
        known = {n.lower(): n for n in os.listdir(self.workspace.folder)}
        if file_id.lower() in known:
            file_id = known[file_id.lower()]
            before = self.workspace.recipe(file_id)
            if before.get("command") != "sql":
                raise Problem(f"There already is a file called '{file_id}'. Choose another name.")
            if before["options"]["query"] != query and not message.get("replace"):
                return {"id": file_id, "exists": True}
        report = self.workspace.run("sql", used, {"query": query, "name": os.path.splitext(file_id)[0]}, message.get("run"), aside=True)["report"]
        return {"id": report["saved_file"], "limited_to": report.get("limited_to")}
