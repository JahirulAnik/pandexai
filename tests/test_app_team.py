"""Colleagues who sign in by themselves, and dashboards that hold only the rows they may see."""
import json
import os
import re
from urllib.parse import urlencode

import app_server
import pytest
from test_app import Client
from test_model import shop


@pytest.fixture(scope="module")
def office(tmp_path_factory):
    """An app with a shop of five linked tables, two shared dashboards and one that isn't."""
    folder = tmp_path_factory.mktemp("office")
    for name, table in shop(300).items():
        table.to_csv(folder / f"{name}.csv", index=False)
    app = app_server.App(folder)
    app.team.host, app.team.port = "127.0.0.1", 0
    import threading
    threading.Thread(target=app.server.serve_forever, daemon=True).start()
    space, client = app.workspace, Client(app)
    space.links.add({"links": space.links.look()["suggestions"]})
    ids = {}
    ids["sales"] = space.build_dashboard("orders.csv", "Sales", charts=["total amount", "number of customers", "total amount by city", "total target"], filters=["region"])[0]["id"]
    ids["prices"] = space.build_dashboard("products.csv", "Prices", charts=["highest price by name"])[0]["id"]
    ids["secret"] = space.build_dashboard("orders.csv", "Not shared", charts=["total amount"])[0]["id"]
    for name in ("sales", "prices"):
        space.share_dashboard(ids[name], True)
    yield client, ids
    app.team.stop()
    app.server.shutdown()
    app.server.server_close()
    space.rest(everything=True)


@pytest.fixture
def visit(office):
    client, _ids = office
    client("POST", "/api/team", {"mode": "each", "on": True})
    for person in client.app.team.status()["people"]:
        client.app.team.remove_person(person["id"])
    client.app.team.tries.clear()

    def go(method, path, body=None, cookie=None, **headers):
        return client(method, path, urlencode(body) if body else None, {**({"Cookie": cookie} if cookie else {}), **headers}, client.app.team.port)

    return go


def join(client, visit, name, sees, password="a long password"):
    person = client("POST", "/api/team/person", {"name": name, "sees": sees})[1]["id"]
    path = client("POST", "/api/team/person/invite", {"id": person})[1]["path"]
    assert f"Welcome, {name}".encode() in visit("GET", path)[1]
    status, _page, answer = visit("POST", path, {"password": password})
    assert status == 303
    return person, path, answer.getheader("Set-Cookie").split(";")[0]


def numbers(page):
    return json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', page.decode(), re.DOTALL)[1])


def test_everybody_gets_only_their_rows(office, visit):
    client, ids = office
    _anna, _path, anna = join(client, visit, "Anna", {"column": "region", "values": ["North"]})
    _ben, _path, ben = join(client, visit, "Ben", None)
    # Prices belong to no region, so Anna doesn't get that dashboard. Ben gets both.
    assert [d["title"] for d in visit("GET", "/list", cookie=anna)[1]["dashboards"]] == ["Sales"]
    assert [d["title"] for d in visit("GET", "/list", cookie=ben)[1]["dashboards"]] == ["Prices", "Sales"]
    page = visit("GET", f"/{ids['sales']}/page", cookie=anna)[1]
    seen, everything = numbers(page), numbers(visit("GET", f"/{ids['sales']}/page", cookie=ben)[1])
    tables = shop(300)
    north = tables["customers"][tables["customers"]["region"] == "North"]
    orders = tables["orders"][tables["orders"]["customer_id"].str.strip().str.upper().isin(north["id"])]
    assert seen["rowCount"] == len(orders) < everything["rowCount"] == 300 and seen["tables"][1]["rowCount"] == len(north)
    assert sum(v or 0 for v in seen["amounts"][0]["values"]) == pytest.approx(orders["amount"].sum())
    assert next(d for d in seen["dims"] if d["name"] == "region")["values"] == ["North"]
    assert not re.search(rb"Munich|South|Essen|West", page.split(b'id="data">')[1].split(b"</script>")[0]) and seen["locked"]
    for path in (f"/{ids['prices']}/page", f"/{ids['secret']}/page"):
        assert visit("GET", path, cookie=anna)[0] == 404
    # The owner can look at it the way Anna sees it.
    assert client("GET", f"/dashboard/{ids['sales']}/as/{_anna}")[1] == page


def test_a_changed_rule_counts_at_once(office, visit):
    client, ids = office
    anna, _path, cookie = join(client, visit, "Anna", {"column": "region", "values": ["North"]})
    client("POST", "/api/team/person", {"id": anna, "name": "Anna", "sees": {"column": "city", "values": ["munich", " Essen "]}})
    cities = next(d for d in numbers(visit("GET", f"/{ids['sales']}/page", cookie=cookie)[1])["dims"] if d["name"] == "city")
    assert cities["values"] == ["Essen", "Munich"]
    client("POST", "/api/team/person", {"id": anna, "name": "Anna", "sees": {"column": "region", "values": ["Nowhere"]}})
    assert visit("GET", "/list", cookie=cookie)[1]["dashboards"] == [] and visit("GET", f"/{ids['sales']}/page", cookie=cookie)[0] == 404
    client("POST", "/api/team/person/remove", {"id": anna})
    assert b"Sign in with the name" in visit("GET", "/list", cookie=cookie)[1]


def test_an_invitation_works_once(office, visit):
    client, _ids = office
    person, path, cookie = join(client, visit, "Carla", None)
    assert b"valid any more" in visit("GET", path)[1] and visit("POST", path, {"password": "another password"})[0] == 401
    with open(client.app.team.file, encoding="utf-8") as f:
        kept = f.read()
    assert path.split("/")[-1] not in kept and "a long password" not in kept
    # A new invitation is a new password, and it ends the old sign-in.
    path = client("POST", "/api/team/person/invite", {"id": person})[1]["path"]
    assert b"at least 8" in visit("POST", path, {"password": "short"})[1]
    assert visit("GET", "/list", cookie=cookie)[1]["name"] == "Carla"
    assert visit("POST", path, {"password": "a new password"})[0] == 303
    assert b"Sign in" in visit("GET", "/list", cookie=cookie)[1]


def test_signing_in_with_a_name(office, visit):
    client, _ids = office
    join(client, visit, "Dora Klein", None)
    status, _page, answer = visit("POST", "/sign-in", {"name": " dora  klein ", "password": "a long password", "to": "/"})
    cookie = answer.getheader("Set-Cookie")
    assert status == 303 and "Secure" not in cookie and visit("GET", "/list", cookie=cookie.split(";")[0])[1]["name"] == "Dora Klein"
    assert "; Secure" in visit("POST", "/sign-in", {"name": "Dora Klein", "password": "a long password"}, **{"X-Forwarded-Proto": "https"})[2].getheader("Set-Cookie")
    wrong = [visit("POST", "/sign-in", {"name": name, "password": password})[1] for name, password in (("Dora Klein", "wrong password"), ("Nobody", "a long password"), ("", "a long password"))]
    assert len(set(wrong)) == 1 and b"fit together" in wrong[0]  # it doesn't say which of the two was wrong
    # A ticket is only good for the person it was made for.
    until, _person, signature = cookie.split("=")[1].split(";")[0].split(".")
    other = client("POST", "/api/team/person", {"name": "Emil", "sees": None})[1]["id"]
    assert b"Sign in" in visit("GET", "/list", cookie=f"pandexai_team={until}.{other}.{signature}")[1]
    assert b"Sign in" in visit("GET", "/list", cookie=f"pandexai_team={until}..{signature}")[1]


def test_guessing_through_a_tunnel_only_slows_down_the_one_who_guesses(office, visit):
    client, _ids = office
    join(client, visit, "Finn", None)
    for _ in range(6):
        page = visit("POST", "/sign-in", {"name": "Finn", "password": "guess"}, **{"Cf-Connecting-Ip": "203.0.113.5"})[1]
    assert b"Too many wrong passwords" in page
    assert visit("POST", "/sign-in", {"name": "Finn", "password": "a long password"}, **{"Cf-Connecting-Ip": "203.0.113.9"})[0] == 303


def test_one_password_for_all_ends_when_everybody_has_their_own(office, visit):
    client, ids = office
    assert client("POST", "/api/team", {"mode": "together"})[1]["on"] is False  # nobody has chosen a password yet
    client("POST", "/api/team", {"on": True, "password": "correct horse"})
    cookie = visit("POST", "/sign-in", {"password": "correct horse"})[2].getheader("Set-Cookie").split(";")[0]
    assert visit("GET", f"/{ids['prices']}/page", cookie=cookie)[0] == 200
    client("POST", "/api/team", {"mode": "each"})
    assert b"Sign in with the name" in visit("GET", f"/{ids['prices']}/page", cookie=cookie)[1] and visit("POST", "/sign-in", {"password": "correct horse"})[0] == 401


@pytest.mark.parametrize("message, words", [({"name": " "}, "Type a name"), ({"name": "Gina", "sees": {"column": "region", "values": []}}, "at least one value"), ({"name": "Gina", "sees": {"values": ["North"]}}, "at least one value")])
def test_people_need_a_name_and_something_to_see(office, visit, message, words):
    client, _ids = office
    assert words in client("POST", "/api/team/person", message)[1]["error"]


def test_two_people_need_two_names(office, visit):
    client, _ids = office
    client("POST", "/api/team/person", {"name": "Hans"})
    assert "already is somebody called hans" in client("POST", "/api/team/person", {"name": "hans"})[1]["error"]


def test_the_columns_to_choose_from(office, visit):
    client, ids = office
    choices = {c["column"]: c for c in client("POST", "/api/team/choices", {})[1]["choices"]}
    assert choices["region"]["values"] == ["East", "North", "South", "West"] and choices["region"]["dashboards"] == ["Sales"] and choices["category"]["dashboards"] == ["Prices", "Sales"]
    # A dashboard that was shared with an older version doesn't have this list yet.
    os.remove(os.path.join(client.app.workspace._dashboard_folder(ids["sales"]), "choices.json"))
    assert {c["column"]: c for c in client("POST", "/api/team/choices", {})[1]["choices"]} == choices


# ---------------------------------------------------------------- hidden columns


def test_a_hidden_column_is_nowhere_in_the_page(office, visit):
    client, ids = office
    mixed = client.app.workspace.build_dashboard("orders.csv", "Mixed", charts=["total amount by region", "text: A note", "page: More", "number of rows by region", "total amount - total amount by region", "page: Only money", "average amount by month"], filters=["region", "city"])[0]["id"]
    client.app.workspace.share_dashboard(mixed, True)
    try:
        dora, _path, cookie = join(client, visit, "Dora", None)
        client("POST", "/api/team/person", {"id": dora, "name": "Dora", "sees": None, "hides": ["Amount", "customers.city"]})
        # "Sales" has a chart that doesn't use it, "Prices" isn't touched by it.
        assert [d["title"] for d in visit("GET", "/list", cookie=cookie)[1]["dashboards"]] == ["Mixed", "Prices", "Sales"]
        page = visit("GET", f"/{mixed}/page", cookie=cookie)[1]
        seen = numbers(page)
        assert [v.get("words") or v["measures"][0]["kind"] for v in seen["visuals"]] == ["A note", "rows"] and seen["pages"] == ["Overview", "More"] and seen["visuals"][1]["page"] == 1
        assert b'"amount"' not in page.split(b'id="data">')[1].split(b"</script>")[0].lower().replace(b'"amounts"', b"") and not seen["amounts"] and [seen["dims"][f]["name"] for f in seen["filters"]] == ["region"]
        assert not re.search(rb"Munich|Essen", page.split(b'id="data">')[1].split(b"</script>")[0])
        # Together with rows of her own, and with nothing left to see.
        client("POST", "/api/team/person", {"id": dora, "name": "Dora", "sees": {"column": "region", "values": ["North"]}, "hides": ["amount"]})
        north = numbers(visit("GET", f"/{mixed}/page", cookie=cookie)[1])
        assert next(d for d in north["dims"] if d["name"] == "region")["values"] == ["North"] and not north["amounts"]
        client("POST", "/api/team/person", {"id": dora, "name": "Dora", "sees": None, "hides": ["amount", "region", "price", "target", "id", "city", "customer_id"]})
        assert visit("GET", f"/{mixed}/page", cookie=cookie)[0] == 404 and "Mixed" not in str(visit("GET", "/list", cookie=cookie)[1])
        assert client("GET", f"/dashboard/{ids['sales']}/as/{dora}")[0] in (200, 400)
        assert "amount" in client("POST", "/api/team/choices", {})[1]["columns"]
    finally:
        client.app.workspace.remove_dashboard(mixed)


# ---------------------------------------------------------------- comments


def test_colleagues_comment_on_what_they_can_open(office, visit):
    client, ids = office
    _anna, _path, anna = join(client, visit, "Anna", {"column": "region", "values": ["North"]})
    _ben, _path, ben = join(client, visit, "Ben", None)

    def say(cookie, message, dashboard=ids["sales"], header="team"):
        return client("POST", f"/{dashboard}/comments", json.dumps(message), {"Cookie": cookie, "X-Pandexai": header, "Content-Type": "application/json"}, client.app.team.port)[:2]

    status, answer = say(anna, {"do": "add", "text": "Why so <low>?", "name": "Somebody else", "about": "Total amount"})
    assert status == 200 and answer["comments"][0]["name"] == "Anna" and answer["comments"][0]["mine"] and answer["comments"][0]["text"] == "Why so <low>?"
    comment = answer["comments"][0]["id"]
    assert visit("GET", f"/{ids['sales']}/comments", cookie=ben)[1]["comments"][0]["mine"] is False
    assert say(ben, {"do": "remove", "id": comment})[0] == 400 and say(ben, {"do": "done", "id": comment, "done": True})[0] == 400
    assert client.app.state()["comments"][ids["sales"]] == {"open": 1, "new": 1}
    # Without signing in, from another page, on a dashboard she doesn't get, and on one that isn't shared.
    assert say("", {"do": "add", "text": "x"})[0] == 403 and say(anna, {"do": "add", "text": "x"}, header="")[0] == 403
    assert say(anna, {"do": "add", "text": "x"}, ids["prices"])[0] == 400 and say(ben, {"do": "add", "text": "x"}, ids["secret"])[0] == 400
    assert visit("GET", f"/{ids['prices']}/comments", cookie=anna)[0] == 404 and visit("GET", f"/{ids['secret']}/comments", cookie=ben)[0] == 404
    assert say(anna, "nonsense")[0] == 403 and client("POST", f"/{ids['sales']}/comments", "{", {"Cookie": anna, "X-Pandexai": "team"}, client.app.team.port)[0] == 400
    # The owner answers in the app, sees that it is new, and ticks it off.
    assert len(client("POST", "/api/comments", {"dashboard": ids["sales"]})[1]["comments"]) == 1 and client.app.state()["comments"][ids["sales"]]["new"] == 0
    client("POST", "/api/comments/add", {"dashboard": ids["sales"], "text": "A holiday", "name": "Me"})
    assert client("POST", "/api/comments/done", {"dashboard": ids["sales"], "id": comment, "done": True})[1]["comments"][0]["done"]
    assert next(d for d in visit("GET", "/list", cookie=ben)[1]["dashboards"] if d["title"] == "Sales")["comments"] == 1
    assert len(say(anna, {"do": "remove", "id": comment})[1]["comments"]) == 1


def test_with_one_password_for_all_everybody_says_their_name(office, visit):
    client, ids = office
    client("POST", "/api/team", {"mode": "together", "password": "for everybody", "on": True})
    cookie = visit("POST", "/sign-in", {"password": "for everybody"})[2].getheader("Set-Cookie").split(";")[0]
    say = lambda message: client("POST", f"/{ids['prices']}/comments", json.dumps(message), {"Cookie": cookie, "X-Pandexai": "team"}, client.app.team.port)[:2]  # noqa: E731
    assert say({"do": "add", "text": "Hello"}) == (400, {"error": "Type your name, so that others know who says it."})
    assert say({"do": "add", "text": "Hello", "name": "Tom"})[1]["comments"][-1]["name"] == "Tom"
    for name in ("talk.js", "talk.css", "team.js"):
        assert visit("GET", f"/{name}")[0] == 200
