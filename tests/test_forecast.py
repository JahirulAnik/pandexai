import json
import math
import random
import subprocess
import sys

import pandas as pd
import pytest
from conftest import SCRIPTS_DIR
from forecast import forecast_file
from forecaster import FEWEST, forecast, tried_out, without_gaps
from openpyxl import load_workbook
from test_dashboard import run_engine
from visuals import pack, parse_visual, prepare, visual_facts, visual_line


def year(n, noise=0.05, slope=5, seed=1):
    """Months with a clear course of the year: December is the best."""
    chance = random.Random(seed)
    return [(1000 + slope * i) * (1 + 0.3 * math.sin(2 * math.pi * i / 12) + (0.8 if i % 12 == 11 else 0)) * (1 + chance.gauss(0, noise)) for i in range(n)]


def orders(values, start="2022-01"):
    """Four rows for the sales of each month, and one more for the month that isn't over."""
    months = pd.period_range(start, periods=len(values), freq="M")
    rows = [(str(m.start_time.date() + pd.Timedelta(days=d)), v / 4, "North" if d > 9 else "South") for m, v in zip(months, values) for d in (0, 9, 18, m.days_in_month - 1)]
    after = months[-1] + 1
    return pd.DataFrame([*rows, (str(after.start_time.date()), 50.0, "North")], columns=["order_date", "amount", "region"])


def test_the_course_of_the_year_is_found_and_goes_on():
    past = year(48)
    found, real = forecast(past, "month", 12), year(60)[48:]
    assert found["season"] and found["values"].index(max(found["values"])) == 11
    assert sum(abs(f - r) for f, r in zip(found["values"], real)) / sum(real) < 0.1
    assert all(low < value < high for value, low, high in zip(found["values"], found["low"], found["high"]))
    assert found["high"][11] - found["low"][11] > 0


def test_without_a_course_it_follows_the_level_and_gets_less_sure():
    chance = random.Random(2)
    found = forecast([500 + chance.gauss(0, 20) for _ in range(20)], "month", 6)
    assert not found["season"] and all(450 < v < 550 for v in found["values"])
    widths = [high - low for low, high in zip(found["low"], found["high"])]
    assert widths == sorted(widths)


def test_a_steady_rise_goes_on_and_what_was_never_negative_stays_so():
    assert forecast([100 + 10 * i for i in range(24)], "month", 3)["values"][0] == pytest.approx(340, rel=0.03)
    falling = forecast([100, 80, 60, 45, 30, 15, 5, 0], "month", 6)
    assert min(falling["low"]) >= 0 and min(falling["values"]) >= 0
    assert forecast([7.0] * 12, "month", 2)["values"] == pytest.approx([7, 7])


def test_too_little_is_too_little():
    assert forecast([1, 2, 3, 4, 5], "month", 3) is None
    assert without_gaps([None, 1, 2, None, 4, 5, 6, 7, None]) == [1, 2, 3, 4, 5, 6, 7]
    assert without_gaps([1, None, None, None, 5, 6, 7, 8, 9][:6]) is None


@pytest.mark.parametrize("unit", ["day", "week", "month", "quarter", "year"])
def test_the_page_calculates_the_same(unit):
    chance, season = random.Random(unit), {"day": 7, "week": 52, "month": 12, "quarter": 4, "year": 1}[unit]
    cases = []
    for _ in range(40):
        n, wave = chance.randint(3, 150), chance.choice([0, 0, 40, 90])
        cases.append([[max(-20 if chance.random() < 0.1 else 0, 100 + wave * math.sin(2 * math.pi * i / season) + chance.gauss(0, 15) + i * 0.3) for i in range(n)], unit, chance.randint(1, 12)])
    code = 'const p = require(process.argv[1]); console.log(JSON.stringify(JSON.parse(require("fs").readFileSync(0, "utf8")).map(c => p.forecastOf(...c))))'
    try:
        out = subprocess.run(["node", "-e", code, str(SCRIPTS_DIR / "dashboard_page.js")], input=json.dumps(cases), capture_output=True, text=True, check=True)
    except FileNotFoundError:
        pytest.skip("needs Node.js")
    seasons = 0
    for case, page in zip(cases, json.loads(out.stdout)):
        own = forecast(*case)
        assert (own is None) == (page is None)
        if own:
            seasons += own["season"]
            assert own["season"] == page["season"]
            for name in ("values", "low", "high"):
                assert page[name] == pytest.approx(own[name], rel=1e-9, abs=1e-9)
    assert seasons or season in (1, 52)


def test_in_a_dashboard_the_page_and_the_facts_agree():
    table, dates = prepare(orders(year(40)))
    lines = ["total amount by month forecast 3", "total amount by month as columns forecast", "average amount by month with a forecast of 2 months", "number of rows by quarter forecast 1 goal 5"]
    visuals = [parse_visual(t, table, dates) for t in lines]
    assert [v["ahead"] for v in visuals] == [3, "auto", 2, 1]
    assert [visual_line(parse_visual(visual_line(v), table, dates)) for v in visuals] == [visual_line(v) for v in visuals]
    data = {**pack(table, dates, visuals, ["region"]), "title": "x", "rowCount": len(table)}
    nothing = {"range": None, "picks": {}}
    found = run_engine(data, [{"visual": v, **nothing} for v in data["visuals"]] + [{"visual": data["visuals"][0], "range": None, "picks": {data["filters"][0]: [0]}}])
    assert "total amount by month of order_date forecast 3" in found["layout"] and found["titles"][0] == "Total amount by month, with a forecast"
    for visual, view, further in zip(visuals, found["views"], (4, 4, 3, 2)):
        facts, ahead = visual_facts(visual, table, dates)["forecast"], view["forecast"]
        shown = [(v, a, b) for v, a, b in zip(ahead["values"], ahead["low"], ahead["high"]) if v is not None]
        assert len(shown) == len(facts) == further
        for (v, a, b), fact in zip(shown, facts):
            assert (v, a, b) == pytest.approx((fact["value"], fact["low"], fact["high"]))
        assert sum(bool(p.get("future")) for p in view["periods"]) in (further, further - 1)
    assert found["views"][-1]["forecast"]["values"] != found["views"][0]["forecast"]["values"]  # only one region


def test_a_chosen_range_looks_ahead_from_its_end():
    table, dates = prepare(orders(year(40)))
    visual = parse_visual("total amount by month forecast 3", table, dates)
    data = {**pack(table, dates, [visual], []), "title": "x", "rowCount": len(table)}
    until = (pd.Timestamp("2024-06-30") - pd.Timestamp("1970-01-01")).days
    view = run_engine(data, [{"visual": data["visuals"][0], "range": [until - 180, until], "picks": {}}])["views"][0]
    own = forecast(year(40)[:30], "month", 3)
    assert [v for v in view["forecast"]["values"] if v is not None] == pytest.approx(own["values"], rel=1e-6)


@pytest.mark.parametrize("text", ["total amount by region forecast 3", "total amount by month and region forecast 3", "total amount by month vs last year forecast 3", "total amount forecast 3", "total amount by month running forecast 2", "table of total amount by month forecast 2"])
def test_where_a_forecast_makes_no_sense(text):
    table, dates = prepare(orders(year(24)))
    with pytest.raises(ValueError, match="can't have a forecast"):
        parse_visual(text, table, dates)


def test_the_command(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    orders(year(40)).to_csv("orders.csv", index=False)
    report = forecast_file("orders.csv", per="month")
    assert report["what"] == "total amount" and report["finished_periods"] == 40 and report["unfinished"] == "2025-05" and [f["period"] for f in report["forecast"]] == ["2025-05", "2025-06", "2025-07", "2025-08"]
    assert report["season_found"] and report["usual_course"][0]["when"] == "December" and report["usual_course"][0]["percent"] > 20
    assert report["together"]["compared_with"] == "the same time a year before" and report["together"]["value"] == pytest.approx(sum(f["value"] for f in report["forecast"][1:]), rel=1e-3)
    assert report["tried_out"]["percent_off"] < report["tried_out"]["percent_off_if_simply_the_same_as_before"] + 5
    sheet = load_workbook(report["forecast_file"])["forecast"]
    assert [c.value for c in sheet[1]] == ["period", "total amount", "forecast", "low", "high"] and sheet.max_row == 45 and len(sheet._charts) == 1
    page = (tmp_path / report["page_file"]).read_text(encoding="utf-8")
    assert '"ahead":3' in page and '"locked":true' in page
    few = forecast_file("orders.csv", "number of rows", "month", 2, ["region = North", "year >= 2024"])
    assert few["rows_used"] == 33 and few["steps"] == 2 and few["too_short_for_a_season"]
    with pytest.raises(ValueError, match="too little for a forecast"):
        forecast_file("orders.csv", per="year")
    with pytest.raises(ValueError, match="one number over time"):
        forecast_file("orders.csv", "total amount by region")
    pd.DataFrame({"a": [1, 2]}).to_csv("plain.csv", index=False)
    with pytest.raises(ValueError, match="no date column"):
        forecast_file("plain.csv")


def test_trying_it_out_hides_the_newest_periods():
    past = year(48, noise=0.02)
    tried = tried_out(past, "month", 3)
    assert tried["times"] == 6 and tried["off"] < tried["simple_off"] and 0 <= tried["inside"] <= 1
    assert tried_out(past[:FEWEST], "month", 3) is None


def test_the_command_line(tmp_path):
    orders(year(30)).to_csv(tmp_path / "orders.csv", index=False)
    out = subprocess.run([sys.executable, str(SCRIPTS_DIR / "forecast.py"), "orders.csv", "--what", "average amount", "--per", "quarter", "--steps", "2"], capture_output=True, text=True, encoding="utf-8", cwd=tmp_path)
    report = json.loads(out.stdout)
    assert report["what"] == "average amount" and report["per"] == "quarter" and report["together"]["is"] == "average"
