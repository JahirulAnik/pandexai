import json
import os
import time

import pandas as pd
import pytest
from app_columns import Columns
from app_comments import PER_HOUR, Comments
from app_versions import Versions, _thin_out
from app_workspace import Problem, Workspace
from meanings import meaning_of, read, written


@pytest.fixture
def workspace(tmp_path):
    pd.DataFrame({"id": [1, 2, 3], "amount": [10, 20, 30]}).to_csv(tmp_path / "orders.csv", index=False)
    made = Workspace(tmp_path)
    yield made
    made.rest(everything=True)


@pytest.fixture
def versions(workspace):
    return Versions(workspace)


def change(workspace, text, seconds):
    path = os.path.join(workspace.folder, "orders.csv")
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    then = time.time() - 1000 + seconds
    os.utime(path, (then, then))


def test_every_change_is_kept_once(versions, workspace):
    assert versions.look_after() == 1 and versions.look_after() == 0
    change(workspace, "id,amount\n1,10\n2,99\n", 10)
    assert versions.look_after() == 1
    os.utime(os.path.join(workspace.folder, "orders.csv"))  # saved again without a change
    assert versions.look_after() == 0
    listed = versions.public("orders.csv")["versions"]
    assert [v["is_now"] for v in listed] == [True, False] and listed[0]["size"] == len("id,amount\n1,10\n2,99\n")
    old = versions.look({"file": "orders.csv", "id": listed[1]["id"]})
    assert old["row_count"] == 3 and old["rows"][2] == [3, 30] and [c["name"] for c in old["columns"]] == ["id", "amount"]
    assert versions.look({"file": "orders.csv", "id": listed[0]["id"]})["row_count"] == 2


def test_an_old_version_comes_back_and_the_newer_one_is_not_lost(versions, workspace):
    versions.look_after()
    change(workspace, "id,amount\n1,10\n", 10)
    first = versions.public("orders.csv")["versions"][1]["id"]
    back = versions.bring_back({"file": "orders.csv", "id": first})
    assert len(pd.read_csv(os.path.join(workspace.folder, "orders.csv"))) == 3
    versions.bring_back({"file": "orders.csv", "id": back["undo"]})
    assert len(pd.read_csv(os.path.join(workspace.folder, "orders.csv"))) == 1
    with pytest.raises(Problem, match="isn't there any more"):
        versions.bring_back({"file": "orders.csv", "id": "nothing"})


def test_what_has_changed_since_then(versions, workspace):
    versions.look_after()
    change(workspace, "id,amount\n1,10\n2,99\n4,40\n", 10)
    old = versions.public("orders.csv")["versions"][1]["id"]
    entry = versions.compare({"file": "orders.csv", "id": old})
    assert entry["command"] == "compare" and entry["files"][1] == "orders.csv" and entry["files"][0].startswith(".pandex/app/old/orders (")
    assert entry["report"]["row_count_change"] == 0 and entry["report"]["comparison_file"].startswith("orders_compared_results/")
    assert workspace.report(entry["id"])["report"] == json.loads(json.dumps(entry["report"]))
    assert workspace.result_path(entry["report"]["comparison_file"])


def test_a_removed_file_can_be_found_again(versions, workspace):
    versions.look_after()
    workspace.remove("orders.csv")
    assert [f["file"] for f in versions.lost()] == ["orders.csv"]
    known = versions.public("orders.csv")
    assert not known["exists"] and len(known["versions"]) == 1
    versions.bring_back({"file": "orders.csv", "id": known["versions"][0]["id"]})
    assert versions.lost() == [] and workspace.path("orders.csv") == "orders.csv"


def test_replacing_a_file_keeps_the_one_before(versions, workspace, tmp_path):
    new = tmp_path / "elsewhere.txt"
    new.write_text("id,amount\n7,70\n", encoding="utf-8")
    with open(new, "rb") as f:
        workspace.add("orders.csv", f, new.stat().st_size, "replace")
    assert [v["is_now"] for v in versions.public("orders.csv")["versions"]] == [True, False]


def test_an_old_version_as_a_file_of_its_own(versions, workspace):
    versions.look_after()
    number = versions.public("orders.csv")["versions"][0]["id"]
    made = versions.save_as({"file": "orders.csv", "id": number})["id"]
    assert made.startswith("orders (") and made in {f["id"] for f in workspace.files()}
    with pytest.raises(Problem, match="there already"):
        versions.save_as({"file": "orders.csv", "id": number})


def test_excel_files_and_results_too(versions, workspace):
    pd.DataFrame({"a": [1]}).to_excel(os.path.join(workspace.folder, "book.xlsx"), index=False)
    cleaned = workspace.run("clean", ["orders.csv"])["report"]["cleaned_file"]
    assert versions.look_after() == 3
    assert versions.look({"file": "book.xlsx", "id": versions.public("book.xlsx")["versions"][0]["id"]})["rows"] == [[1]]
    assert versions.public(cleaned)["versions"][0]["is_now"] and versions.lost() == []


def test_the_newest_ten_stay_and_the_older_ones_get_fewer(monkeypatch, versions, workspace):
    listed = [{"id": str(i), "when": 1000 - i * (1 if i < 30 else 50)} for i in range(50)]
    gone = _thin_out(listed, 40)
    assert len(listed) == 40 and [v["id"] for v in listed[:10]] == [str(i) for i in range(10)] and listed[-1]["id"] == "49" and all(10 <= int(v["id"]) < 31 for v in gone)
    monkeypatch.setattr("app_versions.MOST_BYTES", 150)
    for i in range(6):
        change(workspace, f"id,amount\n{i},{i * 7}\n", 10 * i)
        versions.look_after()
    assert len(versions.public("orders.csv")["versions"]) == 2


# ---------------------------------------------------------------- what the columns mean


def test_meanings_are_read_and_written():
    text = '# comment\namount: In euros, with tax\n"Unnamed: 0": The number of the row\norders.csv / id: The number in the shop\n\nnonsense\n'
    entries = read(text)
    assert entries == [{"file": None, "column": "amount", "meaning": "In euros, with tax"}, {"file": None, "column": "Unnamed: 0", "meaning": "The number of the row"}, {"file": "orders.csv", "column": "id", "meaning": "The number in the shop"}]
    assert sorted(read(written(entries)), key=str) == sorted(entries, key=str)


def test_a_meaning_counts_for_every_file_until_one_says_otherwise(workspace):
    columns, folder = Columns(workspace), workspace.folder
    pd.DataFrame({"id": [1], "amount": [5]}).to_csv(os.path.join(folder, "returns.csv"), index=False)
    columns.keep({"file": "orders.csv", "column": "amount", "meaning": "In euros, with tax"})
    assert meaning_of("amount", "returns.csv", folder) == "In euros, with tax" and meaning_of("customers.amount", None, folder) == "In euros, with tax"
    columns.keep({"file": "returns.csv", "column": "amount", "meaning": "What was paid back"})
    assert columns.of("orders.csv", ["amount", "id"]) == {"amount": "In euros, with tax"} and columns.of("returns.csv", ["amount"]) == {"amount": "What was paid back"}
    shown = columns.look({"file": "orders.csv"})["columns"]
    assert shown[1] == {"name": "amount", "kind": "number", "examples": ["10", "20", "30"], "meaning": "In euros, with tax"}
    cleaned = workspace.run("clean", ["orders.csv"])["report"]["cleaned_file"]
    assert columns.of(cleaned, ["amount"]) == {"amount": "In euros, with tax"}
    assert workspace.run("profile", ["orders.csv"])["report"]["columns"]["amount"]["meaning"] == "In euros, with tax"
    info = workspace.make_dashboard("orders.csv", "Sales")
    assert '"meaning":"In euros, with tax"' in workspace.page(info["id"]).decode()
    columns.keep({"file": "returns.csv", "column": "amount", "meaning": ""})
    columns.keep({"file": "orders.csv", "column": "amount", "meaning": ""})
    assert columns.of("returns.csv", ["amount"]) in ({}, {"amount": "In euros, with tax"})


# ---------------------------------------------------------------- what people say


def test_comments(workspace):
    now = [1000.0]
    comments, info = Comments(workspace, clock=lambda: now[0]), workspace.make_dashboard("orders.csv", "Sales")
    comments.add(info["id"], {"text": "  Look at this\x07 ", "about": "Total amount"}, "Me")
    now[0] += 60
    listed = comments.add(info["id"], {"text": "<b>I see</b>"}, "Anna", "anna", "10.0.0.2")
    assert [(c["name"], c["text"], c["mine"]) for c in listed] == [("Me", "Look at this", False), ("Anna", "<b>I see</b>", True)]
    assert comments.counts() == {info["id"]: {"open": 2, "new": 1}} and len(comments.read(info["id"])) == 2 and comments.counts()[info["id"]]["new"] == 0
    with pytest.raises(Problem, match="Only whoever wrote it"):
        comments.change(info["id"], listed[0]["id"], "anna")
    assert comments.change(info["id"], listed[1]["id"], "anna", done=True)[1]["done"] and comments.counts()[info["id"]]["open"] == 1
    assert len(comments.change(info["id"], listed[1]["id"])) == 1
    for text, name in (("", "Anna"), ("Hello", "")):
        with pytest.raises(Problem):
            comments.add(info["id"], {"text": text}, name, "anna")
    for _ in range(PER_HOUR):
        comments.written.setdefault("x", [])
        comments.add(info["id"], {"text": "again"}, "Anna", "anna", "x")
    with pytest.raises(Problem, match="a lot at once"):
        comments.add(info["id"], {"text": "again"}, "Anna", "anna", "x")
    # They survive when the dashboard is built again, and go with it.
    workspace.refresh_dashboard(info["id"], always=True)
    assert len(comments.all(info["id"])) == 1 + PER_HOUR
