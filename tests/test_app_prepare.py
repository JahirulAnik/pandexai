"""Preparing a file in the app: looking at the table after every step, saving it, and that the saved
version follows its files."""
import os

import pandas as pd
import pytest
from app_prepare import Prepare
from app_sources import Sources
from app_workspace import Problem, Workspace

SALES = pd.DataFrame({"customer": ["Anna Lee", "Ben Kay", "Ben Kay", None], "bought": ["2025-01-05", "2025-02-06", "2025-02-06", "2025-03-01"], "amount": [10.5, 20, 20, None], "zip": ["01067", "50667", "50667", "99999"]})
STEPS = ["remove duplicates", 'add columns city from "zips.csv" by zip', "add double = [amount] * 2"]


@pytest.fixture
def prepare(tmp_path):
    SALES.to_csv(tmp_path / "sales.csv", index=False)
    pd.DataFrame({"zip": ["01067", "50667"], "city": ["Dresden", "Köln"]}).to_csv(tmp_path / "zips.csv", index=False)
    workspace = Workspace(tmp_path)
    yield Prepare(workspace)
    workspace.rest(everything=True)


def test_looking_at_every_step(prepare):
    assert prepare.open({"file": "sales.csv"}) == {"file": "sales.csv", "steps": [], "made": None}
    seen = prepare.look({"file": "sales.csv", "steps": []})
    assert seen["columns"] == [{"name": "customer", "kind": "text", "blank": 1}, {"name": "bought", "kind": "date", "blank": 0}, {"name": "amount", "kind": "number", "blank": 1}, {"name": "zip", "kind": "text", "blank": 0}]
    assert seen["rows"][0] == ["Anna Lee", "2025-01-05", 10.5, "01067"] and seen["steps"] == [{"row_count": 4, "column_count": 4, "note": None}] and seen["failed"] is None

    seen = prepare.look({"file": "sales.csv", "steps": STEPS})
    assert [s["row_count"] for s in seen["steps"]] == [4, 3, 3, 3] and seen["steps"][2]["note"] == "1 row without a match" and seen["rows"][0][-2:] == ["Dresden", 21]
    earlier = prepare.look({"file": "sales.csv", "steps": STEPS, "until": 1})
    assert earlier["column_count"] == 4 and earlier["row_count"] == 3 and len(earlier["steps"]) == 4
    assert prepare.column({"column": "city"})["common"] == [{"value": "Dresden", "count": 1}, {"value": "Köln", "count": 1}] and prepare.column({"column": "amount", "until": 0})["filled"] == 3
    with pytest.raises(Problem, match="no column 'city'"):
        prepare.column({"column": "city", "until": 1})


@pytest.mark.parametrize(("steps", "number", "words"), [
    (["trim", "remove columns nope", "trim"], 1, "'nope'"), (['add columns x from "../secret.csv" by zip'], 0, "no file '../secret.csv'"), (['add rows from "nothing.csv"'], 0, "no file 'nothing.csv'"), (["dance"], 0, "couldn't be understood"),
])
def test_a_step_that_does_not_work(prepare, steps, number, words):
    seen = prepare.look({"file": "sales.csv", "steps": steps})
    assert seen["failed"]["step"] == number and words in seen["failed"]["why"] and len(seen["steps"]) == number + 1 and seen["row_count"] == 4


def test_a_prepared_version_follows_its_files(prepare):
    workspace = prepare.workspace
    made = prepare.save({"file": "sales.csv", "steps": STEPS})
    assert made == {"id": "sales_prepared_results/prepared.xlsx", "row_count": 3} and workspace.reports() == []
    assert {f["id"]: f["steps"] for f in workspace.files()}[made["id"]] == ["prepared"] and os.listdir(os.path.join(workspace.store, "incoming")) == []
    assert Sources(workspace).public()[made["id"]]["from"] == ["sales.csv", "zips.csv"] and Sources(workspace).public()[made["id"]]["steps"] == 3
    for file in ("sales.csv", made["id"]):
        assert prepare.open({"file": file}) == {"file": "sales.csv", "steps": STEPS, "made": made["id"]}

    pd.DataFrame({"zip": ["01067", "50667", "99999"], "city": ["Dresden", "Köln", "Bonn"]}).to_csv(os.path.join(workspace.folder, "zips.csv"), index=False)
    assert [row[4] for row in workspace.preview(made["id"])["rows"]] == ["Dresden", "Köln", "Bonn"]
    SALES.head(1).to_csv(os.path.join(workspace.folder, "sales.csv"), index=False)
    assert workspace.preview(made["id"])["row_count"] == 1 and prepare.look({"file": "sales.csv", "steps": STEPS})["row_count"] == 1

    # Somebody corrects the result in Excel. Saving again asks first.
    pd.DataFrame({"mine": [1]}).to_excel(os.path.join(workspace.folder, made["id"]), index=False)
    assert prepare.save({"file": "sales.csv", "steps": ["trim"]}) == {"id": made["id"], "changed_by_hand": True}
    assert prepare.save({"file": "sales.csv", "steps": ["trim"], "replace": True})["row_count"] == 1


def test_what_is_refused(prepare):
    for message, words in (({"file": "sales.csv", "steps": []}, "Add a step"), ({"file": "sales.csv", "steps": "trim"}, "didn't arrive"), ({"file": "sales.csv", "steps": ["dance"]}, r"Step 1 \(dance\)")):
        with pytest.raises(Problem, match=words):
            prepare.save(message)
    for action in (prepare.look, prepare.save):
        with pytest.raises(Problem, match="isn't in the folder"):
            action({"file": "../sales.csv", "steps": ["trim"]})
    assert {"name": "if", "example": 'if([amount] > 100, "big", "small")'} in prepare.functions()["functions"]
