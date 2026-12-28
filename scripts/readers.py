import json
import os
import re
import sqlite3
import xml.etree.ElementTree as ElementTree
import zipfile
from collections import Counter
from html.parser import HTMLParser
from urllib.request import pathname2url

import pandas as pd
from extras import need

# Reading the less common kinds of files. Every function returns a dataframe with the values as they
# are in the file; what loaders.py does with CSV and Excel files is not repeated here.

ODS = {
    "table": "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}", "office": "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}",
    "text": "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}",
}
MAX_EMPTY = 1000  # LibreOffice writes "this empty cell, 16,000 times" at the end of a row


def frame_from_rows(rows):
    """A list of rows, of which the first one holds the column names, as pandas would read it from a
    file: names that are missing or used twice get a number."""
    width = max(map(len, rows), default=0)
    names, seen = [], Counter()
    for i, name in enumerate([*rows[0], *[None] * (width - len(rows[0]))] if rows else []):
        name = f"Unnamed: {i}" if name is None or str(name).strip() == "" else str(name)
        names.append(f"{name}.{seen[name]}" if seen[name] else name)
        seen[name] += 1
    return pd.DataFrame([[*row, *[None] * (width - len(row))] for row in rows[1:]], columns=names, dtype=object).infer_objects()


# ---------------------------------------------------------------- SQLite databases


def _open_database(path):
    """Read only, so that nothing in it can change."""
    if not os.path.exists(path):
        raise FileNotFoundError(2, "No such file", path)
    connection = sqlite3.connect(f"file:{pathname2url(os.path.abspath(path))}?mode=ro", uri=True)
    connection.text_factory = lambda data: data.decode("utf-8", "replace")
    return connection


def database_tables(path):
    connection = _open_database(path)
    try:
        found = connection.execute("select name from sqlite_master where type in ('table', 'view') and name not like 'sqlite_%' order by type, name")
        return [name for (name,) in found]
    except sqlite3.DatabaseError as e:
        raise ValueError(f"'{os.path.basename(path)}' isn't a SQLite database, or it is damaged.") from e
    finally:
        connection.close()


def read_database(path, table):
    connection = _open_database(path)
    try:
        quoted = table.replace('"', '""')
        df = pd.read_sql_query(f'select * from "{quoted}"', connection)
    finally:
        connection.close()
    for column in df.columns:
        if df[column].map(lambda v: isinstance(v, bytes)).any():  # pictures and the like
            df[column] = df[column].map(lambda v: f"({len(v)} bytes)" if isinstance(v, bytes) else v)
    return df


# ---------------------------------------------------------------- OpenDocument tables


def _ods_tables(path):
    try:
        with zipfile.ZipFile(path) as archive, archive.open("content.xml") as content:
            return ElementTree.parse(content).getroot().iter(f"{ODS['table']}table")
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as e:
        raise ValueError(f"'{os.path.basename(path)}' doesn't look like a valid OpenDocument table. It may be damaged.") from e


def ods_sheets(path):
    return [table.get(f"{ODS['table']}name") for table in _ods_tables(path)]


def _ods_value(cell):
    office = ODS["office"]
    kind = cell.get(f"{office}value-type")
    if kind in ("float", "percentage", "currency"):
        number = float(cell.get(f"{office}value"))
        return int(number) if number.is_integer() else number
    if kind == "date":
        return pd.Timestamp(cell.get(f"{office}date-value"))
    if kind == "boolean":
        return cell.get(f"{office}boolean-value") == "true"
    text = "\n".join("".join(p.itertext()) for p in cell.iter(f"{ODS['text']}p"))
    return text if kind and text else None


def read_ods(path, sheet):
    table = next(t for t in _ods_tables(path) if t.get(f"{ODS['table']}name") == sheet)
    rows = []
    for row in table.iter(f"{ODS['table']}table-row"):
        cells = []
        for cell in row:
            if cell.tag in (f"{ODS['table']}table-cell", f"{ODS['table']}covered-table-cell"):
                value, times = _ods_value(cell), int(cell.get(f"{ODS['table']}number-columns-repeated", 1))
                cells += [value] * (times if value is not None else min(times, MAX_EMPTY))
        while cells and cells[-1] is None:
            cells.pop()
        times = int(row.get(f"{ODS['table']}number-rows-repeated", 1))
        rows += [cells] * (times if cells else min(times, MAX_EMPTY))
    while rows and not rows[-1]:
        rows.pop()
    return frame_from_rows(rows)


# ---------------------------------------------------------------- XML, Parquet, JSON


def _leaves(element, prefix=""):
    """Everything in a record as name and value. What is nested gets the name of its parent too."""
    values = {f"{prefix}{name}": value for name, value in element.attrib.items()}
    for child in element:
        name = f"{prefix}{child.tag.rpartition('}')[2]}"
        if len(child) or child.attrib:
            values.update(_leaves(child, f"{name}."))
        if child.text and child.text.strip():
            values[name] = f"{values[name]}, {child.text.strip()}" if name in values else child.text.strip()
    return values


def read_xml(path):
    """The elements that are repeated most often next to each other are the records."""
    try:
        root = ElementTree.parse(path).getroot()
    except ElementTree.ParseError as e:
        raise ValueError(f"'{os.path.basename(path)}' isn't valid XML. ({e})") from e
    best = []
    for parent in root.iter():
        tag, times = Counter(child.tag for child in parent).most_common(1)[0] if len(parent) else (None, 0)
        records = [child for child in parent if child.tag == tag]
        if times > len(best) and any(len(r) or r.attrib for r in records):
            best = records
    if not best:
        raise ValueError(f"No list of records was found in '{os.path.basename(path)}'.")
    df = pd.DataFrame([_leaves(record) for record in best], dtype=object)
    return with_numbers(df)


def with_numbers(df):
    """XML, web pages and the clipboard know only text. A column of percentages gets the sign into its
    name, because the numbers alone wouldn't say it any more."""
    made = {column: numbers_from_text(df[column]) for column in df.columns}
    percent = [c for c in df.columns if made[c] is not df[c] and "%" not in str(c) and df[c].dropna().astype(str).str.contains("%").any()]
    return pd.DataFrame(made, index=df.index).rename(columns={c: f"{c} (%)" for c in percent})


def numbers_from_text(column):
    """A column in which every value is a number becomes one, unless leading zeros would get lost.
    1,234,567 and 12.5% are numbers too."""
    text = column.astype("string").str.strip().str.replace("\u2212", "-").str.lstrip("+")
    known = text.dropna()
    if len(known) and known.str.endswith("%").all():
        text, known = text.str.rstrip("% "), known.str.rstrip("% ")
    if len(known) and known.str.contains(",").any() and known.str.fullmatch(r"-?\d{1,3}(?:,\d{3})*(?:\.\d+)?|-?\d+(?:\.\d+)?").all():
        text, known = text.str.replace(",", ""), known.str.replace(",", "")
    if len(known) == 0 or not known.str.fullmatch(r"-?(?:0|[1-9]\d*)(?:\.\d+)?").all():
        return column
    return pd.to_numeric(text.astype(object).where(text.notna(), None))


def read_parquet(path):
    duckdb = need("duckdb")
    with duckdb.connect() as connection:
        try:
            return connection.execute("select * from read_parquet(?)", [path]).df()
        except duckdb.Error as e:
            raise ValueError(f"'{os.path.basename(path)}' doesn't look like a valid Parquet file. It may be damaged.") from e


def find_records(value, path=""):
    """The biggest list of records in a JSON document, such as "items" in {"count": 2, "items": [...]},
    and the way to it. Answers of web services are usually wrapped like that."""
    if isinstance(value, list):
        return (value, path) if value and all(isinstance(v, dict) for v in value) else ([], path)
    if not isinstance(value, dict):
        return [], path
    found = [find_records(v, f"{path}.{k}" if path else k) for k, v in value.items()]
    return max(found, key=lambda entry: len(entry[0]), default=([], path))


def flatten(records):
    """{"customer": {"city": "Rome"}} becomes a column "customer.city". Lists stay as they are written."""
    def flat(record, prefix=""):
        result = {}
        for name, value in record.items():
            if isinstance(value, dict):
                result.update(flat(value, f"{prefix}{name}."))
            else:
                result[f"{prefix}{name}"] = json.dumps(value, ensure_ascii=False) if isinstance(value, list) else value
        return result

    return pd.DataFrame([flat(record) for record in records], dtype=object).infer_objects()


# ---------------------------------------------------------------- tables in web pages


class _Tables(HTMLParser):
    """Collects every table of a page as a list of rows. A cell that spans several columns or rows
    is repeated in each of them."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.open, self.skip = [], [], 0

    def handle_starttag(self, tag, attributes):
        given = dict(attributes)
        if tag == "table":
            self.open.append({"rows": [], "cell": None, "waiting": {}, "caption": None})
        elif tag in ("script", "style"):
            self.skip += 1
        elif self.open:
            table = self.open[-1]
            if tag == "tr":
                self._end_cell()
                table["rows"].append([])
                self._fill(table)
            elif tag in ("td", "th"):
                self._end_cell()
                if not table["rows"]:
                    table["rows"].append([])
                table["cell"] = {"text": [], "across": _count(given.get("colspan")), "down": _count(given.get("rowspan"))}
            elif tag == "br" and table["cell"]:
                table["cell"]["text"].append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        elif self.open and tag in ("td", "th", "tr", "table"):
            self._end_cell()
            if tag == "table":
                rows = [row for row in self.open.pop()["rows"] if any(cell not in (None, "") for cell in row)]
                if len(rows) > 1 and max(map(len, rows)) > 1:
                    self.tables.append(rows)

    def handle_data(self, data):
        if self.open and self.open[-1]["cell"] and not self.skip:
            self.open[-1]["cell"]["text"].append(data)

    def _end_cell(self):
        table = self.open[-1]
        cell, table["cell"] = table["cell"], None
        if cell is None:
            return
        # Without the marks of footnotes, as in "India[b]".
        row, text = table["rows"][-1], re.sub(r"(?<=\S)\s?\[\w{1,3}\]", "", " ".join("".join(cell["text"]).split())) or None
        for _i in range(cell["across"]):
            if cell["down"] > 1:
                table["waiting"][len(row)] = [cell["down"] - 1, text]
            row.append(text)
        self._fill(table)

    @staticmethod
    def _fill(table):
        """Puts in the cells that reach down from the rows above."""
        row = table["rows"][-1]
        while table["waiting"].get(len(row), [0])[0] > 0:
            waiting = table["waiting"][len(row)]
            waiting[0] -= 1
            row.append(waiting[1])


def _count(text):
    return min(max(int(text), 1), 200) if text and text.strip().isdecimal() else 1


def html_tables(text):
    """Every table with at least two rows and two columns, as dataframes, in the order of the page."""
    parser = _Tables()
    parser.feed(text)
    parser.close()
    return [with_numbers(frame_from_rows(rows)) for rows in parser.tables]
