"""Formulas, comparisons with last year, running totals and the newer kinds of charts: again the page's
own numbers next to what pandas says about the same rows."""
import io
import re

import pandas as pd
import pytest
from clean import json_safe
from comparer import PERIODS, complete_periods
from dashboard import dashboard_file, read_layout
from test_dashboard import SHOP, Expected, close, random_selections, run_engine
from visuals import (
    EPOCH,
    evaluate,
    pack,
    page_date,
    parse_visual,
    prepare,
    read_visuals,
    suggest_chart,
    suggest_dashboard,
    this_year,
    tidy_facts,
    visual_facts,
    visual_line,
)

SALES = pd.DataFrame({
    "day": pd.date_range("2023-02-10", "2025-06-20", freq="3D").strftime("%Y-%m-%d"),
}).assign(
    sales=lambda t: [(i * 37) % 113 + 1.5 for i in t.index], cost=lambda t: [(i * 17) % 71 for i in t.index], region=lambda t: [["North", "South", "West"][i % 7 % 3] for i in t.index],
    product=lambda t: [f"P{i % 9}" for i in t.index], change=lambda t: [(i * 13) % 41 - 20 for i in t.index])


def page_of(texts, frame=SALES, filters=()):
    table, dates = prepare(frame)
    parsed, pages, problems = read_visuals(texts, table, dates)
    assert not problems, problems
    data = json_safe(pack(table, dates, parsed, list(filters)))
    data.update(rowCount=len(table), title="t", source="s", pages=pages)
    return table, dates, parsed, data


def views_of(texts, frame=SALES, selection=None):
    table, dates, parsed, data = page_of(texts, frame)
    jobs = [{"visual": v, **(selection or {"range": None, "picks": {}})} for v in data["visuals"]]
    return table, dates, data, run_engine(data, jobs)["views"]


def by_period(table, dates, measure, unit, column="day"):
    values = evaluate(table, dates, measure, [dates[column].dt.to_period(PERIODS[unit])])
    return {(p.start_time - EPOCH).days: v for p, v in values.items()}


def day_of(text):
    return (pd.Timestamp(text) - EPOCH).days


# ---------------------------------------------------------------- formulas


@pytest.mark.parametrize("formula", [
    "total sales - total cost", "(total sales - total cost) / total sales", "total sales / total cost / number of rows", "total sales * 1.19 - 10 * number of rows", "average sales + highest cost * 2",
    "total sales / (total cost + number of different product)", "100% - total cost / total sales", "total change - total cost - total sales",
])
def test_formulas_give_what_pandas_gives(formula):
    texts = [formula, f"{formula} by region", f"{formula} by month", f"table of {formula}, number of rows by product"]
    table, dates, parsed, data = page_of(texts)
    selections = random_selections(data, 6, seed=formula)
    views = iter(run_engine(data, [{"visual": v, **s} for s in selections for v in data["visuals"]])["views"])
    for selection in selections:
        expected = Expected(table, dates, data, selection)
        card, bars, line, rows = (next(views) for _ in texts)
        measure, region, product = parsed[0]["measures"][0], data["visuals"][1]["by"][0]["dim"], data["visuals"][3]["by"][0]["dim"]
        assert close(card["value"], expected.whole(measure))
        wanted = expected.by(measure, [region], except_dim=region)
        assert {g["code"]: pytest.approx(g["value"]) for g in bars["groups"]} == wanted
        some, some_dates = expected.rows()
        wanted = by_period(some, some_dates, measure, line["unit"]) if len(some) else {}
        assert all(close(v, wanted[p["start"]]) for p, v in zip(line["periods"], line["series"][0]["values"] if line["series"] else []) if p["start"] in wanted)
        wanted = expected.by(measure, [product], except_dim=product)
        assert all(close(g["values"][0], wanted.get(g["code"])) for g in rows["groups"])


@pytest.mark.parametrize(("text", "value"), [("2 + 3 * total one", 17), ("(2 + 3) * total one", 25), ("total one - 2 - 1", 2), ("total one - (2 - 1)", 4), ("total one / 5 / 2", 0.5), ("total one divided by 2 times 3", 7.5), ("total one minus 1 plus 2", 6)])
def test_the_order_of_calculating(text, value):
    table, dates = prepare(pd.DataFrame({"one": [1, 1, 1, 1, 1], "Net - gross": [2] * 5}))
    assert evaluate(table, dates, parse_visual(text, table, dates)["measures"][0], []).iloc[0] == value
    assert parse_visual('total "Net - gross" - 1', table, dates)["measures"][0]["a"]["column"] == "Net - gross"


# ---------------------------------------------------------------- over time


@pytest.mark.parametrize("unit", ["week", "month", "quarter", "year"])
def test_the_year_before(unit):
    table, dates, _data, [view, growth] = views_of([f"total sales by {unit} vs last year", f"total sales by {unit} vs last year as growth"])
    values = evaluate(table, dates, {"kind": "total", "column": "sales"}, [dates["day"].dt.to_period(PERIODS[unit])])
    complete, steps = set(complete_periods(dates["day"], unit)[1]), {"week": 52, "month": 12, "quarter": 4, "year": 1}[unit]
    seen = 0
    for period, value, before, grown in zip(view["periods"], view["series"][0]["values"], view["before"], growth["series"][0]["values"]):
        now = (EPOCH + pd.Timedelta(days=period["start"])).to_period(PERIODS[unit])
        old = values.get(now - steps, 0) if now - steps in complete else None
        assert close(value, values.get(now, 0)) and close(before, old)
        assert close(grown, (value - old) / old if old else None)
        seen += old is not None
    assert seen >= (1 if unit == "year" else 3) and growth["isChange"] is True and "before" not in growth or growth["before"] is None


def test_running_totals_growth_and_averages():
    chosen = {"range": [day_of("2024-04-01"), day_of("2025-05-31")], "picks": {}}
    texts = ["total sales by month running", "total sales by month running within the year", "total sales by month as growth", "total sales by month smoothed over 3", "total sales by month", "total sales by month running within the year vs last year"]
    table, dates, _data, views = views_of(texts, selection=chosen)
    running, year, growth, smooth, plain, both = (v["series"][0]["values"] for v in views)
    months = evaluate(table, dates, {"kind": "total", "column": "sales"}, [dates["day"].dt.to_period("M")])
    shown = pd.period_range("2024-04", "2025-05", freq="M")
    assert plain == pytest.approx([months[m] for m in shown]) and running == pytest.approx(pd.Series(plain).cumsum().tolist())
    since = {m: months[(months.index.year == m.year) & (months.index <= m)].sum() for m in months.index}
    assert year == pytest.approx([since[m] for m in shown]) and both == pytest.approx(year)                       # the year begins in January, whatever is chosen
    assert growth == pytest.approx([months[m] / months[m - 1] - 1 for m in shown])                                # and March 2024 is still known
    assert smooth[:2] == [None, None] and smooth[2:] == pytest.approx(pd.Series(plain).rolling(3).mean().tolist()[2:])
    before = [None if m - 12 < pd.Period("2023-03") else since[m - 12] for m in shown]
    assert all(close(got, wanted) for got, wanted in zip(views[5]["before"], before))


# ---------------------------------------------------------------- categories and single numbers against last year


@pytest.mark.parametrize("chosen", [None, ["2024-03-01", "2024-08-15"]])
def test_categories_are_compared_for_the_same_days(chosen):
    selection = {"range": [day_of(d) for d in chosen] if chosen else None, "picks": {}}
    table, dates, _data, [bars, card, rows, two] = views_of(["total sales by region vs last year", "total sales vs last year", "table of total sales by region vs last year", "table of total sales, average cost by region vs last year"], selection=selection)
    now, before = (tuple(map(pd.Timestamp, chosen)), tuple(pd.Timestamp(d) - pd.DateOffset(years=1) for d in chosen)) if chosen else this_year(dates["day"])
    sums = [table[dates["day"].between(*span)].groupby("region")["sales"].sum() for span in (now, before)]
    assert [bars["ranges"][k] for k in ("now", "before")] == [[(day - EPOCH).days for day in span] for span in (now, before)]
    assert {g["name"]: (pytest.approx(g["value"]), pytest.approx(g["before"])) for g in bars["groups"]} == {r: (sums[0][r], sums[1][r]) for r in sums[0].index}
    assert close(card["value"], sums[0].sum()) and close(card["change"]["valueBefore"], sums[1].sum()) and close(card["change"]["percent"], (sums[0].sum() / sums[1].sum() - 1) * 100)
    assert [c["shows"] for c in rows["columns"]] == ["value", "before", "change"] and [c["shows"] for c in two["columns"]] == ["value", "change"] * 2
    for group in rows["groups"]:
        a, b = sums[0][group["name"]], sums[1][group["name"]]
        assert group["values"] == pytest.approx([a, b, (a - b) / b])
    assert rows["totals"] == pytest.approx([sums[0].sum(), sums[1].sum(), sums[0].sum() / sums[1].sum() - 1])


def test_who_bought_only_last_year_is_not_forgotten():
    frame = pd.DataFrame({"day": ["2024-02-01", "2024-02-02", "2025-02-01", "2025-03-01"], "who": ["gone", "stays", "stays", "new"], "n": [5, 2, 3, 4]})
    _table, _dates, _data, [bars] = views_of(["total n by who vs last year"], frame)
    assert {g["name"]: (g["value"], g["before"]) for g in bars["groups"]} == {"new": (4, None), "stays": (3, 2), "gone": (0, 5)}


def test_the_facts_for_the_ai_are_the_ones_on_the_page():
    texts = ["total sales vs last year", "total sales by region vs last year", "total sales by month vs last year", "spread of sales"]
    table, dates, _data, [card, bars, line, spread] = views_of(texts)
    facts = [visual_facts(parse_visual(t, table, dates), table, dates) for t in texts]
    assert (facts[0]["value"], facts[0]["a_year_before"]) == pytest.approx((card["value"], card["change"]["valueBefore"])) and facts[0]["percent_change"] == pytest.approx(card["change"]["percent"], abs=0.01)
    assert facts[1]["days"] == ["2025-01-01", facts[1]["days"][1]] and facts[1]["highest"][0]["value"] == pytest.approx(bars["groups"][0]["value"]) and facts[1]["a_year_before"][bars["groups"][0]["name"]] == pytest.approx(bars["groups"][0]["before"])
    newest = max(i for i, p in enumerate(line["periods"]) if p["complete"])
    assert facts[2]["against_last_year"]["value"] == pytest.approx(line["series"][0]["values"][newest]) and facts[2]["against_last_year"]["a_year_before"] == pytest.approx(line["before"][newest])
    assert facts[3]["middle"] == pytest.approx(spread["middle"]) and facts[3]["filled"] == spread["count"]


# ---------------------------------------------------------------- the newer kinds of charts


@pytest.mark.parametrize("measure", ["total sales", "average sales", "total sales / number of rows"])
def test_a_matrix_has_the_right_totals(measure):
    table, dates, parsed, data = page_of([f"{measure} by product and region as matrix", f"{measure} by quarter and region as matrix"])
    selections = random_selections(data, 5, seed=measure)
    views = iter(run_engine(data, [{"visual": v, **s} for s in selections for v in data["visuals"]])["views"])
    for selection in selections:
        expected, one = Expected(table, dates, data, selection), parsed[0]["measures"][0]
        view, over_time = next(views), next(views)
        product, region = (d["dim"] for d in data["visuals"][0]["by"])
        cells, rows, columns = expected.by(one, [product, region]), expected.by(one, [product]), expected.by(one, [region])
        assert close(view["whole"], expected.whole(one)) and {r["code"]: pytest.approx(r["total"]) for r in view["rows"]} == rows and {c["code"]: pytest.approx(c["total"]) for c in view["columns"]} == columns
        for row in view["rows"]:
            assert all(close(value, cells.get((row["code"], column["code"]))) for column, value in zip(view["columns"], row["values"]))
        some, some_dates = expected.rows()
        wanted = by_period(some, some_dates, one, over_time["unit"]) if len(some) else {}
        assert {r["code"]: pytest.approx(r["total"]) for r in over_time["rows"]} == wanted


def test_scatter_spread_waterfall_and_parts():
    texts = ["scatter of total sales, average cost by product", "spread of change", "total change by region as waterfall", "total sales by month as waterfall", "total sales by region as donut", "total sales by product as treemap", "total sales by region as funnel", "total sales by region as columns", "total sales by month and region as columns", "total sales by month and region as area", "total sales by month and region as share"]
    table, _dates, data, views = views_of(texts)
    scatter, spread, steps, months, donut, tree, funnel, columns, *stacked = views
    assert {p["name"]: (pytest.approx(p["x"]), pytest.approx(p["y"])) for p in scatter["points"]} == {p: (g["sales"].sum(), g["cost"].mean()) for p, g in table.groupby("product")}
    values = table["change"]
    assert sum(b["count"] for b in spread["bins"]) == len(values) and spread["middle"] == values.median() and spread["average"] == pytest.approx(values.mean())
    assert all(b["count"] == ((values >= b["from"]) & (values < b["to"])).sum() for b in spread["bins"][:-1]) and spread["bins"][0]["from"] <= values.min() and spread["bins"][-1]["to"] >= values.max()
    assert steps["whole"] == pytest.approx(values.sum()) and steps["steps"][0]["from"] == 0 and all(a["to"] == b["from"] for a, b in zip(steps["steps"], steps["steps"][1:]))
    assert months["whole"] == pytest.approx(table["sales"].sum()) and len(months["steps"]) == 29
    assert donut["kind"] == "share" and donut["whole"] == pytest.approx(table["sales"].sum())
    assert [v["kind"] for v in (tree, funnel, columns, *stacked)] == ["groups"] * 3 + ["time"] * 3 and len(tree["groups"]) == 9
    assert all(len(v["series"]) == 3 for v in stacked) and [v["type"] for v in data["visuals"]][-3:] == ["columns", "area", "share"]


@pytest.mark.parametrize(("text", "words"), [
    ("average sales by region as donut", "Only totals"), ("average sales by month and region as area", "Only totals"), ("total sales by region as area", "It can be: bars, columns, donut"), ("total sales by region running", "has to be a day, week"), ("average sales by month running", "Only totals"),
    ("total sales by month and region vs last year", "at most one thing"), ("total sales by region as growth", "has to be a day, week"), ("total sales by region as donut goal 5", "can have a goal as"), ("scatter of total sales by region", "needs two numbers"), ("scatter of total sales, total cost", "needs two numbers"),
    ("spread of region", "holds numbers"), ("spread of sales sideways", "'sideways' at the end"), ("5 + 3", "nothing from the file"), ("(total sales", "isn't closed"), ("total sales + ", "'+' at the end"), ("total sales by region vs yesterday", "'vs yesterday' at the end"), ("total sales by month goal much", "'goal much' at the end"),
])
def test_what_does_not_go_together(text, words):
    table, dates = prepare(SALES)
    with pytest.raises(ValueError, match=re.escape(words)):
        parse_visual(text, table, dates)


def test_without_dates_there_is_no_last_year():
    table, dates = prepare(SALES.drop(columns="day"))
    with pytest.raises(ValueError, match="no date column"):
        parse_visual("total sales vs last year", table, dates)
    assert page_date([], dates) is None


# ---------------------------------------------------------------- pages, notes and writing them down

LAYOUT = [
    "number of rows", "page: Sales", "Revenue: total sales vs last year goal 5000 in €", "text: These numbers are from the shop: only online orders.", "total sales by month vs last year in € wide", "(total sales - total cost) / total sales by month in %",
    "total sales by month running within the year vs last year", "total sales by month smoothed over 3 as growth", "total sales by month as columns goal 1200.5", "page: Details", "total sales by product and region as matrix", "total sales by month and region as share full", "table of total sales, total cost by product top 5 vs last year",
    "scatter of total sales, total cost by product", "spread of sales half", "total sales by product as treemap", "total sales - (total cost + 2 * number of rows) by region as waterfall", "total sales by region as funnel", "total sales by region as donut", "total sales by month running", "page: Empty",
]


def test_the_page_writes_down_everything_new(tmp_path):
    table, dates, parsed, data = page_of(LAYOUT, filters=["region"])
    result = run_engine(data, [])
    assert data["pages"] == ["Overview", "Sales", "Details", "Empty"] and [v["page"] for v in data["visuals"]] == [0] + [1] * 7 + [2] * 10
    (tmp_path / "layout.txt").write_text(result["layout"], encoding="utf-8")
    layout = read_layout(str(tmp_path / "layout.txt"))
    again, pages, problems = read_visuals(layout["visuals"], table, dates)
    assert not problems and pages == data["pages"] and json_safe(pack(table, dates, again, ["region"]))["visuals"] == data["visuals"]
    for visual, types in zip(data["visuals"], result["types"]):
        assert visual["type"] in [*types, "text", "scatter", "spread"]
    assert result["titles"][1:9] == ["Revenue", "", "Total sales by month, compared with last year", "(Total sales \u2212 total cost) / total sales by month", "Total sales by month, added up within the year, compared with last year",
                                     "Growth of total sales by month, average of 3 months", "Total sales by month", "Total sales by product and region"]
    assert result["titles"][9] == "Total sales by month and region, in shares"


def test_a_dashboard_with_pages(tmp_path):
    path = tmp_path / "sales.csv"
    SALES.to_csv(path, index=False)
    report = dashboard_file(str(path), LAYOUT)
    assert report["pages"] == ["Overview", "Sales", "Details", "Empty"] and len(report["visuals"]) == 18 and report["visuals"][2] == {"visual": LAYOUT[3], "shown_as": "text"}
    assert dashboard_file(str(path), ["total sales"]).get("pages") is None
    assert tidy_facts({"a": [103979.70999999999, 1, None, "x"], "b": 0.33628858937960104}) == {"a": [103979.71, 1, None, "x"], "b": 0.336288589380}
    table, dates = prepare(SHOP)
    assert read_visuals(["page: A", "total amount", "total nope"], table, dates)[1:] == (["A"], [("total nope", "'nope' doesn't start with a column. The columns are: order_id, Order Date, region, amount, unit price, shipping.")])


ANSWERS = [
    ("region,sales\nNorth,5\nSouth,7\n", "total sales by region"),
    ("month,revenue\n2025-01-01,5\n2025-02-01,7\n2025-03-01,9\n", "total revenue by month"),
    ("month,product,revenue\n2025-01-01,A,5\n2025-01-01,B,7\n2025-02-01,A,9\n2025-02-01,B,1\n", "total revenue by month and product"),
    ("customer_id,average_price\nC1,5.5\nC2,7.25\nC3,1.5\n", "average average_price by customer_id"),
    ("total\n1204\n", "total total"),
    ("region\nNorth\nSouth\n", "number of rows by region"),
    ("city,region,sales\nA,North,1\nB,North,2\nC,South,3\nD,South,4\n", "total sales by city"),
]


@pytest.mark.parametrize("text, wanted", ANSWERS)
def test_a_chart_for_the_answer_to_a_question(text, wanted):
    table, dates = prepare(pd.read_csv(io.StringIO(text)))
    assert suggest_chart(table, dates) == wanted
    parse_visual(wanted, table, dates)


def test_a_chart_can_be_written_down_again():
    table, dates = prepare(SALES)
    lines = [
        "total sales", "Margin: (total sales - total cost) / total sales in %", "average sales by region top 5", "total sales by month and region as area", "total sales by region as donut wide",
        "total sales by quarter running within the year vs last year", "total sales by month smoothed over 3", "total sales by month as columns goal 5000 in €", "table of total sales, number of rows by region vs last year",
        "scatter of total sales, total cost by region", "spread of sales", "total sales vs total cost by month", "total sales vs total cost", "total sales by year vs last year as growth", "number of different region by month of day", "text: Only a note.",
    ]
    for line in lines:
        visual = parse_visual(line, table, dates)
        again = parse_visual(visual_line(visual), table, dates)
        assert {**again, "text": ""} == {**visual, "text": ""}, (line, visual_line(visual))


def test_charts_of_sums_say_the_same_as_charts_of_all_rows():
    """A big table is added up in its database (sums_query in sources.py). The suggested charts have to know that
    a row stands for several."""
    orders = SALES.assign(price=[3.5 + i % 7 for i in range(len(SALES))])
    day = next(c for c in prepare(orders)[1])
    sums = orders.groupby([day, "region"], as_index=False).agg(sales=("sales", "sum"), cost=("cost", "sum"), price=("price", "sum"), rows=("price", "size"))
    values = []
    for table in (orders, sums):
        table, dates = prepare(table)
        lines = suggest_dashboard(table, dates)[0]
        visuals, _pages, problems = read_visuals(lines, table, dates)
        assert not problems
        values.append({line.partition(":")[0].lower() if ":" in line else line: visual_facts(v, table, dates).get("value") for line, v in zip(lines, visuals) if v["type"] == "card"})
    assert "Number of rows: total rows" in lines and not any("average" in line.partition(":")[2] or line.startswith("average") for line in lines)
    whole, added = values
    assert len(added) >= 4 and all(close(added[name], whole[name]) for name in added if name in whole) and {"number of rows", "total sales", "average sales"} <= set(added) & set(whole)
