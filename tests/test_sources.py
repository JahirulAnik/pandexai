"""Data from the web, from folders and from databases. A small web server in the test plays the
internet, and SQLite plays the databases behind a stand-in for each driver, so that the queries are
really carried out."""
import datetime
import decimal
import gzip
import io
import json
import sqlite3
import subprocess
import sys
import threading
import types
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pandas as pd
import pytest
import sources
from conftest import SCRIPTS_DIR
from sources import connect, direct_address, fetch, list_tables, look, only_reading, plain, table_query

CITIES = pd.DataFrame({"city": ["Dresden", "Köln"], "plz": ["01067", "50667"], "people": [570000, 1080000]})


@pytest.fixture
def web():
    """Answers with whatever a test puts into .pages: {path: (status, headers, content)}."""
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            status, headers, content = self.server.pages.get(self.path.split("?")[0], (404, {}, b"nothing"))
            self.send_response(status)
            for name, value in {"Content-Length": str(len(content)), **headers}.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(content)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.pages, server.address = {}, f"http://127.0.0.1:{server.server_address[1]}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def as_excel(**sheets):
    file = io.BytesIO()
    with pd.ExcelWriter(file, engine="openpyxl") as writer:
        for name, df in sheets.items():
            df.to_excel(writer, sheet_name=name, index=False)
    return file.getvalue()


def as_zip(**files):
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w") as archive:
        for name, content in files.items():
            archive.writestr(name.replace("__", "."), content)
    return file.getvalue()


@pytest.mark.parametrize(("given", "meant"), [
    ("https://docs.google.com/spreadsheets/d/1Bx-iM_s/edit?usp=sharing#gid=5", "https://docs.google.com/spreadsheets/d/1Bx-iM_s/export?format=xlsx"),
    ("https://docs.google.com/spreadsheets/u/0/d/1Bx/edit", "https://docs.google.com/spreadsheets/d/1Bx/export?format=xlsx"),
    ("https://docs.google.com/spreadsheets/d/e/2PACX-1v/pubhtml", "https://docs.google.com/spreadsheets/d/e/2PACX-1v/pub?output=xlsx"),
    ("https://github.com/me/data/blob/main/a%20b/x.csv", "https://raw.githubusercontent.com/me/data/main/a%20b/x.csv"),
    ("https://www.dropbox.com/scl/fi/abc/x.csv?rlkey=k&dl=0", "https://www.dropbox.com/scl/fi/abc/x.csv?rlkey=k&dl=1"),
    ("https://firm-my.sharepoint.com/:x:/g/personal/x?e=abc", "https://firm-my.sharepoint.com/:x:/g/personal/x?e=abc&download=1"),
    ("example.com/a.csv", "https://example.com/a.csv"), (" http://localhost:8000/x ", "http://localhost:8000/x"),
])
def test_links_that_people_share(given, meant):
    assert direct_address(given) == meant


@pytest.mark.parametrize("address", ["", "prices", "file:///etc/passwd", "ftp://example.com/a.csv", "C:\\data\\a.csv", "javascript:alert(1)"])
def test_other_addresses_are_refused(address):
    with pytest.raises(ValueError, match="isn't a web address"):
        direct_address(address)


@pytest.mark.parametrize(("content", "kind"), [
    (CITIES.to_csv(index=False, sep=";").encode("utf-8-sig"), "csv"), (as_excel(Cities=CITIES), "xlsx"), (json.dumps({"found": 2, "rows": CITIES.to_dict("records")}).encode(), "json"),
    ("\n".join(json.dumps(r) for r in CITIES.to_dict("records")).encode(), "json"), (CITIES.to_html(index=False).encode(), "html"),
    (b"<?xml version='1.0'?><c>" + "".join(f"<city><city>{c}</city><plz>{p}</plz><people>{n}</people></city>" for c, p, n in CITIES.itertuples(index=False)).encode() + b"</c>", "xml"),
    (as_zip(readme__md="x", cities__csv=CITIES.to_csv(index=False)), "csv"), (gzip.compress(CITIES.to_csv(index=False).encode()), "csv"),
], ids=["csv", "excel", "json", "json lines", "web page", "xml", "zip", "gz"])
def test_whatever_is_at_an_address_becomes_the_same_table(web, tmp_path, content, kind):
    web.pages["/files/cities"] = (200, {"Content-Type": "application/octet-stream"}, content)
    source = {"kind": "web", "address": f"{web.address}/files/cities"}
    found = look(source)
    assert found["kind"] == kind and found["name"] == "cities" and len(found["tables"]) == 1
    report = fetch(source, str(tmp_path / "x"))
    df = sources.load_dataframe(report["path"])[0]
    assert df.to_dict("list") == CITIES.to_dict("list") and (report["row_count"], report["column_count"]) == (2, 3)


def test_the_name_a_server_gives_to_a_file(web):
    web.pages["/export"] = (200, {"Content-Disposition": 'attachment; filename="Prices 2025.csv"'}, b"a,b\n1,2\n")
    web.pages["/old"] = (302, {"Location": "/export"}, b"")
    assert look({"kind": "web", "address": f"{web.address}/old"})["name"] == "Prices 2025"


def test_choosing_a_sheet_or_a_table(web, tmp_path):
    web.pages["/book"] = (200, {}, as_excel(First=CITIES.head(1), Second=CITIES))
    assert [t["name"] for t in look({"kind": "web", "address": f"{web.address}/book"})["tables"]] == ["First", "Second"]
    assert fetch({"kind": "web", "address": f"{web.address}/book", "table": "Second"}, str(tmp_path / "a"))["row_count"] == 2

    menu = "<table><tr><th>x</th><th>y</th></tr><tr><td>1</td><td>2</td></tr></table>"
    web.pages["/page"] = (200, {}, f"<html><title>Cities - Site</title>{menu}{CITIES.to_html(index=False)}</html>".encode())
    source = {"kind": "web", "address": f"{web.address}/page"}
    assert look(source)["name"] == "Cities" and [t["row_count"] for t in look(source)["tables"]] == [1, 2]
    report = fetch({**source, "table": 2}, str(tmp_path / "b"))
    assert report["columns"] == ["city", "plz", "people"] and fetch(source, str(tmp_path / "c"))["row_count"] == 2      # the biggest one
    # The page changes, and the table is in another place now.
    web.pages["/page"] = (200, {}, f"{menu}{menu}{CITIES.to_html(index=False)}".encode())
    assert fetch({**source, "table": 2, "columns": report["columns"]}, str(tmp_path / "b"))["row_count"] == 2
    web.pages["/page"] = (200, {}, f"{menu}{menu}".encode())
    with pytest.raises(ValueError, match="isn't there any more"):
        fetch({**source, "table": 2, "columns": report["columns"]}, str(tmp_path / "b"))


@pytest.mark.parametrize(("page", "words"), [
    ((403, {}, b"no"), "without signing in"), ((404, {}, b"no"), "nothing at this address"), ((500, {}, b"no"), "answered with an error"), ((200, {}, b""), "0 bytes"),
    ((200, {}, b"%PDF-1.7 ..."), "This PDF is damaged"), ((200, {}, b"<html><p>hello</p></html>"), "web page without a table"), ((200, {}, b"\x89PNG\0\0\0"), "isn't a kind of file"),
    ((200, {}, as_zip(a__txt="x")), "no data file in this ZIP"), ((200, {}, b'{"just": "a value"}'), "no list of records"),
])
def test_what_goes_wrong_with_an_address(web, page, words):
    web.pages["/x"] = page
    with pytest.raises(ValueError, match=words):
        look({"kind": "web", "address": f"{web.address}/x"})
    with pytest.raises(ValueError, match="can't be reached"):
        look({"kind": "web", "address": "http://127.0.0.1:9/x"})


def test_an_archive_with_an_endless_file(web, monkeypatch):
    monkeypatch.setattr(sources, "MAX_DOWNLOAD", 5_000)
    for name, content in (("/a.gz", gzip.compress(b"a,b\n" * 5_000)), ("/a.zip", as_zip(a__csv="a,b\n" * 5_000)), ("/a.csv", b"a,b\n" * 5_000)):
        web.pages[name] = (200, {}, content)
        with pytest.raises(ValueError, match="too big|too much"):
            look({"kind": "web", "address": web.address + name})


def test_a_folder_becomes_one_table(tmp_path):
    folder = tmp_path / "exports"
    folder.mkdir()
    CITIES.head(1).to_csv(folder / "2025-01.csv", index=False)
    CITIES.tail(1).assign(mayor="X").to_excel(folder / "2025-02.xlsx", index=False)
    (folder / "notes.txt").write_text("not data")
    source = {"kind": "folder", "path": f'"{folder}"'}
    assert look(source)["files"] == ["2025-01.csv", "2025-02.xlsx"] and look(source)["name"] == "exports"
    report = fetch(source, str(tmp_path / "all"))
    df = pd.read_csv(report["path"], dtype={"plz": str})
    assert df["plz"].tolist() == ["01067", "50667"] and df["source_file"].tolist() == ["2025-01.csv", "2025-02.xlsx"] and report["columns_not_in_every_file"] == {"mayor": 1}
    assert fetch({**source, "files": "*.CSV"}, str(tmp_path / "all"))["row_count"] == 1
    for wrong, words in (({"path": str(tmp_path / "x")}, "no folder"), ({"path": str(folder), "files": "*.json"}, "fits '\\*.json'")):
        with pytest.raises(ValueError, match=words):
            look({"kind": "folder", **wrong})
    (folder / "broken.xlsx").write_bytes(b"x")
    with pytest.raises(ValueError, match="'broken.xlsx' can't be read"):
        fetch(source, str(tmp_path / "all"))


# ---------------------------------------------------------------- databases


@pytest.mark.parametrize("sql", [
    "select * from a", "  SELECT 1;  ", "with x as (select 1) select * from x", "-- a ; note\nselect 'a;b' as x", "/* ; */ (select 1) union (select 2)", "show tables", 'select ";" from "a;b"',
])
def test_questions_are_let_through(sql):
    assert only_reading(sql).rstrip().endswith(";") is False


@pytest.mark.parametrize("sql", ["", "delete from a", "drop table a", "select 1; delete from a", "update a set b = 1", "exec x", "-- select\ninsert into a values (1)", "select 1; -- x\n drop table a", "call x()", "truncate a"])
def test_everything_else_is_refused(sql):
    with pytest.raises(ValueError, match="Only questions|one query"):
        only_reading(sql)


def test_names_can_not_break_out_of_a_query():
    evil = 'a"; drop table x --'
    assert table_query("postgresql", "shop", evil, 10) == 'select * from "shop"."a""; drop table x --" limit 11'
    assert table_query("mysql", "", "a`b", 10) == "select * from `a``b` limit 11"
    assert table_query("sqlserver", "dbo", "a]b", 10) == "select top (11) * from [dbo].[a]]b]"
    assert table_query("snowflake", "DB.PUBLIC", "ORDERS", 10) == 'select * from "DB"."PUBLIC"."ORDERS" limit 11'


def stand_in(seen):
    """A driver that remembers how it was called, with SQLite behind it."""
    def driver_connect(*text, **options):
        seen.append((text, options))
        if "wrong" in str((text, options)):
            raise RuntimeError("password authentication failed for user")
        opened = sqlite3.connect(":memory:")
        opened.executescript("""
            attach ':memory:' as INFORMATION_SCHEMA; create table INFORMATION_SCHEMA.TABLES (TABLE_SCHEMA, TABLE_NAME, TABLE_TYPE);
            insert into INFORMATION_SCHEMA.TABLES values ('shop', 'orders', 'BASE TABLE'), ('shop', 'big', 'VIEW'), ('sys', 'x', 'VIEW');
            attach ':memory:' as shop; create table shop.orders (id, code, amount); insert into shop.orders values (1, '007', 1.5), (2, null, 2), (3, 'a,b', 3)""")
        cursor = opened.cursor

        class Opened:
            read_only = False

            def cursor(self, name=None):
                seen.append(name)
                return cursor()

            def rollback(self):
                seen.append("rolled back")

            def close(self):
                seen.append("closed")
                opened.close()

        return Opened()

    return types.SimpleNamespace(connect=driver_connect, cursors=types.SimpleNamespace(SSCursor="SSCursor"))


@pytest.mark.parametrize(("engine", "package", "expected"), [
    ("postgresql", "psycopg", {"host": "db", "port": 5432, "dbname": "shop", "user": "me", "password": "se;cret"}),
    ("mysql", "pymysql", {"host": "db", "port": 3306, "database": "shop", "init_command": "SET SESSION TRANSACTION READ ONLY"}),
])
def test_reading_from_a_database(engine, package, expected, tmp_path, monkeypatch):
    seen = []
    monkeypatch.setitem(sys.modules, package, stand_in(seen))
    connection = {"engine": engine, "host": "db", "database": "shop", "user": "me"}
    assert look({"kind": "database"}, connection, "se;cret")["tables"] == [{"schema": "shop", "name": "big", "is_view": True}, {"schema": "shop", "name": "orders", "is_view": False}]
    assert expected.items() <= seen[0][1].items()
    source = {"kind": "database", "schema": "shop", "table": "orders"}
    report = fetch(source, str(tmp_path / "orders"), connection, "se;cret")
    assert report == {"path": str(tmp_path / "orders.csv"), "row_count": 3, "column_count": 3}
    assert (tmp_path / "orders.csv").read_text(encoding="utf-8") == 'id,code,amount\n1,007,1.5\n2,,2\n3,"a,b",3\n'
    assert fetch({**source, "limit": 2}, str(tmp_path / "few"), connection, "")["limited_to"] == 2
    assert "limited_to" not in fetch({**source, "limit": 3}, str(tmp_path / "all"), connection, "")
    assert fetch({"kind": "database", "query": "select code, code, sum(amount) from shop.orders"}, str(tmp_path / "q"), connection, "")["column_count"] == 3
    assert (tmp_path / "q.csv").read_text().startswith("code,code.1,sum(amount)")
    for query, words in (("select * from nothing", "couldn't answer this"), ("delete from shop.orders", "Only questions")):
        with pytest.raises(ValueError, match=words):
            fetch({"kind": "database", "query": query}, str(tmp_path / "q"), connection, "")
    with pytest.raises(ValueError, match="doesn't accept this user and password"):
        look({"kind": "database"}, connection, "wrong")


def test_a_connection_that_is_kept(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setitem(sys.modules, "psycopg", stand_in(seen))
    monkeypatch.setattr(sources, "KEPT", {})
    connection, source = {"engine": "postgresql", "host": "db", "database": "shop", "name": "shop"}, {"kind": "database", "schema": "shop", "table": "orders"}
    signed_in = lambda: sum(isinstance(s, tuple) for s in seen)  # noqa: E731
    look({"kind": "database"}, connection, "x")
    seen_table = look(source, {**connection, "name": "renamed"}, "x")["tables"][0]
    assert seen_table["columns"] == ["id", "code", "amount"] and seen_table["kinds"] == ["number", "text", "number"]
    assert signed_in() == 1 and seen.count("rolled back") == 3 and "closed" not in seen  # once more, because it knows no sizes
    next(iter(sources.KEPT.values())).close()                                                     # the server has hung up in the meantime
    assert len(look(source, connection, "x")["tables"][0]["rows"]) == 3 and signed_in() == 2
    with pytest.raises(ValueError, match="couldn't answer"):
        look({**source, "table": "nothing"}, connection, "x")
    assert sources.KEPT == {}


def test_how_the_other_databases_are_opened(monkeypatch):
    seen = []
    for package in ("mssql_python", "pyodbc"):
        monkeypatch.setitem(sys.modules, package, stand_in(seen))
    monkeypatch.setitem(sys.modules, "snowflake", types.ModuleType("snowflake"))
    monkeypatch.setitem(sys.modules, "snowflake.connector", stand_in(seen))
    connect({"engine": "sqlserver", "host": "db", "database": "sh;op", "user": "me", "trust": True}, "p}w;x")
    connect({"engine": "sqlserver", "host": "PC\\SQLEXPRESS", "sign_in": "windows"}, None)
    connect({"engine": "snowflake", "host": "https://myorg-acc.snowflakecomputing.com/x", "user": "me", "warehouse": "WH", "sign_in": "browser"}, None)
    connect({"engine": "snowflake", "host": "https://app.snowflake.com/myorg/acc/#/homepage", "user": "me"}, "token")
    connect({"engine": "odbc", "host": "DSN=Old;"}, "x")
    assert seen[0][0][0] == "Server={db,1433};Database={sh;op};UID={me};PWD={p}}w;x};Encrypt=yes;TrustServerCertificate=yes;ApplicationIntent=ReadOnly"
    assert seen[1][0][0].startswith("Server={PC\\SQLEXPRESS};Database={master};Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=no")
    assert seen[2][1] == {"account": "myorg-acc", "user": "me", "application": "PandexAI", "login_timeout": 120, "warehouse": "WH", "authenticator": "externalbrowser"}
    assert seen[3][1]["account"] == "myorg-acc" and seen[3][1]["password"] == "token" and "authenticator" not in seen[3][1]
    assert seen[4] == (("DSN=Old;PWD={x}",), {"readonly": True, "timeout": 15})
    assert "no Snowflake account 'x'" in sources._refused("snowflake", {"host": "x"}, "250001 (08001): Failed to login: Snowflake responded with error status: 404 Not Found")
    with pytest.raises(ValueError, match="doesn't know the database 'dbase'"):
        connect({"engine": "dbase"}, None)


def test_the_tables_of_snowflake():
    class Cursor:
        def execute(self, sql):
            self.sql, self.description = sql, [("created_on",), ("name",), ("database_name",), ("schema_name",), ("rows",)]

        def fetchall(self):
            assert self.sql in ('show tables in database "SH""OP"', 'show views in database "SH""OP"')
            return [(0, "ORDERS", "SH", "PUBLIC", 5_000_000), (0, "X", "SH", "INFORMATION_SCHEMA", 1)] if "tables" in self.sql else [(0, "BIG", "SH", "PUBLIC", None)]

    opened = types.SimpleNamespace(cursor=Cursor)
    assert list_tables(opened, "snowflake", {"database": 'SH"OP'}) == [{"schema": "SH.PUBLIC", "name": "BIG", "is_view": True}, {"schema": "SH.PUBLIC", "name": "ORDERS", "is_view": False, "size": 5_000_000}]


def test_the_kinds_of_columns():
    day, now = datetime.date(2025, 3, 1), datetime.datetime(2025, 3, 1, 8)
    assert [sources._kind(v) for v in ([1, None, decimal.Decimal(2)], [day, now], [None, None], ["1"], [True], [day, "x"], [])] == ["number", "date", "text", "text", "text", "text", "text"]


def test_values_are_written_so_that_they_can_be_read_again():
    assert [plain(v) for v in (None, True, 5, 1.5, "007", decimal.Decimal("12.500"), b"\0\1", ["a"], {"x": 1}, datetime.date(2025, 3, 1), datetime.datetime(2025, 3, 1), datetime.datetime(2025, 3, 1, 8, 30, tzinfo=datetime.timezone.utc))] == [
        "", True, 5, 1.5, "007", "12.500", "(2 bytes)", '["a"]', '{"x": 1}', datetime.date(2025, 3, 1), "2025-03-01", "2025-03-01 08:30:00"]


def test_from_the_command_line(web, python_exe, tmp_path):
    web.pages["/cities.csv"] = (200, {}, CITIES.to_csv(index=False).encode())

    def run(*options):
        proc = subprocess.run([python_exe, str(SCRIPTS_DIR / "fetch.py"), *options], cwd=tmp_path, capture_output=True, text=True)
        return proc.returncode, json.loads(proc.stdout)

    address = f"{web.address}/cities.csv"
    assert run(address, "--look")[1]["tables"][0]["columns"] == ["city", "plz", "people"] and list(tmp_path.iterdir()) == []
    assert run(address)[1] == {"source": address, "fetched_file": "cities.csv", "kind": "csv", "row_count": 2, "column_count": 3}
    code, report = run(address)
    assert code == 1 and "already is a file called 'cities.csv'" in report["error"]
    assert run(address, "--replace")[0] == 0 and run(address, "--as", "My: cities")[1]["fetched_file"] == "My cities.csv"
    assert "no connection called 'shop'" in run("--connection", "shop", "--look")[1]["error"]
    for wrong in ([], [address, "b"], ["--connection", "x"]):
        assert run(*wrong)[0] == 1
