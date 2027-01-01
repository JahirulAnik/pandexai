"""The app: its files and dashboards, and above all who can reach what. The commands behind the
buttons are the ones the other tests cover, so here a few runs on real data are enough."""
import http.client
import json
import os
import re
import shutil
import subprocess
import threading
import time
from io import BytesIO
from urllib.parse import quote, urlencode

import app_server
import app_workspace
import pandas as pd
import pytest
import startup
from app_workspace import Problem, Workspace, command_line, safe_name
from conftest import REAL_DATA_DIR, SCRIPTS_DIR


def copy_data(folder, *names):
    for name in names:
        shutil.copy(REAL_DATA_DIR / f"{name}.csv", folder)


@pytest.fixture
def workspace(tmp_path):
    return Workspace(tmp_path)


class Client:
    """Talks to a running app the way its page does, unless told otherwise."""

    def __init__(self, app):
        self.app = app
        self.usual = {"Cookie": f"{app.cookie_name}={app.key}", "X-Pandexai": "app"}

    def __call__(self, method, path, body=None, headers=None, port=None):
        connection = http.client.HTTPConnection("127.0.0.1", port or self.app.port, timeout=60)
        data = json.dumps(body) if isinstance(body, dict) else body
        connection.request(method, path, data, self.usual if headers is None else headers)
        answer = connection.getresponse()
        content = answer.read()
        connection.close()
        if answer.getheader("Content-Type") == "application/json":
            content = json.loads(content)
        return answer.status, content, answer


@pytest.fixture
def client(tmp_path):
    app = app_server.App(tmp_path)
    app.team.host, app.team.port = "127.0.0.1", 0  # tests stay on this computer
    thread = threading.Thread(target=app.server.serve_forever, daemon=True)
    thread.start()
    yield Client(app)
    app.team.stop()
    app.server.shutdown()
    app.server.server_close()


# ---------------------------------------------------------------- files


def test_the_list_holds_data_files_and_what_was_made_from_them(workspace, tmp_path):
    copy_data(tmp_path, "titanic")
    (tmp_path / "notes.txt").write_text("not data")
    (tmp_path / "package.json").write_text("{}")
    for made in ("titanic_cleaned_results/cleaned.xlsx", "titanic_cleaned_results/duplicates.xlsx",
                 "titanic_gathered_results/gathered.xlsx", "titanic_gathered_results/gathered_cleaned_results/cleaned.xlsx"):
        (tmp_path / made).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / made).write_bytes(b"x")
    assert [(f["id"], f["name"], f["steps"]) for f in workspace.files()] == [
        ("titanic.csv", "titanic.csv", []),
        ("titanic_cleaned_results/cleaned.xlsx", "titanic", ["cleaned"]),
        ("titanic_gathered_results/gathered.xlsx", "titanic", ["gathered"]),
        ("titanic_gathered_results/gathered_cleaned_results/cleaned.xlsx", "titanic", ["gathered", "cleaned"]),
    ]


def test_preview_shows_what_is_in_a_file(workspace, tmp_path):
    copy_data(tmp_path, "titanic")
    raw = pd.read_csv(REAL_DATA_DIR / "titanic.csv")
    preview = workspace.preview("titanic.csv")
    assert (preview["row_count"], preview["column_count"], len(preview["rows"])) == (len(raw), 12, 60)
    assert {c["name"]: c["missing"] for c in preview["columns"]} == raw.isna().sum().to_dict()
    kinds = {c["name"]: c["kind"] for c in preview["columns"]}
    assert (kinds["PassengerId"], kinds["Age"], kinds["Name"]) == ("ID", "number", "text")
    assert preview["rows"][0][3] == raw["Name"][0]
    assert preview["row_numbers"][:2] == [2, 3]

    with pd.ExcelWriter(tmp_path / "book.xlsx") as writer:
        raw.head(3).to_excel(writer, sheet_name="First", index=False)
        raw.head(5).to_excel(writer, sheet_name="Second class", index=False)
    book = workspace.preview("book.xlsx")
    assert (book["sheets"], book["sheet"], book["row_count"]) == (["First", "Second class"], "First", 3)
    assert workspace.preview("book.xlsx::Second class")["row_count"] == 5
    with pytest.raises(Problem, match="isn't in the folder"):
        workspace.preview("../titanic.csv")


@pytest.mark.parametrize(("given", "saved"), [
    ("orders.csv", "orders.csv"), ("C:\\Users\\me\\orders.csv", "orders.csv"), ("../../orders.csv", "orders.csv"),
    ('a<b>:"c|d?*.xlsx', "a_b___c_d__.xlsx"), ("Umsätze März.csv", "Umsätze März.csv"), ("x" * 300 + ".csv", "x" * 120 + ".csv"),
    (".hidden.csv", "hidden.csv"),
])
def test_added_files_get_a_name_every_system_can_store(given, saved):
    assert safe_name(given) == saved


@pytest.mark.parametrize("name", ["setup.exe", "", "orders", ".csv", "NUL.csv", "package.json", "~$book.xlsx"])
def test_other_files_are_refused(name):
    with pytest.raises(Problem):
        safe_name(name)


def test_adding_a_file_again(workspace, tmp_path):
    def add(content, choice="ask"):
        return workspace.add("a.csv", BytesIO(content), len(content), choice)

    assert add(b"x\n1\n") == {"id": "a.csv", "undo": None}
    assert add(b"x\n1\n") == {"id": "a.csv"}                              # the same content is no question
    assert add(b"x\n2\n") == {"id": "a.csv", "exists": True}
    assert (tmp_path / "a.csv").read_bytes() == b"x\n1\n"
    assert add(b"x\n2\n", "keep")["id"] == "a (2).csv"
    replaced = add(b"x\n3\n", "replace")
    assert (tmp_path / "a.csv").read_bytes() == b"x\n3\n"
    workspace.undo(replaced["undo"])
    assert (tmp_path / "a.csv").read_bytes() == b"x\n1\n"
    with pytest.raises(Problem, match="can't be undone"):
        workspace.undo(replaced["undo"])
    with pytest.raises(Problem, match="didn't arrive completely"):
        workspace.add("b.csv", BytesIO(b"x\n"), 100)
    assert not (tmp_path / "b.csv").exists() and not list((tmp_path / ".pandex" / "app" / "incoming").iterdir())


def test_a_removed_file_can_come_back(workspace, tmp_path):
    copy_data(tmp_path, "titanic")
    token = workspace.remove("titanic.csv")["undo"]
    assert not (tmp_path / "titanic.csv").exists() and workspace.files() == []
    assert workspace.undo(token) == {"id": "titanic.csv"}
    assert (tmp_path / "titanic.csv").exists()


# ---------------------------------------------------------------- running commands


def test_options_reach_the_scripts_and_nothing_else_does():
    assert command_line("clean", {"fill": [{"column": "Age", "how": "mean"}, {"how": "leave"}], "day_first": True}) == [
        "--fill=Age=mean", "--fill=leave", "--day-first"]
    assert command_line("gather", {"on": ["id=customer_id", " "]}) == ["--on=id=customer_id"]
    assert command_line("validate", {"rules": ["--rules=/etc/passwd", "a >= 0"]}) == ["--rule=--rules=/etc/passwd", "--rule=a >= 0"]
    assert command_line("compare", {"between": ["2024Q1", "2025Q1"]}) == ["--between", "2024Q1", "2025Q1"]
    assert command_line("anomalies", {"period": "month"}) == ["--period=month"]
    assert command_line("analyze", {"anything": "else"}) == []
    with pytest.raises(Problem):
        command_line("compare", {"between": ["--key", "2025"]})


def test_files_with_difficult_names(workspace, tmp_path):
    for name in ("--fill=zero.csv", "Größe & Preis (1).csv"):
        (tmp_path / name).write_text("a,b\n1,2\n1,2\n", encoding="utf-8")
        entry = workspace.run("profile", [name])
        assert entry["report"]["file"] == name and entry["report"]["row_count"] == 2


def write_orders(path, more=""):
    path.write_text("order_id,region,amount\n" + "".join(f"{i},{'North' if i % 2 else 'South'},{i if i > 3 else ''}\n" for i in range(1, 41)) + more)


def test_new_numbers_reach_everything_made_from_them(workspace, tmp_path):
    """orders.csv is cleaned, and the clean file becomes a dashboard. When orders.csv changes,
    opening the dashboard cleans it again with the same options and builds a new page."""
    write_orders(tmp_path / "orders.csv")
    entry = workspace.run("clean", ["orders.csv"], {"fill": [{"column": "amount", "how": "zero"}]})
    assert entry["report"]["cleaned_file"] == "orders_cleaned_results/cleaned.xlsx"
    assert entry["report"]["columns_cleaned"]["amount"]["filled_with"]["strategy"] == "zero"

    made = workspace.make_dashboard("orders_cleaned_results/cleaned.xlsx", "  My\norders ")
    assert (made["title"], made["rows"], made["shared"]) == ("My orders", 40, False)
    page = workspace.page(made["id"]).decode()
    assert "<title>My orders</title>" in page and '"source":"orders"' in page
    assert workspace.refresh_dashboard(made["id"])["built"] == made["built"]    # nothing changed, nothing is built

    write_orders(tmp_path / "orders.csv", "41,West,999\n")
    fresh = workspace.refresh_dashboard(made["id"])
    assert (fresh["rows"], fresh.get("problem")) == (41, None) and "West" in workspace.page(made["id"]).decode()
    assert workspace.preview("orders_cleaned_results/cleaned.xlsx")["row_count"] == 41
    assert len(workspace.reports()) == 2 and workspace.reports()[0]["options"] == entry["options"]


def test_nobody_waits_for_a_run_that_has_nothing_to_do_with_them(workspace, tmp_path, monkeypatch):
    monkeypatch.setattr(Workspace, "_build_page", quick_page)
    write_orders(tmp_path / "orders.csv")
    made = workspace.make_dashboard("orders.csv", "Orders")
    seen = []
    with workspace.lock:                         # as if somebody was cleaning a very big file
        visitor = threading.Thread(target=lambda: seen.append(workspace.refresh_dashboard(made["id"])))
        visitor.start()
        visitor.join(timeout=5)
        assert [info["id"] for info in seen] == [made["id"]]


def test_colleagues_get_a_page_without_the_other_columns(workspace, tmp_path):
    copy_data(tmp_path, "titanic")
    made = workspace.make_dashboard("titanic.csv", "Ship")
    with pytest.raises(FileNotFoundError):
        workspace.page(made["id"], shared=True)
    info = workspace.share_dashboard(made["id"], True)
    left_out = set(info["columns"]) - set(info["shared_columns"])
    page, shared = (workspace.page(made["id"], shared=is_shared).decode() for is_shared in (False, True))
    assert left_out and all(f'"{column}"' in page and f'"{column}"' not in shared for column in left_out)
    assert '"locked":true' in shared and "Braund" not in shared


def quick_page(self, folder, info, line, name, run_id=None):
    """Stands in for building a real page, which takes seconds and is tested elsewhere."""
    info["mark"], info["page"] = self.mark(info["file"]), app_workspace.page_mark()
    with open(os.path.join(folder, name), "w") as f:
        f.write(f"<title>{info['title']}</title>" + ("only what is shown" if "--locked" in line else "Braund, Mr. Owen Harris"))
    return {"title": info["title"], "row_count": 891, "columns_in_the_page": ["Age"], "filters": [], "visuals": [{"visual": "number of rows"}]}


def test_corrections_by_hand_are_never_overwritten(workspace, tmp_path, monkeypatch):
    monkeypatch.setattr(Workspace, "_build_page", quick_page)
    write_orders(tmp_path / "orders.csv")
    workspace.run("clean", ["orders.csv"])
    made = workspace.make_dashboard("orders_cleaned_results/cleaned.xlsx", "Orders")
    clean = tmp_path / "orders_cleaned_results" / "cleaned.xlsx"
    pd.read_excel(clean).assign(amount=5).to_excel(clean, index=False)
    write_orders(tmp_path / "orders.csv", "41,West,1\n")
    assert workspace.refresh_dashboard(made["id"])["built"] > made["built"]     # it shows the corrected numbers
    assert set(pd.read_excel(clean)["amount"]) == {5}

    clean.unlink()
    gone = workspace.refresh_dashboard(made["id"])
    assert "isn't in the folder any more" in gone["problem"] and "Orders" in workspace.page(made["id"]).decode()


def test_changes_in_the_editor_are_kept_and_bad_ones_are_not(workspace, tmp_path):
    copy_data(tmp_path, "titanic")
    workspace.save_settings({"company": "Ship & Co", "color": "#aa3355"})
    made = workspace.make_dashboard("titanic.csv", "Ship")
    assert '"color":"#aa3355"' in workspace.page(made["id"]).decode()
    pixel = "data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw=="
    saved = workspace.save_dashboard(made["id"], "title: Passengers\ncolor: #0a7d5a\n\naverage Age by Pclass\n", pixel)
    page = workspace.page(made["id"]).decode()
    assert saved["title"] == "Passengers" and "#0a7d5a" in page and pixel in page
    with pytest.raises(Problem, match="None of the visuals"):
        workspace.save_dashboard(made["id"], "title: Broken\n\ntotal nothing by nowhere\n")
    assert workspace.refresh_dashboard(made["id"], always=True)["title"] == "Passengers"
    assert pixel in workspace.page(made["id"]).decode()

    token = workspace.remove_dashboard(made["id"])["undo"]
    assert workspace.dashboards() == []
    workspace.undo(token)
    assert [d["title"] for d in workspace.dashboards()] == ["Passengers"]
    for wrong in ("data:text/html;base64,PGI+", "javascript:alert(1)", "data:image/png;base64," + "A" * 800_000):
        with pytest.raises(Problem):
            workspace.save_settings({"logo": wrong})


def test_a_run_can_be_stopped(workspace, tmp_path):
    copy_data(tmp_path, "titanic")
    seen = []

    def stop_soon():
        while "run-1" not in workspace.running:
            time.sleep(0.01)
        seen.append(workspace.stop("run-1"))

    threading.Thread(target=stop_soon).start()
    with pytest.raises(Problem, match="Stopped"):
        workspace.run("clean", ["titanic.csv"], {}, "run-1")
    assert seen == [{"stopped": True}] and workspace.reports() == [] and not workspace.running


def test_rules_are_shared_with_the_command_line(workspace, tmp_path):
    copy_data(tmp_path, "titanic")
    workspace.save_rules(["Age >= 18", " "])
    assert "Age >= 18" in (tmp_path / "pandex-rules.txt").read_text() and workspace.rules() == ["Age >= 18"]
    assert workspace.run("validate", ["titanic.csv"])["report"]["rules_source"] == "pandex-rules.txt"
    workspace.save_rules([])
    assert not (tmp_path / "pandex-rules.txt").exists()


# ---------------------------------------------------------------- who can reach the app


def test_only_the_browser_with_the_key_gets_in(client):
    app = client.app
    status, page, answer = client("GET", f"/?key={app.key}", headers={})
    assert status == 303 and answer.getheader("Location") == "/"
    cookie = answer.getheader("Set-Cookie")
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert client("GET", "/", headers={"Cookie": cookie.split(";")[0]})[0] == 200

    for headers in ({}, {"Cookie": f"{app.cookie_name}=wrong"}, {"Cookie": f"other={app.key}"}):
        assert client("GET", "/", headers=headers)[0] == 403
        assert client("GET", "/api/state", headers=headers)[0] == 403
        assert client("POST", "/api/example", {}, headers)[0] == 403
    assert client("GET", "/?key=wrong", headers={})[0] == 403


def test_other_web_pages_can_not_use_it(client):
    cookie = {"Cookie": client.usual["Cookie"]}
    assert client("POST", "/api/example", {}, cookie)[0] == 403                                       # a form or a link
    assert client("POST", "/api/example", {}, {**client.usual, "Origin": "http://evil.example"})[0] == 403
    assert client("GET", "/api/state", headers={**cookie, "Host": "evil.example"})[0] == 403          # DNS rebinding
    assert client("POST", "/api/example", {}, {**client.usual, "Origin": f"http://127.0.0.1:{client.app.port}"})[0] == 200


def test_the_page_without_a_key_can_ask_for_a_window_with_one(client, monkeypatch):
    opened = []
    monkeypatch.setattr(app_server.webbrowser, "open", opened.append)
    page = client("GET", "/", headers={})[1].decode()
    assert "This page has no key" in page and client.app.key not in page and client("GET", "/closed.js", headers={})[0] == 200
    own = {"X-Pandexai": "app"}
    for headers in ({}, {**own, "Origin": "http://evil.example"}, {**own, "Host": "evil.example"}):
        assert client("POST", "/open", {}, headers)[0] == 403
    assert opened == []
    status, answer, _response = client("POST", "/open", {}, own)
    assert status == 200 and answer == {} and opened == [client.app.address]
    assert client("POST", "/open", {}, own)[0] == 200 and len(opened) == 1  # pressed twice
    assert client("POST", "/open", b"x" * 5000, own)[0] == 400


def test_nothing_outside_the_folder_can_be_read_or_opened(client, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(app_server, "open_on_this_computer", lambda path, folder: opened.append((path, folder)))
    secret = tmp_path.parent / "secret_results"
    secret.mkdir(exist_ok=True)
    (secret / "x.xlsx").write_bytes(b"x")
    copy_data(tmp_path, "titanic")
    (tmp_path / "plain.txt").write_text("x")
    for path in ("/../app_server.py", "/..%2fapp_server.py", "/web/app.js", "/app_server.py", "/example/example_orders.csv", "/%00.js"):
        assert client("GET", path)[0] == 404, path
    for name in ("../secret_results/x.xlsx", str(secret / "x.xlsx"), "plain.txt", ".pandex/app/team.json", "titanic_results/../../secret_results/x.xlsx"):
        assert client("GET", f"/api/preview?file={quote(name)}")[0] == 400, name
        assert client("POST", "/api/open", {"file": name})[0] == 400, name
        assert client("POST", "/api/run", {"command": "profile", "files": [name]})[0] == 400, name
        assert client("POST", "/api/remove", {"file": name})[0] == 400, name
    assert opened == []
    assert client("POST", "/api/open", {"file": "titanic.csv", "folder": True})[0] == 200
    assert opened == [(str(tmp_path / "titanic.csv"), True)]
    assert client("POST", "/api/run", {"command": "app", "files": ["titanic.csv"]})[1]["error"]
    assert client("GET", "/dashboard/..%2f..%2fsettings")[0] == 404
    assert client("POST", "/api/nothing", {})[0] == 400


def test_the_page_and_its_parts(client):
    status, page, answer = client("GET", "/")
    assert status == 200 and "script-src 'self'" in answer.getheader("Content-Security-Policy")
    for part in ("/app.js", "/chat.js", "/report.js", "/app.css", "/chat.css", "/base.css", "/icon.svg"):
        assert part.encode() in page and client("GET", part, headers={})[0] == 200


def test_a_file_goes_through_the_whole_app(client, tmp_path):
    data = (REAL_DATA_DIR / "titanic.csv").read_bytes()
    assert client("PUT", "/api/file?name=ship.csv", data)[1]["id"] == "ship.csv"
    assert (tmp_path / "ship.csv").read_bytes() == data
    assert client("PUT", "/api/file?name=ship.csv", b"a\n1\n")[1] == {"id": "ship.csv", "exists": True}
    assert "something else" in client("PUT", "/api/file?name=ship.exe", b"MZ")[1]["error"]
    status, made, _answer = client("POST", "/api/dashboard", {"file": "ship.csv", "title": "Ship"})
    assert status == 200
    status, page, answer = client("GET", f"/dashboard/{made['id']}")
    assert b"<title>Ship</title>" in page and answer.getheader("Content-Security-Policy").startswith("sandbox")
    assert "allow-same-origin" not in answer.getheader("Content-Security-Policy")
    state = client("GET", "/api/state")[1]
    assert [d["title"] for d in state["dashboards"]] == ["Ship"] and [f["id"] for f in state["files"]] == ["ship.csv"]


def test_the_reason_arrives_when_something_is_refused(client, tmp_path, monkeypatch):
    # The answer comes while a big file is still on its way.
    for size in (2, 5_000_000):
        status, answer, _answer = client("PUT", "/api/file?name=scan.exe", bytes(size))
        assert status == 400 and "something else" in answer["error"]
        assert client("PUT", "/api/file?name=scan.csv", bytes(size), {"X-Pandexai": "app"})[0] == 403
    monkeypatch.setattr(app_server, "MAX_MESSAGE", 1000)
    status, answer, _answer = client("POST", "/api/source/paste", {"text": "a" * 5_000_000})
    assert status == 400 and "too big" in answer["error"]
    assert client("GET", "/api/state")[1]["files"] == [] and not list(tmp_path.glob("scan*"))


def test_it_closes_by_itself_when_nobody_uses_it(tmp_path, monkeypatch):
    monkeypatch.setattr(app_server, "IDLE_TICKS", 3)
    monkeypatch.setattr(app_server.time, "sleep", lambda seconds: None)
    app = app_server.App(tmp_path)
    thread = threading.Thread(target=app.serve, daemon=True)
    thread.start()
    thread.join(timeout=20)
    assert not thread.is_alive()


# ---------------------------------------------------------------- colleagues


@pytest.fixture
def shared(client, tmp_path, monkeypatch):
    monkeypatch.setattr(Workspace, "_build_page", quick_page)
    copy_data(tmp_path, "titanic")
    ids = [client("POST", "/api/dashboard", {"file": "titanic.csv", "title": title})[1]["id"] for title in ("Open", "Private")]
    assert "password first" in client("POST", "/api/team", {"on": True})[1]["error"]
    assert "8 characters" in client("POST", "/api/team", {"on": True, "password": "short"})[1]["error"]
    status = client("POST", "/api/team", {"on": True, "password": "correct horse"})[1]
    assert status["on"] and status["links"]
    client("POST", "/api/dashboard/share", {"id": ids[0], "shared": True})

    def visit(method, path, body=None, cookie=None):
        return client(method, path, urlencode(body) if body else None, {"Cookie": cookie} if cookie else {}, client.app.team.port)

    def sign_in(password="correct horse", to="/"):
        status, page, answer = visit("POST", "/sign-in", {"password": password, "to": to})
        return status, page, (answer.getheader("Set-Cookie") or "").split(";")[0], answer.getheader("Location")

    return client, ids, visit, sign_in


def test_colleagues_see_the_shared_dashboards_and_nothing_else(shared):
    client, (open_id, private_id), visit, sign_in = shared
    for path in ("/", "/list", f"/{open_id}", f"/{open_id}/page"):
        page = visit("GET", path)[1]
        assert b"password" in page and b"Open</title>" not in page and b"shown" not in page
    status, _page, cookie, place = sign_in(to=f"/{open_id}")
    assert (status, place) == (303, f"/{open_id}")
    assert sign_in(to="//evil.example")[3] == "/"

    listed = visit("GET", "/list", cookie=cookie)[1]
    assert [d["title"] for d in listed["dashboards"]] == ["Open"]
    status, page, answer = visit("GET", f"/{open_id}/page", cookie=cookie)
    assert status == 200 and answer.getheader("Content-Security-Policy").startswith("sandbox")
    assert page == b"<title>Open</title>only what is shown"
    assert visit("GET", f"/{private_id}/page", cookie=cookie)[0] == 404
    for path in ("/api/state", "/api/reports", f"/dashboard/{open_id}", "/app.js", "/titanic.csv", "/../titanic.csv"):
        assert visit("GET", path, cookie=cookie)[0] == 404, path
    # The team's cookie is worth nothing in the app itself.
    assert client("GET", "/api/state", headers={"Cookie": cookie})[0] == 403


def test_a_new_password_signs_everybody_out(shared):
    client, (open_id, _private), visit, sign_in = shared
    cookie = sign_in()[2]
    assert visit("GET", f"/{open_id}/page", cookie=cookie)[0] == 200
    client("POST", "/api/team", {"password": "another horse"})
    assert b"password" in visit("GET", "/", cookie=cookie)[1]
    assert sign_in()[0] == 401 and sign_in("another horse")[0] == 303
    forged = cookie.replace(cookie.split("=")[1].split(".")[0], str(int(time.time()) + 10**6))
    assert b"password" in visit("GET", "/", cookie=forged)[1]
    with open(client.app.team.file, encoding="utf-8") as f:
        assert "another horse" not in f.read()


def test_guessing_the_password_gets_slow(shared):
    client, _ids, _visit, sign_in = shared
    answers = [sign_in(f"guess {i}")[1] for i in range(6)]
    assert b"Too many wrong passwords" not in answers[4] and b"Too many wrong passwords" in answers[5]
    assert sign_in()[0] == 401                       # even the right one has to wait now
    client.app.team.tries.clear()
    assert sign_in()[0] == 303


def test_sharing_ends_when_it_is_turned_off_and_survives_a_restart(shared):
    client, (open_id, _private), visit, sign_in = shared
    cookie = sign_in()[2]
    client("POST", "/api/dashboard/share", {"id": open_id, "shared": False})
    assert visit("GET", f"/{open_id}/page", cookie=cookie)[0] == 404
    client.app.team.stop()
    client.app.team.port = 0
    client.app.team.resume()
    assert client.app.team.running and visit("GET", "/list", cookie=cookie)[0] == 200
    assert client("POST", "/api/team", {"on": False})[1]["on"] is False
    with pytest.raises(OSError):
        visit("GET", "/")


# ---------------------------------------------------------------- starting it


def test_start_twice_and_stop(python_exe, tmp_path):
    copy_data(tmp_path, "titanic")

    def app(*options):
        proc = subprocess.run([python_exe, str(SCRIPTS_DIR / "app.py"), str(tmp_path), *options], capture_output=True, text=True, timeout=60)
        return proc.returncode, json.loads(proc.stdout)

    code, first = app("--no-browser", "--port", "0")
    assert (code, first["already_open"], first["folder"]) == (0, False, str(tmp_path))
    try:
        assert app("--no-browser")[1] == {**first, "already_open": True}
    finally:
        assert app("--stop")[1]["closed"] is True
    running = tmp_path / ".pandex" / "app" / "running.json"
    for _ in range(100):
        if not running.exists():
            break
        time.sleep(0.1)
    assert not running.exists() and app("--stop")[1]["closed"] is False
    assert app("--what")[0] == 1
    shutil.rmtree(tmp_path / ".pandex")


def test_a_folder_that_does_not_exist(python_exe, tmp_path):
    proc = subprocess.run([python_exe, str(SCRIPTS_DIR / "app.py"), str(tmp_path / "x")], capture_output=True, text=True, timeout=60)
    assert proc.returncode == 1 and "There is no folder" in json.loads(proc.stdout)["error"]


def test_it_can_keep_running_and_start_with_the_computer(client, tmp_path, monkeypatch):
    place = tmp_path / "startup folder"
    monkeypatch.setattr(startup, "_place", lambda: str(place))
    assert client("GET", "/api/state")[1]["keeps_running"] is False
    assert client("POST", "/api/running", {"on": True})[1] == {"on": True}
    [entry] = place.iterdir()
    content = entry.read_bytes()
    if os.name == "nt":  # a shortcut is written in two alphabets
        content = content + content.decode("utf-16-le", "ignore").encode() + content[1:].decode("utf-16-le", "ignore").encode()
    assert b"--no-browser" in content and b"app.py" in content and client("GET", "/api/state")[1]["keeps_running"] is True
    # Then it stays, also when nobody has looked at it for a long time.
    monkeypatch.setattr(app_server, "IDLE_TICKS", 3)
    ticks = []

    def tick(seconds):
        ticks.append(seconds)
        if len(ticks) == 12:
            os.remove(client.app.running_file)

    monkeypatch.setattr(app_server.time, "sleep", tick)
    monkeypatch.setattr(client.app, "stop", lambda: None)
    client.app._watch()
    assert len(ticks) == 14  # three quiet ones in a row end it
    assert client("POST", "/api/running", {"on": False})[1] == {"on": False} and list(place.iterdir()) == []
    monkeypatch.setattr(startup, "turn_on", lambda folder: (_ for _ in ()).throw(ValueError("This computer doesn't let programs add themselves.")))
    assert "doesn't let programs" in client("POST", "/api/running", {"on": True})[1]["error"] and client.app.keeps_running is False


def test_a_result_that_gets_too_long_for_excel_is_still_followed(workspace, tmp_path, monkeypatch):
    import clean

    def run_here(script, line, paths, run_id):
        """The same command in this process, where the limit of Excel can be a small one."""
        monkeypatch.chdir(tmp_path)
        return json.loads(json.dumps(clean.main([*line, *paths]), default=str))

    pd.DataFrame({"order_id": range(1, 41), "region": ["North", "South"] * 20, "amount": range(100, 140)}).to_csv(tmp_path / "orders.csv", index=False)
    made = workspace.run("clean", ["orders.csv"])["report"]["cleaned_file"]
    board = workspace.make_dashboard(made, "Orders")
    execute = workspace.execute
    monkeypatch.setattr(clean, "MAX_EXCEL_ROWS", 50)
    monkeypatch.setattr(workspace, "execute", lambda script, *given: run_here(script, *given) if script == "clean" else execute(script, *given))
    pd.DataFrame({"order_id": range(1, 61), "region": ["North", "South"] * 30, "amount": range(100, 160)}).to_csv(tmp_path / "orders.csv", index=False)
    fresh = workspace.refresh_dashboard(board["id"])
    assert fresh["file"] == "orders_cleaned_results/cleaned.csv" and fresh["rows"] == 60 and "problem" not in fresh
    assert [f["id"] for f in workspace.files()] == ["orders.csv", "orders_cleaned_results/cleaned.csv"] and not (tmp_path / "orders_cleaned_results" / "cleaned.xlsx").exists()
    assert workspace.reports()[0]["report"]["too_long_for_excel"] is True
    # And back again, when there are fewer rows.
    pd.DataFrame({"order_id": range(1, 31), "region": ["North", "South"] * 15, "amount": range(100, 130)}).to_csv(tmp_path / "orders.csv", index=False)
    assert workspace.refresh_dashboard(board["id"])["file"] == "orders_cleaned_results/cleaned.xlsx"


def test_a_new_version_of_the_page_reaches_older_dashboards(workspace, tmp_path, monkeypatch):
    copy_data(tmp_path, "titanic")
    made = workspace.make_dashboard("titanic.csv", "Passengers")
    assert workspace.refresh_dashboard(made["id"])["built"] == workspace.refresh_dashboard(made["id"])["built"]
    before = workspace.dashboard(made["id"])["built"]
    monkeypatch.setattr(app_workspace, "page_mark", lambda: "a newer one")
    assert workspace.refresh_dashboard(made["id"])["built"] != before


def test_two_pages_do_not_style_the_same_thing():
    """All pages share one document. A class that two of them use for different things looks wrong on one of them."""
    shared = {"actions", "askline", "bar", "button", "column", "data", "desk", "failed", "form", "hello", "pair", "panel", "pulling", "sheet", "table", "tools", "under", "watched", "ways", "work"}
    where = {}
    for path in (SCRIPTS_DIR / "web").glob("*.css"):
        if not path.name.startswith(("team", "sign", "join", "closed")):
            styles = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)
            while styles != (styles := re.sub(r"\([^()]*\)", "", styles)):  # what stands in :is(...) only narrows a rule
                pass
            for name in re.findall(r"(?:^|[,{}])\s*\.([\w-]+)", styles):
                where.setdefault(name, set()).add(path.name)
    assert {name for name, files in where.items() if len(files) > 1} <= shared
