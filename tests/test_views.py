"""The numbers of a chart for slides and documents are the ones that the page shows."""
import json
import math
import random

import pandas as pd
import pytest
from dashboard import connect_tables
from test_dashboard import run_engine
from test_pivot import CUSTOMERS, shop
from views import title_of, view_of
from visuals import MAX_PACKED_ROWS, PARTS_OF, pack, parse_visual, prepare
from wording import finding

NOTHING = {"range": None, "picks": {}}


def data():
    chance, rows = random.Random(9), shop(500, 3)
    rows["size"] = [chance.choice(["S", "M", "L", "XL"]) for _ in rows.index]
    rows["customer"] = [chance.choice([f"k{i}" for i in range(17)]) for _ in rows.index]
    rows["age"] = [chance.choice(["18-25", "26-35", "36-50", "51+"]) for _ in rows.index]
    rows["day"] = [None if d is None else d for d in rows["day"]]
    return rows


def same(a, b):
    return a is None and b is None or a is not None and b is not None and math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)


def equal(here, there):
    assert len(here) == len(there) and all(same(a, b) for a, b in zip(here, there)), (here, there)


OVER_TIME = [
    "total amount by month", "average amount by month", "number of rows by week", "total amount by quarter as columns", "total amount by month vs last year", "total amount by month running", "total amount by month running within the year vs last year",
    "average amount by month smoothed over 3", "total amount by month as growth", "total amount by month vs last year as growth", "total amount by month vs total cost", "total amount by month vs total cost as growth", "total amount by month forecast 4", "average cost by quarter as columns forecast 2",
    "number of different customer by month", "(total amount - total cost) / total amount by month in %", "total amount by year",
]


@pytest.mark.parametrize("line", OVER_TIME)
def test_over_time(line):
    table, dates = prepare(data())
    visual = parse_visual(line, table, dates)
    packed = {**pack(table, dates, [visual], []), "title": "x", "rowCount": len(table)}
    found = run_engine(packed, [{"visual": packed["visuals"][0], **NOTHING}])
    here, there = view_of(visual, table, dates), found["views"][0]
    assert here["period"] == there["unit"] and len(here["names"]) == len(there["periods"]) and here["complete"] == [p["complete"] for p in there["periods"]]
    series = {s.get("role"): s["values"] for s in here["series"]}
    equal(series[None], there["series"][0]["values"])
    if there.get("before") and not visual["change"]:
        equal(series["before"], there["before"])
    if visual["ahead"]:
        for role, name in (("forecast", "values"), ("low", "low"), ("high", "high")):
            equal(series[role], there["forecast"][name])
    assert here["unit"] == ("%" if visual["change"] else visual["unit"])


@pytest.mark.parametrize("line", [
    "total amount by product", "total amount by customer", "total amount by customer top 5", "average amount by size", "number of rows by age", "total amount by customer as treemap", "total amount by product vs last year", "total amount by customer vs total cost", "total amount by customer as columns",
    "total amount by product as share", "total amount by customer as donut", "number of rows by customer as share", "total amount by customer and size", "total amount by product and customer", "number of rows by size and product",
])
def test_groups(line):
    table, dates = prepare(data())
    visual = parse_visual(line, table, dates)
    packed = {**pack(table, dates, [visual], []), "title": "x", "rowCount": len(table)}
    there = run_engine(packed, [{"visual": packed["visuals"][0], **NOTHING}])["views"][0]
    here = view_of(visual, table, dates)
    groups = there.get("parts") if there["kind"] == "share" else there["groups"]
    assert here["names"] == [g["name"] for g in groups]
    if len(visual["by"]) == 2:
        assert [s["name"] for s in here["series"]] == [s["name"] for s in there["series"]]
        for k, series in enumerate(here["series"]):
            equal(series["values"], [g["parts"][k] for g in groups])
    else:
        equal(here["series"][0]["values"], [g["value"] for g in groups])
    if visual["versus"]:
        equal(here["series"][1]["values"], [g["before"] for g in groups])
    if there["kind"] != "share":
        assert here["hidden"] == (there["other"] or {"count": 0})["count"]
    assert same(here["whole"], there["whole"]) if there["whole"] is not None else here["whole"] is None


@pytest.mark.parametrize("line", ["total amount", "average amount", "number of rows vs last year", "total amount vs total cost", "total amount goal 90000", "number of different customer"])
def test_single_numbers(line):
    table, dates = prepare(data())
    visual = parse_visual(line, table, dates)
    packed = {**pack(table, dates, [visual], []), "title": "x", "rowCount": len(table)}
    there, here = run_engine(packed, [{"visual": packed["visuals"][0], **NOTHING}])["views"][0], view_of(visual, table, dates)
    assert same(here["value"], there["value"]) and same(here["percent"], there["change"]["percent"]) and same(here["before"], there["change"]["valueBefore"])


@pytest.mark.parametrize("line", [
    "table of total amount, average cost by product", "table of number of rows, total amount by customer top 4", "table of total amount, average amount by quarter", "table of total amount by product vs last year", "total amount by month and size as matrix", "average amount by customer and product as matrix",
    "total amount by customer and size as heatmap",
])
def test_tables(line):
    table, dates = prepare(data())
    visual = parse_visual(line, table, dates)
    packed = {**pack(table, dates, [visual], []), "title": "x", "rowCount": len(table)}
    there, here = run_engine(packed, [{"visual": packed["visuals"][0], **NOTHING}])["views"][0], view_of(visual, table, dates)
    if there["kind"] == "matrix":
        assert here["head"][1:-1] == [c["name"] for c in there["columns"]] and len(here["rows"]) == len(there["rows"])
        for a, b in zip(here["rows"], there["rows"]):
            equal(a[1:], [*b["values"], b["total"]])
        equal(here["total"][1:], [*(c["total"] for c in there["columns"]), there["whole"]])
    elif there["kind"] == "heat":
        assert here["head"][1:] == there["columns"] and {r[0] for r in here["rows"]} <= set(table["customer"])
        for row in here["rows"]:
            if row[0] in there["rows"]:
                equal(row[1:], there["cells"][there["rows"].index(row[0])])
    else:
        assert len(here["rows"]) == len(there["groups"])
        for a, b in zip(here["rows"], there["groups"]):
            equal(a[1:], b["values"])
        if there.get("totals") and here.get("total"):
            equal(here["total"][1:], there["totals"])


def test_the_rest():
    table, dates = prepare(data())
    lines = ["scatter of total amount, total cost by customer", "spread of amount", "text: Hello", "pivot of total amount by product, size across year", "Best: total amount by product", "total amount by month as waterfall", "total amount by month and size as columns"]
    visuals = [parse_visual(t, table, dates) for t in lines]
    packed = {**pack(table, dates, visuals, []), "title": "x", "rowCount": len(table)}
    found = run_engine(packed, [{"visual": v, **NOTHING} for v in packed["visuals"]])
    scatter, spread, words, pivot, _best, waterfall, split = [view_of(v, table, dates) for v in visuals]
    assert [p[0] for p in scatter["points"]] == [p["name"] for p in found["views"][0]["points"]]
    assert spread["bins"] == [[pytest.approx(b["from"]), pytest.approx(b["to"]), b["count"]] for b in found["views"][1]["bins"]]
    assert words == {"kind": "text", "words": "Hello"} and pivot["head"] == ["Product, size", "2023", "2024", "2025", "(no date)", "All"] and pivot["levels"][:2] == [0, 1]
    assert waterfall["kind"] == "time" and split["kind"] == "time"
    for here, there in zip(split["series"], found["views"][6]["series"]):
        assert here["name"] == there["name"]
        equal(here["values"], there["values"])
    titles = [title_of(v) for v in visuals]
    assert [t for t in found["titles"]][:5] == [titles[0], titles[1], "", titles[3], "Best"] and titles[5] == "Total amount by month"


def test_linked_tables():
    orders, customers = prepare(shop()), prepare(CUSTOMERS)
    model = connect_tables(("orders", *orders), [("customers", *customers)], ["orders.customer = customers.customer"])
    lines = ["total amount by region", "total amount / total visits by region", "number of rows in customers by region", "total amount by month"]
    table, dates, visuals = model.gather([parse_visual(t, model, model.dates) for t in lines], PARTS_OF, False, MAX_PACKED_ROWS)
    packed = json.loads(pd.Series([{**pack(table, dates, visuals, []), "title": "x", "rowCount": len(table)}]).to_json(orient="records"))[0]
    found = run_engine(packed, [{"visual": v, **NOTHING} for v in packed["visuals"]])["views"]
    for visual, there in zip(visuals, found):
        here = view_of(visual, table, dates)
        equal(here["series"][0]["values"], [g["value"] for g in there["groups"]] if "groups" in there else there["series"][0]["values"])


def test_rows_without_a_name_do_not_come_first():
    table, dates = prepare(pd.DataFrame({"customer": ["Anna", "Ben", None, None], "amount": [30, 20, 100, 50]}))
    visual = parse_visual("total amount by customer", table, dates)
    assert finding(visual, view_of(visual, table, dates)) == "Anna comes first with 30, 15% of all. Ben follows with 20. Rows without a value there come to 150."
