"""Tables that go into a database. SQLite stands in for each of them and understands their dialects as far
as they are used here. PostgreSQL has also been tried with a real server."""
import datetime
import re
import sqlite3
import sys
import types

import pandas as pd
import pytest
import saving
from app_sources import Sources
from app_stores import Stores
from app_workspace import Problem, Workspace
from saving import ready_table, save_table
from sources import fetch, sums_query

ORDERS = pd.DataFrame({"order id": [1, 2, 3], "code": ["007", None, "a'b"], "amount": [1.5, None, -3.0], "day": ["2025-01-05", "2025-02-06", None], "ok": ["True", "False", None]})


class Server:
    """What is in the database, and everything that was asked."""

    def __init__(self):
        self.file, self.asked, self.options = sqlite3.connect(":memory:", check_same_thread=False, isolation_level=None), [], []
        self.file.execute("attach ':memory:' as shop")

    def connect(self, *text, **options):
        self.options.append((text, options))
        server = self

        class Cursor:
            def __init__(self, *name):
                self.rows, self.description = [], None

            def execute(self, sql, values=()):
                server.asked.append(sql)
                if "INFORMATION_SCHEMA.COLUMNS" in sql:
                    others = {"timestamp": "timestamp without time zone", "nvarchar": "nvarchar"}
                    self.rows = [(name, others.get(kind.lower(), kind.lower()), None) for _i, name, kind, *_more in server.file.execute(f'pragma shop.table_info("{values[1]}")')]
                    return
                if "INFORMATION_SCHEMA" in sql:
                    self.rows = server.file.execute("select upper(type) from shop.sqlite_master where name = ?", (values[1],)).fetchall()
                    return
                for line in server.plain(sql):
                    found = server.file.execute(line, values)
                self.description, self.rows = found.description, found.fetchall()

            def executemany(self, sql, rows):
                server.asked.append(sql)
                server.file.executemany(sql.replace("%s", "?").replace("[", '"').replace("]", '"').replace("`", '"').replace('"DB"."PUBLIC"', '"shop"'), rows)

            def copy(self, sql):
                server.asked.append(sql)
                place, names = re.fullmatch(r"copy (\S+) \((.+)\) from stdin", sql).groups()

                class Copy:
                    def __enter__(self):
                        return self

                    def __exit__(self, *given):
                        pass

                    def write_row(self, row):
                        server.file.execute(f"insert into {place} ({names}) values ({', '.join('?' * len(row))})", row)

                return Copy()

            def fetchall(self):
                return self.rows

            def fetchmany(self, size):
                part, self.rows = self.rows[:size], self.rows[size:]
                return part

            def close(self):
                pass

        class Opened:
            read_only = None

            def __init__(self):
                server.file.execute("begin")
                server.opened = self

            def cursor(self, *name, **more):
                return Cursor()

            def commit(self):
                server.file.execute("commit")

            def rollback(self):
                if server.file.in_transaction:
                    server.file.execute("rollback")

            close = rollback

        return Opened()

    @staticmethod
    def plain(sql):
        sql = sql.replace("[", '"').replace("]", '"').replace("`", '"').replace("(max)", "").replace('"DB"."PUBLIC"', '"shop"')
        if both := re.match(r"rename table (.+)", sql):
            return [f"alter table {a} rename to {b.split('.')[-1]}" for a, b in (pair.split(" to ") for pair in both[1].split(", "))]
        if new := re.match(r"exec sp_rename N'(.+)', N'(.+)'", sql):
            return [f'alter table {new[1]} rename to "{new[2]}"']
        if again := re.match(r"create or replace table (\S+) copy grants as (.+)", sql):
            return [f"drop table {again[1]}", f"create table {again[1]} as {again[2]}"]
        return [re.sub(r"(alter table \S+ rename to) \S+\.(\S+)", r"\1 \2", sql)]

    def table(self, name):
        found = self.file.execute(f'select * from shop."{name}"')
        return [d[0] for d in found.description], found.fetchall()


@pytest.fixture
def server(monkeypatch):
    made = Server()
    driver = types.SimpleNamespace(connect=made.connect, cursors=types.SimpleNamespace(SSCursor="SSCursor"))
    for package in ("psycopg", "pymysql", "mssql_python", "snowflake.connector"):
        monkeypatch.setitem(sys.modules, package, driver)
    monkeypatch.setitem(sys.modules, "snowflake", types.ModuleType("snowflake"))
    return made


ENGINES = [("postgresql", "shop", "Orders"), ("mysql", "shop", "Orders"), ("sqlserver", "shop", "Orders"), ("snowflake", "DB.PUBLIC", "ORDERS")]


@pytest.mark.parametrize("engine, schema, name", ENGINES)
def test_a_table_goes_into_every_database(server, engine, schema, name):
    connection = {"engine": engine, "host": "db", "database": "shop", "user": "me"}
    assert save_table(connection, "x", schema, "Orders", ORDERS) == {"table": name, "schema": schema, "rows": 3, "existed": False}
    columns, rows = server.table(name)
    assert columns == (["ORDER_ID", "CODE", "AMOUNT", "DAY", "OK"] if engine == "snowflake" else ["order id", "code", "amount", "day", "ok"])
    assert rows == [(1, "007", 1.5, "2025-01-05", 1), (2, None, None, "2025-02-06", 0), (3, "a'b", -3.0, None, None)]
    with pytest.raises(ValueError, match="There already is a table"):
        save_table(connection, "x", schema, "Orders", ORDERS)
    assert save_table(connection, "x", schema, "Orders", ORDERS, "add")["existed"] and len(server.table(name)[1]) == 6
    save_table(connection, "x", schema, "Orders", ORDERS.head(1), "replace")
    assert len(server.table(name)[1]) == 1 and server.file.execute("select name from shop.sqlite_master").fetchall() == [(name,)]
    # A connection for reading can't be used for writing by mistake, and the other way round.
    options = str(server.options[0])
    assert "READ ONLY" not in options and "ReadOnly" not in options and (engine != "postgresql" or server.opened.read_only is False)


@pytest.mark.parametrize("engine, schema, name", ENGINES)
def test_a_mistake_leaves_the_old_table_alone(server, monkeypatch, engine, schema, name):
    connection = {"engine": engine, "host": "db", "database": "shop", "user": "me"}
    save_table(connection, "x", schema, "Orders", ORDERS)
    monkeypatch.setattr(saving, "_switch", lambda *given: ["this is no sql"])
    with pytest.raises(ValueError, match="refused to write this"):
        save_table(connection, "x", schema, "Orders", ORDERS.head(1).rename(columns={"code": "sign"}), "replace")
    assert len(server.table(name)[1]) == 3
    insert, calls = saving._insert, []

    def breaks_off(*given):
        calls.append(insert(*given))
        raise OSError("the line is dead")

    monkeypatch.setattr(saving, "_insert", breaks_off)
    with pytest.raises(ValueError, match="the line is dead"):
        save_table(connection, "x", schema, "Orders", ORDERS.head(1), "replace")
    assert calls and len(server.table(name)[1]) == 3


def test_a_table_that_stays_keeps_who_may_read_it(server):
    """A new table with the old name would be closed for everybody who was allowed to read the old one."""
    connection = {"engine": "postgresql", "host": "db", "database": "shop", "user": "me"}
    save_table(connection, "x", "shop", "orders", ORDERS)

    def replaced(**changes):
        server.asked.clear()
        report = save_table(connection, "x", "shop", "orders", ORDERS.assign(**changes), "replace")
        return "delete from" in " ".join(server.asked), report.get("rights_are_lost", False)

    assert replaced() == (True, False)
    assert replaced(amount=[1, 2, 3]) == (True, False)              # whole numbers fit into a column for amounts
    assert replaced(code=[None] * 3, day=None) == (True, False)     # and nothing fits anywhere
    assert replaced(**{"order id": [1.5, 2, 3]}) == (False, True)   # but half an ID doesn't fit into a column for whole ones
    assert replaced(more=1) == (False, True)
    assert server.table("orders")[0][-1] == "more" and len(server.table("orders")[1]) == 3


def test_what_can_not_be_written(server):
    connection = {"engine": "snowflake", "host": "a-b", "user": "me"}
    with pytest.raises(ValueError, match="Type the database and the schema"):
        save_table(connection, "x", "", "Orders", ORDERS)
    with pytest.raises(ValueError, match="only read"):
        save_table({"engine": "odbc", "host": "DSN=x"}, "x", "", "Orders", ORDERS)
    server.file.execute("create view shop.Orders as select 1 as x")
    with pytest.raises(ValueError, match="is a view there"):
        save_table({"engine": "postgresql", "host": "db", "database": "shop"}, "x", "shop", "Orders", ORDERS, "replace")


def test_every_column_gets_a_fitting_type():
    rows, columns = ready_table(pd.DataFrame({"a": [1.0, None], "b": [1.5, 2], "c": ["01067", "5"], "d": pd.to_datetime(["2025-01-01", None]), "e": pd.to_datetime(["2025-01-01 10:30", None]), "f": [True, False], "g": [None, None]}))
    assert [kind for _name, kind in columns] == ["whole", "number", "text", "date", "date and time", "yes or no", "empty"]
    assert rows[0] == (1, 1.5, "01067", datetime.date(2025, 1, 1), datetime.datetime(2025, 1, 1, 10, 30), True, None) and rows[1][3:5] == (None, None)


# ---------------------------------------------------------------- sums


def test_the_database_adds_up():
    sums = {"date": "day", "unit": "month", "groups": ["region"], "amounts": ["amount"]}
    assert sums_query("postgresql", "shop", "big", sums, 10) == (
        'select cast(date_trunc(\'month\', cast("day" as timestamp)) as date) as "day", "region" as "region", sum("amount") as "amount", count(*) as "rows" from "shop"."big" '
        'group by cast(date_trunc(\'month\', cast("day" as timestamp)) as date), "region" limit 11')
    assert sums_query("sqlserver", "dbo", "big", {"groups": ["a]b"]}, 10) == "select top (11) [a]]b] as [a]]b], count(*) as [rows] from [dbo].[big] group by [a]]b]"
    assert "date_format(`day`, '%Y-%m-01')" in sums_query("mysql", "shop", "big", sums, 10) and '"DB"."PUBLIC"."big"' in sums_query("snowflake", "DB.PUBLIC", "big", sums, 10)
    # A column can't be in it twice, and the number of rows never takes the name of another column.
    twice = sums_query("mysql", "", "big", {"date": "day", "groups": ["day", "Rows"], "amounts": ["Rows", "day", "x"]}, 10)
    assert twice.startswith("select date(`day`) as `day`, `Rows` as `Rows`, sum(`x`) as `x`, count(*) as `number of rows` from `big`")
    for wrong, words in (({}, "Choose a date or a column"), ({"date": "day", "unit": "minute"}, "by day, week or month")):
        with pytest.raises(ValueError, match=words):
            sums_query("postgresql", "", "big", wrong, 10)
    with pytest.raises(ValueError, match="Write a query"):
        sums_query("odbc", "", "big", sums, 10)


def test_a_big_table_becomes_a_parquet_file(server, tmp_path, monkeypatch):
    pytest.importorskip("duckdb")
    import sources
    from loaders import load_dataframe

    monkeypatch.setattr(sources, "BIG", 2)
    connection = {"engine": "mysql", "host": "db", "database": "shop", "user": "me"}
    save_table(connection, "x", "shop", "orders", ORDERS)
    source = {"kind": "database", "schema": "shop", "table": "orders"}
    assert fetch(source, str(tmp_path / "a"), connection, "x")["path"].endswith("a.csv")  # nobody has asked for more than usual
    report = fetch({**source, "limit": 5_000_000}, str(tmp_path / "b"), connection, "x")
    assert report["path"].endswith("b.parquet") and report["row_count"] == 3 and not (tmp_path / "b.csv").exists()
    back = load_dataframe(report["path"])[0]
    assert back["code"].tolist()[0] == "007" and back["amount"].tolist()[0] == 1.5 and pd.isna(back["code"][1])
    # A file that is a Parquet file already stays one, however small it is now.
    assert fetch({**source, "as": "parquet"}, str(tmp_path / "c"), connection, "x")["path"].endswith("c.parquet")


# ---------------------------------------------------------------- in the app


@pytest.fixture
def stores(server, tmp_path):
    from clean import open_table

    (tmp_path / "work").mkdir()
    ORDERS.to_csv(tmp_path / "work" / "orders.csv", index=False)
    space = Workspace(tmp_path / "work")
    sources = Sources(space, tmp_path / "home")
    key = sources.connections.save({"engine": "postgresql", "host": "db", "database": "shop", "user": "me", "name": "Warehouse"}, "secret")

    def ask(helper, job, run_id=None):
        assert helper == f"store {key}" and job["secret"] == "secret"
        try:
            return save_table(job["connection"], job["secret"], job["schema"], job["table"], open_table(str(tmp_path / "work" / job["file"]))[0], job["how"])
        except ValueError as e:
            raise Problem(str(e)) from e

    space.ask = ask
    return Stores(space, sources), key, tmp_path / "work" / "orders.csv"


def test_a_file_and_its_table_stay_in_step(stores, server):
    made, key, file = stores
    message = {"file": "orders.csv", "connection": key, "schema": "shop", "table": "orders", "follow": True}
    stored = made.save(message)["stored"]["orders.csv"]
    assert (stored["in"], stored["table"], stored["rows"], stored["follow"]) == ("Warehouse", "shop.orders", 3, True)
    with pytest.raises(Problem, match="There already is a table"):
        made.save(message)
    made.look_after()
    assert len(server.table("orders")[1]) == 3
    ORDERS.head(2).to_csv(file, index=False)
    made.look_after()
    assert len(server.table("orders")[1]) == 2 and made.public()["orders.csv"]["rows"] == 2
    made.change({"file": "orders.csv", "do": "follow", "on": False})
    ORDERS.to_csv(file, index=False)
    made.look_after()
    assert len(server.table("orders")[1]) == 2
    assert made.change({"file": "orders.csv"})["stored"]["orders.csv"]["rows"] == 3
    assert made.change({"file": "orders.csv", "do": "forget"})["stored"] == {} and len(server.table("orders")[1]) == 3
    with pytest.raises(Problem, match="isn't in a database"):
        made.change({"file": "orders.csv"})


def test_a_table_that_can_not_be_written_is_mentioned_once(stores, server, monkeypatch):
    made, key, file = stores
    made.save({"file": "orders.csv", "connection": key, "schema": "shop", "table": "orders", "follow": True})
    tries = []
    monkeypatch.setattr(made.workspace, "ask", lambda *given: tries.append(1) or (_ for _ in ()).throw(Problem("The server is gone.")))
    ORDERS.head(1).to_csv(file, index=False)
    made.look_after()
    made.look_after()
    assert len(tries) == 1 and made.public()["orders.csv"]["problem"] == "The server is gone."


@pytest.mark.parametrize("change, words", [({"connection": ""}, "Choose a database"), ({"table": " "}, "Type a name"), ({"how": "delete"}, "Choose what happens"), ({"file": "x.csv"}, "isn't in the folder"), ({"connection": "nope"}, "doesn't exist any more")])
def test_forms_that_make_no_sense(stores, change, words):
    made, key, _file = stores
    with pytest.raises(Problem, match=words):
        made.save({"file": "orders.csv", "connection": key, "schema": "shop", "table": "orders", **change})
