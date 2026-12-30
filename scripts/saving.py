"""Writes a table into a database, such as Snowflake. Only here is something ever written to one, and only
into a table that somebody has named for it."""

import pandas as pd
from cleaner import exact_view
from sources import ENGINES, _close, connect, quoted

TYPES = {
    "postgresql": {"whole": "bigint", "number": "double precision", "yes or no": "boolean", "date": "date", "date and time": "timestamp", "text": "text"},
    "mysql": {"whole": "bigint", "number": "double", "yes or no": "boolean", "date": "date", "date and time": "datetime(6)", "text": "longtext"},
    "sqlserver": {"whole": "bigint", "number": "float", "yes or no": "bit", "date": "date", "date and time": "datetime2", "text": "nvarchar(max)"},
    "snowflake": {"whole": "number(38,0)", "number": "double", "yes or no": "boolean", "date": "date", "date and time": "timestamp_ntz", "text": "varchar"},
}
USUAL_SCHEMA = {"postgresql": "public", "sqlserver": "dbo"}
# What a column has to be there, so that the new values go into the table that is there already.
TAKES = {
    "postgresql": {"whole": {"bigint", "double precision", "numeric"}, "number": {"double precision", "numeric"}, "yes or no": {"boolean"}, "date": {"date", "timestamp without time zone"}, "date and time": {"timestamp without time zone"}, "text": {"text"}},
    "sqlserver": {"whole": {"bigint", "float"}, "number": {"float"}, "yes or no": {"bit"}, "date": {"date", "datetime2"}, "date and time": {"datetime2"}, "text": {"nvarchar"}},
}
AT_ONCE = {"snowflake": 16_000}
WAYS = ("new", "replace", "add")


def can_write(engine):
    return engine in TYPES


def ready_table(df):
    """Returns (rows as they are written, [(name, kind)]). Codes such as 007 stay text, dates become dates."""
    table = exact_view(df)[0]
    columns, made = [], []
    for name in table.columns:
        kind, values = _kind_and_values(table[name])
        columns.append((str(name), kind))
        made.append(values)
    return list(zip(*made)) if made else [], columns


def _kind_and_values(values):
    known = values.dropna()
    if not len(known):
        return "empty", [None] * len(values)
    if pd.api.types.is_bool_dtype(values) or len(known) and known.map(lambda v: isinstance(v, bool)).all():
        return "yes or no", [None if pd.isna(v) else bool(v) for v in values]
    if len(known) and set(map(str, known)) <= {"True", "False"}:
        return "yes or no", [None if pd.isna(v) else str(v) == "True" for v in values]
    if pd.api.types.is_numeric_dtype(values):
        if len(known) and (known % 1 == 0).all() and known.abs().max() < 2**53:
            return "whole", [None if pd.isna(v) else int(v) for v in values]
        return "number", [None if pd.isna(v) else float(v) for v in values]
    if pd.api.types.is_datetime64_any_dtype(values):
        if len(known) and (known == known.dt.normalize()).all():
            return "date", [None if pd.isna(v) else v.date() for v in values]
        return "date and time", [None if pd.isna(v) else v.to_pydatetime().replace(tzinfo=None) for v in values]
    return "text", [None if v is None or isinstance(v, float) and pd.isna(v) or v is pd.NaT else str(v) for v in values]


def names_for(engine, table, columns):
    """The names as people write them in this database. Snowflake wants capitals, or quotes for ever."""
    if engine != "snowflake":
        return table, [name for name, _kind in columns]
    from sql import simple_name

    names, seen = [], {}
    for name, _kind in columns:
        name = simple_name(name).upper()
        seen[name] = seen.get(name, 0) + 1
        names.append(name if seen[name] == 1 else f"{name}_{seen[name]}")
    return simple_name(table).upper(), names


def place_of(engine, connection, schema):
    schema = (schema or "").strip()
    if engine == "snowflake":
        schema = schema or (f"{connection['database']}.PUBLIC" if connection.get("database") else "")
        if schema.count(".") != 1:
            raise ValueError("Type the database and the schema in Snowflake that the table goes into, such as SALES.PUBLIC.")
        return schema
    return schema or USUAL_SCHEMA.get(engine) or connection.get("database") or ""


def save_table(connection, secret, schema, table, df, how="new"):
    """Writes all rows. "new" refuses if the table is there already, "replace" puts the new rows in its place
    in one step at the very end, and "add" puts them below what is there. Returns what was done."""
    engine = connection["engine"]
    if not can_write(engine):
        raise ValueError("PandexAI can only read from this kind of database.")
    if how not in WAYS:
        raise ValueError("Choose what happens if the table is there already.")
    rows, columns = ready_table(df)
    if not columns:
        raise ValueError("This table has no columns.")
    table, names = names_for(engine, " ".join(str(table).split()), columns)
    if not table or len(table) > 100:
        raise ValueError("Type a name for the table.")
    schema = place_of(engine, connection, schema)
    opened = connect(connection, secret, writing=True)
    try:
        report = _write(opened, engine, schema, table, list(zip(names, (kind for _name, kind in columns))), rows, how)
        opened.commit()
    except ValueError:
        opened.rollback()
        raise
    except Exception as e:  # every driver has its own kinds of errors
        opened.rollback()
        raise ValueError(f"{ENGINES[engine]['name']} refused to write this. {' '.join(str(e).split())[:400]}") from e
    finally:
        _close(opened)
    return report


def _write(opened, engine, schema, table, columns, rows, how):
    cursor, full = opened.cursor(), lambda name: ".".join(quoted(engine, part) for part in [*(schema.split(".") if engine == "snowflake" else [schema] if schema else []), name])
    there = _look_for(cursor, engine, schema, table)
    if there == "view":
        raise ValueError(f"'{table}' is a view there. Choose another name.")
    if there and how == "new":
        raise ValueError(f"There already is a table '{table}' in {schema}. Choose another name, or say what should happen with it.")
    report = {"table": table, "schema": schema, "rows": len(rows), "existed": bool(there)}
    if there and how == "add":
        _insert(cursor, engine, full(table), columns, rows)
        return report
    if there and _fits_in(cursor, engine, schema, table, columns):
        # The table stays, and with it who may read it. Others see the old rows until everything is there.
        cursor.execute(f"delete from {full(table)}")
        _insert(cursor, engine, full(table), columns, rows)
        return report
    fresh = f"{table}__new"
    cursor.execute(f"drop table if exists {full(fresh)}")
    types = {**TYPES[engine], "empty": TYPES[engine]["text"]}
    cursor.execute(f"create table {full(fresh)} ({', '.join(f'{quoted(engine, name)} {types[kind]}' for name, kind in columns)})")
    _insert(cursor, engine, full(fresh), columns, rows)
    # Until here the old table was as it was. If anything went wrong, it still is.
    for step in _switch(engine, full, schema, table, fresh, there):
        cursor.execute(step)
    # In MySQL rights belong to the name of a table, and Snowflake copies them.
    return {**report, **({"rights_are_lost": True} if there and engine in TAKES else {})}


def _fits_in(cursor, engine, schema, table, columns):
    """Whether a table there has the same columns, and each of them takes the new values."""
    if engine not in TAKES:
        return False
    mark = "?" if engine == "sqlserver" else "%s"
    cursor.execute(f"select COLUMN_NAME, DATA_TYPE, CHARACTER_MAXIMUM_LENGTH from INFORMATION_SCHEMA.COLUMNS where TABLE_SCHEMA = {mark} and TABLE_NAME = {mark} order by ORDINAL_POSITION", (schema, table))
    there = {name: str(kind).lower() if length in (None, -1) else "too short" for name, kind, length in cursor.fetchall()}
    return set(there) == {name for name, _kind in columns} and all(kind == "empty" or there[name] in TAKES[engine][kind] for name, kind in columns)


def _look_for(cursor, engine, schema, table):
    """"table", "view", or None if there is nothing with this name."""
    from_where, mark = "INFORMATION_SCHEMA.TABLES", "?" if engine == "sqlserver" else "%s"
    if engine == "snowflake":
        database, schema = schema.split(".")
        from_where = f"{quoted(engine, database)}.INFORMATION_SCHEMA.TABLES"
    cursor.execute(f"select TABLE_TYPE from {from_where} where TABLE_SCHEMA = {mark} and TABLE_NAME = {mark}", (schema, table))
    found = cursor.fetchall()
    return None if not found else "view" if "VIEW" in str(found[0][0]).upper() else "table"


def _insert(cursor, engine, place, columns, rows):
    names = ", ".join(quoted(engine, name) for name, _kind in columns)
    if engine == "postgresql":
        with cursor.copy(f"copy {place} ({names}) from stdin") as copy:
            for row in rows:
                copy.write_row(row)
        return
    mark = "?" if engine == "sqlserver" else "%s"
    line, size = f"insert into {place} ({names}) values ({', '.join([mark] * len(columns))})", AT_ONCE.get(engine, 2_000)
    for start in range(0, len(rows), size):
        cursor.executemany(line, rows[start:start + size])


def _switch(engine, full, schema, table, fresh, there):
    if engine == "postgresql":
        return [*([f"drop table {full(table)}"] if there else []), f"alter table {full(fresh)} rename to {quoted(engine, table)}"]
    if engine == "mysql":
        if not there:
            return [f"rename table {full(fresh)} to {full(table)}"]
        old = full(f"{table}__old")
        return [f"drop table if exists {old}", f"rename table {full(table)} to {old}, {full(fresh)} to {full(table)}", f"drop table {old}"]
    if engine == "sqlserver":
        said = f"{quoted(engine, schema)}.{quoted(engine, fresh)}".replace("'", "''")
        return [*([f"drop table {full(table)}"] if there else []), f"exec sp_rename N'{said}', N'{table.replace(chr(39), chr(39) * 2)}'"]
    if there:
        return [f"create or replace table {full(table)} copy grants as select * from {full(fresh)}", f"drop table {full(fresh)}"]
    return [f"alter table {full(fresh)} rename to {full(table)}"]


