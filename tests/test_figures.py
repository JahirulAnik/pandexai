import json
import subprocess
import sys

import figures
import pandas as pd
import pytest
from app_figures import Figures
from app_workspace import Problem, Workspace
from calculate import calculate_file
from dashboard import dashboard_file
from test_dashboard import run_engine
from visuals import measure_label, pack, parse_visual, prepare, visual_line
from watch import watched

ORDERS = pd.DataFrame({
    "order_id": range(1, 9), "day": pd.date_range("2025-01-10", periods=8, freq="21D").strftime("%Y-%m-%d"), "region": ["North", "South"] * 4,
    "amount": [100, 200, 300, 400, 500, 600, 700, 800], "profit": [10, 40, 60, 80, 150, 150, 140, 240], "customer": list("aabbccdd")})


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    ORDERS.to_csv(tmp_path / "orders.csv", index=False)
    return tmp_path


def write(folder, text):
    (folder / figures.FILE).write_text(text, encoding="utf-8")


def test_reads_the_file_with_its_notes_and_says_what_is_wrong():
    found, problems = figures.read("# Key figures\n\n# What is left\nMargin = total profit / total amount in %\nnothing here\nTable of x = total amount\n2nd = total amount\nMargin = 1\n\nPer head= total amount/number of rows")
    assert {f["name"]: (f["formula"], f["note"]) for f in found.values()} == {"Margin": ("total profit / total amount in %", "What is left"), "Per head": ("total amount/number of rows", "")}
    assert [line for line, _why in problems] == ["nothing here", "Table of x = total amount", "2nd = total amount", "Margin = 1"]
    assert figures.read(figures.written(found.values()))[0] == found | {k: {**v, "pattern": found[k]["pattern"]} for k, v in found.items()}


@pytest.mark.parametrize(("line", "label", "unit", "value"), [
    ("Margin", "Margin", "%", 870 / 3600), ("margin by region", "Margin", "%", None), ("Margin * 2", "Margin * 2", None, 870 / 1800),
    ("total amount / Clients", "total amount / Clients", None, 900), ('"Average order value" in €', "Average order value", "€", 450), ("Average order value - 50", "Average order value - 50", None, 400),
])
def test_a_key_figure_stands_for_its_formula(folder, line, label, unit, value):
    from visuals import evaluate

    write(folder, "Margin = total profit / total amount in %\nClients = number of different customer\nAverage order value = total amount / number of rows")
    table, dates = prepare(ORDERS)
    visual = parse_visual(line, table, dates)
    measure = visual["measures"][0]
    assert measure_label(measure) == label and (visual["unit"] or measure.get("unit")) == unit
    if value is not None:
        assert evaluate(table, dates, measure, []).iloc[0] == pytest.approx(value)
    assert parse_visual(visual_line(visual), table, dates)["measures"] == visual["measures"]


def test_the_longest_name_counts_and_figures_build_on_each_other(folder):
    write(folder, "Sales = total amount\nSales tax = Sales * 0.2\nAfter tax = Sales - Sales tax in €")
    table, dates = prepare(ORDERS)
    from visuals import evaluate

    assert [evaluate(table, dates, parse_visual(t, table, dates)["measures"][0], []).iloc[0] for t in ("Sales", "sales tax", "After tax")] == [3600, 720, 2880]
    # On a dashboard with other tables the names could mean something else, so the formula is written out.
    assert visual_line(parse_visual("After tax by region", table, dates), lambda c: f"orders.{c}") == '(total "orders.amount") - ((total "orders.amount") * (0.2)) by "orders.region" as bars in €'


@pytest.mark.parametrize(("text", "why"), [
    ("A = B\nB = A", "explained with itself"), ("Total amount = total amount * 1.19", "Give the key figure another name"), ("A = total nothing", "doesn't work here"),
    ("A = 5", "nothing from the data"), ("A = total amount by region", "couldn't be understood"),
])
def test_what_cannot_be_calculated_is_explained(folder, text, why):
    write(folder, text)
    table, dates = prepare(ORDERS)
    with pytest.raises(ValueError, match=why):
        parse_visual(text.split(" = ")[0], table, dates)


def test_calculations_alerts_and_dashboards_use_them(folder):
    write(folder, "Margin = total profit / total amount in %")
    report = calculate_file("orders.csv", ["Margin"], ["region"])
    assert report["units"] == {"Margin": "%"} and {g["region"]: g["Margin"] for g in report["groups"]} == {"North": pytest.approx(360 / 1600, abs=1e-4), "South": pytest.approx(510 / 2000, abs=1e-4)}
    seen = watched("orders.csv", "Margin", per="month")
    assert seen["unit"] == "%" and seen["what"] == "Margin" and seen["periods"][0]["value"] == pytest.approx(50 / 300, abs=1e-4)
    made = dashboard_file("orders.csv", ["Margin", "Margin by month", "table of Margin, total amount by region"])
    assert made["visuals"][0] == {**made["visuals"][0], "visual": "Margin", "value": pytest.approx(870 / 3600)}


def test_the_page_knows_their_names_units_and_offers_them(folder):
    write(folder, "Margin = total profit / total amount in %\nElsewhere = total nothing")
    table, dates = prepare(ORDERS)
    visuals = [parse_visual(t, table, dates) for t in ("Margin by region", "Margin * 2 - total profit", "total profit / (Margin + 1)", "Margin vs total profit by month in kg")]
    data = pack(table, dates, visuals, [])
    assert [(f["figure"], f["unit"], f["kind"]) for f in data["figures"]] == [("Margin", "%", "ratio")]
    found = run_engine({**data, "title": "x"}, [])
    assert found["layout"].split("\n\n")[1].splitlines() == ["Margin by region", "Margin * 2 - total profit", "total profit / (Margin + 1)", "Margin by month of day vs total profit in kg"]
    assert found["titles"][0] == "Margin by region" and found["titles"][2] == "Total profit / (margin + 1)"
    assert "figures" not in pack(table, dates, visuals, [], only_shown=True)


def test_linked_tables_offer_the_figures_that_need_both(folder):
    pd.DataFrame({"customer": list("abcd"), "visits": [1, 2, 3, 4]}).to_csv("customers.csv", index=False)
    write(folder, "Per visit = total amount / total visits\nOnly orders = total amount / number of rows in orders")
    made = dashboard_file("orders.csv", ["Per visit", "Per visit by region"][:1], others=["customers.csv"])
    assert made["visuals"][0]["value"] == 360
    page = (folder / "orders_dashboard_results" / "dashboard.html").read_text(encoding="utf-8")
    assert '"figure":"Per visit"' in page and '"figure":"Only orders"' in page


# ---------------------------------------------------------------- in the app


@pytest.fixture
def app(folder):
    workspace = Workspace(folder)
    yield Figures(workspace)
    workspace.rest(everything=True)


def test_keeping_renaming_and_removing_one(app, folder):
    seen = app.look({"file": "orders.csv", "formula": "= total profit / total amount", "unit": "%", "name": "Margin"})
    assert seen["value"] == pytest.approx(870 / 3600) and seen["unit"] == "%" and b'"bare":true' in app.workspace.kept_page(seen["page"])
    app.keep({"file": "orders.csv", "name": "Margin", "formula": "total profit / total amount", "unit": "%", "note": "What is left"})
    dashboard = app.workspace.build_dashboard("orders.csv", "Sales", charts=["Margin: Margin", "Margin by region", "text: Margin is good", "Margin * 2 vs Margin by month"])[0]
    (folder / ".pandex/app/alerts.json").write_text(json.dumps([{"id": "1", "name": "Low", "what": "Margin / 2", "file": "orders.csv"}]), encoding="utf-8")
    app.keep({"file": "orders.csv", "name": "Double", "formula": "Margin * 2"})
    known = {f["name"]: f for f in app.public()["figures"]}
    assert known["Margin"]["unit"] == "%" and known["Margin"]["formula"] == "total profit / total amount" and [u["name"] for u in known["Margin"]["used"]] == ["Sales", "Low", "Double"]
    app.keep({"file": "orders.csv", "was": "Margin", "name": "Profit share", "formula": "total profit / total amount", "unit": "%", "note": "What is left"})
    assert app.workspace.layout(dashboard["id"])["charts"] == ["Margin: Profit share", "Profit share by region", "text: Margin is good", "Profit share * 2 vs Profit share by month"]
    assert json.loads((folder / ".pandex/app/alerts.json").read_text(encoding="utf-8"))[0]["what"] == "Profit share / 2"
    assert (folder / figures.FILE).read_text(encoding="utf-8").endswith("# What is left\nProfit share = total profit / total amount in %\n\nDouble = Profit share * 2\n")
    assert app.workspace.refresh_dashboard(dashboard["id"])["built"] > dashboard["built"]
    gone = app.remove("Double")["removed"]
    assert app.names() == [{"name": "Profit share", "unit": "%"}]
    assert [f["name"] for f in app.put_back(gone)["figures"]] == ["Profit share", "Double"]


@pytest.mark.parametrize(("message", "why"), [
    ({"name": "", "formula": "total amount"}, "Give it a name"), ({"name": "x", "formula": ""}, "Write what the key figure is"), ({"name": "Table of x", "formula": "total amount"}, "another name"),
    ({"name": "Total amount", "formula": "total amount * 2"}, "already means something else"), ({"name": "x", "formula": "total amount by month"}, "single number"), ({"name": "First", "formula": "total amount"}, "already is a key figure"),
    ({"name": "First", "was": "First", "formula": "Second * 2"}, "explained with itself"),
])
def test_the_app_refuses_what_would_not_work(app, message, why):
    app.keep({"file": "orders.csv", "name": "First", "formula": "total amount"})
    app.keep({"file": "orders.csv", "name": "Second", "formula": "First + 1"})
    with pytest.raises(Problem, match=why):
        app.keep({"file": "orders.csv", **message})


def test_the_command_line_uses_the_file(folder, scripts_dir):
    write(folder, "Margin = total profit / total amount in %")
    out = subprocess.run([sys.executable, str(scripts_dir / "calculate.py"), "orders.csv", "--what", "Margin"], capture_output=True, text=True, encoding="utf-8", cwd=folder)
    assert json.loads(out.stdout)["overall"] == {"Margin": 0.2417}
