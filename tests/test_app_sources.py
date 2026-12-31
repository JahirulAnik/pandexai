"""Files in the app that come from somewhere else: that they are fetched again without losing what a
person did, and that nobody gets to see a password."""
import json
import os
import sys
import threading
import time

import app_server
import app_sources
import pandas as pd
import pytest
import storage
from app_sources import Connections, Sources, _rows_of
from app_workspace import Problem, Workspace
from conftest import SCRIPTS_DIR
from test_app import Client
from test_sources import CITIES, as_excel, web  # noqa: F401

SECRET = "correct horse battery"


@pytest.fixture
def sources(tmp_path, tmp_path_factory):
    (tmp_path / "work").mkdir()
    found = Sources(Workspace(tmp_path / "work"), tmp_path_factory.mktemp("home"))
    yield found
    found.workspace.rest(everything=True)


def csv(df):
    return df.to_csv(index=False).encode()


def test_a_file_from_the_web_and_everything_made_from_it_stays_fresh(sources, web, tmp_path):  # noqa: F811
    web.pages["/sales.csv"] = (200, {}, csv(pd.DataFrame({"region": ["North", "South"] * 5, "amount": range(10)})))
    source = {"kind": "web", "address": f"{web.address}/sales.csv", "something": "else"}
    assert sources.look({"source": source})["name"] == "sales"
    assert sources.add({"source": source, "name": "Sales: north/south", "every": 60}) == {"id": "Sales north south.csv", "limited_to": None}
    assert sources.add({"source": source, "name": "sales north south"})["id"] == "sales north south 2.csv"
    [first, _second] = sources.public().values()
    assert (first["from"], first["kind"], first["every"], first["problem"]) == ("127.0.0.1", "web", 60, None) and first["fetched"] > time.time() - 60

    workspace, file = sources.workspace, "Sales north south.csv"
    workspace.run("clean", [file])
    made = workspace.make_dashboard("Sales north south_cleaned_results/cleaned.xlsx", "Sales")
    assert made["rows"] == 10
    web.pages["/sales.csv"] = (200, {}, csv(pd.DataFrame({"region": ["East"] * 12, "amount": range(12)})))
    assert sources.refresh(file) == {"id": file, "undo": None, "row_count": 12}
    assert workspace.refresh_dashboard(made["id"])["rows"] == 12 and "East" in workspace.page(made["id"]).decode()


def test_when_fetching_again_fails_the_old_numbers_stay(sources, web):  # noqa: F811
    web.pages["/a.csv"] = (200, {}, csv(CITIES))
    file = sources.add({"source": {"kind": "web", "address": f"{web.address}/a.csv"}, "name": "a"})["id"]
    path = os.path.join(sources.workspace.folder, file)
    before = open(path, "rb").read()
    web.pages["/a.csv"] = (500, {}, b"")
    with pytest.raises(Problem, match="answered with an error"):
        sources.refresh(file)
    assert open(path, "rb").read() == before and "answered with an error" in sources.public()[file]["problem"]
    web.pages["/a.csv"] = (200, {}, as_excel(A=CITIES))
    with pytest.raises(Problem, match="different kind of file"):
        sources.refresh(file)
    web.pages["/a.csv"] = (200, {}, csv(CITIES))
    assert sources.refresh(file)["row_count"] == 2 and sources.public()[file]["problem"] is None
    assert not os.listdir(os.path.join(sources.workspace.store, "incoming"))

    # Somebody has corrected a number by hand. Fetching again must not swallow that.
    with open(path, "a", encoding="utf-8") as f:
        f.write("Oslo,0150,700000\n")
    undo = sources.refresh(file)["undo"]
    assert b"Oslo" not in open(path, "rb").read()
    sources.workspace.undo(undo)
    assert b"Oslo" in open(path, "rb").read()


def test_a_chosen_sheet(sources, web):  # noqa: F811
    web.pages["/book"] = (200, {}, as_excel(First=CITIES.head(1), Second=CITIES))
    added = sources.add({"source": {"kind": "web", "address": f"{web.address}/book", "table": "Second"}, "name": "book"})
    assert added["id"] == "book.xlsx::Second" and sources.workspace.preview(added["id"])["row_count"] == 2
    assert sources.refresh("book.xlsx::Second")["row_count"] == 2


def test_fetching_by_itself(sources, web, monkeypatch):  # noqa: F811
    web.pages["/a.csv"] = (200, {}, csv(CITIES))
    file = sources.add({"source": {"kind": "web", "address": f"{web.address}/a.csv"}, "name": "a", "every": 15})["id"]
    fetched, now = [], time.time()
    monkeypatch.setattr(Sources, "refresh", lambda self, name: fetched.append(name))
    for minutes, count in ((5, 0), (16, 1)):
        monkeypatch.setattr(app_sources.time, "time", lambda: now + minutes * 60)
        sources.refresh_what_is_due()
        assert len(fetched) == count == sources.stamp
    assert sources.set_every(file, 0)[file]["every"] == 0 and sources.set_every(file, 7)[file]["every"] == 0
    sources.refresh_what_is_due()
    assert len(fetched) == 1
    assert sources.forget(file) == {} and os.path.exists(os.path.join(sources.workspace.folder, file))
    monkeypatch.undo()
    with pytest.raises(Problem, match="doesn't come from a source"):
        sources.refresh(file)


@pytest.mark.parametrize(("text", "rows"), [
    ("a\tb\r\n1\t2\r\n", [["a", "b"], ["1", "2"]]), ("a;b\n1,5;2\n", [["a", "b"], ["1,5", "2"]]), ('a,b\n"x, y",\n', [["a", "b"], ["x, y", None]]),
    ("| a | b |\n|---|:-:|\n| 1 | 2 |\n", [["a", "b"], ["1", "2"]]), (" \n ", []), ("just a word", [["just a word"]]),
])
def test_what_people_paste(text, rows):
    assert _rows_of(text) == rows


def test_a_pasted_table(sources):
    text = CITIES.to_csv(index=False, sep="\t")
    seen = sources.paste({"text": text})
    assert seen["columns"] == ["city", "plz", "people"] and seen["row_count"] == 2 and seen["rows"][0] == ["Dresden", "01067", 570000]
    assert [sources.paste({"text": text, "keep": True, "name": "Cities"})["id"] for _ in range(2)] == ["Cities.csv", "Cities 2.csv"]
    assert pd.read_csv(os.path.join(sources.workspace.folder, "Cities.csv"), dtype={"plz": str}).to_dict("list") == CITIES.to_dict("list")
    assert sources.paste({"html": CITIES.to_html(index=False), "text": "Dresden 01067"})["columns"] == ["city", "plz", "people"]
    assert sources.paste({"text": "1\t2\n3\t4", "header": False})["columns"] == ["Column 1", "Column 2"]
    with pytest.raises(Problem, match="no table"):
        sources.paste({"text": "  "})
    assert sources.public() == {}


# ---------------------------------------------------------------- databases


@pytest.fixture
def database(sources, monkeypatch):
    """The databases of these tests are asked in this process, with a stand-in for the driver."""
    import sources as places
    from app_helper import JOBS
    from test_sources import stand_in

    seen = []
    monkeypatch.setitem(sys.modules, "psycopg", stand_in(seen))

    def ask(self, name, job, run_id=None):
        assert SECRET not in name
        try:
            return JOBS[job["do"]](job)
        except ValueError as e:
            raise Problem(str(e)) from e

    monkeypatch.setattr(Workspace, "ask", ask)
    assert places.ENGINES.keys() == {k for k, v in app_sources.ENGINES.items() if not v.get("program")}
    return seen


FORM = {"engine": "postgresql", "host": " db.example.com ", "database": "shop", "user": "me", "secret": SECRET, "port": ""}


def test_a_database_is_connected_once(sources, database):
    connected = sources.connect(FORM)
    assert [t["name"] for t in connected["tables"]] == ["big", "orders"] and connected["connections"] == [
        {"id": connected["id"], "engine": "postgresql", "host": "db.example.com", "database": "shop", "user": "me", "name": "shop"}]
    assert database[0][1]["password"] == SECRET and database[0][1]["host"] == "db.example.com"
    with open(sources.connections.drawer.file, encoding="utf-8") as f:
        assert SECRET not in f.read()

    source = {"kind": "database", "connection": connected["id"], "schema": "shop", "table": "orders"}
    assert sources.look({"source": source})["tables"] == [{"name": "orders", "columns": ["id", "code", "amount"], "kinds": ["number", "text", "number"], "rows": [[1, "007", 1.5], [2, None, 2], [3, "a,b", 3]]}]
    file = sources.add({"source": source, "name": "orders"})["id"]
    assert sources.refresh(file)["row_count"] == 3 and sources.public()[file]["from"] == "orders in shop"
    query = sources.add({"source": {"kind": "database", "connection": connected["id"], "query": "select sum(amount) as total from shop.orders", "limit": 5}, "name": "total"})["id"]
    assert sources.public()[query]["from"] == "a query on shop" and "select sum" in sources.public()[query]["query"]
    assert SECRET not in json.dumps([sources.public(), sources.connections.public()]) + open(sources.file, encoding="utf-8").read()

    assert sources.connect({**FORM, "secret": SECRET + "2"})["id"] == connected["id"]            # the same one with a new password
    assert [c["name"] for c in sources.connect({**FORM, "host": "other"})["connections"]] == ["shop", "shop 2"]
    sources.connections.remove(connected["id"])
    with pytest.raises(Problem, match="doesn't exist any more"):
        sources.refresh(file)
    assert "isn't connected any more" in sources.public()[file]["from"]


@pytest.mark.parametrize(("change", "words"), [
    ({"engine": "dbase"}, "kind of database"), ({"host": " "}, "name or address of the server"), ({"database": ""}, "name of the database"), ({"port": "x"}, "port is a number"),
    ({"secret": "wrong"}, "doesn't accept this user"), ({"engine": "snowflake", "host": ""}, "name of your account"),
])
def test_a_connection_that_does_not_work_is_not_kept(sources, database, change, words):
    with pytest.raises(Problem, match=words):
        sources.connect({**FORM, **change})
    assert sources.connections.public() == []


@pytest.mark.parametrize("way", ["execute", "ask"])
def test_missing_packages_are_installed_by_themselves(sources, monkeypatch, way):
    installed, given = [], ("fetch", [], [], "x") if way == "execute" else ("sources", {"do": "look"})
    monkeypatch.setattr(Workspace, f"_{way}", lambda self, *_given: {"done": True} if installed else {"error": "This needs one more package.", "needs": "duckdb"})
    monkeypatch.setattr("extras.install", installed.append)
    assert getattr(sources.workspace, way)(*given) == {"done": True} and installed == ["duckdb"]

    def fails(module):
        raise ValueError("No internet")

    installed.clear()
    monkeypatch.setattr("extras.install", fails)
    with pytest.raises(Problem, match="No internet"):
        getattr(sources.workspace, way)(*given)


def test_a_helper_stays_until_nobody_needs_it(sources, web, monkeypatch):  # noqa: F811
    web.pages["/a.csv"] = (200, {}, csv(CITIES))
    source, workspace = {"kind": "web", "address": f"{web.address}/a.csv"}, sources.workspace
    assert sources.look({"source": source})["tables"][0]["rows"] == [["Dresden", "01067", 570000], ["Köln", "50667", 1080000]]
    process = workspace.helpers["sources"].process
    with pytest.raises(Problem, match="can't be reached"):
        sources.look({"source": {"kind": "web", "address": "http://127.0.0.1:9/x"}})
    workspace.rest()
    sources.look({"source": source})
    assert workspace.helpers["sources"].process is process and process.poll() is None
    monkeypatch.setattr("app_helper.IDLE_SECONDS", -1)
    workspace.rest()
    assert process.poll() is not None
    assert sources.look({"source": source})["kind"] == "csv" and workspace.helpers["sources"].process is not process    # it comes back

    workspace.stop("now")                                                                       # Stop was pressed before it began
    with pytest.raises(Problem, match="Stopped"):
        sources.look({"source": source, "run": "now"})
    assert sources.look({"source": source})["kind"] == "csv"
    workspace.rest(everything=True)
    assert workspace.helpers["sources"].process is None


def test_through_the_apps_server(web, tmp_path, tmp_path_factory, monkeypatch):  # noqa: F811
    monkeypatch.setattr(storage, "HOME", str(tmp_path_factory.mktemp("home")))
    web.pages["/a.csv"] = (200, {}, csv(CITIES))
    app = app_server.App(tmp_path)
    threading.Thread(target=app.server.serve_forever, daemon=True).start()
    client = Client(app)
    try:
        for path in ("source/look", "source/add", "source/refresh", "source/paste", "source/folder", "connection", "connection/remove"):
            assert client("POST", f"/api/{path}", {}, {"Cookie": client.usual["Cookie"]})[0] == 403
        source = {"kind": "web", "address": f"{web.address}/a.csv"}
        assert client("POST", "/api/source/look", {"source": source})[1]["kind"] == "csv"
        assert client("POST", "/api/source/look", {"source": {"kind": "web", "address": "file:///etc/passwd"}})[0] == 400
        assert client("POST", "/api/source/look", {"source": {"kind": "secret"}})[1]["error"] == "Choose where the data is."
        assert client("POST", "/api/source/add", {"source": source, "name": "a", "every": 60})[1]["id"] == "a.csv"
        state = client("GET", "/api/state")[1]
        assert state["sources"]["a.csv"]["every"] == 60 and state["connections"] == [] and "snowflake" in state["engines"]
        assert client("POST", "/api/ping", {})[1] == {"stamp": 0}
        assert client("POST", "/api/source/refresh", {"file": "a.csv"})[1]["row_count"] == 2
        assert Connections().public() == []
    finally:
        app.server.shutdown()
        app.server.server_close()
        app.workspace.rest(everything=True)


def test_the_window_for_choosing_a_folder(monkeypatch):
    real = app_sources.subprocess.run
    monkeypatch.setattr(app_sources.subprocess, "run", lambda line, **given: real([line[0], "-c", f"print({str(SCRIPTS_DIR)!r})"], **given))
    assert app_sources.choose_folder() == {"path": str(SCRIPTS_DIR), "works": True}
    monkeypatch.setattr(app_sources.subprocess, "run", lambda line, **given: real([line[0], "-c", "import nothing_like_this"], **given))
    assert app_sources.choose_folder() == {"path": None, "works": False}
