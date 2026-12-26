"""The dashboard calculates twice: pandas for the report the AI reads, and JavaScript inside
the page for every click. These tests hold the two against each other on real data."""
import json
import random
import re
import shutil
import subprocess

import pandas as pd
import pytest
from clean import json_safe
from comparer import PERIODS, complete_periods
from conftest import REAL_DATA_DIR, SCRIPTS_DIR
from dashboard import dashboard_file, read_layout
from visuals import EPOCH, evaluate, pack, parse_visual, prepare, pretty, suggest_dashboard, trend_unit, visual_facts

ENGINE = """
const page = require(process.argv[1]);
const {data, jobs} = JSON.parse(require("fs").readFileSync(0, "utf8"));
const views = jobs.map(({visual, range, picks}) => page.viewOf(data, visual,
  {range, picks: new Map(Object.entries(picks).map(([dim, codes]) => [Number(dim), new Set(codes)]))}));
console.log(JSON.stringify({views, layout: page.layoutText(data), titles: data.visuals.map(v => page.titleOf(data, v)),
  types: data.visuals.map(v => page.possibleTypes(data, v.measures, v.by))}));
"""


def run_engine(data, jobs):
    if shutil.which("node") is None:
        pytest.skip("needs Node.js")
    message = json.dumps({"data": json_safe(data), "jobs": jobs})
    proc = subprocess.run(["node", "-e", ENGINE, str(SCRIPTS_DIR / "dashboard_page.js")], input=message, capture_output=True,
                          text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def load(name):
    raw = pd.read_csv(REAL_DATA_DIR / f"{name}.csv", engine="python", on_bad_lines="skip")
    return prepare(raw)


VISUALS = {
    "northwind_orders": [
        "number of rows", "total freight", "Customers: number of different customerID", "total freight / number of rows",
        "total freight by month", "average freight by quarter", "number of rows by week of shippedDate", "highest freight by year",
        "total freight by month and shipVia", "number of different customerID by month and shipCountry", "total freight by shipCountry",
        "average freight by shipCountry top 5", "number of rows by shipVia as share", "total freight by shipCountry and shipVia",
        "total freight by shipVia and shipCountry", "number of rows by shipCountry as share",
        "average freight by shipCountry and shipVia", "table of total freight, lowest freight, number of rows by shipCity",
        "table of number of rows, average freight by month", "total freight by month as columns",
    ],
    "titanic": [
        "number of rows by Sex and Pclass", "average Survived by Sex", "average Age by Pclass", "total Fare by Embarked as share",
        "average Fare by Embarked and Pclass", "highest Age by Sex", "number of different Cabin by Pclass", "average Survived by Pclass and Sex", "average Age",
    ],
    "uci_automobile": ["average price by make top 7", "average price by body_style and fuel_type", "lowest price by make", "average price"],
}


def random_selections(data, count, seed):
    choose, selections = random.Random(seed), [{"range": None, "picks": {}}]
    categories = [i for i, d in enumerate(data["dims"]) if d["type"] == "category" and len(d["values"]) < 60]
    for _ in range(count):
        picks = {}
        for dim in choose.sample(categories, choose.randint(0, 2)):
            size = len(data["dims"][dim]["values"])
            picks[dim] = choose.sample(range(size), choose.randint(1, max(1, size // 2)))
        days = None
        if data["date"] is not None and choose.random() < 0.6:
            days = sorted(choose.randint(data["days"][0], data["days"][1]) for _ in range(2))
        selections.append({"range": days, "picks": picks})
    return selections


class Expected:
    """What pandas says about the rows that pass the filters."""

    def __init__(self, table, dates, data, selection):
        self.dims, self.dates, self.data, self.table = data["dims"], dates, data, table
        self.columns = {str(c): c for c in table.columns}
        self.selection = selection

    def labels(self, dim):
        entry, column = self.dims[dim], self.columns[self.dims[dim]["name"]]
        raw = dict(zip(range(len(self.table)), entry["codes"]))
        return pd.Series(raw, index=range(len(self.table))).set_axis(self.table.index), column

    def rows(self, except_dim=None):
        keep = pd.Series(True, index=self.table.index)
        for dim, codes in self.selection["picks"].items():
            if dim != except_dim:
                keep &= self.labels(dim)[0].isin(codes)
        if self.selection["range"]:
            days = (self.dates[self.columns[self.dims[self.data["date"]]["name"]]] - EPOCH).dt.days
            keep &= days.between(*self.selection["range"])
        return self.table[keep], {c: d[keep] for c, d in self.dates.items()}

    def by(self, measure, groups, except_dim=None):
        table, dates = self.rows(except_dim)
        keys = [self.labels(g)[0][table.index].rename(i) for i, g in enumerate(groups)]
        return {} if len(table) == 0 else evaluate(table, dates, measure, keys).to_dict()

    def whole(self, measure, except_dim=None):
        return self.by(measure, [], except_dim).get("all")


def close(got, wanted):
    return got == pytest.approx(wanted, rel=1e-9, abs=1e-9) if wanted is not None else got is None


def check_view(view, text, visual, expected, table, dates):
    measures, dims = visual["measures"], [expected.data["visuals"][text]["by"][i]["dim"] for i in range(len(visual["by"]))]
    measure = measures[0]
    counts_as_zero = measure["kind"] in ("total", "rows", "different")
    if view["kind"] == "card":
        assert close(view["value"], expected.whole(measure))
    elif view["kind"] in ("groups", "stacked"):
        wanted = expected.by(measure, dims[:1], except_dim=dims[0])
        for group in view["groups"]:
            assert close(group["value"], wanted[group["code"]])
        shown = {g["code"] for g in view["groups"]}
        assert len(wanted) == len(shown) + (view["other"] or {"count": 0})["count"]
        if not expected.dims[dims[0]]["ordered"] and shown:
            assert min(wanted[c] for c in shown) >= max([v for c, v in wanted.items() if c not in shown], default=-1e18)
        if view["kind"] == "stacked":
            cells, named = expected.by(measure, dims, except_dim=dims[0]), {s["code"] for s in view["series"]}
            for group in view["groups"]:
                for series, value in zip(view["series"], group["parts"]):
                    parts = [v for (g, s), v in cells.items() if g == group["code"] and (
                        s == series["code"] if series["code"] is not None else s not in named)]
                    assert close(value, sum(parts))
    elif view["kind"] == "share":
        wanted, named = expected.by(measure, dims), {p["code"] for p in view["parts"]}
        for part in view["parts"]:
            assert close(part["value"], sum(v for c, v in wanted.items() if (
                c == part["code"] if part["code"] is not None else c not in named)))
    elif view["kind"] == "heat":
        wanted = {(expected.dims[dims[0]]["values"][r], expected.dims[dims[1]]["values"][c]): v
                  for (r, c), v in expected.by(measure, dims).items()}
        for row, values in zip(view["rows"], view["cells"]):
            for column, value in zip(view["columns"], values):
                assert close(value, wanted.get((row, column)))
        if not view["hidden"]:
            assert sum(v is not None for values in view["cells"] for v in values) == len(wanted)
    elif view["kind"] == "list":
        is_time = "unit" in visual["by"][0]
        for i, one in enumerate(measures):
            assert close(view["totals"][i], expected.whole(one, None if is_time else dims[0]))
            if is_time:
                wanted = over_time(one, visual, view["unit"], expected)
            else:
                wanted = expected.by(one, dims, except_dim=dims[0])
            for group in view["groups"]:
                assert close(group["values"][i], wanted.get(group["code"]))
    elif view["kind"] == "time" and view["periods"]:
        assert len(view["periods"]) >= 3 or view["unit"] == "day"
        named = {s["code"] for s in view["series"]}
        for series in view["series"]:
            wanted = over_time(measure, visual, view["unit"], expected, dims[1:], series["code"], named)
            for period, value in zip(view["periods"], series["values"]):
                assert close(value, wanted.get(period["start"], 0 if counts_as_zero else None))
            assert set(wanted) <= {p["start"] for p in view["periods"]}


def over_time(measure, visual, unit, expected, split=(), code=None, named=()):
    table, dates = expected.rows()
    if split:
        codes = expected.labels(split[0])[0][table.index]
        keep = codes == code if code is not None else ~codes.isin([c for c in named if c is not None])
        table, dates = table[keep], {c: d[keep] for c, d in dates.items()}
    if len(table) == 0:
        return {}
    column = visual["by"][0]["column"]
    values = evaluate(table, dates, measure, [dates[column].dt.to_period(PERIODS[unit])])
    return {(period.start_time - EPOCH).days: value for period, value in values.items()}


@pytest.mark.parametrize("name", list(VISUALS))
def test_every_click_gives_the_numbers_pandas_gives(name):
    table, dates = load(name)
    parsed = [parse_visual(text, table, dates) for text in VISUALS[name]]
    data = json_safe(pack(table, dates, parsed, []))
    data.update(rowCount=len(table), title="t", source="s")
    selections = random_selections(data, 12, seed=name)
    jobs = [{"visual": visual, **selection} for selection in selections for visual in data["visuals"]]
    views = iter(run_engine(data, jobs)["views"])
    for selection in selections:
        expected = Expected(table, dates, data, selection)
        for i, visual in enumerate(parsed):
            check_view(next(views), i, visual, expected, table, dates)


def test_unfinished_months_are_the_same_ones_compare_leaves_out():
    table, dates = load("northwind_orders")
    parsed = [parse_visual(f"number of rows by {unit}", table, dates) for unit in ("week", "month", "quarter", "year")]
    data = {**pack(table, dates, parsed, []), "rowCount": len(table), "title": "t"}
    views = run_engine(data, [{"visual": v, "range": None, "picks": {}} for v in json_safe(data["visuals"])])["views"]
    for unit, view in zip(("week", "month", "quarter", "year"), views):
        _periods, complete = complete_periods(dates["orderDate"], unit)
        finished = {(p.start_time - EPOCH).days for p in complete}
        assert {p["start"] for p in view["periods"] if not p["complete"]} & finished == set()
        assert finished <= {p["start"] for p in view["periods"]}, unit


def test_too_many_rows_are_put_together_without_changing_a_number(monkeypatch):
    table, dates = load("titanic")
    parsed = [parse_visual(t, table, dates) for t in VISUALS["titanic"]]
    whole = pack(table, dates, parsed, [])
    monkeypatch.setattr("visuals.MAX_PACKED_ROWS", 700)
    packed = pack(table, dates, parsed, [])
    assert packed["counts"] is not None and len(packed["counts"]) < 700 and sum(packed["counts"]) == 891
    results = []
    for data in (whole, packed):
        data.update(rowCount=len(table), title="t")
        jobs = [{"visual": v, "range": None, "picks": {}} for v in json_safe(data["visuals"])]
        results.append(run_engine(data, jobs)["views"])
    for a, b in zip(*results):
        # The order of the categories is the same, so the views have to be too, apart from rounding.
        assert flat(a) == pytest.approx(flat(b), rel=1e-9)


def flat(view):
    if isinstance(view, dict):
        return [x for key in sorted(view) if key not in ("dim", "split") for x in flat(view[key])]
    if isinstance(view, list):
        return [x for item in view for x in flat(item)]
    return [float(view)] if isinstance(view, (int, float)) and not isinstance(view, bool) else []


@pytest.mark.parametrize("name", [*VISUALS, "uci_adult_sample", "openflights_airlines", "northwind_customers"])
def test_the_page_writes_layouts_that_build_the_same_dashboard(name, tmp_path):
    table, dates = load(name)
    texts, filters = suggest_dashboard(table, dates)
    texts += VISUALS.get(name, [])
    data = {**pack(table, dates, [parse_visual(t, table, dates) for t in texts], filters), "rowCount": len(table), "title": "My shop"}
    result = run_engine(data, [])
    (tmp_path / "layout.txt").write_text(result["layout"], encoding="utf-8")
    layout = read_layout(str(tmp_path / "layout.txt"))
    again = pack(table, dates, [parse_visual(t, table, dates) for t in layout["visuals"]], layout["filters"])
    assert again["visuals"] == data["visuals"] and again["filters"] == data["filters"]
    assert layout["title"] == "My shop"
    # Python and the page agree on what every combination can be shown as.
    for visual, types in zip(data["visuals"], result["types"]):
        assert visual["type"] in types


# ---------------------------------------------------------------- reading visuals


SHOP = pd.DataFrame({
    "order_id": range(100, 112), "Order Date": pd.date_range("2024-01-05", periods=12, freq="MS").strftime("%Y-%m-%d"),
    "region": ["N", "S", "n "] * 4, "amount": range(12), "unit price": [1.5] * 12, "shipping": [1, 2, 3] * 4,
})


@pytest.mark.parametrize(
    "text, kind, measures, by",
    [
        ("total amount", "card", [("total", "amount")], []),
        ("Sum of Amount by Region", "bars", [("total", "amount")], ["region"]),
        ("average unit price by region top 3", "bars", [("average", "unit price")], ["region"]),
        ('mean "unit price" by month', "line", [("average", "unit price")], ["Order Date/month"]),
        ("number of rows by region and week", "line", [("rows", None)], ["Order Date/week", "region"]),
        ("total amount by quarter of order date as columns", "columns", [("total", "amount")], ["Order Date/quarter"]),
        ("number of different order_id by shipping as share", None, None, "Only totals and numbers of rows"),
        ("number of rows by shipping as share", "share", [("rows", None)], ["shipping"]),
        ("total amount by region and shipping", "stacked", [("total", "amount")], ["region", "shipping"]),
        ("average amount by region and shipping", "heatmap", [("average", "amount")], ["region", "shipping"]),
        ("table of total amount, number of rows by region", "table", [("total", "amount"), ("rows", None)], ["region"]),
        ("total region", None, None, "'region' doesn't hold numbers"),
        ("total amounts", None, None, "doesn't start with a column. The columns are: order_id, Order Date"),
        ("total amount by regions", None, None, "'regions' doesn't start with a column"),
        ("total amount by region and shipping and month", None, None, "more than two things"),
        ("total amount by region sideways", None, None, "'sideways' at the end"),
        ("show me sales", None, None, "couldn't be understood. Visuals look like"),
    ],
)
def test_reading_visuals(text, kind, measures, by):
    table, dates = prepare(SHOP)
    if kind is None:
        with pytest.raises(ValueError, match=re.escape(by)):
            parse_visual(text, table, dates)
        return
    visual = parse_visual(text, table, dates)
    assert visual["type"] == kind
    assert [(m["kind"], m.get("column")) for m in visual["measures"]] == measures
    assert [f"{d['column']}/{d['unit']}" if "unit" in d else d["column"] for d in visual["by"]] == by


def test_reading_titles_units_and_shares():
    table, dates = prepare(SHOP)
    visual = parse_visual("Price per order: total amount / number of rows by month in € wide", table, dates)
    assert (visual["title"], visual["unit"], visual["size"]) == ("Price per order", "€", "wide")
    assert visual["measures"][0]["kind"] == "ratio" and visual["measures"][0]["bottom"] == {"kind": "rows"}


def test_columns_with_a_colon_are_not_mistaken_for_a_title():
    table, dates = prepare(pd.DataFrame({"Net: total": [1.5, 2.5, 4.5], "x": list("aab")}))
    visual = parse_visual('Net amount: average "Net: total" by x', table, dates)
    assert (visual["title"], visual["measures"][0]["column"]) == ("Net amount", "Net: total")
    assert parse_visual('average "Net: total"', table, dates)["title"] is None


def test_without_dates_nothing_can_be_shown_by_month():
    table, dates = prepare(SHOP.drop(columns="Order Date"))
    with pytest.raises(ValueError, match="no date column"):
        parse_visual("total amount by month", table, dates)


def test_suggestions_make_sense_for_a_shop():
    visuals, filters = suggest_dashboard(*prepare(SHOP))
    assert visuals[:4] == ["Orders: number of rows", "total amount", 'average "unit price"', "average amount"]
    assert 'total amount by "Order Date"' in visuals and "total amount by region" in visuals
    assert filters == ["region", "shipping"]  # the shipping method is a category, not an amount


@pytest.mark.parametrize("name, wanted", [
    ("order_amount", "order amount"), ("orderAmount", "order amount"), ("customerID", "customer ID"), ("Order Date", "Order Date"),
    ("order_id", "order ID"), ("price", "price")])
def test_pretty(name, wanted):
    assert pretty(name) == wanted


def test_facts_for_the_ai_come_from_the_rows():
    table, dates = load("northwind_orders")
    raw = pd.read_csv(REAL_DATA_DIR / "northwind_orders.csv", engine="python", on_bad_lines="skip")
    facts = visual_facts(parse_visual("total freight by shipCountry", table, dates), table, dates)
    by_country = raw.groupby("shipCountry")["freight"].sum().sort_values(ascending=False)
    assert [(g["group"], round(g["value"], 6)) for g in facts["highest"]] == [(c, round(v, 6)) for c, v in by_country.head(3).items()]
    assert facts["groups"] == raw["shipCountry"].nunique()
    facts = visual_facts(parse_visual("total freight by month", table, dates), table, dates)
    assert facts["incomplete_periods"] == ["1998-05"]
    assert (facts["latest_complete"]["period"], facts["latest_complete"]["period_before"]) == ("1998-04", "1998-03")
    assert trend_unit(dates["orderDate"]) == "month"


# ---------------------------------------------------------------- the file


@pytest.fixture
def shop(tmp_path):
    path = tmp_path / "shop.csv"
    SHOP.to_csv(path, index=False)
    return path


def data_in(page):
    return json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.DOTALL)[1])


def test_the_page_is_one_file_that_never_goes_online(shop):
    report = dashboard_file(str(shop), color="#0a7", title="Our <shop>")
    page = open(report["dashboard_file"], encoding="utf-8").read()
    assert not re.search(r"""(?:src|href)=["']?(?:https?:)?//|@import|url\(|fetch\(|XMLHttpRequest""", page)
    assert "default-src 'none'" in page
    assert "<title>Our &lt;shop&gt;</title>" in page
    assert data_in(page)["color"] == "#00aa77" and "{{" not in page


def test_text_from_the_data_cannot_break_out_of_the_page(tmp_path):
    path = tmp_path / "evil.csv"
    evil = "</script><script>alert(1)</script>"
    pd.DataFrame({"name": [evil, "ok"] * 5, "amount": range(10)}).to_csv(path, index=False)
    page = open(dashboard_file(str(path))["dashboard_file"], encoding="utf-8").read()
    assert evil not in page and page.count("</script>") == 2
    assert evil in data_in(page)["dims"][0]["values"]


def test_locked_dashboards_only_hold_what_they_show(shop):
    names = {}
    for locked in (False, True):
        report = dashboard_file(str(shop), ["total amount by region"], locked=locked)
        names[locked] = report["columns_in_the_page"]
        data = data_in(open(report["dashboard_file"], encoding="utf-8").read())
        assert data["locked"] is locked
    assert names[True] == ["Order Date", "region", "amount"]
    assert {"shipping", "unit price"} <= set(names[False])


def test_a_layout_file_can_be_used_for_other_data(shop, tmp_path):
    layout = tmp_path / "pandex-dashboard.txt"
    (tmp_path / "logo.png").write_bytes(b"\x89PNG....")
    layout.write_text("# ours\ntitle: Weekly\ncolor: #123456\nlogo: logo.png\nfilter: region, store\n\n"
                      "Sales: total amount\ntotal margin by region\n", encoding="utf-8")
    report = dashboard_file(str(shop), layout_path=str(layout))
    assert report["title"] == "Weekly" and report["filters"] == ["region"]
    assert [v["visual"] for v in report["visuals"]] == ["Sales: total amount"]
    assert "'margin by region' doesn't start with a column" in report["visuals_left_out"][0]["why"]
    data = data_in(open(report["dashboard_file"], encoding="utf-8").read())
    assert data["logo"].startswith("data:image/png;base64,") and data["color"] == "#123456"


@pytest.mark.parametrize("options, message", [
    ({"color": "blue"}, "isn't a color code"), ({"logo": "logo.bmp"}, "can't be used as a logo"),
    ({"filters": ["regions"]}, "no column called 'regions'"), ({"visuals": ["total nope"]}, "doesn't start with a column")])
def test_wrong_options_are_explained(shop, options, message):
    with pytest.raises(ValueError, match=message):
        dashboard_file(str(shop), **options)
