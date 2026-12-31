"""The worksheets for SQL in the app: running, looking at an answer, and answers that become files and
follow the files they are from."""
import json
import os

import pandas as pd
import pytest
from app_sources import Sources
from app_sql import Worksheets
from app_workspace import Problem, Workspace

pytest.importorskip("duckdb")
ORDERS = pd.DataFrame({"region": ["North", "South", "north", "East"] * 3, "amount": [10.1, 20.2, 30.3, None] * 3, "ordered": ["2025-01-05", "2025-02-06", "2025-02-07", "2025-03-01"] * 3})


@pytest.fixture
def sql(tmp_path, tmp_path_factory):
    folder = tmp_path / "work"
    folder.mkdir()
    ORDERS.to_csv(folder / "orders.csv", index=False)
    workspace = Workspace(folder)
    yield Worksheets(workspace, Sources(workspace, tmp_path_factory.mktemp("home")))
    workspace.rest(everything=True)


def test_worksheets_are_kept(sql):
    assert sql.all() == {"worksheets": [], "history": []}
    first, second = sql.keep({"query": "select 1"}), sql.keep({"query": "", "on": "abc"})
    assert (first["name"], second["name"], second["on"]) == ("Worksheet 1", "Worksheet 2", "abc")
    sql.keep({"id": first["id"], "name": "  Best \n customers "})
    assert [(s["name"], s["query"]) for s in sql.all()["worksheets"]] == [("Best customers", "select 1"), ("Worksheet 2", "")]
    removed = sql.remove(first["id"])["removed"]
    assert len(sql.all()["worksheets"]) == 1
    sql.put_back(removed)
    assert sql.all()["worksheets"][1] == removed and sql.keep({})["name"] == "Worksheet 3"


def test_asking_and_looking_at_the_answer(sql):
    assert sql.tables() == {"tables": [{"name": "orders", "file": "orders.csv"}]}
    assert sql.columns({"table": "orders"})["columns"] == [{"name": "region", "kind": "text"}, {"name": "amount", "kind": "number"}, {"name": "ordered", "kind": "date"}]
    answer = sql.run({"sheet": "a", "query": "select region, amount from orders where amount is not null order by amount;"})
    assert answer["row_count"] == 9 and answer["rows"][0] == ["North", 10.1] and answer["columns"][1] == {"name": "amount", "kind": "number"} and "limited_to" not in answer
    assert [r[0] for r in sql.rows({"sheet": "a", "sort": "region"})["rows"]][:4] == ["North"] * 3 + ["north"]
    assert sql.rows({"sheet": "a", "sort": "amount", "descending": True})["rows"][0] == ["north", 30.3] and len(sql.rows({"sheet": "a", "first": 7})["rows"]) == 2
    assert sql.column({"sheet": "a", "column": "region"})["common"][0] == {"value": "North", "count": 3}
    sql.run({"sheet": "b", "query": "select 1 as x"})
    assert sql.column({"sheet": "a", "column": "amount"})["filled"] == 9
    for wrong, words in (({"sheet": "c", "column": "x"}, "isn't here any more"), ({"sheet": "b", "column": "y"}, "no column 'y'")):
        with pytest.raises(Problem, match=words):
            sql.column(wrong)


def test_the_history(sql):
    for query in ("select 1", "select nothing", "select 2", "select 1"):
        try:
            sql.run({"query": query})
        except Problem:
            pass
    history = sql.all()["history"]
    assert [e["query"] for e in history] == ["select 1", "select 2", "select nothing"]
    assert history[0]["rows"] == 1 and "nothing" in history[2]["problem"]
    with pytest.raises(Problem, match="Write a question first"):
        sql.run({"query": "  "})


def test_an_answer_becomes_a_file_that_stays_fresh(sql):
    workspace = sql.workspace
    query = "select region, sum(amount) as total from orders group by region order by region"
    assert sql.save({"query": query, "name": "By: region"}) == {"id": "By region.csv", "limited_to": None}
    assert workspace.recipe("By region.csv")["command"] == "sql" and workspace.preview("By region.csv")["row_count"] == 4
    assert workspace.reports() == []                                                                  # it isn't in the way there

    # New numbers in the original, and everything behind it follows: a file made from a file made from it.
    sql.save({"query": 'select count(*) as regions from "by_region"', "name": "Count"})
    pd.concat([ORDERS, ORDERS.assign(region="West", amount=5)]).to_csv(os.path.join(workspace.folder, "orders.csv"), index=False)
    assert workspace.preview("Count.csv")["rows"] == [[5]] and workspace.preview("By region.csv")["row_count"] == 5
    assert sql.run({"query": "select total from by_region where region = 'West'"})["rows"] == [[60]]

    assert sql.sources.public()["Count.csv"]["from"] == ["By region.csv"]
    assert sql.save({"query": "select * from orders", "name": "count"}) == {"id": "Count.csv", "exists": True}
    ORDERS.to_csv(os.path.join(workspace.folder, "list.csv"), index=False)
    for name, words in (("orders", "needs another name"), ("List", "already is a file")):
        with pytest.raises(Problem, match=words):
            sql.save({"query": "select * from orders", "name": name, "replace": True})
    with pytest.raises(Problem, match="needs another name"):                                          # it would be made from itself
        sql.save({"query": "select * from count", "name": "By region", "replace": True})


def test_create_table_as(sql):
    answer = sql.run({"query": "create or replace table shop.Top_regions as\nselect region from orders limit 2"})
    assert answer["saved"] == "Top_regions.csv" and answer["row_count"] == 2
    assert sql.run({"query": "CREATE VIEW top_regions AS SELECT 1 AS x"})["saved"] == "Top_regions.csv"
    assert sql.workspace.preview("Top_regions.csv")["rows"] == [[1]]
    with pytest.raises(Problem, match="needs another name"):
        sql.run({"query": "create or replace table orders as select * from orders"})
    assert pd.read_csv(os.path.join(sql.workspace.folder, "orders.csv")).shape == (12, 3)


def test_asking_a_database(sql, monkeypatch):
    import sys

    from app_helper import JOBS
    from test_app_sources import FORM, SECRET
    from test_sources import stand_in

    seen = []
    monkeypatch.setitem(sys.modules, "psycopg", stand_in(seen))
    helpers = []

    def ask(self, name, job, run_id=None):
        helpers.append(name)
        try:
            return JOBS[job["do"]](job)
        except ValueError as e:
            raise Problem(str(e)) from e

    monkeypatch.setattr(Workspace, "ask", ask)
    on = sql.sources.connect(FORM)["id"]
    answer = sql.run({"sheet": "db", "query": "select id, code from shop.orders order by id", "on": on})
    assert answer["rows"] == [[1, "007"], [2, None], [3, "a,b"]] and helpers[-1] == f"database {on}" and answer["columns"][0]["kind"] == "number"
    assert sql.column({"sheet": "db", "on": on, "column": "code"})["blank"] == 1
    saved = sql.save({"query": "select id from shop.orders;", "name": "ids", "on": on, "every": 60})["id"]
    assert sql.sources.public()[saved]["every"] == 60 and sql.sources.refresh(saved)["row_count"] == 3
    assert SECRET not in json.dumps(sql.all())


# ---------------------------------------------------------------- answers as charts


def test_an_answer_becomes_a_chart(sql):
    sql.run({"sheet": "a", "query": "select region, sum(amount) as sales from orders group by all order by all"})
    made = sql.chart({"sheet": "a"})
    page = sql.workspace.kept_page(made["id"]).decode()
    assert made["chart"] == "total sales by region" and '"bare":true' in page and "North" in page
    assert sql.chart({"sheet": "a", "chart": "Best regions: total sales by region as donut"})["chart"].endswith("as donut")
    with pytest.raises(Problem, match="can't be shown as line"):
        sql.chart({"sheet": "a", "chart": "total sales by region as line"})
    with pytest.raises(Problem, match="isn't here any more"):
        sql.workspace.kept_page("0" * 16)
    sql.run({"sheet": "b", "query": "select * from orders where region = 'nowhere'"})
    with pytest.raises(Problem, match="nothing to draw"):
        sql.chart({"sheet": "b"})


def test_a_chart_goes_onto_a_dashboard(sql):
    space = sql.workspace
    query = "select region, count(*) as orders, max(amount) as amount from orders group by all"
    sql.run({"sheet": "a", "query": query})
    chart = sql.chart({"sheet": "a", "chart": "total orders by region"})["chart"]
    first = sql.put_on_dashboard({"sheet": "a", "query": query, "chart": chart, "name": "Orders per region", "dashboard": None})["dashboard"]
    assert space.dashboard(first)["title"] == "Orders per region" and space.layout(first)["charts"] == ["total orders by region"]
    # On another dashboard it is one more table, and its columns are called by its name.
    other = space.build_dashboard("orders.csv", "Shop", charts=["total amount by region"])[0]["id"]
    sql.put_on_dashboard({"sheet": "a", "query": query, "chart": "Highest: highest amount by region top 3", "name": "Orders per region", "dashboard": other})
    info = space.dashboard(other)
    assert info["also"] == ["Orders per region.csv"] and info["left_out"] == []
    assert space.layout(other)["charts"] == ["total amount by region", 'Highest: highest "Orders per region.amount" by "Orders per region.region" top 3 as bars']
    facts = space.dashboard_facts(other)["visuals"]
    assert facts[0]["highest"][0]["value"] > facts[1]["highest"][0]["value"]
    # Another question needs another name, unless it may take the place of the old one.
    message = {"sheet": "a", "query": query + " having count(*) > 0", "chart": chart, "name": "Orders per region", "dashboard": first}
    assert sql.put_on_dashboard(message) == {"id": "Orders per region.csv", "exists": True}
    # A second chart of the same numbers needs no second table.
    sql.put_on_dashboard({"sheet": "a", "query": query, "chart": "total orders by region as donut", "name": "Orders per region", "dashboard": first})
    assert "also" not in space.dashboard(first) and len(space.layout(first)["charts"]) == 2
