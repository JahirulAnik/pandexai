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
