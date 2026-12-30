import os

from app_workspace import Problem
from discovery import BOOK_EXTENSIONS, split_sheet
from storage import read_json, write_json

# Which tables belong together. A link connects two originals through one column of each. Dashboards can
# then use the columns of all tables that are connected with theirs, directly or through another one.


class Links:
    def __init__(self, workspace):
        self.workspace = workspace
        self.file = os.path.join(workspace.store, "links.json")

    def _saved(self):
        return {"links": [], "use": {}, **read_json(self.file, {})}

    # ---------------------------------------------------------------- tables and their versions

    def _stem(self, table):
        """The name that the versions of a table begin with: a sheet is part of it."""
        file, sheet = split_sheet(table)
        return os.path.splitext(file)[0] + (f"_{sheet}" if sheet else "")

    def tables(self):
        """{table: [its versions]}: every original, every sheet of a workbook, and the versions of an original
        that is gone. The newest version is the last one."""
        def in_order(versions):
            return [f["id"] for f in sorted(versions, key=lambda f: (len(f["steps"]), f["changed"]))]

        files = self.workspace.files()
        made = [f for f in files if f["steps"]]
        found = {}
        for file in files:
            if not file["steps"]:
                for table in self._sheets(file["id"]):
                    stem = self._stem(table)
                    found[table] = [table, *in_order(f for f in made if f["name"] == stem)]
        known = {version for versions in found.values() for version in versions}
        left = [f for f in made if f["id"] not in known]
        # Links go by the original, also after somebody has removed it and kept only the clean version.
        linked = {self._stem(link[side]): link[side] for link in self._saved()["links"] for side in ("table", "to") if link[side] not in found}
        for name in dict.fromkeys(f["name"] for f in left):
            versions = in_order(f for f in left if f["name"] == name)
            found[linked.get(name, versions[0])] = versions
        return found

    def _sheets(self, file_id):
        if not file_id.lower().endswith(BOOK_EXTENSIONS):
            return [file_id]
        try:
            names = self.workspace.sheets(file_id)
        except (Problem, OSError, ValueError):
            return [file_id]
        return [f"{file_id}::{name}" for name in names] if len(names) > 1 else [file_id]

    def table_of(self, file_id, tables):
        """The original that a file is a version of."""
        file_id = str(file_id)
        if file_id in tables:
            return file_id
        found = next((table for table, versions in tables.items() if file_id in versions), None)
        # "book.xlsx" alone means its first sheet.
        return found or next((table for table in tables if table.startswith(f"{file_id}::")), file_id)

    def _used(self, table, tables, use):
        return use[table] if use.get(table) in tables[table] else tables[table][-1]

    # ---------------------------------------------------------------- for a dashboard

    def around(self, file_id, also=()):
        """What a dashboard about this file can use besides: {"name", "tables": [{"name", "file"}], "links"},
        as dashboard.py reads it. None if it stands alone."""
        saved = self._saved()
        links = [link for link in saved["links"]]
        if not links and not also:
            return None
        from dashboard import table_names

        tables = self.tables()
        links = [link for link in links if link["table"] in tables and link["to"] in tables]
        main = self.table_of(file_id, tables)
        reached = [main]
        for table in reached:
            for link in links:
                for one, other in ((link["table"], link["to"]), (link["to"], link["table"])):
                    if one == table and other not in reached:
                        reached.append(other)
        others = {table: self._used(table, tables, saved["use"]) for table in reached[1:]}
        for extra in also:
            if (table := self.table_of(extra, tables)) in tables and table not in reached:
                others[table] = extra
        if not others:
            return None
        order = [main, *others]
        names = dict(zip(order, table_names([str(file_id), *others.values()])))
        return {
            "name": names[main], "tables": [{"name": names[table], "file": others[table]} for table in others],
            "links": [[names[link["table"]], link["column"], names[link["to"]], link["to_column"]] for link in links if link["table"] in names and link["to"] in names],
        }

    def groups(self):
        """{file: the names of the tables its dashboards can use besides}, for every file that is linked."""
        links = self._saved()["links"]
        if not links:
            return {}
        tables, found = self.tables(), {}
        neighbors = {}
        for link in links:
            if link["table"] in tables and link["to"] in tables:
                neighbors.setdefault(link["table"], []).append(link["to"])
                neighbors.setdefault(link["to"], []).append(link["table"])
        for table in neighbors:
            reached = [table]
            for one in reached:
                reached += [other for other in neighbors[one] if other not in reached]
            for version in tables[table]:
                found[version] = [_name(other) for other in reached[1:]]
        return found

    # ---------------------------------------------------------------- the page

    def look(self, run_id=None):
        """Everything for the page: the tables with their columns, the links with how well they fit, and
        links that suggest themselves."""
        saved, tables = self._saved(), self.tables()
        used = {table: self._used(table, tables, saved["use"]) for table in tables}
        for file_id in used.values():
            self.workspace.refresh(file_id)
        links = [link for link in saved["links"] if link["table"] in tables and link["to"] in tables]
        job = {"do": "linked", "tables": [{"id": table, "file": file, "marks": self.workspace.mark(file)} for table, file in used.items()], "links": links}
        seen = self.workspace.ask("links", job, run_id) if tables else {"tables": {}, "links": [], "suggestions": []}
        return {
            "tables": [{"id": table, "use": used[table], "versions": tables[table], **seen["tables"][table]} for table in tables],
            "links": seen["links"], "suggestions": seen["suggestions"],
        }

    def add(self, message):
        """Links two tables, or several at once. Two tables have one link at the most: a second one would
        leave open which one a chart means."""
        wanted = message.get("links") or [message]
        with self.workspace.lock:
            saved, tables = self._saved(), self.tables()
            for link in wanted:
                link = {k: str(link[k]) for k in ("table", "column", "to", "to_column")}
                if link["table"] not in tables or link["to"] not in tables:
                    raise Problem("One of these tables isn't in the folder any more.")
                if link["table"] == link["to"]:
                    raise Problem("A table can only be linked with another one.")
                pair = {link["table"], link["to"]}
                saved["links"] = [old for old in saved["links"] if {old["table"], old["to"]} != pair]
                seen = self._check(link, tables, saved["use"])
                if not seen["matched"]:
                    raise Problem(f"No value of “{link['column']}” is also in “{link['to_column']}”, so these two columns don't connect anything.")
                saved["links"].append(link)
            write_json(self.file, saved)
        return self.look()

    def _check(self, link, tables, use):
        used = {table: self._used(table, tables, use) for table in (link["table"], link["to"])}
        job = {"do": "linked", "tables": [{"id": table, "file": file, "marks": self.workspace.mark(file)} for table, file in used.items()], "links": [link], "only_check": True}
        return self.workspace.ask("links", job)["links"][0]

    def remove(self, message):
        with self.workspace.lock:
            saved = self._saved()
            pair = {str(message["table"]), str(message["to"])}
            saved["links"] = [old for old in saved["links"] if {old["table"], old["to"]} != pair]
            write_json(self.file, saved)
        return self.look()

    def use(self, message):
        """Which version of a table the others see: the original, or the clean one."""
        with self.workspace.lock:
            saved, tables = self._saved(), self.tables()
            table, version = str(message["table"]), str(message["file"])
            if version not in tables.get(table, []):
                raise Problem("This version isn't in the folder any more.")
            saved["use"][table] = version
            write_json(self.file, saved)
        return self.look()


# ---------------------------------------------------------------- in the helper process

OPENED = {}
KINDS = {"number": "number", "date": "date"}


def linked(job):
    """Reads the tables, or remembers them from the last time, and says how they fit together."""
    from clean import open_table
    from model import identifying_columns, suggest_links
    from visuals import prepare

    for table in job["tables"]:
        known = OPENED.get(table["id"])
        if known is None or known["mark"] != (table["file"], table["marks"]):
            try:
                frame, dates = prepare(open_table(table["file"].replace("/", os.sep))[0])
                columns = identifying_columns(frame, dates)
                OPENED[table["id"]] = {
                    "mark": (table["file"], table["marks"]), "rows": len(frame), "identifying": columns, "keys": {}, "dates": {str(c): d for c, d in dates.items()},
                    "values": {str(c): frame[c] for c in frame.columns},
                    "columns": [{"name": str(c), "kind": _kind(frame, dates, c), "unique": bool(columns.get(c, {}).get("unique"))} for c in frame.columns]}
            except ValueError as e:
                OPENED[table["id"]] = {"mark": (table["file"], table["marks"]), "rows": 0, "identifying": {}, "keys": {}, "dates": {}, "values": {}, "columns": [], "problem": str(e)}
    ids = [table["id"] for table in job["tables"]]
    links = [{**link, **_fit(OPENED[link["table"]], link["column"], OPENED[link["to"]], link["to_column"])} for link in job["links"]]
    if job.get("only_check"):
        return {"links": links}
    linked_already = {frozenset((link["table"], link["to"])) for link in links}
    suggestions = []
    for found in suggest_links([(_name(i), OPENED[i]["identifying"]) for i in ids]):
        link = {"table": ids[found["table"]], "column": str(found["column"]), "to": ids[found["to"]], "to_column": str(found["to_column"])}
        if frozenset((link["table"], link["to"])) not in linked_already:
            suggestions.append({**link, **_fit(OPENED[link["table"]], link["column"], OPENED[link["to"]], link["to_column"])})
    return {
        "tables": {i: {"rows": OPENED[i]["rows"], "columns": OPENED[i]["columns"], **({"problem": OPENED[i]["problem"]} if "problem" in OPENED[i] else {})} for i in ids},
        "links": links, "suggestions": suggestions[:12]}


def _name(table):
    file, sheet = split_sheet(table)
    return sheet or os.path.splitext(os.path.basename(file))[0]


def _kind(frame, dates, column):
    import pandas as pd
    from cleaner import is_id_column

    if column in dates:
        return "date"
    if is_id_column(column):
        return "ID"
    return "yes or no" if pd.api.types.is_bool_dtype(frame[column]) else "number" if pd.api.types.is_numeric_dtype(frame[column]) else "text"


def _keys(table, column):
    from model import key_of

    if column not in table["keys"]:
        table["keys"][column] = key_of(table["values"], table["dates"], column).dropna()
    return table["keys"][column]


def _fit(table, column, other, other_column):
    """How well a link fits: how many rows find something on the other side, and what doesn't."""
    from gatherer import MOSTLY_UNIQUE, distinct_share

    if column not in table["values"] or other_column not in other["values"]:
        return {"missing": True, "matched": 0, "filled": 0, "unique": False, "to_unique": False, "without": []}
    here, there = _keys(table, column), _keys(other, other_column)
    found = here.isin(set(there))
    lost = table["values"][column][here.index[~found]].astype(str).str.strip().value_counts()
    return {
        "matched": int(found.sum()), "filled": len(here), "unique": bool(distinct_share(here) >= MOSTLY_UNIQUE), "to_unique": bool(distinct_share(there) >= MOSTLY_UNIQUE),
        "without": [str(v) for v in lost.index[:5]], "without_count": len(lost)}
