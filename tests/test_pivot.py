import json
import math
import random
import subprocess

import pandas as pd
import pytest
from app_pivots import Pivots, line_of
from app_workspace import Problem, Workspace
from clean import json_safe
from conftest import SCRIPTS_DIR
from dashboard import connect_tables
from openpyxl import load_workbook
from pivot import open_pivot, pivot_file, rows_behind, wish_of
from pivoter import Pivot
from visuals import MAX_PACKED_ROWS, PARTS_OF, pack, parse_visual, prepare, suggest_pivot, visual_line

CODE = """
const page = require(process.argv[1]), {data, selection: s} = JSON.parse(require("fs").readFileSync(0, "utf8"));
const selection = {range: s.range, picks: new Map(Object.entries(s.picks).map(([d, c]) => [Number(d), new Set(c)]))};
console.log(JSON.stringify(data.visuals.map(v => { const t = page.viewOf(data, v, selection), everything = {id: 0, path: []};
  return {rows: t.rows.length, columns: t.columns.length, hidden: t.hidden, line: page.visualText(data, v), title: page.titleOf(data, v),
    values: [...t.rows, everything].map(r => [...t.columns, everything].map(c => v.measures.map((_m, m) => t.value(r.id, c.id, m))))}; })));
"""


def shop(n=600, seed=4):
    chance = random.Random(seed)
    return pd.DataFrame({
        "order_id": range(1, n + 1), "day": [None if chance.random() < 0.03 else str((pd.Timestamp("2023-01-05") + pd.Timedelta(days=chance.randint(0, 900))).date()) for _ in range(n)],
        "customer": [chance.choice(["c1", "c2", "c3", "c4", None]) for _ in range(n)], "product": [chance.choice(["Chair", "Table", "Lamp"]) for _ in range(n)],
        "amount": [None if chance.random() < 0.05 else round(chance.uniform(5, 400), 2) for _ in range(n)], "cost": [round(chance.uniform(5, 200), 2) for _ in range(n)]})


CUSTOMERS = pd.DataFrame({"customer": ["c1", "c2", "c3", "c4"], "region": ["North", "South", "North", "West"], "visits": [3, 4, 5, 6]})


def hold_against_each_other(table, dates, visuals, picks=None, rows=None):
    data = json_safe({**pack(table, dates, visuals, []), "rowCount": len(table)})
    try:
        out = subprocess.run(["node", "-e", CODE, str(SCRIPTS_DIR / "dashboard_page.js")], input=json.dumps({"data": data, "selection": {"range": None, "picks": picks(data) if picks else {}}}), capture_output=True, text=True, encoding="utf-8")
    except FileNotFoundError:
        pytest.skip("needs Node.js")
    assert out.returncode == 0, out.stderr[-1500:]
    if rows is not None:
        table, dates = table[rows], {c: d[rows] for c, d in dates.items()}
    found = json.loads(out.stdout)
    for visual, page in zip(visuals, found):
        pivot = Pivot(table, dates, visual)
        assert (len(pivot.rows), len(pivot.columns), pivot.hidden) == (page["rows"], page["columns"], page["hidden"]), visual["text"]
        for row, line in zip([*(r["path"] for r in pivot.rows), ()], page["values"]):
            for column, cell in zip([*(c["path"] for c in pivot.columns), ()], line):
                for m, there in enumerate(cell):
                    here = pivot.value(row, column, m)
                    assert (here or 0) == (there or 0) if here is None or there is None else math.isclose(here, there, rel_tol=1e-9, abs_tol=1e-9), (visual["text"], row, column, m)
    return found


LINES = [
    "pivot of total amount by product across year", "pivot of total amount, average amount, number of rows, highest cost by customer, product across year, quarter", "pivot of (total amount - total cost) / total amount by month across year in %",
    "pivot of total amount by customer, product as share of the row across year".replace(" as share of the row across year", " across year as share of the row"), "pivot of total amount by product across customer as share of the column", "pivot of number of rows by weekday, product as share of all",
    "pivot of number of different customer by quarter, month", "pivot of total amount by customer, product highest first top 2", "pivot of average amount by product, customer across year lowest first", "pivot of total amount", "pivot of number of rows across year, quarter, month",
    "Days: pivot of total amount by day of day across month top 5",
]


def test_the_page_adds_up_like_pandas():
    table, dates = prepare(shop())
    visuals = [parse_visual(t, table, dates) for t in LINES]
    found = hold_against_each_other(table, dates, visuals)
    assert found[0]["line"] == "pivot of total amount by product across year of day" and found[0]["title"] == "Total amount by product for each year" and found[-1]["title"] == "Days"
    for visual, page in zip(visuals, found):
        again = parse_visual(page["line"], table, dates)
        assert {k: v for k, v in again.items() if k != "text"} == {k: v for k, v in visual.items() if k != "text"}
        assert visual_line(parse_visual(visual_line(visual), table, dates)) == visual_line(visual)


def test_filters_reach_every_total():
    table, dates = prepare(shop())
    visuals = [parse_visual(t, table, dates) for t in LINES[:3]]
    hold_against_each_other(table, dates, visuals, lambda data: {next(i for i, d in enumerate(data["dims"]) if d["name"] == "product"): [0, 2]}, table["product"].isin(["Chair", "Table"]))


def test_linked_tables():
    orders, customers = prepare(shop()), prepare(CUSTOMERS)
    model = connect_tables(("orders", *orders), [("customers", *customers)], ["orders.customer = customers.customer"])
    for line in ("pivot of total amount, average amount by region, product across year", "pivot of total amount, total visits, number of rows in customers by region, customer", "pivot of total amount / total visits by region"):
        table, dates, visuals = model.gather([parse_visual(line, model, model.dates)], PARTS_OF, False, MAX_PACKED_ROWS)
        hold_against_each_other(table, dates, visuals)


def test_months_stand_next_to_each_other_only_if_the_years_do():
    table, dates = prepare(shop())
    apart = Pivot(table, dates, parse_visual("pivot of total amount by month across year", table, dates))
    assert [apart.label(0, r["path"][0]) for r in apart.rows][:3] == ["January", "February", "March"] and len(apart.rows) == 13 and apart.label(0, apart.rows[-1]["path"][0]) == "(no date)"
    alone = Pivot(table, dates, parse_visual("pivot of total amount by month", table, dates))
    assert alone.label(0, alone.rows[0]["path"][0]) == "January 2023" and len(alone.rows) > 28


@pytest.mark.parametrize(("line", "why"), [
    ("pivot of total amount by product, product", "twice"), ("pivot of average amount by product as share of the row", "add up to a whole"), ("pivot of total amount by a, b", "doesn't start with a column"),
    ("pivot of total amount by product, customer, day, order_id, cost", "at the most"), ("pivot of total amount by product sideways", "couldn't be understood"),
])
def test_what_does_not_work_is_explained(line, why):
    table, dates = prepare(shop())
    with pytest.raises(ValueError, match=why):
        parse_visual(line, table, dates)


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    shop().to_csv("orders.csv", index=False)
    CUSTOMERS.to_csv("customers.csv", index=False)
    return tmp_path


def test_the_excel_file(folder):
    report = pivot_file("orders.csv", "total amount, number of rows by product, customer across year as share of the row", only=["year >= 2024"])
    book = load_workbook(report["pivot_file"])
    sheet, data = book["pivot"], book["data"]
    assert [sheet.cell(1, c).value for c in (2, 4, 6)] == ["2024", "2025", "All"] and sheet.cell(2, 1).value == "Product, customer" and sheet.cell(2, 2).value == "Total amount"
    assert sheet.cell(3, 1).value == "Chair" and sheet.cell(3, 1).font.bold and sheet.cell(4, 1).value == "c1" and sheet.cell(4, 1).alignment.indent == 2 and sheet.row_dimensions[4].outlineLevel == 1
    assert sheet.cell(3, 2).number_format == "0.0%" and sheet.cell(3, 2).value + sheet.cell(3, 4).value == pytest.approx(1) and sheet.cell(sheet.max_row, 1).value == "All"
    rows = shop()
    rows = rows[rows["day"].fillna("") >= "2024"]
    assert [c.value for c in data[1]] == ["product", "customer", "year", "Total amount", "Number of rows"] and sum(r[4].value for r in data.iter_rows(min_row=2)) == len(rows)
    assert sum(r[3].value or 0 for r in data.iter_rows(min_row=2)) == pytest.approx(rows["amount"].sum())
    assert report["shows"].startswith("total amount") and report["line_count"] == 18 and report["all"]["all Number of rows".replace("Number", "number")] == pytest.approx(1)


def test_the_rows_behind_a_number(folder):
    rows = shop()
    behind = rows_behind("orders.csv", "total amount", [{"column": "product", "values": ["Lamp"]}, {"column": "day", "part": "month", "is": 0}, {"column": "customer", "values": [None]}])
    wanted = rows[(rows["product"] == "Lamp") & rows["day"].fillna("").str.contains("-01-") & rows["customer"].isna()]
    assert behind["row_count"] == len(wanted) and [r[0] for r in behind["rows"]] == list(wanted["order_id"]) and behind["row_numbers"] == [i + 2 for i in wanted.index]
    first, last = ((pd.Timestamp(d) - pd.Timestamp("1970-01-01")).days for d in ("2024-01-01", "2024-03-31"))
    assert rows_behind("orders.csv", "total amount", [{"column": "day", "from": first, "to": last}])["row_count"] == rows["day"].fillna("").between("2024-01-01", "2024-03-31").sum()
    given = {"name": "orders", "tables": [{"name": "customers", "file": "customers.csv"}], "links": [["orders", "customer", "customers", "customer"]]}
    north = rows_behind("orders.csv", "total amount", [{"column": "region", "values": ["North"]}], given)
    assert north["file"] == "orders.csv" and north["row_count"] == rows["customer"].isin(["c1", "c3"]).sum()
    there = rows_behind("orders.csv", "total visits", [{"column": "region", "values": ["North"]}], given, "Northern customers")
    assert there["file"] == "customers.csv" and there["row_count"] == 2 and load_workbook(there["saved_file"])["result"].max_row == 3


def test_a_first_one_suggests_itself_and_can_be_changed(folder):
    made = open_pivot("orders.csv", color="#0c7a74")
    assert made["line"] == "pivot of total amount by customer across year of day" and made["wish"]["columns"] == [{"name": "day", "unit": "year"}] and '"pivot":true' in made["page"]
    assert {f["name"]: f["kind"] for f in made["fields"]} == {"order_id": "ID", "day": "date", "customer": "text", "product": "text", "amount": "number", "cost": "number"}
    assert parse_visual(line_of(made["wish"]), *prepare(shop()))["measures"] == [{"kind": "total", "column": "amount"}]
    table, dates = prepare(shop())
    line = "pivot of total amount / number of rows, number of different customer by product across month of day as share of all highest first top 4"
    with pytest.raises(ValueError):
        parse_visual(line, table, dates)
    visual = parse_visual(line.replace(" as share of all", ""), table, dates)
    again = parse_visual(line_of(wish_of(visual)), table, dates)
    assert {**again, "text": ""} == {**visual, "text": ""} == {**parse_visual(visual_line(visual), table, dates), "text": ""}
    assert suggest_pivot(*prepare(CUSTOMERS)) == "pivot of total visits by region"


@pytest.fixture
def app(folder):
    workspace = Workspace(folder)
    yield Pivots(workspace)
    workspace.rest(everything=True)


def test_in_the_app(app, folder):
    made = app.open({"file": "orders.csv"})
    assert app.workspace.kept_page(made["page"]).startswith(b"<!doctype html>")
    wish = {**made["wish"], "rows": [{"name": "product"}], "columns": [], "values": [{"kind": "total", "name": "cost"}, {"kind": "rows"}], "filters": ["customer"]}
    kept = app.keep({"id": made["pivot"]["id"], "name": "Costs", "wish": wish})["pivot"]
    assert kept["line"] == "pivot of total cost, number of rows by product" and app.open({"id": kept["id"]})["wish"]["filters"] == ["customer"]
    saved = app.save({"id": kept["id"], "picks": [{"column": "customer", "values": ["c1", None]}]})
    rows = shop()
    assert load_workbook(folder / saved["file"])["pivot"].cell(5, 3).value == (rows["customer"].isna() | (rows["customer"] == "c1")).sum()
    assert app.behind({"id": kept["id"], "measure": "total cost", "conditions": [{"column": "product", "values": ["Lamp"]}]})["row_count"] == (rows["product"] == "Lamp").sum()
    dashboard = app.put_on_dashboard({"id": kept["id"]})["dashboard"]
    app.put_on_dashboard({"id": kept["id"], "dashboard": dashboard})
    assert app.workspace.layout(dashboard)["charts"] == ["Costs: pivot of total cost, number of rows by product"] * 2
    gone = app.remove(kept["id"])["removed"]
    assert not app.public()["pivots"] and app.put_back(gone)["pivots"] == [gone]
    # The file has other columns now: what is kept for it begins anew instead of being lost in an error.
    CUSTOMERS.to_csv(folder / "orders.csv", index=False)
    with pytest.raises(Problem):
        app.open({"id": kept["id"]})
    assert app.open({"id": kept["id"], "anew": True})["pivot"]["line"] == "pivot of total visits by region"


def test_a_page_cannot_write_anything_into_the_line():
    with pytest.raises(Problem):
        line_of({"values": [{"kind": "drop", "name": "x"}]})
    with pytest.raises(Problem):
        line_of({"values": [{"kind": "rows"}], "rows": [{"name": "x", "unit": "all of it"}]})
    assert line_of({"values": [{"kind": "total", "name": 'a" by b'}]}) == 'pivot of total "a by b"'
