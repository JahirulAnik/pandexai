"""Numbers that are watched: what they are, when they ring, and that somebody is told once."""
import http.server
import json
import os
import socketserver
import subprocess
import threading

import messenger
import pandas as pd
import pytest
from app_alerts import Alerts, in_words, judge, written
from app_workspace import Problem, Workspace
from test_model import shop
from watch import usual_range, watched

DAYS = pd.date_range("2025-01-06", "2025-04-13")  # a Monday to a Sunday, 14 weeks


LOOK = messenger.look_at_this_computer


def orders(last_week=70.0):
    return pd.DataFrame({"day": DAYS.strftime("%Y-%m-%d"), "amount": [10.0] * 91 + [last_week / 7] * 7, "region": ["North", "South"] * 49})


@pytest.fixture
def alerts(tmp_path, tmp_path_factory, monkeypatch):
    folder = tmp_path / "work"
    folder.mkdir()
    orders().to_csv(folder / "orders.csv", index=False)
    workspace = Workspace(folder)
    made = Alerts(workspace, tmp_path_factory.mktemp("home"), lambda: "http://127.0.0.1:1/#alerts")
    made.shown = []
    monkeypatch.setattr(messenger, "on_this_computer", lambda *given: made.shown.append(given))
    monkeypatch.setattr(messenger, "look_at_this_computer", lambda: None)
    yield made
    workspace.rest(everything=True)


# ---------------------------------------------------------------- the number


def test_a_number_and_its_past(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    table = orders(35.0)
    table.to_csv("orders.csv", index=False)
    whole = watched("orders.csv", "total amount")
    assert whole["value"] == 945 and whole["periods"] == [] and whole["adds_up"]
    weeks = watched("orders.csv", "total amount", per="week")
    assert len(weeks["periods"]) == 14 and weeks["value"] == 35 and weeks["period"] == "2025-04-07/2025-04-13" and weeks["usual"][0] > 60
    assert watched("orders.csv", "total amount", ["region = North"], "month")["periods"][0]["value"] == table[(table["region"] == "North") & (table["day"] < "2025-02")]["amount"].sum()
    # A week without a row had nothing, and the running month isn't finished.
    table[(table["day"] < "2025-02-03") | (table["day"] > "2025-02-09")].to_csv("orders.csv", index=False)
    assert watched("orders.csv", "total amount", per="week")["periods"][4] == {"period": "2025-02-03/2025-02-09", "value": 0, "complete": True}
    assert [p["complete"] for p in watched("orders.csv", "average amount", per="month")["periods"]][-1] is False
    with pytest.raises(ValueError, match="isn't a single number"):
        watched("orders.csv", "total amount by region")


def test_a_number_from_linked_tables(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    tables = shop(200)
    for name, table in tables.items():
        table.to_csv(f"{name}.csv", index=False)
    given = {"name": "orders", "tables": [{"name": "customers", "file": "customers.csv"}, {"name": "returns", "file": "returns.csv"}], "links": [["orders", "customer_id", "customers", "id"], ["returns", "customer_id", "customers", "id"]]}
    north = tables["customers"][tables["customers"]["region"] == "North"]["id"]
    seen = watched("orders.csv", "total refund / total amount", ["region = North"], given=given)
    amount = tables["orders"][tables["orders"]["customer_id"].str.strip().str.upper().isin(north)]["amount"].sum()
    assert seen["value"] == pytest.approx(tables["returns"][tables["returns"]["customer_id"].isin(north)]["refund"].sum() / amount, rel=1e-3)


def test_what_is_usual():
    assert usual_range([1, 2, 3]) is None
    low, high = usual_range([100, 104, 98, 101, 99, 103, 97, 102, 500])
    assert 80 < low < 97 and 104 < high < 125  # the one odd week doesn't count
    low, high = usual_range([50] * 10)
    assert low < 50 < high


def found(values, value=None, adds_up=True, unfinished=None, usual=None):
    periods = [{"period": f"2025-{i + 1:02}", "value": v, "complete": True} for i, v in enumerate(values)]
    if unfinished is not None:
        periods.append({"period": f"2025-{len(values) + 1:02}", "value": unfinished, "complete": False})
    return {"value": value if value is not None else values[-1] if values else None, "period": f"2025-{len(values):02}" if values else None, "adds_up": adds_up, "periods": periods, "usual": usual}


@pytest.mark.parametrize("test, limit, seen, rings, words", [
    ("below", 5000, found([6000, 3200]), True, "3,200 € in February 2025, below 5,000 €."),
    ("below", 5000, found([6000, 5000]), False, "not below"),
    ("above", 5000, found([6000, 4000], unfinished=5200), True, "5,200 € in March 2025, above 5,000 €."),  # it can only get more
    ("above", 5000, found([6000, 4000], unfinished=5200, adds_up=False), False, "4,000 € in February 2025, not above"),
    ("below", 5000, found([6000, 5500], unfinished=200), False, "5,500 €"),  # the month isn't over
    ("change", 20, found([100, 75]), True, "75 € in February 2025, 25% less than the month before (100 €)."),
    ("change", 20, found([100, 110]), False, "10% more"),
    ("change", 20, found([0, 110]), False, "nothing before it"),
    ("unusual", None, found([100, 40], usual=[80, 120]), True, "40 € in February 2025, unlike usual. Mostly it is between 80 € and 120 €."),
    ("unusual", None, found([100, 90], usual=[-10, 120]), False, "like usual. Mostly it is between 0 €"),
    ("unusual", None, found([100, 90]), False, "a few more months"),
    ("below", 5, found([]), False, "no value yet"),
])
def test_when_it_rings(test, limit, seen, rings, words):
    said = judge({"test": test, "limit": limit, "per": "month", "unit": "€"}, seen)
    assert said["rings"] is rings and words in said["text"]


def test_numbers_and_times_in_words():
    assert [written(v, u) for v, u in ((0.2345, "%"), (12.5, ""), (1204.4, "€"), (3, "kg"))] == ["23.4%", "12.50", "1,204 €", "3 kg"]
    assert [in_words(p, per) for p, per in (("2025-03-03/2025-03-09", "week"), ("2025Q1", "quarter"), ("2025-03-05", "day"), ("2025", "year"))] == ["the week of 3 March 2025", "Q1 2025", "5 March 2025", "2025"]


# ---------------------------------------------------------------- in the app


FORM = {"file": "orders.csv", "what": "total amount", "per": "week", "test": "below", "limit": 60, "name": "Sales of a week", "unit": "€"}


def test_somebody_is_told_once(alerts):
    folder = alerts.workspace.folder
    seen = alerts.look(FORM)
    assert seen["value"] == 70 and len(seen["periods"]) == 14
    kept = alerts.keep(FORM)["alerts"][0]
    assert not kept["seen"]["rings"] and "marks" not in kept and alerts.count() == {"ringing": 0, "unread": 0}
    assert alerts.check() == 0
    orders(35.0).to_csv(os.path.join(folder, "orders.csv"), index=False)
    assert alerts.check() == 1 and alerts.check() == 0
    assert alerts.shown == [("Sales of a week", "35 € in the week of 7 April 2025, below 60 €.", "http://127.0.0.1:1/#alerts")]
    assert alerts.count() == {"ringing": 1, "unread": 1} and alerts.read()["news"][0]["read"] and alerts.count()["unread"] == 0
    # The same week again, with other numbers: nobody wants to hear it twice.
    orders(28.0).to_csv(os.path.join(folder, "orders.csv"), index=False)
    assert alerts.check() == 0 and alerts.public()["alerts"][0]["seen"]["value"] == 28
    more = pd.concat([orders(28.0), pd.DataFrame({"day": pd.date_range("2025-04-14", periods=7).strftime("%Y-%m-%d"), "amount": 1.0, "region": "North"})])
    more.to_csv(os.path.join(folder, "orders.csv"), index=False)
    assert alerts.check() == 1  # another week, another message
    os.remove(os.path.join(folder, "orders.csv"))
    assert alerts.check() == 0 and "isn't in the folder" in alerts.public()["alerts"][0]["seen"]["problem"]
    assert alerts.remove(kept["id"])["alerts"] == []


def test_it_can_be_changed_and_rings_at_once_only_on_the_page(alerts):
    kept = alerts.keep({**FORM, "limit": 100})["alerts"][0]
    assert kept["seen"]["rings"] and alerts.shown == [] and alerts.check() == 0
    changed = alerts.keep({**FORM, "id": kept["id"], "test": "above", "limit": 100, "only": ["region = North"]})["alerts"]
    assert len(changed) == 1 and changed[0]["id"] == kept["id"] and not changed[0]["seen"]["rings"]


@pytest.mark.parametrize("change, words", [
    ({"what": ""}, "Choose a number"), ({"limit": None}, "Type the number"), ({"limit": float("nan")}, "Type the number"), ({"test": "change", "limit": 0}, "how many percent"), ({"test": "unusual", "per": None}, "compare something with earlier"),
    ({"per": "hour"}, "when you want"), ({"what": "total nothing"}, "doesn't start with a column"), ({"only": ["region = West"]}, "There is no 'West'"), ({"file": "../x.csv"}, "isn't in the folder"),
])
def test_forms_that_make_no_sense(alerts, change, words):
    with pytest.raises(Problem, match=words):
        alerts.keep({**FORM, **change})
    assert alerts.public()["alerts"] == []


# ---------------------------------------------------------------- telling


class Mailbox(socketserver.StreamRequestHandler):
    """As much of a mail server as is needed for one mail."""

    def handle(self):
        say = lambda text: self.wfile.write(text.encode() + b"\r\n")  # noqa: E731
        say("220 here")
        while line := self.rfile.readline().decode().strip():
            word = line.upper()
            if word.startswith("EHLO"):
                say("250-here")
                say("250 AUTH PLAIN")
            elif word.startswith("AUTH"):
                self.server.logins.append(line)
                say("235 fine" if self.server.lets_in else "535 no")
            elif word == "DATA":
                say("354 go on")
                lines = []
                while (part := self.rfile.readline().decode().rstrip("\r\n")) != ".":
                    lines.append(part)
                self.server.mails.append("\n".join(lines))
                say("250 taken")
            elif word == "QUIT":
                say("221 bye")
                return
            else:
                say("250 fine")


@pytest.fixture
def mailbox():
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Mailbox)
    server.logins, server.mails, server.lets_in = [], [], True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def chat_room():
    got = []

    class Room(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(404 if self.path == "/gone" else 200)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *given):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Room)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", got
    server.shutdown()
    server.server_close()


def test_mail_is_tried_out_and_then_used(alerts, mailbox):
    form = {"way": "mail", "host": "127.0.0.1", "port": str(mailbox.server_address[1]), "user": "me@shop.example", "secret": "open sesame", "to": "boss@shop.example, office@shop.example"}
    mailbox.lets_in = False
    with pytest.raises(Problem, match="app password"):
        alerts.save_ways(form)
    assert not alerts.ways()["mail"]["on"]
    mailbox.lets_in = True
    ways = alerts.save_ways(form)
    assert ways["mail"]["on"] and ways["mail"]["has_secret"] and ways["mail"]["to"] == ["boss@shop.example", "office@shop.example"] and "sesame" not in json.dumps(alerts.public())
    assert "This is a test" in mailbox.mails[0] and "To: boss@shop.example, office@shop.example" in mailbox.mails[0]
    with open(alerts.drawer.file, encoding="utf-8") as f:
        assert "sesame" not in f.read()
    alerts.keep(FORM)
    orders(35.0).to_csv(os.path.join(alerts.workspace.folder, "orders.csv"), index=False)
    alerts.check()
    assert "Sales of a week: 35" in mailbox.mails[1].replace("=?utf-8?", "") or "Sales" in mailbox.mails[1]
    # A server that is gone later is shown on the page, and the message on the screen still comes.
    mailbox.lets_in = False
    alerts.keep({**FORM, "name": "Another", "limit": 50, "tell": ["computer", "mail"]})
    orders(21.0).to_csv(os.path.join(alerts.workspace.folder, "orders.csv"), index=False)
    alerts.check()
    assert alerts.save_ways({"way": "mail", "on": False})["mail"]["on"] is False


@pytest.mark.parametrize("change, words", [({"host": ""}, "Type the server"), ({"port": "x"}, "is a number"), ({"to": "boss"}, "'boss' isn't a mail address"), ({"to": ""}, "that the alerts go to"), ({"user": "", "to": "a@b.example"}, "that the mails come from")])
def test_mail_needs_a_few_things(alerts, change, words):
    with pytest.raises(Problem, match=words):
        alerts.save_ways({"way": "mail", "host": "mail.example", "port": "587", "user": "me@shop.example", "to": "a@b.example", **change})


def test_a_chat_room_gets_the_news(alerts, chat_room):
    address, got = chat_room
    with pytest.raises(Problem, match="refused the message"):
        alerts.save_ways({"way": "chat", "address": f"{address}/gone"})
    ways = alerts.save_ways({"way": "chat", "address": f"{address}/secret-place"})
    assert ways["chat"] == {"on": True, "host": "127.0.0.1", "has_address": True, "problem": None} and "secret-place" not in json.dumps(ways) and got[-1]["text"].startswith("PandexAI can write here")
    with pytest.raises(Problem, match="begin with https"):
        alerts.save_ways({"way": "chat", "address": "http://hooks.example/x"})


@pytest.mark.parametrize("host, key", [("prod-1.westeurope.logic.azure.com", "attachments"), ("discord.com", "content"), ("hooks.slack.com", "text")])
def test_every_chat_has_its_own_form(monkeypatch, host, key):
    sent = []

    class Answer:
        def __enter__(self):
            return self

        def __exit__(self, *given):
            pass

        def read(self, size):
            return b""

    monkeypatch.setattr(messenger.urllib.request, "urlopen", lambda request, timeout: sent.append(request) or Answer())
    messenger.to_a_chat(f"https://{host}/x", "Sales", "35 is below 60")
    body = json.loads(sent[0].data)
    assert key in body and "35 is below 60" in json.dumps(body) and "andex" not in str(sent[0].headers)


def test_somebody_who_has_turned_off_messages_is_told(alerts, monkeypatch):
    form = {"file": "orders.csv", "what": "total amount", "per": "week", "test": "below", "limit": 60}
    assert alerts.keep(form)["ways"]["computer"] == {"on": True, "problem": None}
    monkeypatch.setattr(messenger.os, "name", "nt")
    monkeypatch.setattr(messenger.subprocess, "CREATE_NO_WINDOW", 0, raising=False)
    monkeypatch.setattr(messenger.subprocess, "run", lambda line, **settings: subprocess.CompletedProcess(line, messenger.TURNED_OFF))
    monkeypatch.setattr(messenger, "look_at_this_computer", LOOK)
    kept = alerts.keep({**form, "name": "Again"})
    assert "turned off in Windows" in kept["ways"]["computer"]["problem"] and len(kept["alerts"]) == 2
    assert alerts.keep({**form, "name": "By mail only", "tell": ["mail"]})["ways"]["computer"]["problem"]
    monkeypatch.setattr(messenger.subprocess, "run", lambda line, **settings: subprocess.CompletedProcess(line, 0))
    assert alerts.keep({**form, "name": "Now they are on"})["ways"]["computer"]["problem"] is None


def test_words_can_not_become_commands(monkeypatch):
    ran = []
    monkeypatch.setattr(messenger.subprocess, "run", lambda line, **settings: ran.append((line, settings["env"])) or subprocess.CompletedProcess(line, 0))
    evil = "'; Remove-Item x #\" <b>$(whoami)</b>\x07"
    messenger.on_this_computer(evil, evil, "http://127.0.0.1:8720/#alerts")
    line, env = ran[0]
    if os.name == "nt":
        assert "whoami" not in " ".join(line) and "&lt;b&gt;$(whoami)" in env["PANDEXAI_MESSAGE"] and "\x07" not in env["PANDEXAI_MESSAGE"]
    elif line[0] == "osascript":
        assert "whoami" not in " ".join(line)
    else:
        assert line[2] == "--"
