"""Dashboards from several linked tables. The page is held against pandas once more, this time with every
table joined by hand."""
import random

import pandas as pd
import pytest
from clean import json_safe
from dashboard import connect_tables, dashboard_file, link_text
from model import identifying_columns, suggest_links
from test_dashboard import close, run_engine
from visuals import EPOCH, MAX_PACKED_ROWS, PARTS_OF, pack, prepare, read_visuals, suggest_dashboard

NAMES = ["orders", "customers", "products", "returns", "targets"]


def shop(orders_count=700):
    """Orders with customers and products, returns with both, and targets for each region and month."""
    pick, days = random.Random(5), pd.date_range("2024-01-01", "2025-11-20")
    regions = {"Berlin": "East", "Kiel": "North", "Hamburg": "North", "Munich": "South", "Essen": "West"}
    customers = pd.DataFrame([{
        "id": f"C{i:03}", "name": f"Customer {i % 25}", "city": (city := pick.choice(list(regions))), "region": regions[city], "segment": pick.choice(["Office", "Hotel", None]),
        "customer since": f"20{pick.randint(19, 24)}-{pick.randint(1, 12):02}-15", "discount": pick.choice([0, 0.05, 0.1])} for i in range(1, 31)])
    products = pd.DataFrame([("P1", "Beans", "Coffee", 18.5), ("P2", "Filter", "Coffee", 14.0), ("P3", "Green", "Tea", 9.5), ("P4", "Grinder", "Machines", 129.0)], columns=["product_id", "name", "category", "price"])
    orders = pd.DataFrame([{
        "order_id": 10001 + i, "order_date": pick.choice(days).date().isoformat(), "customer_id": f"c{pick.randint(1, 32):03} " if i % 7 == 0 else f"C{pick.randint(1, 32):03}",
        "product_id": pick.choice(["P1", "P2", "P3", "P4"]), "quantity": pick.randint(1, 9), "amount": None if i % 50 == 0 else round(pick.uniform(5, 400), 2)} for i in range(orders_count)])
    returns = pd.DataFrame([{"order_id": pick.randint(10001, 10000 + orders_count), "customer_id": f"C{pick.randint(1, 30):03}", "product_id": pick.choice(["P1", "P3"]), "return_date": pick.choice(days).date().isoformat(), "refund": round(pick.uniform(5, 90), 2)} for _ in range(80)])
    targets = pd.DataFrame([{"region": region, "month": f"{year}-{month:02}-01", "target": 100 * pick.randint(8, 20)} for region in ("North", "East", "South", "West") for year in (2024, 2025) for month in range(1, 13)])
    return dict(zip(NAMES, (orders, customers, products, returns, targets)))


@pytest.fixture(scope="module")
def tables():
    return shop()


def model_of(tables, names=NAMES, links=(), guess=True):
    opened = [(name, *prepare(tables[name])) for name in names]
    return connect_tables(opened[0], opened[1:], links, guess)


@pytest.fixture(scope="module")
def model(tables):
    return model_of(tables)


@pytest.fixture(scope="module")
def by_hand(tables):
    """Every table with what it can look up, joined the usual way."""
    customers = tables["customers"].rename(columns={"id": "customer_id", "name": "customers.name"})
    products = tables["products"].rename(columns={"name": "products.name"})
    tidy = {name: t.assign(customer_id=t["customer_id"].str.strip().str.upper()) if "customer_id" in t else t for name, t in tables.items()}
    joined = {
        "orders": tidy["orders"].merge(customers, how="left", on="customer_id").merge(products, how="left", on="product_id"),
        "returns": tidy["returns"].merge(customers, how="left", on="customer_id").merge(products, how="left", on="product_id"),
        "customers": customers, "products": products, "targets": tables["targets"],
    }
    dates = {"orders": "order_date", "returns": "return_date", "customers": "customer since", "targets": "month"}
    return {name: t.assign(day=(pd.to_datetime(t[dates[name]]) - EPOCH).dt.days if name in dates else None) for name, t in joined.items()}


def test_the_links_suggest_themselves(tables, model):
    assert {link_text(model, link) for link in model.links} == {
        "customers.region = targets.region", "orders.customer_id = customers.id", "orders.product_id = products.product_id", "returns.order_id = orders.order_id", "returns.customer_id = customers.id",
        "returns.product_id = products.product_id"}
    found = suggest_links([(name, identifying_columns(*prepare(tables[name]))) for name in ("targets", "customers", "products")])
    assert len(found) == 1 and found[0]["both_repeat"]  # a price and a target have nothing to do with each other
    # A name that several tables use gets its table in front, and a linked column is one field for both.
    assert {"region", "customers.name", "products.name", "category", "customer_id"} <= set(model.columns) and not {"name", "id", "targets.region"} & set(model.columns)
    assert model.known["region"] == {0, 1, 3, 4} and model.known["category"] == {0, 2, 3} and model.owner["region"] == (1, "region")
    assert model.wide_table(0)[2][1] == sum(~tables["orders"]["customer_id"].str.strip().str.upper().isin(tables["customers"]["id"]))


CHARTS = {
    # what is written: (table, what, column) for each number, and the column it is grouped by
    "total amount": ([("orders", "sum", "amount")], None),
    "number of rows in customers": ([("customers", "size", None)], None),
    "number of customers": ([("customers", "size", None)], None),
    "average discount": ([("customers", "mean", "discount")], None),
    "highest price": ([("products", "max", "price")], None),
    "number of different customer_id": ([("orders", "nunique", "customer_id")], None),
    "total amount by region": ([("orders", "sum", "amount")], "region"),
    "total refund by category": ([("returns", "sum", "refund")], "category"),
    "number of customers by region": ([("customers", "size", None)], "region"),
    "average amount by customers.segment": ([("orders", "mean", "amount")], "segment"),
    "total amount by products.name": ([("orders", "sum", "amount")], "products.name"),
    "total amount vs total target by region": ([("orders", "sum", "amount"), ("targets", "sum", "target")], "region"),
    "table of total amount, total refund, number of customers by region": ([("orders", "sum", "amount"), ("returns", "sum", "refund"), ("customers", "size", None)], "region"),
    "scatter of total amount, total refund by customer_id": ([("orders", "sum", "amount"), ("returns", "sum", "refund")], "customer_id"),
    "number of different products.name by region": ([("orders", "nunique", "products.name")], "region"),
}


def selections(data, count):
    choose = random.Random(3)
    fields = {d["name"]: d["values"] for d in data["dims"] if d["type"] == "category" and d["name"] in ("region", "category", "segment", "city")}
    yield {}, None
    for _ in range(count):
        picks = {name: choose.sample(fields[name], choose.randint(1, 2)) for name in choose.sample(sorted(fields), choose.randint(0, 2))}
        yield picks, sorted(choose.randint(*data["days"]) for _ in range(2)) if choose.random() < 0.6 else None


def expected(by_hand, number, group, picks, days, skip=None):
    """A table that doesn't have a filter's column isn't filtered by it, like in Power BI."""
    name, how, column = number
    table = by_hand[name]
    for field, values in picks.items():
        if field in table and field != skip:
            table = table[table[field].fillna("(blank)").isin(values)]
    if days and table["day"].notna().any():
        table = table[table["day"].between(*days)]
    if group is None:
        value = len(table) if how == "size" else getattr(table[column], how)()
        return None if pd.isna(value) or how in ("size", "nunique") and not value or how == "sum" and not table[column].notna().any() else value
    grouped = table.assign(**{group: table[group].fillna("(blank)")}).groupby(group)
    return (grouped.size() if how == "size" else grouped[column].sum(min_count=1) if how == "sum" else getattr(grouped[column], how)()).dropna().to_dict()


def test_every_number_is_counted_in_its_own_table(model, by_hand):
    texts = list(CHARTS)
    visuals, _pages, problems = read_visuals(texts, model, model.dates)
    assert problems == []
    table, dates, visuals = model.gather(visuals, PARTS_OF, False, MAX_PACKED_ROWS)
    data = {"rowCount": 700, "title": "Shop", "color": None, "logo": None, **pack(table, dates, visuals, ["region"])}
    names, jobs, wanted = [d["name"] for d in data["dims"]], [], []
    assert [t["name"] for t in data["tables"]] == NAMES and [t["lines"] for t in data["tables"]] == [700, 30, 4, 80, 96]
    for picks, days in selections(data, 12):
        for text, visual in zip(texts, data["visuals"]):
            codes = {names.index(name): [data["dims"][names.index(name)]["values"].index(v) for v in values] for name, values in picks.items()}
            jobs.append({"visual": {**visual, "top": 500 if visual["by"] else None}, "range": days, "picks": codes})
            wanted.append((text, picks, days))
    results = run_engine(data, jobs)["views"]
    for view, (text, picks, days) in zip(results, wanted):
        numbers, group = CHARTS[text]
        found = [expected(by_hand, number, group, picks, days, skip=group) for number in numbers]
        if view["kind"] == "card":
            assert close(view["value"], found[0]), (text, picks, days)
        elif view["kind"] == "scatter":
            assert {p["name"]: (p["x"], p["y"]) for p in view["points"]} == {k: (pytest.approx(v), pytest.approx(found[1][k])) for k, v in found[0].items() if k in found[1]}, (text, picks, days)
        else:
            rows = {g["name"]: g for g in view["groups"]}
            assert set(rows) == {k for values in found for k in values}, (text, picks, days)
            for name, row in rows.items():
                got = row["values"] if view["kind"] == "list" else [row["value"], *([row["before"]] if len(found) > 1 else [])]
                for value, values in zip(got, found):
                    assert close(value, values.get(name)) or value == 0 and name not in values, (text, name, picks, days)


def test_over_time_each_table_uses_its_own_date(model, by_hand):
    texts = ["total amount vs total target by month", "total refund by month", "total amount by month running within the year vs total target", "total amount vs total target by month as growth",
             "total refund / total amount by quarter", "number of customers by year", "total amount by month of date and category"]
    visuals, _pages, problems = read_visuals(texts, model, model.dates)
    assert problems == []
    table, dates, visuals = model.gather(visuals, PARTS_OF, False, MAX_PACKED_ROWS)
    data = {"rowCount": 700, "title": "Shop", "color": None, "logo": None, **pack(table, dates, visuals, [])}
    assert data["dims"][data["date"]]["name"] == "date" and data["dims"][data["date"]]["label"] == "Date"
    views = run_engine(data, [{"visual": v, "range": None, "picks": {}} for v in data["visuals"]])["views"]

    def monthly(name, column, freq="MS"):
        t = by_hand[name]
        return t.set_index(EPOCH + pd.to_timedelta(t["day"], unit="D"))[column].resample(freq).sum(min_count=1)

    amounts, goals = monthly("orders", "amount"), monthly("targets", "target")
    months = [EPOCH + pd.Timedelta(days=p["start"]) for p in views[0]["periods"]]
    assert months == list(goals.index) and months[-1] == pd.Timestamp("2025-12-01")
    # After the last order there is nothing, and not 0. The target goes on.
    assert views[0]["series"][0]["values"] == pytest.approx([*amounts.tolist(), None]) and views[0]["before"] == pytest.approx(goals.tolist())
    assert [p["complete"] for p in views[0]["periods"]] == [True] * 22 + [False] * 2
    assert views[1]["series"][0]["values"] == pytest.approx(monthly("returns", "refund").fillna(0).tolist())
    year = amounts.groupby(amounts.index.year).cumsum()
    assert views[2]["series"][0]["values"] == pytest.approx([*year.tolist(), None]) and views[2]["before"] == pytest.approx(goals.groupby(goals.index.year).cumsum().tolist())
    assert views[3]["series"][0]["values"][:23] == pytest.approx(((amounts - goals[amounts.index]) / goals[amounts.index]).tolist()) and views[3]["isChange"]
    quarters = monthly("returns", "refund", "QS") / monthly("orders", "amount", "QS")
    assert views[4]["series"][0]["values"] == pytest.approx(quarters.tolist())
    since = by_hand["customers"]["customer since"].str[:4].value_counts().sort_index()
    assert views[5]["series"][0]["values"] == since.tolist()
    assert sum(v or 0 for s in views[6]["series"] for v in s["values"]) == pytest.approx(by_hand["orders"]["amount"].sum())


def test_only_one_table_is_a_normal_dashboard(model, tables):
    visuals, _pages, problems = read_visuals(["total amount by month", "total amount by region"], model, model.dates)
    table, dates, visuals = model.gather(visuals, PARTS_OF, True, MAX_PACKED_ROWS)
    data = pack(table, dates, visuals, [], only_shown=True)
    assert problems == [] and "tables" not in data and [d["name"] for d in data["dims"]] == ["order_date", "region"] and data["dims"][1]["of"] == "Customers"
    # What is looked up isn't offered for adding up: the discount of a customer would be counted with every order.
    offered = pack(table, dates, visuals, [])
    assert {a["name"] for a in offered["amounts"]} == {"quantity", "amount"} and {"customers.name", "segment", "category"} <= {d["name"] for d in offered["dims"]}


@pytest.mark.parametrize("text, words", [
    ("total target by category", "targets has no link to products, where 'category' is"),
    ("total amount vs total target by products.name", "targets has no link to products"),
    ("highest price by month", "no date column in products"),
    ("total nothing", "doesn't start with a column"),
    ("total amount by name", "'name' is in several tables. Write customers.name or products.name"),
])
def test_what_does_not_fit_together_is_explained(model, text, words):
    _visuals, _pages, [(_text, why)] = read_visuals([text], model, model.dates)
    assert words in why


def test_a_link_can_be_written_down(tables):
    model = model_of(tables, ["orders", "customers"], ["customer_id = id"], guess=False)
    assert [link_text(model, link) for link in model.links] == ["orders.customer_id = customers.id"]
    assert model_of(tables, ["orders", "customers"], guess=False).links == []
    with pytest.raises(ValueError, match="No two tables can be connected by 'customer_id = nothing'"):
        model_of(tables, ["orders", "customers"], ["customer_id = nothing"])


def test_the_command(tables, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name, table in tables.items():
        table.to_csv(f"{name}.csv", index=False)
    report = dashboard_file("orders.csv", others=["customers.csv", "targets.csv"])
    assert [t["name"] for t in report["tables"]] == ["orders", "customers", "targets"] and report["tables"][1]["rows_without_a_match"] > 0
    assert any("region" in v["visual"] or "city" in v["visual"] for v in report["visuals"])
    # The layout remembers the tables, so that it can be used again.
    (tmp_path / "pandex-dashboard.txt").write_text("with: customers.csv, targets.csv\nlink: orders.customer_id = customers.id\nfilter: region\n\ntotal amount vs total target by region\n", encoding="utf-8")
    report = dashboard_file("orders.csv", layout_path="pandex-dashboard.txt")
    assert report["visuals"][0]["compared_with"] == "total target" and report["filters"] == ["region"] and "visuals_left_out" not in report
    page = (tmp_path / "orders_dashboard_results" / "dashboard.html").read_text(encoding="utf-8")
    assert '"with":["customers.csv","targets.csv"]' in page
    locked = dashboard_file("orders.csv", layout_path="pandex-dashboard.txt", locked=True)
    assert set(locked["columns_in_the_page"]) == {"region", "amount", "target", "date"}


def test_the_layout_is_read_back_the_same(model):
    texts = ["total amount vs total target by month", "number of customers", "total refund / total amount by region in %", "total amount by customers.name top 5"]
    visuals, _pages, _problems = read_visuals(texts, model, model.dates)
    table, dates, visuals = model.gather(visuals, PARTS_OF, False, MAX_PACKED_ROWS)
    data = json_safe({"rowCount": 700, "title": "Shop", "color": None, "logo": None, **pack(table, dates, visuals, ["region"])})
    result = run_engine(data, [])
    lines = [line for line in result["layout"].splitlines() if line and not line.startswith(("#", "title", "filter"))]
    assert lines == ["total amount by month of date vs total target", "number of rows in customers", "total refund / total amount by region in %", 'total amount by "customers.name" top 5']
    assert result["titles"][0] == "Total amount by month, compared with total target" and result["titles"][1] == "Number of customers"
    again, _pages, problems = read_visuals(lines, model, model.dates)
    table, dates, again = model.gather(again, PARTS_OF, False, MAX_PACKED_ROWS)
    assert problems == [] and json_safe(pack(table, dates, again, ["region"]))["visuals"] == data["visuals"]


def test_only_some_rows(tables, by_hand, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name, table in tables.items():
        table.to_csv(f"{name}.csv", index=False)
    charts = ["total amount", "number of customers", "total target", "highest price", "total amount by category"]
    report = dashboard_file("orders.csv", charts, others=["customers.csv", "products.csv", "targets.csv"], locked=True, only=["region = North"])
    north = {name: t[t["region"] == "North"] for name, t in by_hand.items() if "region" in t}
    values = [v.get("value") for v in report["visuals"][:4]]
    # A price belongs to no region. Whoever may only see the North doesn't get it.
    assert values == [pytest.approx(north["orders"]["amount"].sum()), len(north["customers"]), pytest.approx(north["targets"]["target"].sum()), None]
    page = (tmp_path / "orders_dashboard_results" / "dashboard.html").read_text(encoding="utf-8")
    assert "Munich" not in page and "South" not in page and f'"rowCount":{len(north["orders"])}' in page
    with pytest.raises(ValueError, match="There is no 'Atlantis' in 'region'"):
        dashboard_file("orders.csv", charts, others=["customers.csv", "targets.csv", "products.csv"], only=["region = Atlantis"])
    alone = dashboard_file("orders.csv", ["total amount"], only=["product_id = P1", "order_date >= 2025"])
    kept = tables["orders"][(tables["orders"]["product_id"] == "P1") & (tables["orders"]["order_date"] >= "2025")]
    assert alone["visuals"][0]["value"] == pytest.approx(kept["amount"].sum())


def test_suggested_charts_use_the_names_from_linked_tables():
    tables = shop(400)
    tables["customers"]["name"] = [f"Customer {i}" for i in range(30)]
    orders = tables["orders"].merge(tables["customers"][["id", "region"]], left_on="customer_id", right_on="id", how="left").drop(columns="id")  # it says itself what the list of customers says too
    parts = [(name, *prepare(table)) for name, table in (("orders", orders), ("customers", tables["customers"]), ("products", tables["products"]))]
    model = connect_tables(parts[0], parts[1:], [])
    charts, filters = suggest_dashboard(*model.wide_table(0)[:2])
    text = "\n".join(charts)
    assert "by customer_id" not in text and "by product_id" not in text and any(c.startswith("map of total amount by") and "city" in c for c in charts)
    assert sum("region" in c and " and " not in c and "table" not in c for c in charts) <= 1 and sum("region" in f for f in filters) == 1
    _visuals, _pages, problems = read_visuals(charts, model, model.dates)
    assert problems == []
