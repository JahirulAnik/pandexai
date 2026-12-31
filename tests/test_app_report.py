"""What the app says about a result, in plain words. The sentences are made by web/report.js from
the same reports the AI gets, so these tests run the real commands on real data, and read them."""
import json
import re
import shutil
import subprocess

import pytest
from app_workspace import COMMANDS, Workspace
from conftest import FIXTURES_DIR, REAL_DATA_DIR, SCRIPTS_DIR

RUN = """
const {explain} = require(process.argv[1]);
const {entries, language} = JSON.parse(require("fs").readFileSync(0, "utf8"));
console.log(JSON.stringify(entries.map(entry => explain(entry, language))));
"""


def explain(entries, language="en"):
    if shutil.which("node") is None:
        pytest.skip("needs Node.js")
    proc = subprocess.run(["node", "-e", RUN, str(SCRIPTS_DIR / "web" / "report.js")], input=json.dumps({"entries": entries, "language": language}),
                          capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def words(value):
    """Every text in an explanation."""
    if isinstance(value, str):
        return [value]
    return [text for part in (value.values() if isinstance(value, dict) else value if isinstance(value, list) else []) for text in words(part)]


def check(entry, told, folder):
    assert re.search(r"[.]$", told["headline"]) and told["step"] and told["about"]
    for text in words(told):
        assert not re.search(r"undefined|NaN|\bnull\b|\[object|Infinity|\bNone\b.*None", text), text
        assert "—" not in text and "!" not in text, text
    for file in told["files"]:
        assert (folder / file["id"]).exists(), file
    for section in told["sections"]:
        assert section.get("text") or section.get("table") or (folder / section["page"]).exists(), section["title"]
        for row in (section.get("table") or {"rows": []})["rows"]:
            assert len(row) == len(section["table"]["head"]), section["title"]


def run(tmp_path, command, *files, **options):
    for file in files:
        source = next(p for p in (REAL_DATA_DIR / file, FIXTURES_DIR / file, SCRIPTS_DIR / "web" / "example" / file, tmp_path / file) if p.exists())
        if source.parent != tmp_path:
            shutil.copy(source, tmp_path)
    return Workspace(tmp_path).run(command, list(files), options)


CASES = [
    ("clean", ["example_orders.csv"], {}), ("clean", ["uci_automobile.csv"], {}), ("clean", ["test_all_cases_v2.csv"], {}),
    ("gather", ["northwind_orders.csv", "northwind_customers.csv"], {}), ("gather", ["titanic.csv", "uci_automobile.csv"], {}),
    ("profile", ["uci_adult_sample.csv"], {}), ("profile", ["test_all_cases_v2.csv"], {}), ("analyze", ["northwind_orders.csv"], {}), ("analyze", ["titanic.csv"], {}),
    ("validate", ["example_orders.csv"], {}), ("validate", ["titanic.csv"], {"rules": ["Age >= 18", "Name is unique", "Fare is a number"]}),
    ("compare", ["northwind_orders.csv"], {}), ("compare", ["example_orders.csv"], {"period": "quarter"}),
    ("calculate", ["example_orders.csv"], {"what": ["total amount", "number of rows"], "by": ["month"]}),
    ("calculate", ["example_orders.csv"], {"what": ["total amount"], "by": ["customer_id"], "bottom": 5, "only": ["month >= 2025-06"], "save": "Small customers"}),
    ("calculate", ["example_orders.csv"], {"what": ["average amount"], "by": ["month", "region"]}), ("calculate", ["example_orders.csv"], {"by": ["region", "payment"]}),
    ("calculate", ["titanic.csv"], {"rows": True, "sort": "Fare", "top": 3}), ("calculate", ["titanic.csv"], {"rows": True, "only": ["Age is blank"]}),
    ("calculate", ["titanic.csv"], {"what": ["average Age, highest Fare"]}), ("calculate", ["titanic.csv"], {"only": ["Age > 200", "Sex = male"]}),
    ("forecast", ["example_orders.csv"], {"what": "total amount", "per": "month", "steps": 3}), ("forecast", ["northwind_orders.csv"], {"per": "week", "only": ["ShipCountry = Germany"]}),
    ("difference", ["example_orders.csv"], {"what": "amount", "between": "region"}), ("difference", ["titanic.csv"], {"what": "Survived", "between": "Sex", "value": "1"}), ("difference", ["titanic.csv"], {"what": "Embarked", "between": "Pclass"}),
    ("influences", ["titanic.csv"], {"what": "Survived"}), ("influences", ["uci_automobile.csv"], {"what": "price"}), ("customers", ["example_orders.csv"], {}), ("customers", ["northwind_orders.csv"], {"customer": "CustomerID"}),
    ("anomalies", ["example_orders.csv", "example_customers.csv"], {}), ("anomalies", ["openflights_airlines.csv"], {}),
]


@pytest.mark.parametrize(("command", "files", "options"), CASES, ids=lambda v: v if isinstance(v, str) else None)
def test_real_reports_become_plain_sentences(command, files, options, tmp_path):
    entry = run(tmp_path, command, *files, **options)
    [told], [german] = explain([entry]), explain([entry], "de")
    check(entry, told, tmp_path)
    assert len(words(told)) == len(words(german))


def test_every_command_can_be_explained():
    text = (SCRIPTS_DIR / "web" / "report.js").read_text(encoding="utf-8")
    listed = re.search(r"const EXPLAIN = \{(.+?)\}", text)[1]
    assert set(re.findall(r"(\w+):", listed)) == set(COMMANDS)
    page = (SCRIPTS_DIR / "web" / "app.js").read_text(encoding="utf-8")
    tools = re.search(r"const TOOLS = \{(.+?)\n  \};", page, re.DOTALL)[1]
    assert set(re.findall(r"^    (\w+): \{", tools, re.MULTILINE)) == {*COMMANDS, "dashboard", "prepare", "store", "pivot"}


def test_the_numbers_are_the_ones_from_the_report(tmp_path):
    entry = run(tmp_path, "clean", "example_orders.csv")
    report, [told] = entry["report"], explain([entry])
    filled = sum(c.get("missing_values_filled", 0) for c in report["columns_cleaned"].values())
    assert told["headline"].startswith(f"{report['duplicate_rows_removed']} duplicate rows removed, {report['empty_rows_removed']} empty rows removed, {filled} blanks filled")
    assert told["detail"] == f"{report['original_row_count']} rows before, {report['final_row_count']} now."
    assert [f["name"] for f in told["files"]] == ["cleaned.xlsx", "duplicates.xlsx", "conflicts.xlsx", "missing_values.xlsx", "empty_rows.xlsx"]
    assert told["next"][0] == {"tool": "dashboard", "file": report["cleaned_file"], "label": "Make a dashboard from the clean file"}


@pytest.mark.parametrize(("options", "headline"), [
    ({"what": ["total amount"]}, "The total amount is 1,250.50."),
    ({"what": ["number of different region"], "only": ["amount > 90"]}, "The number of different regions is 2."),
    ({}, "The file has 4 rows."),
    ({"only": ["region = north"]}, "2 rows meet the condition."),
    ({"only": ["region = north", "amount > 5000"]}, "No row meets all of these conditions."),
    ({"what": ["total amount"], "by": ["region"]}, "“South” is at the top with a total amount of 1,100."),
    ({"what": ["average amount"], "by": ["region"], "bottom": 1}, "“North” is at the bottom with an average amount of 75.25."),
    ({"by": ["month"]}, "January 2025 is at the top with 3 rows."),
    ({"what": ["total amount"], "by": ["month", "region"]}, "“South” in January 2025 is at the top with a total amount of 1,000."),
    ({"rows": True, "sort": "amount", "top": 1}, "The row with the highest “amount”."),
    ({"rows": True, "only": ["month = 2025-02"]}, "1 row meets the condition."),
])
def test_what_was_calculated_in_one_sentence(tmp_path, options, headline):
    (tmp_path / "sales.csv").write_text("day,region,amount\n2025-01-01,North,100\n2025-01-15,North,50.5\n2025-01-31,South,1000\n2025-02-28,South,100\n")
    entry = run(tmp_path, "calculate", "sales.csv", **options)
    [told] = explain([entry])
    check(entry, told, tmp_path)
    assert told["headline"] == headline


def test_two_versions_of_a_file(tmp_path):
    (tmp_path / "old.csv").write_text("id,price,name\n1,3,Tea\n2,9,Mug\n3,4,Pan\n")
    (tmp_path / "new.csv").write_text("id,price,name\n1,3.5,Tea\n2,9,Cup\n4,8,Pot\n")
    entry = run(tmp_path, "compare", "old.csv", "new.csv")
    [told] = explain([entry])
    check(entry, told, tmp_path)
    assert told["headline"] == "2 rows changed, 1 is new and 1 is gone."
    [same] = explain([run(tmp_path, "compare", "old.csv", "old.csv")])
    assert same["headline"] == "Nothing changed between the two files."
    totals = next(s for s in told["sections"] if s["title"] == "The numbers")["table"]["rows"]
    assert totals[0][0]["text"] == "Average price"       # prices are never added up


def test_files_that_are_linked_in_different_ways(tmp_path):
    (tmp_path / "orders.csv").write_text("order_id,customer_id,product_id,amount\n1,C1,P1,10\n2,C2,P2,20\n3,C9,P1,30\n4,,P3,5\n5,C1,P2,7\n")
    (tmp_path / "customers.csv").write_text("customer_id,name,city\nC1,Ann,Rome\nC2,Ben,Oslo\nC3,Cid,Bern\n")
    (tmp_path / "products.csv").write_text("product_id,product,price\nP1,Tea,3\nP2,Mug,9\nP3,Pan,4\n")
    (tmp_path / "payments.csv").write_text("customer_id,paid\nC1,5\nC1,6\nC2,7\nC2,1\n")
    entry = run(tmp_path, "gather", "orders.csv", "customers.csv", "products.csv", "payments.csv")
    [told] = explain([entry])
    check(entry, told, tmp_path)
    assert told["headline"] == "3 files are one table now, with 6 rows."
    assert any(note["text"].startswith("payments.csv is on its own sheet.") for note in told["notes"])
    entry = run(tmp_path, "anomalies", "orders.csv", "customers.csv")
    [told] = explain([entry])
    check(entry, told, tmp_path)
    assert told["headline"] == "1 row in orders.csv points to a “customer_id” that isn't in customers.csv."


def test_unclear_dates_offer_to_read_them_the_other_way(tmp_path):
    (tmp_path / "dates.csv").write_text("day,amount\n05/06/2024,1\n07/08/2024,2\n01/02/2024,3\n")
    [told] = explain([run(tmp_path, "clean", "dates.csv")])
    assert told["notes"][0]["action"] == {"label": "Read them as day first", "options": {"day_first": True}}


def test_a_file_without_rows(tmp_path):
    (tmp_path / "empty.csv").write_text("a,b\n")
    for command in ("clean", "profile", "analyze", "validate", "compare"):
        [told] = explain([run(tmp_path, command, "empty.csv")])
        assert told["headline"] == "This file has column names but no rows." and told["sections"] == []


def test_how_the_text_of_the_ai_is_read():
    if shutil.which("node") is None:
        pytest.skip("needs Node.js")

    def read(code):
        proc = subprocess.run(["node", "-e", f"const {{blocks, inline, money}} = require(process.argv[1]); console.log(JSON.stringify({code}))", str(SCRIPTS_DIR / "web" / "chat.js")],
                              capture_output=True, text=True, encoding="utf-8")
        assert proc.returncode == 0, proc.stderr
        return json.loads(proc.stdout)

    text = "Your best customer is **C005**.\nReally.\n\n### Then\n- one\n- two\n   goes on\n\n- three\n1. first\n2) second\n\n| a | b |\n|---|:-:|\n| 1 | 2 |\n\n<b>Bye</b>"
    assert read(f"blocks({json.dumps(text)})") == [
        {"kind": "p", "text": "Your best customer is **C005**.\nReally."}, {"kind": "p", "text": "**Then**"}, {"kind": "ul", "items": ["one", "two goes on", "three"]},
        {"kind": "ol", "items": ["first", "second"]}, {"kind": "table", "rows": [["a", "b"], ["1", "2"]]}, {"kind": "p", "text": "<b>Bye</b>"}]
    pieces = read('inline("Up **47% to 1,234** from `47` or 1,234.5 and 147", ["47", "1,234"])')
    assert [(p["text"], p["strong"], p["unsure"]) for p in pieces] == [
        ("Up ", False, False), ("47", True, True), ("% to ", True, False), ("1,234", True, True), (" from ", False, False), ("47", False, True), (" or 1,234.5 and 147", False, False)]
    assert read("[0.004, 0.012, 0.6, 1.234].map(money)") == ["less than 1 cent", "about 1 cent", "about 60 cents", "about $1.23"]
