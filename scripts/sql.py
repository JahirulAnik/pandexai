import datetime
import decimal
import os
import re
import tempfile
import time

import pandas as pd
from clean import CommandLine, json_safe, run_command
from cleaner import exact_view
from discovery import BOOK_EXTENSIONS, DATA_EXTENSIONS, discover_data_files, discover_results, split_sheet
from extras import need
from loaders import load_dataframe, sheets_with_data
from sources import MAX_ROWS, only_reading

# SQL over the files of a folder. Every file is a table, and so is every clean or combined version.
# DuckDB answers the questions in this process. It works with copies, and it is told that there are no
# other files and no internet, so a query can neither change anything nor look anywhere else.

SHOWN_ROWS = 20
ALSO_READING = {"from", "summarize", "pivot", "unpivot"}
NUMBER_TYPES = re.compile(r"(U?(TINY|SMALL|BIG|HUGE)?INT(EGER)?|DOUBLE|FLOAT|DECIMAL.*|REAL|BIGNUM|VARINT)$")
PARTS = "year|quarter|month|week|day|hour|minute|second"
# "dateadd(month, 1, d)" is how Snowflake and SQL Server write it. DuckDB wants quotes around the month.
BARE_PART = re.compile(rf"\b(dateadd|datediff|date_trunc|date_part|datepart|timestampadd|timestampdiff)(\s*\(\s*)({PARTS})s?(\s*,)", re.IGNORECASE)
# Names that people know from Snowflake, Oracle or SQL Server.
OTHER_NAMES = {
    "iff(condition, yes, no)": "CASE WHEN condition THEN yes ELSE no END",
    "nvl(a, b)": "coalesce(a, b)",
    "nvl2(a, yes, no)": "CASE WHEN a IS NOT NULL THEN yes ELSE no END",
    "zeroifnull(a)": "coalesce(a, 0)",
    "nullifzero(a)": "nullif(a, 0)",
    "div0(a, b)": "CASE WHEN b = 0 THEN 0 ELSE a / b END",
    "div0null(a, b)": "CASE WHEN coalesce(b, 0) = 0 THEN 0 ELSE a / b END",
    "to_varchar(a)": "CAST(a AS VARCHAR)",
    "to_number(a)": "CAST(a AS DOUBLE)",
    "try_to_number(a)": "TRY_CAST(a AS DOUBLE)",
    "to_date(a)": "CAST(a AS DATE)",
    "try_to_date(a)": "TRY_CAST(a AS DATE)",
    "to_timestamp_ntz(a)": "CAST(a AS TIMESTAMP)",
    "len(a)": "length(a)",
    "charindex(part, a)": "instr(a, part)",
    "getdate()": "CAST(now() AS TIMESTAMP)",
    "timestampdiff(part, a, b)": "date_diff(part, a, b)",
    "datepart(part, a)": "date_part(part, a)",
}
STEPS = {"quarter": ("3 * n", "month"), **{part: ("n", part) for part in ("year", "month", "week", "day", "hour", "minute", "second")}}


# ---------------------------------------------------------------- files as tables


def simple_name(text):
    """A name that needs no quotes in SQL."""
    name = re.sub(r"\W+", "_", text).strip("_") or "table"
    return f"_{name}" if name[0].isdigit() else name


SHEETS = {}


def _sheets_of(path):
    """Opening a big workbook takes a moment, so its sheets are remembered until it changes."""
    mark = os.stat(path).st_mtime_ns
    if SHEETS.get(path, (None,))[0] != mark:
        SHEETS[path] = (mark, sheets_with_data(path))
    return SHEETS[path][1]


def find_tables(folder):
    """{name of the table: its file} for every data file in a folder, and every clean, combined or
    prepared version. Each sheet of a workbook is a table too."""
    found = {}

    def include(name, path):
        number, first = 2, name
        while name.lower() in (known.lower() for known in found):
            name, number = f"{first}_{number}", number + 1
        found[name] = path

    for path in discover_data_files(folder, DATA_EXTENSIONS):
        stem = simple_name(os.path.splitext(path)[0])
        include(stem, path)
        if path.lower().endswith(BOOK_EXTENSIONS):
            try:
                names = _sheets_of(os.path.join(folder, path))
            except Exception:  # noqa: BLE001 - a broken file must not hide the others
                continue
            if len(names) > 1:
                for name in names:
                    include(simple_name(f"{stem}_{name}"), f"{path}::{name}")
    for path, name, steps in discover_results(folder):
        include(simple_name("_".join([name, *steps])), path)
    return found


def _exact(df):
    """Returns (table, notes about columns that are almost dates)."""
    table, odd = exact_view(df)
    notes = [f"{n} of the values in '{c}' {'is' if n == 1 else 'are'} no date, so this column is text. Clean the file first, or write try_cast(\"{c}\" as date)." for c, n in odd.items()]
    names, seen = [], {}
    for column in map(str, table.columns):  # SQL doesn't tell Name and name apart
        key = column.lower()
        seen[key] = seen.get(key, 0) + 1
        names.append(column if seen[key] == 1 else f"{column}_{seen[key]}")
    table.columns = names
    return table, notes


class Files:
    """The files of a folder, ready to be asked. A file is read when a query needs it, and again after
    it has changed."""

    def __init__(self, folder):
        self.folder, self.loaded, self.notes = folder, {}, {}
        duckdb = need("duckdb")
        self.connection = duckdb.connect()
        for setting in (
            f"temp_directory='{os.path.join(tempfile.gettempdir(), 'pandexai-duckdb')}'".replace("\\", "/"), "enable_external_access=false", "autoinstall_known_extensions=false",
            "autoload_known_extensions=false", "allow_community_extensions=false",
        ):
            self.connection.execute(f"SET {setting}")
        for name, meaning in OTHER_NAMES.items():
            self.connection.execute(f"CREATE MACRO {name} AS {meaning}")
        cases = " ".join(f"WHEN '{part}' THEN d + ({count}) * INTERVAL 1 {unit}" for part, (count, unit) in STEPS.items())
        for name in ("dateadd", "timestampadd"):
            self.connection.execute(f"CREATE MACRO {name}(part, n, d) AS CASE lower(part) {cases} END")
        self.connection.execute("SET lock_configuration=true")

    def load(self, name, path):
        full = os.path.join(self.folder, path)
        mark = os.stat(split_sheet(full)[0]).st_mtime_ns
        if self.loaded.get(name) == (path, mark):
            return
        try:
            table, self.notes[name] = _exact(load_dataframe(full)[0])
        except Exception as e:
            from clean import friendly_error_message
            raise ValueError(friendly_error_message(e, path)) from e
        whole_days = [c for c in table.columns if pd.api.types.is_datetime64_any_dtype(table[c]) and (table[c].dropna() == table[c].dropna().dt.normalize()).all()]
        dates = f" REPLACE ({', '.join(f'CAST({_quoted(c)} AS DATE) AS {_quoted(c)}' for c in whole_days)})" if whole_days else ""
        self.connection.register("incoming", table)
        try:
            self.connection.execute(f"CREATE OR REPLACE TABLE {_quoted(name)} AS SELECT *{dates} FROM incoming")
        finally:
            self.connection.unregister("incoming")
        self.loaded[name] = (path, mark)

    def columns(self, name):
        tables = find_tables(self.folder)
        if name not in tables:
            raise ValueError(f"There is no table '{name}'.")
        self.load(name, tables[name])
        rows = self.connection.execute(f"DESCRIBE {_quoted(name)}").fetchall()
        [(count,)] = self.connection.execute(f"SELECT count(*) FROM {_quoted(name)}").fetchall()
        return {"columns": [{"name": row[0], "kind": kind_of(row[1])} for row in rows], "row_count": count, "notes": self.notes[name]}

    def used_in(self, query):
        """The tables that a query mentions. One too many does no harm."""
        words = {word.lower() for word in re.findall(r"\w+", query)}
        return {name: path for name, path in find_tables(self.folder).items() if name.lower() in words}

    def ask(self, query, limit=MAX_ROWS, given=None):
        """Returns (the answer as a table, its columns, whether it was cut off, the files it is from, notes).
        Tables that are given with a name come before files that have the same one."""
        given = {name.lower(): table for name, table in (given or {}).items()}
        query = translated(only_reading(query, ALSO_READING))
        if re.fullmatch(r"show\s+(all\s+)?tables", query, re.IGNORECASE):
            tables = find_tables(self.folder)
            return pd.DataFrame({"table": list(tables), "file": list(tables.values())}), [{"name": "table", "kind": "text"}, {"name": "file", "kind": "text"}], False, [], []
        used = {name: path for name, path in self.used_in(query).items() if name.lower() not in given}
        for name, path in used.items():
            self.load(name, path)
        # On a line of its own, which is hung up afterwards. Whatever happens there, the loaded tables are
        # as they were, and an answer that was cut off isn't in the way of the next one.
        line = self.connection.cursor()
        try:
            for name, table in given.items():
                line.register(name, table)
            line.begin()
            answer = line.execute(query)
            columns = [{"name": str(d[0]), "kind": kind_of(d[1])} for d in answer.description or []]
            parts, count = [], 0
            while len(part := answer.fetch_df_chunk()) and count <= limit:
                parts.append(part)
                count += len(part)
            frame = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=[c["name"] for c in columns])
        except Exception as e:
            raise ValueError(_in_words(str(e), find_tables(self.folder))) from e
        finally:
            line.close()
        frame.columns = names = _once(c["name"] for c in columns)
        columns = [{**column, "name": name} for column, name in zip(columns, names)]
        notes = [note for name in used for note in self.notes[name] if (column := re.search(r"'(.+?)'", note)) and column[1].lower() in query.lower()]
        return _tidy(frame.head(limit), columns), columns, count > limit, sorted({split_sheet(path)[0] for path in used.values()}), notes


def _quoted(name):
    return '"' + str(name).replace('"', '""') + '"'


def _once(names):
    found, seen = [], {}
    for name in names:
        seen[name] = seen.get(name, 0) + 1
        found.append(name if seen[name] == 1 else f"{name}_{seen[name]}")
    return found


def kind_of(sql_type):
    text = str(sql_type).upper()
    if NUMBER_TYPES.match(text):
        return "number"
    return {"DATE": "date", "BOOLEAN": "yes or no"}.get(text, "date and time" if text.startswith("TIMESTAMP") else "text")


def _tidy(frame, columns):
    """Big whole numbers come back as 1204.0, and lists as something no file can hold."""
    for column in columns:
        name, values = column["name"], frame[column["name"]]
        if column["kind"] == "number" and pd.api.types.is_float_dtype(values):
            known = values.dropna()
            if len(known) and (known % 1 == 0).all() and known.abs().max() < 2**53:
                frame[name] = values.astype("Int64")
        elif column["kind"] == "date and time":
            if getattr(values.dtype, "tz", None) is not None:
                frame[name] = values = values.dt.tz_localize(None)
            if (values.dropna() == values.dropna().dt.normalize()).all():
                column["kind"] = "date"  # date_trunc('month', ...), for example
        elif column["kind"] == "text" and values.map(lambda v: v is not None and not isinstance(v, (str, float))).any():
            frame[name] = [None if v is None or isinstance(v, float) else v if isinstance(v, str) else str(v.tolist() if hasattr(v, "tolist") else v) for v in values]
    return frame


def translated(query):
    """The query with the date parts that Snowflake and SQL Server write without quotes. Texts and
    comments stay as they are."""
    pieces = re.split(r"('(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"|--[^\n]*|/\*.*?\*/)", query, flags=re.DOTALL)
    for i in range(0, len(pieces), 2):
        code = BARE_PART.sub(lambda m: f"{m[1]}{m[2]}'{m[3].lower()}'{m[4]}", pieces[i])
        pieces[i] = re.sub(r"\bisnull(?=\s*\()", "ifnull", code, flags=re.IGNORECASE)
    return re.sub(r"^\s*(?:desc|describe)\s+(?:table|view)\s+", "DESCRIBE ", "".join(pieces), flags=re.IGNORECASE)


def _in_words(text, tables):
    """DuckDB explains itself well. What it can't know is what else could be meant."""
    place = re.search(r"^LINE (\d+):", text, re.MULTILINE)
    line = f"Line {place[1]}: " if place and int(place[1]) > 1 else ""
    message = re.sub(r"^[\w ]+ Error:\s*", "", text.split("\n\nLINE")[0]).strip()
    if missing := re.match(r"Table with name \"?([^\"]+?)\"? does not exist", message):
        return f"{line}There is no table '{missing[1]}'. The tables are: {', '.join(tables) or 'none yet'}."
    if wrong := re.match(r"No function matches the given name and argument types '(.+?)'", message):
        return (f"{line}{re.sub('INTEGER_LITERAL', 'INTEGER', wrong[1]).replace('VARCHAR', 'text')} doesn't work. A column that holds text is used like a number or a date. "
                "try_cast(column as double) or try_cast(column as date) turns it into one, with a blank where that isn't possible.")
    if "does not exist" in message and "Function" in message:
        message = message.split("\n")[0] + (f" {close[0]}" if (close := re.search(r"Did you mean \".+?\"\?", message)) else "")
    message = re.sub(r"\s*\n\s*", " ", message).replace("Referenced column", "The column").replace("not found in FROM clause!", "isn't in these tables.").replace("Candidate bindings:", "Similar ones:")
    return f"{line}{message[:500]}"


# ---------------------------------------------------------------- what is in one column of an answer


def column_facts(values, kind):
    """The numbers next to a column: how full it is, its range, and how its values are spread."""
    known = values.dropna()
    facts = {"kind": kind, "filled": len(known), "blank": len(values) - len(known), "different": int(known.astype(str).nunique() if known.dtype == object else known.nunique())}
    if not len(known):
        return facts
    if kind == "number":
        numbers = known.astype(float)
        facts.update(total=numbers.sum(), average=numbers.mean(), middle=numbers.median(), lowest=numbers.min(), highest=numbers.max(), spread=_spread(numbers))
    elif kind in ("date", "date and time"):
        days = pd.to_datetime(known)
        facts.update(lowest=str(days.min()).removesuffix(" 00:00:00"), highest=str(days.max()).removesuffix(" 00:00:00"), spread=_spread(days))
    else:
        common = known.astype(str).value_counts().head(50)
        facts["common"] = [{"value": str(value), "count": int(count)} for value, count in sorted(common.items(), key=lambda e: (-e[1], str(e[0]).lower(), str(e[0])))[:8]]
    return json_safe(facts)


def _spread(values, bars=16):
    """How many values are in each of a few equal steps between the lowest and the highest."""
    is_date = pd.api.types.is_datetime64_any_dtype(values)
    counts = pd.cut(values.astype("int64") if is_date else values, bins=min(bars, max(values.nunique(), 1)), include_lowest=True).value_counts(sort=False)
    ends = [(i.left, i.right) for i in counts.index]
    if is_date:
        unit = values.dt.unit
        ends = [tuple(str(pd.Timestamp(int(end), unit=unit).date()) for end in pair) for pair in ends]
    return [{"from": a if is_date else float(f"{a:.6g}"), "to": b if is_date else float(f"{b:.6g}"), "count": int(n)} for (a, b), n in zip(ends, counts)]


def rows_of(frame, first=0, count=SHOWN_ROWS):
    """Rows for showing them, with six decimals at most. A sum such as 35497.28999999999 is 35497.29. A file
    that is saved keeps everything."""
    rows = frame.iloc[first:first + count].astype(object).to_numpy().tolist()
    return json_safe([[(round(v, 6) if abs(v) >= 1 else float(f"{v:.6g}")) if isinstance(v, float) else v for v in row] for row in rows])


def frame_of(cursor, limit):
    """What a database answered: (table, its columns, whether there would have been more)."""
    from sources import column_names, plain

    names, rows = column_names(cursor), cursor.fetchmany(limit + 1)
    columns, made = [], {}
    for i, name in enumerate(names):
        values = [row[i] for row in rows[:limit]]
        known = [v for v in values if v is not None]
        if known and all(isinstance(v, bool) for v in known):
            kind = "yes or no"
        elif known and all(isinstance(v, (int, float, decimal.Decimal)) for v in known):
            kind, values = "number", [None if v is None else v if isinstance(v, int) else float(v) for v in values]
        elif known and all(isinstance(v, datetime.date) for v in known):
            has_time = any(isinstance(v, datetime.datetime) and (v.hour or v.minute or v.second) for v in known)
            kind, values = "date and time" if has_time else "date", pd.to_datetime([None if v is None else v.replace(tzinfo=None) if isinstance(v, datetime.datetime) else v for v in values])
        else:
            kind, values = "text", [None if v is None else str(plain(v)) for v in values]
        columns.append({"name": name, "kind": kind})
        made[name] = pd.Series(values, dtype=object if kind == "text" else None)
    return _tidy(pd.DataFrame(made, columns=names), columns), columns, len(rows) > limit


# ---------------------------------------------------------------- the command


def save_answer(frame, name, folder, replace):
    """The whole answer as a file in the folder, so that it can be used like every other one."""
    from fetch import file_stem

    name = f"{file_stem(re.sub(r'[.]csv$', '', name, flags=re.IGNORECASE))}.csv"
    if os.path.exists(os.path.join(folder, name)) and not replace:
        raise ValueError(f"There already is a file called '{name}'. Choose another name, or replace it with --replace.")
    frame.to_csv(os.path.join(folder, name), index=False, encoding="utf-8", float_format="%.14g")
    return name


def main(argv):
    parser = CommandLine("sql.py", '"<query>" [--save <name>] [--replace] [--limit <rows>]\nor: python sql.py --tables', files="query")
    parser.add_argument("--save")
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--limit", type=int, default=MAX_ROWS)
    parser.add_argument("--tables", action="store_true")
    args = parser.parse_args(argv)
    files = Files(os.getcwd())
    if args.tables:
        return {"tables": [{"table": name, "file": path, **files.columns(name)} for name, path in find_tables(files.folder).items()]}
    if len(args.query) != 1:
        parser.error("one query is needed, in quotes")
    started = time.perf_counter()
    frame, columns, is_cut, used, notes = files.ask(args.query[0], args.limit)
    report = {"query": args.query[0], "files_used": used, "row_count": len(frame), "seconds": round(time.perf_counter() - started, 2), "columns": columns, "rows": rows_of(frame)}
    if len(frame) > SHOWN_ROWS:
        report["rows_not_listed"] = len(frame) - SHOWN_ROWS
    if is_cut:
        report["limited_to"] = args.limit
    if notes:
        report["notes"] = notes
    if args.save:
        report["saved_file"] = save_answer(frame, args.save, os.getcwd(), args.replace)
    return report


if __name__ == "__main__":
    run_command(main)
