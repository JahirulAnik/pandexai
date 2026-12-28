"""Formulas for new columns: that they calculate what Excel and Power BI would, that a blank stays a
blank, and that a mistake is explained."""
import pandas as pd
import pytest
from formula import FUNCTIONS, Formula

TABLE = pd.DataFrame({
    "amount": [10.5, 200, None, 0], "Unit price": [1.005, 2.5, 3, None], "n": [1, 2, 3, 4], "region": ["North", "South", "north", None], "ok": [True, False, True, False],
    "day": pd.to_datetime(["2025-01-31", "2025-02-05", None, "2025-12-31"]), "due": pd.to_datetime(["2025-02-10", "2025-02-01", "2025-05-05", None]),
    "price": ["1.234,50 €", "12,5", "1,234", "x"], "name": ["anna o'neil", " BEN  kay", None, "Cora"],
})


def calculate(text, table=TABLE):
    values = Formula(text, table.columns).calculate(table)
    assert len(values) == len(table) and values.name is None
    return [None if pd.isna(v) else str(v).removesuffix(" 00:00:00") if isinstance(v, pd.Timestamp) else v for v in values.tolist()]


@pytest.mark.parametrize(("formula", "values"), [
    ("[amount] * [n]", [10.5, 400, None, 0]), ("= amount / n", [10.5, 100, None, 0]), ("[amount] / 0", [None] * 4), ("[n] / ([n] - 2)", [-1, None, 3, 2]), ("2 ^ 3 ^ 2 - 1", [511] * 4), ("-2 ^ 2", [-4] * 4),
    ("10% * 50", [5] * 4), ("1 + 2 * 3 - -4", [11] * 4), ("(1 + 2) * 3", [9] * 4), (".5 + 1", [1.5] * 4),
    ('if([amount] > 100, "big", "small")', ["small", "big", None, "small"]), ('if([amount] > 100, "big", 5)', ["5", "big", None, "5"]), ("if([ok], [day], [due])", ["2025-01-31", "2025-02-01", None, None]),
    ("if([ok], [n])", [1, None, 3, None]), ('if(isblank([region]), "?", [region])', ["North", "South", "north", "?"]), ("if([ok], [ok], false)", [True, False, True, False]), ('if(1 > 2, "a", "b")', ["b"] * 4),
    ('[region] = "north"', [True, False, True, None]), ('[region] <> "north"', [False, True, False, None]), ("[amount] = blank", [False, False, True, False]), ("[amount] <> blank", [True, True, False, True]),
    ('[amount] > 5 and ([n] < 3 or [region] = "south")', [True, True, False, False]), ("and([amount] > 5, [n] < 3)", [True, True, False, False]), ("or([n] = 1, [n] = 4)", [True, False, False, True]),
    ("not ([amount] > 5)", [False, False, None, True]), ("not [ok] && [n] >= 2", [False, True, False, True]), ("[ok] = true", [True, False, True, False]), ("[ok] || [n] == 2", [True, True, True, False]),
    ('[day] >= "2025-02-01"', [False, True, None, True]), ("[day] = date(2025, 1, 31)", [True, False, None, False]), ("[day] < [due]", [True, False, None, None]),
    ("round([Unit price], 2)", [1.01, 2.5, 3, None]), ("round(2.5) + round(-2.5)", [0] * 4), ("round(1234, -2)", [1200] * 4), ("roundup([amount] / 3, 1)", [3.5, 66.7, None, 0]), ("rounddown(-1.55, 1)", [-1.5] * 4),
    ("abs(0 - [n])", [1, 2, 3, 4]), ("sqrt([n] * [n])", [1, 2, 3, 4]), ("mod([n], 2) = 0", [False, True, False, True]),
    ("[day] - [due]", [-10, 4, None, None]), ("[day] + 30", ["2025-03-02", "2025-03-07", None, "2026-01-30"]), ("7 + [day]", ["2025-02-07", "2025-02-12", None, "2026-01-07"]), ("[day] - 1", ["2025-01-30", "2025-02-04", None, "2025-12-30"]),
    ("addmonths([day], 1)", ["2025-02-28", "2025-03-05", None, "2026-01-31"]), ("adddays([day], [n])", ["2025-02-01", "2025-02-07", None, "2026-01-04"]), ("startofmonth([day])", ["2025-01-01", "2025-02-01", None, "2025-12-01"]),
    ("startofweek([day])", ["2025-01-27", "2025-02-03", None, "2025-12-29"]), ("startofquarter([day])", ["2025-01-01", "2025-01-01", None, "2025-10-01"]), ("startofyear([day])", ["2025-01-01", "2025-01-01", None, "2025-01-01"]),
    ("year([day]) * 100 + month([day])", [202501, 202502, None, 202512]), ("quarter([day]) + day([day]) + week([day])", [1 + 31 + 5, 1 + 5 + 6, None, 4 + 31 + 1]), ("weekday([day])", ["Friday", "Wednesday", None, "Wednesday"]),
    ('monthname([day]) & " " & year([day])', ["January 2025", "February 2025", None, "December 2025"]), ('datediff([day], [due], "month")', [1, 0, None, None]), ("datediff([day], [due])", [10, -4, None, None]),
    ('datediff([day], "2026-01-01", "year")', [1, 1, None, 1]), ("hour([day])", [0, 0, None, 0]), ("date([n] + 2000, 2, 1)", ["2001-02-01", "2002-02-01", "2003-02-01", "2004-02-01"]),
    ("total([amount])", [210.5] * 4), ("[n] / total([n])", [0.1, 0.2, 0.3, 0.4]), ("total([n] per [ok])", [4, 6, 4, 6]), ("average([n] per [ok])", [2, 3, 2, 3]), ("countrows()", [4] * 4), ("countrows(per [ok])", [2] * 4),
    ("rank([amount])", [2, 1, None, 3]), ("rank([n] per [ok])", [2, 2, 1, 1]), ("running([n] per [ok])", [1, 2, 4, 6]), ("previous([n] per [ok])", [None, None, 1, 2]), ("next([n])", [2, 3, 4, None]), ("previous([n], 2)", [None, None, 1, 2]),
    ("rownumber(per [ok])", [1, 1, 2, 2]), ("different([region])", [3] * 4), ("median([n])", [2.5] * 4), ("highest([day])", ["2025-12-31"] * 4), ("total([n] per [region], [ok])", [1, 2, 3, 4]), ("total([n] per lower([region]))", [4, 2, 4, 4]),
    ("max([amount], [n])", [10.5, 200, 3, 4]), ("sum([amount], [n], 1)", [12.5, 203, 4, 5]), ("min([amount])", [0] * 4), ("average([amount], [n])", [5.75, 101, 3, 2]),
    ("value([price])", [1234.5, 12.5, 1234, None]), ('value("-1,234.5 kg")', [-1234.5] * 4), ("text([n]) & text([day])", ["12025-01-31", "22025-02-05", "3", "42025-12-31"]), ("text([ok])", ["yes", "no", "yes", "no"]), ("text([amount])", ["10.5", "200", None, "0"]),
    ("title(trim([name]))", ["Anna O'neil", "Ben Kay", None, "Cora"]), ("upper(left([name], 3))", ["ANN", " BE", None, "COR"]), ("lower(right([name], 2))", ["il", "ay", None, "ra"]), ("mid([name], 2, 3)", ["nna", "BEN", None, "ora"]),
    ('part(trim([name]), " ", 2)', ["o'neil", "kay", None, None]), ('contains([name], "N")', [True, True, None, False]), ('startswith([region], "NOR")', [True, False, True, None]), ('endswith([region], "h")', [True, True, True, None]),
    ('replace([name], "n", "")', ["aa o'eil", " BEN  kay", None, "Cora"]), ("length([name])", [11, 9, None, 4]), ('concat([region], "-", [n])', ["North-1", "South-2", "north-3", "-4"]), ('"say ""hi"""', ['say "hi"'] * 4),
    ('switch([region], "North", 1, "South", 2, 0)', [1, 2, 1, 0]), ('switch([n], 1, "a", 2, "b")', ["a", "b", None, None]), ("ifblank([amount], [n], 0)", [10.5, 200, 3, 0]), ('coalesce([region], "none")', ["North", "South", "north", "none"]),
    ('datevalue("2025-03-01")', ["2025-03-01"] * 4), ('if([n] > 1; "a"; "b")', ["b", "a", "a", "a"]), ("blank", [None] * 4),
])
def test_what_formulas_calculate(formula, values):
    assert calculate(formula) == pytest.approx(values, nan_ok=True) if all(isinstance(v, float) for v in values) else calculate(formula) == values


@pytest.mark.parametrize(("formula", "words"), [
    ("", "formula is empty"), ("1 +", "ends too early"), ("[nope]", "no column 'nope'. The columns are"), ("Nord", "put it in quotes: \"Nord\""), ('"open', "quotation mark at the end is missing"), ("[open", "bracket at the end is missing"),
    ("rond([n])", "Is it 'round'"), ("xyzzy([n])", "There are: abs"), ("[region] * 2", "holds text, and '\\*' needs numbers. value"), ("[day] * 2", "holds dates"), ("[n] [amount]", "couldn't be understood"), ("round([n], 2, 3)", "is written like this: round"),
    ("upper([n] per [ok])", "'per' doesn't work with 'upper'"), ("([n]", "isn't closed"), ("round([n] 2)", "comma may be missing"), ("[region] > 5", "can't be compared"), ("if([n], 1, 2)", "isn't a condition"), ("* 2", "missing before"),
    ("year([region])", "holds no dates"), ("__import__('os')", "couldn't be understood"), ("[n].real", "couldn't be understood"), ('datediff([day], [due], "moon")', '"day", "week"'), ("1" * 3000, "too long"), ("[n] = [region]", "can't be compared"),
])
def test_mistakes_are_explained(formula, words):
    with pytest.raises(ValueError, match=words):
        calculate(formula)


def test_every_example_works():
    """Whoever makes a mistake gets to see how the function is written. That has to be right."""
    columns = {
        "date": ["order date", "ordered", "shipped"], "number": ["amount", "price", "change", "area", "number", "year", "month"],
        "text": ["size", "email", "phone", "mobile", "code", "name", "first name", "last name", "full name", "zip", "product", "file", "region", "customer"], "condition": ["a", "b"],
    }
    table = pd.DataFrame({name: {"date": pd.to_datetime(["2025-01-05", None]), "number": [5, 2.0], "text": ["a b", None], "condition": [1, 2]}[kind] for kind, names in columns.items() for name in names})
    table["time"], table["day"] = table["order date"], ["2025-01-01", "x"]
    for name, (_work, fewest, most, example) in FUNCTIONS.items():
        table["number"], table["price"] = ("1234567", 5.0) if name == "right" else (7, "5 EUR") if name in ("replace", "value") else (7, 5.0)
        assert example.startswith(name) and fewest <= most and len(Formula(example, table.columns).calculate(table)) == 2, name


def test_only_the_columns_that_are_used_are_needed():
    formula = Formula('[N] + total([amount] per [REGION])', TABLE.columns)
    assert formula.used == ["n", "amount", "region"]


def test_an_empty_table():
    empty = TABLE.iloc[:0]
    for text in ("[amount] * 2", 'if([n] > 1, "a", "b")', "total([amount])", "rank([amount] per [region])", 'title([name]) & "x"', "[day] + 1"):
        assert calculate(text, empty) == []
