"""The chat in the app, with stand-ins for the AIs (see fake_ai.py). What they say is written into
each test, so these tests are about everything around an AI: what it gets to see, that its mistakes
do no harm, and that the person can rely on what is shown."""
import inspect
import json
import os
import shutil
import stat
import threading
import time
import types

import app_ai
import app_chat
import app_server
import pandas as pd
import pytest
import storage
from app_ai import Connection
from app_alerts import Alerts
from app_chat import TOOLS, Chat, brief, unknown_numbers, wrong_input
from app_columns import Columns
from app_figures import Figures
from app_prepare import Prepare
from app_sources import Sources
from app_sql import Worksheets
from app_workspace import COMMANDS, Problem, Workspace
from conftest import REAL_DATA_DIR
from fake_ai import KEY, FakeAI, Refuse
from test_app import Client

pytest.importorskip("anthropic")


@pytest.fixture
def fake():
    server = FakeAI()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.hold.clear()
    server.shutdown()
    server.server_close()


@pytest.fixture
def connection(fake, tmp_path_factory):
    connection = Connection(tmp_path_factory.mktemp("home"))
    connection.anthropic = connection.ollama = fake.address
    return connection


def claude(connection, model="claude-opus-5-6"):
    return connection.connect({"kind": "claude", "model": model, "key": KEY})


def local(connection):
    return connection.connect({"kind": "local", "model": "qwen3.5:4b"})


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "sales.csv").write_text(
        "order_id,day,region,amount\n1,2025-01-01,North,100\n2,2025-01-15,north,50.5\n3,2025-01-31,South,1000\n4,2025-02-28,South,100\n4,2025-02-28,South,100\n")
    return tmp_path


def chat_in(folder, connection):
    workspace = Workspace(folder)
    sources = Sources(workspace, os.path.join(folder, ".home"))
    return Chat(workspace, connection, sources, Worksheets(workspace, sources), Prepare(workspace), Alerts(workspace, os.path.join(folder, ".home")), Figures(workspace), Columns(workspace))


@pytest.fixture
def chat(folder, connection):
    chat = chat_in(folder, connection)
    yield chat
    chat.workspace.rest(everything=True)


def ask(chat, text, name="file", value="sales.csv"):
    """Asks and waits. Returns the new entries of the log."""
    before = len(chat.log)
    chat.say(text, {"name": name, "value": value})
    return finish(chat)[before + 1:]


def finish(chat):
    *_changes, last = chat.follow()
    assert last["summary"]["busy"] is False
    return chat.log


def results(request):
    """What the tools answered, in the last message of a request."""
    content = request["messages"][-1]["content"]
    return [b.get("content") for b in content] if isinstance(content, list) else [content]


@pytest.mark.parametrize("connect", [claude, local])
def test_a_wish_becomes_steps_and_an_answer(chat, connection, fake, folder, connect):
    connect(connection)
    fake.script = [
        [("clean_file", {"file": "sales.csv"})],
        [("calculate", {"file": "sales_cleaned_results/cleaned.xlsx", "what": ["total amount"], "by": ["region"]})],
        "South is far in front with 1,100, the North has 150.50.",
    ]
    log = ask(chat, "Clean this and show me the regions")
    assert [(e["who"], e.get("tool"), e["state"]) for e in log] == [("step", "clean", "done"), ("step", "calculate", "done"), ("ai", None, "done")]
    assert log[-1]["text"].startswith("South is far") and "unsure" not in log[-1]
    clean, total = (chat.workspace.report(e["report"]) for e in log[:2])
    assert clean["report"]["duplicate_rows_removed"] == 1 and chat.workspace.reports() == [clean] and total["aside"]
    assert [g["total amount"] for g in total["report"]["groups"]] == [1100, 150.5]
    assert "sales_cleaned_results/cleaned.xlsx" in results(fake.requests[1])[0] and "1100" in results(fake.requests[2])[0]

    # The next question goes on in the same chat, also after a restart. fake_ai.py refuses any change to what was said.
    again = chat_in(folder, connection)
    assert [e["who"] for e in again.log] == ["person", "step", "step", "ai"] and [r["id"] for r in next(again.follow())["reports"]] == [clean["id"], total["id"]]
    fake.script = ["You are welcome."]
    assert ask(again, "Thank you")[-1]["text"] == "You are welcome."
    sent = fake.requests[-1]["messages"]
    assert len(sent) == (7 if connect is claude else 8)
    assert (again.cost > 0.03) == (connect is claude)


def test_the_ai_is_told_what_is_there_but_never_gets_a_whole_file(chat, connection, fake, folder):
    claude(connection)
    shutil.copy(REAL_DATA_DIR / "titanic.csv", folder)
    fake.script = [[("look_at_file", {"file": "Titanic"}), ("list_rows", {"file": "titanic.csv"})], "It is about a ship.", "Yes."]
    ask(chat, "What is this?", value="titanic.csv")
    first = fake.requests[0]["messages"][0]["content"][0]["text"]
    assert "- sales.csv" in first and "titanic.csv with 891 rows" in first and "Age (number, 177 missing)" in first and "Braund" not in first
    looked, listed = results(fake.requests[1])
    assert len(looked) < 14_000 and "Braund" in looked and listed.count("\\n") == 0 and "rows_not_listed" in listed
    everything = json.dumps(fake.requests)
    assert sum(name in everything for name in pd.read_csv(REAL_DATA_DIR / "titanic.csv")["Ticket"].unique()) < 60
    # What it knows already isn't sent again.
    ask(chat, "Sure?", value="titanic.csv")
    assert fake.requests[-1]["messages"][-1]["content"][0]["text"] == "<message>\nSure?\n</message>"


def test_mistakes_of_the_ai_go_back_to_it(chat, connection, fake):
    claude(connection)
    fake.script = [
        [("calculate", {"file": "sales.csv", "what": ["total amount"], "only": ["region = Nort"]}), ("calculate", {"file": "salse.csv", "what": ["total amount"]})],
        [("calculate", {"file": "sales.csv", "what": "total amount"}), ("calculate", {"what": []}), ("delete_file", {"file": "sales.csv"}), ("make_dashboard", {"file": "sales.csv", "title": "x", "charts": ["total nothing"]})],
        "I could not do that.",
    ]
    log = ask(chat, "Do something")
    assert results(fake.requests[1]) == ["There is no 'Nort' in 'region'. Similar ones are: North.", "There is no file 'salse.csv'. There are: sales.csv."]
    assert all(b["is_error"] for b in fake.requests[1]["messages"][-1]["content"])
    wrong_kind, missing, unknown, chart = results(fake.requests[2])
    assert "what has to be of the type array" in wrong_kind and "lacks file" in missing and "no tool called delete_file" in unknown and "'nothing' doesn't start with a column" in chart
    assert [e["state"] for e in log if e["who"] == "step"] == ["failed"] * 3 and log[-1]["text"] == "I could not do that."
    assert chat.workspace.dashboards() == [] and chat.workspace.reports() == []


def test_numbers_nobody_calculated_are_marked(chat, connection, fake):
    claude(connection)
    fake.script = [[("calculate", {"file": "sales.csv", "what": ["total amount"]})], "You sold for 1,350.50, 47% more than last year."]
    assert ask(chat, "How much?")[-1]["unsure"] == ["47"]


@pytest.mark.parametrize(("answer", "marked"), [
    ("The total is 121,940.13, and March had 24,466 (20.1%).", []), ("Insgesamt 121.940,13 Euro, im März 24.466,32.", []), ("121 940,13 € au total", []),
    ("about 122,000 or 122k, that is 0.12 million", []), ("১,২১,৯৪০ টাকা", []), ("1,21,940 or 1.2 lakh", []), ("23.5 % or 23,45 %", []),
    ("On 3 March 2025 at 10:45, 28.02.2025 and in Q2 2024, customer C777 bought 7 of the 10 things, 100%.", []), ("It fell by 9.7%.", []),
    ("From 31 December to the 28th, am 24. Februar, le 15 août and on June 30, 2025", []), ("In March 2,500 were sold, in May 40", ["2,500", "40"]),
    ("North has 5,924.65, or 0.23 of 14 orders, 13.66%", []), ("It rose by 47% to 1,234.", ["47", "1,234"]), ("about 130,000", ["130,000"]), ("500 orders", ["500"]), ("1.4 million", ["1.4"]), ("24,466.99", ["24,466.99"]),
])
def test_which_numbers_count_as_known(answer, marked):
    source = '{"total":121940.13,"groups":[["2025-03",24466.32,20.06],["North",5924.65,0.2345,14,13.66]],"change":-9.68,"id":"C005"}'
    assert unknown_numbers(answer, [source]) == marked


@pytest.mark.parametrize("is_late", [False, True])
def test_stopping_an_answer(chat, connection, fake, is_late):
    claude(connection)
    fake.hold.set()
    fake.script = [{"text": "This will never be complete.", "late": is_late}, "Hello again."]
    chat.say("Tell me a story")
    wait_until(lambda: fake.requests)
    with pytest.raises(Problem, match="Wait until the answer"):
        chat.say("And another one")
    chat.stop()
    started = time.monotonic()
    assert [e.get("kind") for e in finish(chat)][-1] == "stopped" and time.monotonic() - started < 5
    fake.hold.clear()
    assert ask(chat, "Hello?")[-1]["text"] == "Hello again."
    # The stopped answer isn't there for the AI, both messages of the person are.
    assert [m["role"] for m in fake.requests[-1]["messages"]] == ["user"] and len(fake.requests[-1]["messages"][0]["content"]) == 2


@pytest.mark.parametrize("is_late", [False, True])
def test_stopping_a_model_on_this_computer_makes_it_stop(chat, connection, fake, is_late):
    local(connection)
    fake.hold.set()
    fake.script = [{"text": "This will never be complete.", "late": is_late}]
    chat.say("Tell me a story")
    wait_until(lambda: fake.requests)
    chat.stop()
    started = time.monotonic()
    assert finish(chat)[-1]["kind"] == "stopped" and time.monotonic() - started < 5
    fake.hold.clear()
    assert is_late or fake.hung_up.wait(5)


def test_stopping_a_command_that_runs(chat, connection, fake, folder):
    claude(connection)
    shutil.copy(REAL_DATA_DIR / "titanic.csv", folder)
    fake.script = [[("clean_file", {"file": "titanic.csv"}), ("analyze_file", {"file": "titanic.csv"})], "Fine."]
    chat.say("Clean and analyze it")
    wait_until(lambda: chat.workspace.running)
    chat.stop()
    log = finish(chat)
    assert [e.get("state", e.get("kind")) for e in log[1:]] == ["stopped", "stopped", "stopped"] and not (folder / "titanic_cleaned_results").exists()
    assert ask(chat, "Then leave it")[-1]["text"] == "Fine."
    assert results(fake.requests[-1])[:2] == ["The person pressed Stop before this was done."] * 2


def wait_until(is_so):
    until = time.monotonic() + 20
    while not is_so():
        assert time.monotonic() < until
        time.sleep(0.01)


@pytest.mark.parametrize(("refusal", "words", "way_out"), [
    (Refuse(401, "authentication_error", "invalid x-api-key"), "doesn't accept this key", "connect"),
    (Refuse(400, "invalid_request_error", "Your credit balance is too low to access the Anthropic API."), "no credit left", "credit"),
    (Refuse(402, "billing_error", "There's an issue with your billing"), "no credit left", "credit"),
    (Refuse(400, "invalid_request_error", "You have reached your specified API usage limits."), "spending limit", "credit"),
    (Refuse(400, "invalid_request_error", "In order to access this model, your organization or workspace must have data retention enabled."), "Choose Sonnet 5.6", "connect"),
    (Refuse(404, "not_found_error", "model: claude-opus-5-6"), "Choose another model", "connect"),
    (Refuse(413, "request_too_large", "Request exceeds the maximum size"), "Request exceeds the maximum size", "again"),
    ({"text": "Half a", "break_off": True}, "broke off", "again"),
    ({"text": "Half an answer", "stop_reason": "max_tokens"}, "too long", "again"),
    ({"text": "", "stop_reason": "model_context_window_exceeded"}, "Start a new one", "new"),
])
def test_what_goes_wrong_is_said_in_plain_words(chat, connection, fake, refusal, words, way_out):
    claude(connection)
    fake.script = [refusal, "Now it works."]
    problem = ask(chat, "How much?")[-1]
    assert problem["kind"] == "problem" and words in problem["text"] and problem["way_out"] == way_out
    assert KEY not in json.dumps(chat.log)
    chat.again()
    assert finish(chat)[-1]["text"] == "Now it works." and "problem" not in [e.get("kind") for e in chat.log]
    assert len(fake.requests[-1]["messages"]) == 1


@pytest.mark.parametrize(("refusal", "words", "way_out"), [
    (Refuse(404, "", "model 'qwen3.5:4b' not found"), "isn't on this computer any more", "connect"),
    (Refuse(500, "", "model requires more system memory (6.1 GiB) than is available (3.0 GiB)"), "more memory", "connect"),
    (Refuse(400, "", "qwen3.5:4b does not support tools"), "can only talk", "connect"),
    (Refuse(500, "", "something else"), "something else", "again"),
    ({"text": "Half an answer", "stop_reason": "length"}, "too long", "again"),
])
def test_what_goes_wrong_with_a_free_model(chat, connection, fake, refusal, words, way_out):
    local(connection)
    fake.script = [refusal, "Now it works."]
    problem = ask(chat, "How much?")[-1]
    assert problem["kind"] == "problem" and words in problem["text"] and problem["way_out"] == way_out
    chat.again()
    assert finish(chat)[-1]["text"] == "Now it works."
    connection.made[1].ollama.address = app_ai.urlsplit("http://127.0.0.1:9")
    assert "Ollama isn't running" in ask(chat, "And now?")[-1]["text"]


def test_a_connection_that_breaks_while_stopping_is_no_problem(chat, connection, fake, monkeypatch):
    claude(connection)
    fake.hold.set()
    fake.script = ["This will never be complete."]

    def breaks(self, *args):
        wait_until(lambda: args[5]())
        raise app_ai.AiProblem("Claude can't be reached.")

    monkeypatch.setattr(app_ai.Claude, "ask", breaks)
    chat.say("Hello")
    chat.stop()
    assert finish(chat)[-1]["text"] == "Stopped."


def test_busy_servers_are_asked_again_by_themselves(chat, connection, fake):
    claude(connection)
    fake.script = [Refuse(529, "overloaded_error", "Overloaded"), "Here I am."]
    assert ask(chat, "Hello")[-1]["text"] == "Here I am."


def test_a_refused_question_does_not_spoil_the_next_one(chat, connection, fake):
    claude(connection)
    fake.script = ["Hello.", {"text": "", "stop_reason": "refusal"}, "Of course."]
    ask(chat, "Hello")
    assert ask(chat, "Something terrible")[-1]["way_out"] == "refused"
    assert ask(chat, "Something nice")[-1]["text"] == "Of course."
    assert "terrible" not in json.dumps(fake.requests[-1])
    chat.new()
    fake.script = [{"text": "", "stop_reason": "refusal"}, "Of course."]
    ask(chat, "Something terrible")
    ask(chat, "Something nice")
    assert "- sales.csv" in fake.requests[-1]["messages"][0]["content"][0]["text"]       # it is told about the files again


def test_an_unusable_answer_is_asked_for_again(chat, connection, fake):
    claude(connection)
    broken = {"text": "Let me", "tools": [("calculate", {"file": "sales.csv"})], "stop_reason": "schema_enforcement_failed"}
    fake.script = [broken, "Good."]
    assert [(e["text"], e["state"]) for e in ask(chat, "Hello")] == [("Let me", "failed"), ("Good.", "done")]
    fake.script = [broken] * 3
    assert "made no sense" in ask(chat, "Hello")[-1]["text"]


def test_a_model_that_writes_its_tools_down_or_repeats_itself(chat, connection, fake):
    local(connection)
    total = {"name": "calculate", "arguments": {"file": "sales.csv", "what": ["total amount"]}}
    fake.script = [f"<tool_call>\n{json.dumps(total)}\n</tool_call>", [("calculate", total["arguments"])], "It is 1,350.50.", '{"not": "a tool"}', "", ""]
    log = ask(chat, "How much?")
    assert [(e["who"], e["state"]) for e in log] == [("step", "done"), ("ai", "done")] and log[-1]["text"] == "It is 1,350.50."
    assert "You have this result already" in fake.requests[2]["messages"][-1]["content"]
    assert ask(chat, "What?")[-1]["text"] == '{"not": "a tool"}'
    assert ask(chat, "What?")[-1]["text"] == "The AI gave no answer in words."
    claude(connection)
    assert ask(chat, "What?")[-1]["text"] == "The AI gave no answer in words."
    fake.script = ["Here I am."]
    chat.again()
    assert finish(chat)[-1]["text"] == "Here I am." and len(fake.requests[-1]["messages"]) == 1


def test_a_mistake_in_pandexai_does_not_end_the_chat(chat, connection, fake, monkeypatch):
    claude(connection)
    monkeypatch.setattr(app_chat, "brief", lambda report, room: 1 / 0)
    fake.script = [[("calculate", {"file": "sales.csv", "what": ["total amount"]})], "It didn't work."]
    assert ask(chat, "How much?")[-1]["text"] == "It didn't work." and results(fake.requests[-1]) == ["division by zero"]
    monkeypatch.setattr(app_chat, "unknown_numbers", lambda *a: 1 / 0)
    fake.script = ["Hello"]
    assert "Something went wrong inside PandexAI" in ask(chat, "Hello")[-1]["text"]
    monkeypatch.undo()
    fake.script = ["Hello"]
    assert ask(chat, "Hello?")[-1]["text"] == "Hello"


def test_what_an_answer_costs(chat, connection, fake):
    claude(connection)
    fake.script = ["Hello."]
    ask(chat, "Hello")
    # The stand-in always reads 100 tokens, keeps 1,000, reads 5,000 kept ones again, and writes 200.
    assert chat.cost == pytest.approx((100 * 4 + 1000 * 5 + 5000 * 0.2 + 200 * 20) / 1e6) and chat.length == 6300
    fake.script = [{"text": "Too long", "stop_reason": "max_tokens"}]
    ask(chat, "Hello")
    assert chat.cost == pytest.approx(2 * 0.0104)                                 # paid for, even if it was of no use


def test_it_does_not_go_on_forever(chat, connection, fake):
    claude(connection)
    fake.script = [[("nothing", {})]] * (app_chat.MAX_ROUNDS - 1) + ["That is all."]
    assert ask(chat, "Go on")[-1]["text"] == "That is all."
    assert [r["tool_choice"]["type"] for r in fake.requests[-2:]] == ["auto", "none"]


def test_corrections_by_hand_are_safe_from_the_ai(chat, connection, fake, folder):
    claude(connection)
    chat.workspace.run("clean", ["sales.csv"])
    clean = folder / "sales_cleaned_results" / "cleaned.xlsx"
    pd.read_excel(clean).assign(amount=5).to_excel(clean, index=False)
    fake.script = [[("clean_file", {"file": "sales.csv"})], "It was changed by hand, so I left it."]
    ask(chat, "Clean it")
    assert "changed the earlier result by hand" in results(fake.requests[1])[0] and set(pd.read_excel(clean)["amount"]) == {5}


def test_dashboards(chat, connection, fake, folder):
    claude(connection)
    (folder / "secret.png").write_bytes(b"\x89PNG not for a dashboard")
    chat.workspace.save_settings({"color": "#aa3355"})
    fake.script = [
        [("make_dashboard", {"file": "sales.csv", "title": "Sales", "charts": ["total amount", "logo: secret.png"]})],
        [("make_dashboard", {"file": "sales.csv", "title": "Sales", "charts": ["total amount", "Regions: total amount by region"], "filters": ["region"]})],
        "There it is.",
    ]
    log = ask(chat, "Make a dashboard")
    assert [e["state"] for e in log if e["who"] == "step"] == ["failed", "done"] and "isn't a chart" in results(fake.requests[1])[0]
    [info] = chat.workspace.dashboards()
    assert log[1]["dashboard"] == info["id"] and chat.workspace.layout(info["id"]) == {
        "charts": ["total amount", "Regions: total amount by region"], "filters": ["region"], "settings": {"title": "Sales", "color": "#aa3355"}}

    fake.script = [
        [("change_dashboard", {"dashboard": info["id"], "charts": ["total amount", "total amount by town"]})],
        [("change_dashboard", {"dashboard": info["id"], "charts": ["total amount by month as columns", "total amount"], "title": "Our sales"})],
        [("look_at_dashboard", {"dashboard": "our SALES"}), ("look_at_dashboard", {"dashboard": "Other"}), ("compare", {"files": []})], "Done.",
    ]
    log = ask(chat, "Show the months instead", "dashboard", info["id"])
    assert "Regions: total amount by region" in fake.requests[3]["messages"][-1]["content"][0]["text"]
    assert [e["state"] for e in log if e["who"] == "step"] == ["failed", "done", "done", "failed", "failed"]
    assert "Our sales" in results(fake.requests[-1])[1] and "1 to 2 files" in results(fake.requests[-1])[2]
    assert chat.workspace.layout(info["id"])["charts"] == ["total amount by month as columns", "total amount"] and chat.workspace.dashboards()[0]["title"] == "Our sales"
    page = chat.workspace.page(info["id"]).decode()
    assert '"color":"#aa3355"' in page and "1350.5" in results(fake.requests[-1])[0]
    (folder / ".pandex" / "app" / "dashboards" / info["id"] / "facts.json").unlink()              # one from an older version
    assert [v["visual"] for v in chat.workspace.dashboard_facts(info["id"])["visuals"]] == ["total amount by month as columns", "total amount"]


def test_preparing_a_table(chat, connection, fake, folder):
    claude(connection)
    fake.script = [[("prepare_file", {"file": "sales.csv", "steps": ["remove duplicates", "add tax = [amount] * 0.19"]})], "Done."]
    *_before, step, _answer = ask(chat, "Add the tax")
    made = "sales_prepared_results/prepared.xlsx"
    assert (step["state"], step["made"], step["about"]) == ("done", made, "4 rows, 5 columns") and "report" not in step
    told = json.dumps(fake.requests[-1])
    assert "remove duplicates" in told and "The first rows" in told

    # More steps come on top of the ones it has. Beginning again with the original would lose them.
    fake.script = [[("prepare_file", {"file": "sales.csv", "steps": ["sort by amount"]})], [("prepare_file", {"file": made, "steps": ["sort by amount"]})], "Sorted."]
    log = ask(chat, "Sort it")
    assert [e["state"] for e in log if e["who"] == "step"] == ["failed", "done"] and chat.prepare.open({"file": made})["steps"] == ["remove duplicates", "add tax = [amount] * 0.19", "sort by amount"]
    assert "has a prepared version already" in json.dumps(fake.requests[-2])
    pd.DataFrame({"mine": [1]}).to_excel(folder / made, index=False)
    fake.script = [[("prepare_file", {"file": made, "steps": ["trim"]})], "I left it."]
    assert ask(chat, "And tidy it")[0]["state"] == "failed" and pd.read_excel(folder / made).columns.tolist() == ["mine"]


def test_questions_in_sql(chat, connection, fake, folder):
    pytest.importorskip("duckdb")
    claude(connection)
    query = "select upper(region) as area, sum(amount) as sold from sales group by all order by area"
    fake.script = [[("ask_sql", {"query": query})], "The north sold for 150.50."]
    step, answer = ask(chat, "Per region?")
    assert step["query"] == query and step["about"] == "2 rows" and "unsure" not in answer and "made" not in step
    fake.script = [[("ask_sql", {"query": "delete from sales"})], [("ask_sql", {"query": query, "save_as": "Regions"})], "It is in a file now."]
    log = ask(chat, "Keep it")
    assert [e["state"] for e in log if e["who"] == "step"] == ["failed", "done"] and log[1]["made"] == "Regions.csv" and (folder / "Regions.csv").exists()
    fake.script = ["Hello"]
    ask(chat, "Hello")
    assert "Regions.csv (the answer to a question in SQL)" in json.dumps(fake.requests[-1])


def test_linked_tables_and_alerts(chat, connection, fake, folder):
    claude(connection)
    (folder / "regions.csv").write_text("region,manager,country\nNorth,Anna,Norway\nSouth,Ben,Italy\nEast,Cleo,Poland\n")
    sales = pd.read_csv(folder / "sales.csv").assign(region=["North", "North", "South", "South", "South"])
    sales.to_csv(folder / "sales.csv", index=False)
    chat.workspace.links.add({"links": [{"table": "sales.csv", "column": "region", "to": "regions.csv", "to_column": "region"}]})
    alert = {"file": "sales", "what": "total amount", "per": "month", "test": "below", "limit": 500, "title": "Weak month"}
    fake.script = [
        [("make_dashboard", {"file": "sales.csv", "title": "Managers", "charts": ["total amount by manager", "map of total amount by country"]})],
        [("set_alert", {**alert, "limit": True}), ("set_alert", {**alert, "test": "change", "per": "all"}), ("set_alert", alert), ("set_alert", {**alert, "per": "all", "only": ["manager = Anna"], "title": "Anna"})],
        [("set_alert", {**alert, "limit": 400})], "Done.",
    ]
    log = ask(chat, "Who sells most? And tell me about weak months")
    first = fake.requests[0]["messages"][0]["content"][0]["text"]
    assert "Linked tables: \n- sales.csv with regions\n- regions.csv with sales" in first
    assert [e["state"] for e in log if e["who"] == "step"] == ["done", "failed", "done", "done", "failed"]
    assert "Ben" in results(fake.requests[1])[0]
    refused, no_past, made, only = results(fake.requests[2])
    assert "limit has to be of the type number" in refused and "a number per day" in no_past and "It rings already" in made and "on this computer" in made and "150.5" in only
    kept = {a["name"]: a for a in chat.alerts.public()["alerts"]}
    assert set(kept) == {"Weak month", "Anna"} and kept["Anna"]["only"] == ["manager = Anna"] and kept["Weak month"]["per"] == "month"
    assert log[2]["alert"] == kept["Weak month"]["id"] and log[2]["title"] == "Weak month" and "below 500" in log[2]["about"]


def test_key_figures_forecasts_and_statistics(chat, connection, fake, folder):
    claude(connection)
    days = pd.date_range("2024-01-01", "2025-06-30")
    pd.DataFrame({"day": days.strftime("%Y-%m-%d"), "customer": [f"C{i % 40}" for i in range(len(days))], "region": ["North" if i % 3 else "South" for i in range(len(days))], "amount": [100 + (i % 7) * 5 + (30 if i % 3 else 0) for i in range(len(days))]}).to_csv(folder / "orders.csv", index=False)
    fake.script = [
        [("define_figure", {"file": "orders.csv", "name_of_it": "Average order", "formula": "total amount / number of rows", "unit": "€"}), ("define_figure", {"file": "orders.csv", "name_of_it": "Wrong", "formula": "total nothing", "unit": ""})],
        [("calculate", {"file": "orders.csv", "what": ["Average order"]}), ("look_ahead", {"file": "orders.csv", "what": "total amount", "per": "month", "steps": 2, "only": []})],
        [("compare_groups", {"file": "orders.csv", "what": "amount", "between": "region", "value": "", "only": []}), ("what_influences", {"file": "orders.csv", "what": "amount", "value": "", "only": []}), ("look_at_customers", {"file": "orders.csv", "only": []})], "Done.",
    ]
    log = ask(chat, "Explain my sales")
    assert [e["state"] for e in log if e["who"] == "step"] == ["done", "failed", "done", "done", "done", "done", "done"]
    kept, refused = results(fake.requests[1])
    average, ahead = results(fake.requests[2])
    groups, influences, customers = results(fake.requests[3])
    assert "Average order is kept" in kept and "nothing" in refused and [f["name"] for f in chat.figures.public()["figures"]] == ["Average order"]
    assert '"units":{"Average order":"€"}' in average and '"low":' in ahead and '"tried_out":' in ahead
    assert '"says":"real"' in groups and '"explained_percent"' in influences and '"came_back"' in customers
    ask(chat, "And now?")
    assert "Average order = total amount / number of rows" in "".join(part["text"] for m in fake.requests[-1]["messages"] if m["role"] == "user" for part in m["content"] if part["type"] == "text")


def test_only_known_sources_are_fetched_again(chat, connection, fake, folder, monkeypatch):
    claude(connection)
    fetched = []
    monkeypatch.setattr(chat.sources, "public", lambda: {"sales.csv": {"kind": "web", "from": "example.com"}, "other.csv": {"kind": "sql", "from": ["sales.csv"]}})
    monkeypatch.setattr(chat.sources, "refresh", lambda file, run: fetched.append(file) or {"row_count": 9})
    (folder / "other.csv").write_text("a,b\n1,2\n")
    fake.script = [[("refresh_file", {"file": "sales.csv"})], [("refresh_file", {"file": "other.csv"})], [("refresh_file", {"file": "https://example.com/a.csv"})], "Fresh."]
    log = ask(chat, "Get the newest numbers")
    assert fetched == ["sales.csv"] and [e["state"] for e in log if e["who"] == "step"] == ["done"] + ["failed"] * 2 and log[0]["made"] == "sales.csv"
    assert "sales.csv (from example.com, can be fetched again)" in json.dumps(fake.requests[0])


def test_changing_the_ai_starts_a_new_memory(chat, connection, fake, folder, monkeypatch):
    claude(connection)
    fake.script = ["I am Claude."] * 2 + ["I am local."]
    ask(chat, "Who are you?")
    claude(connection, "claude-haiku-5-5")
    ask(chat, "And now?")
    assert len(fake.requests[-1]["messages"]) == 3 and fake.requests[-1]["model"] == "claude-haiku-5-5"
    local(connection)
    assert [e.get("kind") for e in ask(chat, "And now?")] == [None, None] and [e.get("kind") for e in chat.log].count("break") == 1
    assert len(fake.requests[-1]["messages"]) == 2 and "Files" in fake.requests[-1]["messages"][1]["content"]

    monkeypatch.setattr(app_chat, "EDITION", "newer")       # PandexAI was updated, with other instructions
    fake.script = ["Hello."]
    ask(chat_in(folder, connection), "Hello")
    assert len(fake.requests[-1]["messages"]) == 2


def test_a_new_chat_and_back_again(chat, connection, fake):
    claude(connection)
    fake.script = ["Hello.", "Still here."]
    ask(chat, "Hello")
    chat.new()
    assert chat.log == chat.history == [] and chat.summary()["can_undo"] and chat.cost == 0
    chat.undo_new()
    assert len(chat.log) == 2 and ask(chat, "Are you there?")[-1]["text"] == "Still here."
    assert len(fake.requests[-1]["messages"]) == 3


def test_two_windows_and_one_that_comes_late(chat, connection, fake):
    claude(connection)
    fake.hold.set()
    fake.script = ["One two three"]
    chat.say("Count")
    seen = []
    watchers = [threading.Thread(target=lambda: seen.append(list(chat.follow()))) for _ in range(2)]
    [w.start() for w in watchers]
    wait_until(lambda: fake.requests)
    fake.hold.clear()
    [w.join(20) for w in watchers]
    for events in seen:
        log = list(events[0]["chat"]["log"])
        for event in events[1:]:
            if "entry" in event:
                log[event["at"]:event["at"] + 1] = [event["entry"]]
            elif "more" in event:
                log[event["at"]] = {**log[event["at"]], "text": log[event["at"]]["text"] + event["more"]}
        assert [(e["who"], e["text"]) for e in log] == [("person", "Count"), ("ai", "One two three")]
    assert len(list(chat.follow())) == 2                      # nothing is going on any more


# ---------------------------------------------------------------- the tools


def test_every_tool_does_what_a_button_does():
    assert {t["step"] for t in TOOLS} == {*COMMANDS, "dashboard", "prepare", "sql", "fetch", "alerts", "figures"}
    for tool in TOOLS:
        _self, _step, _room, *wanted = inspect.signature(getattr(Chat, f"_{tool['name']}")).parameters.values()
        assert [p.name for p in wanted] == list(tool["schema"]["properties"]), tool["name"]
        assert [p.name for p in wanted if p.default is p.empty] == tool["schema"]["required"], tool["name"]
    # More than 24 optional fields in all tools together are too much for some models.
    assert sum(len(t["schema"]["properties"]) - len(t["schema"]["required"]) for t in TOOLS) <= 24


def test_what_a_small_model_gets_wrong():
    schema = next(t for t in TOOLS if t["name"] == "clean_file")["schema"]
    assert wrong_input(schema, {"file": "a.csv", "fill": [{"column": "x", "how": "mean"}], "day_first": True}) is None
    for given in (None, [], {}, {"file": 5}, {"file": "a", "other": 1}, {"file": "a", "day_first": "yes"}, {"file": "a", "fill": [{"column": "x"}]}, {"file": "a", "fill": [{"column": "x", "how": "magic"}]}):
        assert wrong_input(schema, given), given
    assert wrong_input({"type": "integer"}, True) and not wrong_input({"type": "integer"}, 5)
    assert wrong_input({"type": "number"}, True) and wrong_input({"type": "number"}, "5") and not wrong_input({"type": "number"}, 5) and not wrong_input({"type": "number"}, 0.5)


def test_results_are_made_short():
    report = {"output_folder": "x", "groups": [{"name": f"customer {i}", "total amount": i * 1.23456789} for i in range(5000)], "text": "x" * 5000}
    for room in (12_000, 3_500):
        text = brief(report, room)
        assert len(text) <= room and '"columns":["name","total amount"]' in text and "customer 5" in text and "rows not shown" in text and "output_folder" not in text
    assert len(brief({"a": {str(i): ["x" * 300] * 50 for i in range(100)}}, 3_500)) < 3_600
    assert brief({"ok": [1, 2.0, None, True]}, 3_500) == '{"ok":[1,2.0,null,true]}'


# ---------------------------------------------------------------- through the app's server


def test_the_whole_way_through_the_app(fake, folder, tmp_path_factory, monkeypatch):
    monkeypatch.setattr(storage, "HOME", str(tmp_path_factory.mktemp("home")))
    app = app_server.App(folder)
    app.ai.anthropic = app.ai.ollama = fake.address
    threading.Thread(target=app.server.serve_forever, daemon=True).start()
    client, seen = Client(app), []

    def call(method, path, body=None, headers=None):
        status, content, answer = client(method, path, body, headers)
        seen.append(content if isinstance(content, bytes) else json.dumps(content).encode())
        return status, content

    try:
        cookie = {"Cookie": client.usual["Cookie"]}
        for path in ("say", "stop", "new", "again", "undo", "open"):
            assert call("POST", f"/api/chat/{path}", {}, cookie)[0] == 403                        # another web page
        for path in ("connect", "disconnect", "look", "download"):
            assert call("POST", f"/api/ai/{path}", {}, {})[0] == 403
        assert [call("GET", path, headers={})[0] for path in ("/api/chat", "/api/ai", "/api/report?id=1")] == [403] * 3

        assert call("GET", "/api/state")[1]["ai"]["kind"] is None
        status, refused = call("POST", "/api/chat/say", {"text": "Hello"})
        assert status == 400 and refused == {"error": "Choose an AI first.", "way_out": "connect"}
        assert call("POST", "/api/ai/connect", {"kind": "claude", "model": "claude-opus-5-6", "key": KEY})[1]["name"] == "Claude Opus 5.6"

        fake.script = [[("calculate", {"file": "sales.csv", "what": ["total amount"]})], "You sold for 1,350.50."]
        assert call("POST", "/api/chat/say", {"text": "How much?", "view": {"name": "file", "value": "sales.csv"}})[0] == 200
        status, lines, answer = client("GET", "/api/chat")
        assert answer.getheader("Content-Type") == "application/x-ndjson"
        seen.append(lines)
        events = [json.loads(line) for line in lines.splitlines()]
        assert events[0]["chat"]["log"][0] == {"who": "person", "text": "How much?"} and events[-1]["summary"]["busy"] is False
        [*_others, step] = (e["report"] for e in events if "report" in e)
        assert call("GET", f"/api/report?id={step['id']}")[1]["report"]["overall"] == {"total amount": 1350.5}
        assert call("GET", "/api/reports")[1] == [] and call("GET", "/api/report?id=../../ai")[1] is None
        assert call("GET", "/api/state")[1]["ai"]["key_end"] == "0000"
        assert call("POST", "/api/ai/look", {})[1]["models"] == [{"id": "qwen3.5:4b", "size": 3.4}]
        assert call("POST", "/api/ai/disconnect", {})[1]["kind"] is None
        assert KEY.encode() not in b"".join(seen)
        # Nothing of it is in the folder with the data either.
        assert not any(KEY.encode() in p.read_bytes() for p in folder.rglob("*") if p.is_file())
    finally:
        app.server.shutdown()
        app.server.server_close()


# ---------------------------------------------------------------- the connection


def test_the_key_stays_secret(connection):
    status = claude(connection)
    assert (status["kind"], status["name"], status["key_end"]) == ("claude", "Claude Opus 5.6", "0000") and KEY not in json.dumps(status)
    with open(connection.drawer.file, encoding="utf-8") as f:
        assert KEY not in f.read()
    if os.name != "nt":
        assert stat.S_IMODE(os.stat(connection.drawer.file).st_mode) == 0o600
    again = Connection(os.path.dirname(connection.drawer.file))
    again.anthropic = connection.anthropic
    assert again.status()["key_end"] == "0000" and again.open().name == "Claude Opus 5.6"
    # Another model works without the key being typed again.
    assert again.connect({"kind": "claude", "model": "claude-sonnet-5-6"})["name"] == "Claude Sonnet 5.6"
    assert connection.status()["name"] == "Claude Sonnet 5.6"         # the app for another folder knows it too
    assert again.disconnect()["kind"] is None and not os.path.exists(connection.drawer.file)
    with pytest.raises(Problem, match="Choose an AI first"):
        again.open()


@pytest.mark.parametrize(("message", "words"), [
    ({"kind": "claude", "model": "claude-opus-5-6"}, "Paste your key"), ({"kind": "claude", "model": "claude-opus-5-6", "key": "my key is here, right?"}, "doesn't look like a key"),
    ({"kind": "claude", "model": "claude-opus-5-6", "key": KEY[:-1] + "9"}, "doesn't accept this key"), ({"kind": "claude", "model": "gpt", "key": KEY}, "Choose one"),
    ({"kind": "local", "model": "poet:1b"}, "can't work with tools"), ({"kind": "local", "model": "../../x"}, "isn't on this computer"), ({}, "Choose one"),
])
def test_a_connection_that_does_not_work_is_not_kept(connection, message, words):
    with pytest.raises(Problem, match=words):
        connection.connect(message)
    assert connection.status()["kind"] is None and not os.path.exists(connection.drawer.file)


def test_settings_of_other_programs_do_not_get_the_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "somebody else's")
    client = app_ai.Claude(KEY, "claude-opus-5-6").client
    assert str(client.base_url).startswith("https://api.anthropic.com") and client.api_key == KEY and client.auth_token is None


def test_finding_and_downloading_a_free_model(connection, fake, monkeypatch):
    fake.local = {}
    monkeypatch.setattr(app_ai, "computer_memory", lambda: 16.4)
    found = connection.look_for_local()
    assert (found["running"], found["models"], [o["id"] for o in found["offers"] if o["best"]]) == (True, [], ["qwen3.5:4b"])
    with pytest.raises(Problem):
        connection.start_download("something/else")
    fake.hold.set()
    connection.start_download("qwen3.5:4b")
    with pytest.raises(Problem, match="already"):
        connection.start_download("qwen3.5:4b")
    assert fake.pulling.wait(5)  # stopped any earlier, there would be nobody to hang up on
    connection.stop_download()
    assert fake.hung_up.wait(5) and connection.status()["download"]["state"] == "stopped" and connection.status()["kind"] is None
    fake.hold.clear()
    connection.start_download("qwen3.5:4b")
    wait_until(lambda: connection.status()["kind"] == "local")
    assert connection.status()["download"] == {"model": "qwen3.5:4b", "state": "done", "done": 5_000_000_000, "all": 5_000_000_000}
    connection.ollama = "http://127.0.0.1:9"
    assert connection.look_for_local()["running"] is False
    with pytest.raises(Problem, match="Ollama isn't running"):
        connection.connect({"kind": "local", "model": "qwen3.5:4b"})


def test_reading_and_writing_at_the_same_time(connection):
    """Windows can't replace a file that somebody is reading."""
    local(connection)
    is_over, seen = threading.Event(), set()

    def look():
        while not is_over.is_set():
            seen.add(connection.status()["model"])

    readers = [threading.Thread(target=look) for _ in range(3)]
    [r.start() for r in readers]
    try:
        for i in range(60):
            connection.drawer.change(local_model=f"model:{i % 2}")
    finally:
        is_over.set()
        [r.join() for r in readers]
    assert seen <= {"qwen3.5:4b", "model:0", "model:1"} and connection.status()["model"] == "model:1"


def test_a_local_model_gets_ready_once(chat, connection, fake):
    local(connection)
    chat.get_ready()
    chat.get_ready()
    fake.script = []
    ask(chat, "Hello")
    assert [r["options"].get("num_predict") for r in fake.requests] == [1, None]
    chat.get_ready()
    assert len(fake.requests) == 2 and fake.requests[0]["messages"][0] == fake.requests[1]["messages"][0]


def test_a_local_model_gets_ready_right_after_the_computer_was_started(monkeypatch):
    model = app_ai.Local("qwen3.5:4b", "http://127.0.0.1:9")  # nobody answers there
    monkeypatch.setattr(app_ai, "time", types.SimpleNamespace(monotonic=lambda: 5.0))
    model.get_ready("Be brief.", [])
    model.warming.join(20)


def test_a_local_model_forgets_the_oldest_questions_first():
    history = []
    for i in range(40):
        history += [{"role": "user", "content": f"question {i}"}, {"role": "assistant", "content": "", "tool_calls": []}, {"role": "tool", "tool_name": "x", "content": "y" * 3000}]
    kept = app_ai.Local._recent(history, 12_000)
    assert kept[0]["role"] == "user" and kept[-1] is history[-1] and 6 < len(kept) < 60
    huge = [{"role": "user", "content": "x"}, {"role": "tool", "content": "y" * 90_000}]
    assert app_ai.Local._recent(huge, 12_000) == huge
