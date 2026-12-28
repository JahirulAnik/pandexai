"""Preparing a table step by step: what every kind of step does, how people may write it, and that the
result is the same file again when the steps are done again."""
import json
import re
import subprocess

import pandas as pd
import pytest
from cleaner import exact_view
from conftest import SCRIPTS_DIR
from preparer import STEP_HELP, do_step, do_steps, files_in

TABLE = exact_view(pd.DataFrame({
    "Order ID": [1, 2, 3, 4, 4], "region": ["North", "South", "north", None, None], "amount": [10.5, 200, None, 0, 0], "day": ["2025-01-31", "2025-02-05", None, "2025-12-31", "2025-12-31"],
    "name": ["Anna O'Neil", " Ben  Kay", None, "Cora, Lee", "Cora, Lee"], "price": ["1.234,50 €", "12,5", "1,234", "x", "x"], "jan": [1, 2, 3, 4, 4], "feb": [5, 6, None, 8, 8],
}))[0]
OTHERS = {
    "customers.csv": exact_view(pd.DataFrame({"id": [1, 2, 2, 9], "city": ["Köln", "Berlin", "Bonn", "X"], "since": ["2020-01-01"] * 4, "amount": [1, 2, 3, 4]}))[0],
    "more.csv": pd.DataFrame({"Region": ["West"], "amount": [5.5], "extra": ["new"]}),
}


def look(name):
    if name not in OTHERS:
        raise ValueError(f"'{name}' isn't in this folder.")
    return OTHERS[name]


def plain(value):
    if isinstance(value, pd.Timestamp):
        return str(value).removesuffix(" 00:00:00")
    return None if pd.isna(value) else value


def do(step, table=TABLE):
    before = table.copy()
    made, note = do_step(table, step, look)
    pd.testing.assert_frame_equal(table, before)                     # the table that was given stays as it is
    assert list(made.index) == list(range(len(made))) and len({str(c).lower() for c in made.columns}) == len(made.columns)
    return made, note


def column(step, name, table=TABLE):
    return [plain(v) for v in do(step, table)[0][name].tolist()]


@pytest.mark.parametrize(("step", "names"), [
    ('rename region to "Sales region"', ["Order ID", "Sales region", "amount", "day", "name", "price", "jan", "feb"]), ('Rename column "order id" to id, amount to revenue', ["id", "region", "revenue", "day", "name", "price", "jan", "feb"]),
    ("rename region to Region", ["Order ID", "Region", "amount", "day", "name", "price", "jan", "feb"]), ("remove columns jan, feb and price", ["Order ID", "region", "amount", "day", "name"]), ("delete column [Order ID]", ["region", "amount", "day", "name", "price", "jan", "feb"]),
    ("keep only the columns amount, region", ["amount", "region"]), ("move amount first", ["amount", "Order ID", "region", "day", "name", "price", "jan", "feb"]), ("move amount, day after price", ["Order ID", "region", "name", "price", "amount", "day", "jan", "feb"]),
    ("move feb before region", ["Order ID", "feb", "region", "amount", "day", "name", "price", "jan"]), ("move region to the end", ["Order ID", "amount", "day", "name", "price", "jan", "feb", "region"]), ("number the rows as no", ["no", "Order ID", "region", "amount", "day", "name", "price", "jan", "feb"]),
])
def test_columns_are_renamed_and_moved(step, names):
    made, _note = do(step)
    assert list(made.columns) == names and len(made) == 5


@pytest.mark.parametrize(("step", "kept"), [
    ("keep rows where region = north", [1, 3]), ("only rows where region is not North", [2]), ("rows where region in (South, north)", [1, 2, 3]), ("keep rows where amount >= 10", [1, 2]), ("keep rows where [amount] > 5 and [region] <> \"south\"", [1]),
    ("rows where day >= 2025-02", [2, 4, 4]), ("rows where month = 2025-01", [1]), ("remove rows where amount is blank", [1, 2, 4, 4]), ("remove rows where region = North", [2, 4, 4]), ("remove rows where region = Cancelled", [1, 2, 3, 4, 4]),
    ("keep rows where name contains anna", [1]), ("keep the first 2 rows", [1, 2]), ("keep last 1 row", [4]), ("remove the first 3 rows", [4, 4]), ("remove last 2 rows", [1, 2, 3]), ("keep the 2 rows with the highest amount", [2, 1]), ("keep 1 oldest day", [1]),
    ("remove duplicates", [1, 2, 3, 4]), ('remove duplicates by "Order ID"', [1, 2, 3, 4]), ("remove duplicates by region", [1, 2, 4, 4]), ("remove empty rows", [1, 2, 3, 4, 4]),
    ("sort by region, amount descending", [1, 3, 2, 4, 4]), ("sort by day newest first", [4, 4, 2, 1, 3]), ('sort by jan desc then by "Order ID"', [4, 4, 3, 2, 1]), ("sort by name", [2, 1, 4, 4, 3]),
])
def test_rows_are_chosen_and_sorted(step, kept):
    assert column(step, "Order ID") == kept


@pytest.mark.parametrize(("step", "name", "values", "note"), [
    ("replace north with South in region", "region", ["South", "South", "South", None, None], "2 values changed"), ('replace "South" with blank in region', "region", ["North", None, "north", None, None], "1 value changed"),
    ("replace blank with 0 in amount, feb", "amount", [10.5, 200, 0, 0, 0], "2 values changed"), ("replace 4 with 7.5 in jan", "jan", [1, 2, 3, 7.5, 7.5], "2 values changed"), ("replace 2025-12-31 with 2026-01-01 in day", "day", ["2025-01-31", "2025-02-05", None, "2026-01-01", "2026-01-01"], "2 values changed"),
    ('replace text "," with "" in name', "name", ["Anna O'Neil", " Ben  Kay", None, "Cora Lee", "Cora Lee"], "2 values changed"), ('replace text " €" with nothing in price', "price", ["1.234,50", "12,5", "1,234", "x", "x"], "1 value changed"),
    ("fill blanks in region with the value above", "region", ["North", "South", "north", "north", "north"], "2 blanks filled"), ("fill blanks in feb with value below", "feb", [5, 6, 8, 8, 8], "1 blank filled"), ("fill blanks in amount with the average", "amount", [10.5, 200, 52.625, 0, 0], "1 blank filled"),
    ("fill blanks in feb with the median", "feb", [5, 6, 7, 8, 8], "1 blank filled"), ('fill gaps in region with "unknown"', "region", ["North", "South", "north", "unknown", "unknown"], "2 blanks filled"), ("fill blanks in amount with the most common value", "amount", [10.5, 200, 0, 0, 0], "1 blank filled"),
    ("change price to number", "price", [1234.5, 12.5, 1234, None, None], "2 values couldn't be changed and are blank now"), ("change amount to whole number", "amount", [10, 200, None, 0, 0], None), ('change "Order ID" to text', "Order ID", ["1", "2", "3", "4", "4"], None),
    ("change day to text", "day", ["2025-01-31", "2025-02-05", None, "2025-12-31", "2025-12-31"], None), ("change jan to yes or no", "jan", [True, None, None, None, None], "4 values couldn't be changed and are blank now"),
    ("change region to upper case", "region", ["NORTH", "SOUTH", "NORTH", None, None], "3 values changed"), ("make name title case", "name", ["Anna O'neil", " Ben  Kay", None, "Cora, Lee", "Cora, Lee"], "1 value changed"), ("trim", "name", ["Anna O'Neil", "Ben Kay", None, "Cora, Lee", "Cora, Lee"], "1 value changed"),
    ("add double = [amount] * 2", "double", [21, 400, None, 0, 0], "1 row blank"), ('add "big one" = if([amount] > 5, "yes", "no")', "big one", ["yes", "yes", None, "no", "no"], "1 row blank"), ("set AMOUNT = [amount] + 1", "amount", [11.5, 201, None, 1, 1], "1 row blank"),
])
def test_values_are_changed(step, name, values, note):
    made, said = do(step)
    assert [plain(v) for v in made[name].tolist()] == values and said == note


def test_dates_are_recognized():
    table = pd.DataFrame({"a": ["05.01.2025", "06.02.2025"], "b": ["05/01/2025", "06/02/2025"], "c": [20250105, 20250206], "d": [45662, 45694], "e": [2025, 2024]})
    assert [column(f"change {c} to date", c, table) for c in "acd"] == [["2025-01-05", "2025-02-06"]] * 3 and column("change e to date", "e", table) == ["2025-01-01", "2024-01-01"]
    assert column("change b to date", "b", table) == ["2025-05-01", "2025-06-02"] and column("change b to date, the day comes first", "b", table) == ["2025-01-05", "2025-02-06"]


def test_splitting_and_joining():
    made, _ = do('split name at " " into first, last')
    assert list(made.columns)[4:7] == ["name", "first", "last"] and made["last"].tolist()[:2] == ["O'Neil", "Kay"] and plain(made["first"][2]) is None
    assert column("split name at comma into name, given", "given") == [None, None, None, "Lee", "Lee"] and column("split name at the last space into rest, end", "rest")[3] == "Cora,"
    assert column("split price after 2 letters into a, b", "b")[1] == ",5" and column('split day at "-" into y, m, d', "m") == ["01", "02", None, "12", "12"]
    made, _ = do('join region, name with " / " as both')
    assert list(made.columns)[:3] == ["Order ID", "both", "amount"] and [plain(v) for v in made["both"]][1:4] == ["South /  Ben  Kay", "north", "Cora, Lee"]


def test_turning_a_table_around():
    made, _ = do("unpivot jan, feb into month, value")
    assert len(made) == 9 and made[["Order ID", "month", "value"]].iloc[:3].values.tolist() == [[1, "jan", 1], [1, "feb", 5], [2, "jan", 2]]
    small = TABLE[["region", "jan", "feb"]]
    assert do("unpivot everything except region into month, value", small)[0].equals(do("unpivot jan, feb into month, value", small)[0])
    back, _ = do("pivot month with total value by Order ID", made)
    assert list(back.columns) == ["Order ID", "jan", "feb"] and back["jan"].tolist() == [1, 2, 3, 8] and [plain(v) for v in back["feb"]] == [5, 6, None, 16]
    made, _ = do("pivot region with number of rows by day")
    assert list(made.columns) == ["day", "North", "South"] and made["North"].tolist() == [1, 0, 1]             # North and north are one
    dated = pd.DataFrame({"month": pd.to_datetime(["2025-02-01", "2025-01-01"]), "who": ["a", "a"], "n": [2, 1]})
    assert do("pivot month with total n by who", dated)[0].to_dict("records") == [{"who": "a", "2025-01-01": 1, "2025-02-01": 2}]


def test_grouping_keeps_the_blanks():
    made, _ = do("group by region: total amount as revenue, number of rows as orders, highest jan")
    assert list(made.columns) == ["region", "revenue", "orders", "highest jan"] and [plain(v) for v in made["region"]] == ["North", "South", None]
    assert do("group by region: number of rows as n", TABLE.assign(region=["North", "north ", "NORTH", " North", None]))[0]["n"].tolist() == [4, 1]
    assert made["orders"].tolist() == [2, 1, 2] and [plain(v) for v in made["revenue"]] == [10.5, 200, 0]
    made, _ = do('group by day, region: number of different "Order ID" as ids')
    assert made["ids"].tolist() == [1, 1, 1, 1] and pd.api.types.is_datetime64_any_dtype(made["day"])


def test_other_files():
    made, note = do('add columns city, amount from "customers.csv" by "Order ID" = id')
    assert [plain(v) for v in made["city"]] == ["Köln", "Berlin", None, None, None] and [plain(v) for v in made["amount 2"]] == [1, 2, None, None, None]
    assert "3 rows without a match" in note and "only the first match counts" in note
    assert list(do('add columns all from "customers.csv" by [Order ID]=id')[0].columns)[-3:] == ["city", "since", "amount 2"]
    made, note = do('add rows from "more.csv"')
    assert len(made) == 6 and made["region"][5] == "West" and note == "new columns: extra" and pd.api.types.is_integer_dtype(made["jan"])
    assert files_in(['add columns city from "a ""b"".csv" by id', "sort by x", 'append the rows of "c.csv"', 'add x = "from ""c.csv"""']) == ['a "b".csv', "c.csv"]


def test_names_in_the_first_row():
    table = pd.DataFrame({"Sales 2025": ["made by", "pieces", "1", "2"], "Unnamed: 1": [None, "day", "2025-01-05", "2025-01-06"]})
    made, _ = do("use row 2 as the column names", table)
    assert list(made.columns) == ["pieces", "day"] and made["pieces"].tolist() == [1, 2] and pd.api.types.is_datetime64_any_dtype(made["day"])


@pytest.mark.parametrize(("step", "words"), [
    ("do something", "Steps look like: rename"), ("split name into a, b", "It is written like this: split name"), ("rename nope to x", "The columns are: Order ID"), ("rename region to amount", "already is a column 'amount'"), ("rename region to a, jan to A", "already is a column"),
    ("remove columns " + ", ".join(f'"{c}"' for c in TABLE.columns), "no column would be left"), ("keep rows where region = Nort", "Similar ones are: North"), ("keep rows where [amount]", "isn't a condition"), ("keep rows where foo = 1", "doesn't start with a column"),
    ("use row 9 as names", "has no row 9"), ("replace a with b in amount", "holds numbers, and 'a' isn't one"), ('replace text "a" with "b" in amount', "holds no text"), ("fill blanks in region with the average", "holds no numbers"), ("change day to number", "holds dates"),
    ("split name at x into a, b", "Splitting is written like this"), ('split name at " " into first, region', "already is a column 'region'"), ("add x = ", "couldn't be understood"), ("add x = [nope] + 1", "no column 'nope'"), ("unpivot jan into month", "Two names are needed"), ('remove columns "nope", jan', "There is no column 'nope'. The columns are"),
    ("unpivot region, jan into a, b", "hold different things"), ("unpivot jan, feb into region, x", "already is a column"), ("pivot region with total amount by region", "at the same time"), ("group by region: foo", "total amount as revenue"), ("group by region: total amount as region", "same name"),
    ("group by region: total name", "doesn't hold numbers"), ('add columns city from "nothing.csv" by id', "isn't in this folder"), ('add columns nope from "customers.csv" by "Order ID" = id', "doesn't start with a column"), ("move region after region", "next to itself"), ("sort by region sideways", "Sorting is written like this"),
])
def test_mistakes_are_explained(step, words):
    with pytest.raises(ValueError, match=words):
        do(step)


def test_the_examples_in_the_help_work():
    table = pd.DataFrame({
        "old name": [1, 2], "a": [1, 2], "b": [1, 2], "region": ["Nort", "North"], "email": ["x", "X "], "amount": [1, 2], "price": ["1 €", "2"], "name": ["A B", "C D"], "quantity": [1, 2], "customer_id": [1, 2], "month": ["jan", "feb"], "jan": [1, 2], "feb": [1, 2], "mar": [1, 2],
        "first": ["A", "B"], "last": ["C", "D"]})
    tables = {"customers.csv": pd.DataFrame({"customer_id": [1], "city": ["Köln"]}), "february.csv": table}
    for example in STEP_HELP.removeprefix("Steps look like: ").split(" | "):
        given = table.drop(columns=["name"]) if example.startswith("join") else table.drop(columns=["first", "last"]) if example.startswith("split") else table.drop(columns=["month"]) if example.startswith("unpivot") else table.drop(columns=["amount"]) if "into month, amount" in example else table
        given = given.drop(columns=["amount"]) if example.startswith("unpivot") else given
        given = given.assign(price=[1.5, 2.5]) if example.startswith("add total") else given
        assert len(do_step(given, example, tables.get)[0].columns), example


def test_the_examples_in_the_instructions_work():
    text = (SCRIPTS_DIR.parent / "commands" / "prepare.md").read_text(encoding="utf-8")
    examples = [re.split(r"\s{2,}", line.strip())[0] for line in text.split("## Steps")[1].split("### Formulas")[0].splitlines() if re.match(r"    \S", line)]
    dates, words = pd.to_datetime(["2025-01-05", "2025-02-05", "2025-02-06"]), ["Anna Lee", "Ben Kay", "Cora Li"]
    full = pd.DataFrame({
        "old name": words, "a": [1, 2, 3], "b": [1, 2, 3], "amount": [100, 2, 3], "cost": [1, 2, 3], "region": ["North", "Nort", None], "email": words, "price": ["5 EUR", "6", "7"], "day": ["05/06/2025"] * 3, "name": words, "first": words, "last": words,
        "quantity": [1, 2, 3], "customer_id": [1, 2, 3], "month": ["jan", "feb", "mar"], "jan": [1, 2, 3], "feb": [1, 2, 3], "mar": [1, 2, 3], "ordered": dates})
    others = {"customers.csv": pd.DataFrame({"customer_id": [1], "city": ["Köln"]}), "february.csv": full}
    assert len(examples) >= 25
    for step in examples:
        table = full.assign(price=[5, 6, 7]) if step.startswith("add total") else full
        for _attempt in range(3):
            try:
                assert len(do_step(table, step, others.get)[0].columns), step
                break
            except ValueError as e:  # the example makes a column that the table already has
                table = table.drop(columns=re.search(r"already is a column '(.+?)'", str(e))[1])
        else:
            raise AssertionError(step)


def test_several_steps_and_where_one_goes_wrong():
    steps = ["remove duplicates", "fill blanks in region with the value above", "group by region: total amount as total", "sort by total descending"]
    made, done = do_steps(TABLE, steps, look)
    assert made.values.tolist()[0] == ["South", 200] and [s["row_count"] for s in done] == [4, 4, 2, 2] and done[1]["note"] == "1 blank filled"
    with pytest.raises(ValueError, match=r"Step 2 \(remove columns nope\): 'nope'"):
        do_steps(TABLE, ["trim", "remove columns nope"], look)


def test_from_the_command_line(python_exe, tmp_path):
    pd.DataFrame({"customer": ["Anna Lee", "Ben Kay", "Ben Kay"], "bought": ["05.01.2025", "06.02.2025", "06.02.2025"], "amount": ["10,50", "20,00", "20,00"], "zip": ["01067", "50667", "50667"]}).to_csv(tmp_path / "sales.csv", index=False, sep=";")
    pd.DataFrame({"zip": ["01067"], "city": ["Dresden"]}).to_csv(tmp_path / "zips.csv", index=False)

    def run(*options):
        proc = subprocess.run([python_exe, str(SCRIPTS_DIR / "prepare.py"), *options], cwd=tmp_path, capture_output=True, text=True)
        return proc.returncode, json.loads(proc.stdout)

    steps = ["remove duplicates", 'split customer at " " into first, last', 'add columns city from "zips.csv" by zip', "add with_tax = round([amount] * 1.19, 2)", "remove columns customer"]
    code, report = run("sales.csv", *(part for step in steps for part in ("--step", step)))
    assert code == 0 and (report["row_count_before"], report["row_count"]) == (3, 2) and report["steps"][2]["note"] == "1 row without a match" and report["columns"] == ["first", "last", "bought", "amount", "zip", "city", "with_tax"]
    folder = tmp_path / "sales_prepared_results"
    made = pd.read_excel(folder / "prepared.xlsx", dtype={"zip": str})
    assert made["with_tax"].tolist() == [12.5, 23.8] and made["zip"].tolist() == ["01067", "50667"] and made["bought"].tolist() == [pd.Timestamp("2025-01-05"), pd.Timestamp("2025-02-06")]
    assert run("sales.csv", "--steps", str(folder / "steps.txt"))[1]["steps"] == report["steps"]
    assert "at least one step is needed" in run("sales.csv")[1]["error"].lower() and "nothing is left" in run("sales.csv", "--step", "keep rows where [amount] > 99")[1]["error"]
    code, report = run("sales.csv", "--step", "remove columns nope")
    assert code == 1 and report["error"].startswith("Step 1 (remove columns nope)")
