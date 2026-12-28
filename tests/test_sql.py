"""SQL over the files in a folder: that every file is a table with the right types, that a query can
neither change nor reach anything, and that mistakes are explained."""
import datetime
import decimal
import json
import sqlite3
import subprocess

import pandas as pd
import pytest
from conftest import SCRIPTS_DIR

pytest.importorskip("duckdb")
import sql  # noqa: E402
from sql import Files, column_facts, find_tables, frame_of, simple_name, translated  # noqa: E402

ORDERS = pd.DataFrame({
    "id": [1, 2, 3, 4], "Region": ["North", "South", "North", None], "amount": [10.1, 20.2, 30.3, None], "ordered": ["05.01.2025", "06.02.2025", "07.02.2025", None],
    "plz": ["01067", "50667", "01067", "80331"], "pieces": [1, None, 3, 4],
})


@pytest.fixture
def folder(tmp_path):
    ORDERS.to_csv(tmp_path / "orders 2025.csv", index=False)
    with pd.ExcelWriter(tmp_path / "plan.xlsx") as book:
        pd.DataFrame({"region": ["North", "South"], "goal": [50, 60]}).to_excel(book, sheet_name="Goals", index=False)
        pd.DataFrame({"team": ["A"], "people": [3]}).to_excel(book, sheet_name="Our teams", index=False)
    results = tmp_path / "orders 2025_cleaned_results"
    results.mkdir()
    ORDERS.dropna().to_excel(results / "cleaned.xlsx", index=False)
    return tmp_path


def ask(folder, query, **more):
    frame, columns, _cut, _used, _notes = Files(str(folder)).ask(query, **more)
    return {c["name"]: c["kind"] for c in columns}, sql.rows_of(frame, 0, 100)


def test_every_file_is_a_table(folder):
    shop = sqlite3.connect(folder / "shop.db")
    ORDERS[["id"]].to_sql("items", shop, index=False)
    ORDERS[["plz"]].to_sql("stores", shop, index=False)
    shop.commit()
    shop.close()
    (folder / "broken.xlsx").write_bytes(b"x")
    assert find_tables(str(folder)) == {
        "broken": "broken.xlsx", "orders_2025": "orders 2025.csv", "plan": "plan.xlsx", "plan_Goals": "plan.xlsx::Goals", "plan_Our_teams": "plan.xlsx::Our teams",
        "shop": "shop.db", "shop_items": "shop.db::items", "shop_stores": "shop.db::stores", "orders_2025_cleaned": "orders 2025_cleaned_results/cleaned.xlsx"}
    assert [simple_name(n) for n in ("2025 sales", "a-b (1)", "Größe", "...")] == ["_2025_sales", "a_b_1", "Größe", "table"]


def test_the_columns_have_the_right_types(folder):
    kinds, rows = ask(folder, "select * from orders_2025 order by id")
    assert kinds == {"id": "number", "Region": "text", "amount": "number", "ordered": "date", "plz": "text", "pieces": "number"}
    assert rows[0] == [1, "North", 10.1, "2025-01-05", "01067", 1] and rows[3] == [4, None, None, None, "80331", 4] and rows[1][5] is None


def test_questions_that_analysts_ask(folder):
    assert ask(folder, "select region, sum(amount) as total, count(*) n from orders_2025 group by all order by total desc nulls last")[1] == [["North", 40.4, 2], ["South", 20.2, 1], [None, None, 1]]
    kinds, rows = ask(folder, "select date_trunc(month, ordered) as month, sum(pieces) p from orders_2025 where ordered is not null group by 1 order by 1")
    assert kinds == {"month": "date", "p": "number"} and rows == [["2025-01-01", 1], ["2025-02-01", 3]]
    assert ask(folder, "select id from orders_2025 where region is not null qualify row_number() over (partition by region order by amount desc) = 1 order by id")[1] == [[2], [3]]
    assert ask(folder, 'select o.id, g.goal from orders_2025_cleaned o join plan_goals g using (region) order by o.id')[1] == [[1, 50], [3, 50]]
    assert ask(folder, "from plan_our_teams")[1] == [["A", 3]]
    assert len(ask(folder, "summarize orders_2025")[1]) == 6 and ask(folder, "describe table orders_2025")[1][0][:2] == ["id", "BIGINT"]
    assert ask(folder, "show tables")[1][0] == ["orders_2025", "orders 2025.csv"]
    assert ask(folder, "pivot orders_2025 on region using sum(pieces) group by plz order by plz")[0].keys() == {"plz", "North", "South"} | set()


def test_names_that_come_from_other_databases(folder):
    [row] = ask(folder, "select dateadd(month, 1, date '2025-01-31'), datediff('day', date '2025-01-01', date '2025-02-01'), datediff(Day, date '2025-01-01', date '2025-02-01'), iff(1 > 2, 'a', 'b'), nvl(null, 7), "
                       "isnull(null, 8), zeroifnull(null), div0(5, 0), nvl2(1, 'x', 'y'), to_date('2025-03-01'), try_to_number('x'), dateadd(quarter, -1, date '2025-03-05'), 'dateadd(month, 1)'")[1]
    assert row == ["2025-02-28", 31, 31, "b", 7, 8, 0, 0, "x", "2025-03-01", None, "2024-12-05", "dateadd(month, 1)"]
    assert translated("select 'isnull(day, 1)' -- isnull(a)\n, isnull(a, 1)") == "select 'isnull(day, 1)' -- isnull(a)\n, ifnull(a, 1)"


def test_unusual_answers_can_be_shown(folder):
    kinds, rows = ask(folder, "select [1, 2] as l, {'a': 1} as s, interval 3 day as i, true as b, null as n, 1 as x, 2 as x, 1/0 as e, sum(9007199254740993::hugeint) as h, timestamptz '2025-01-01 10:00:00+00' as t")
    assert list(kinds) == ["l", "s", "i", "b", "n", "x", "x_2", "e", "h", "t"] and rows[0][0] == "[1, 2]" and rows[0][3:8] == [True, None, 1, 2, None] and kinds["t"] == "date and time"
    assert ask(folder, "select * from orders_2025 where id > 99")[1] == []


def test_a_column_with_a_few_odd_values_stays_text(tmp_path):
    pd.DataFrame({"day": ["2025-01-05"] * 19 + ["soon"], "n": range(20)}).to_csv(tmp_path / "a.csv", index=False)
    files = Files(str(tmp_path))
    _frame, columns, _cut, _used, notes = files.ask("select day from a")
    assert columns == [{"name": "day", "kind": "text"}] and "1 of the values in 'day' is no date" in notes[0] and files.ask("select n from a")[4] == []
    assert files.ask("select count(try_cast(day as date)) from a")[0].iloc[0, 0] == 19


def test_a_file_is_read_again_after_it_has_changed(folder):
    files = Files(str(folder))
    count = lambda: int(files.ask("select count(*) from orders_2025")[0].iloc[0, 0])  # noqa: E731
    assert count() == 4
    pd.concat([ORDERS, ORDERS]).to_csv(folder / "orders 2025.csv", index=False)
    assert count() == 8 and files.columns("orders_2025")["row_count"] == 8
    with pytest.raises(ValueError, match="no table 'nothing'"):
        files.columns("nothing")


@pytest.mark.parametrize("query", [
    "delete from orders_2025", "update orders_2025 set id = 1", "drop table orders_2025", "insert into orders_2025 values (1)", "create table x as select 1", "copy orders_2025 to 'x.csv'",
    "attach 'x.db'", "install httpfs", "set memory_limit = '1GB'", "select 1; drop table orders_2025", "export database 'x'", "load httpfs", "call pragma_version()",
])
def test_a_query_can_only_ask(folder, query):
    with pytest.raises(ValueError, match="Only questions|one query"):
        ask(folder, query)


@pytest.mark.parametrize("query", [
    "select * from read_csv('orders 2025.csv')", "select * from 'orders 2025.csv'", "select * from read_text('../secret.txt')", "select * from glob('*')", "select * from 'https://example.com/a.csv'",
    "from read_blob('orders 2025.csv')", "select * from sniff_csv('orders 2025.csv')",
])
def test_a_query_can_not_look_anywhere_else(folder, query):
    with pytest.raises(ValueError, match="disabled|no table|does not exist|not found|isn't"):
        ask(folder, query)


@pytest.mark.parametrize(("query", "words"), [
    ("select * from nothing", "There is no table 'nothing'. The tables are: orders_2025, plan, plan_Goals"), ("select foo from orders_2025", 'The column "foo" isn\'t in these tables'),
    ("select id\nfrom orders_2025\nwhere foo = 1", "Line 3: The column"), ("select sum(region) from orders_2025", r"sum\(text\) doesn't work.*try_cast"), ("select frobnicate(1)", "frobnicate"),
    ("select from where", "syntax error"), ("select region, count(*) from orders_2025", "GROUP BY"),
])
def test_mistakes_are_explained(folder, query, words):
    with pytest.raises(ValueError, match=words):
        ask(folder, query)


def test_a_long_answer_is_cut(folder):
    frame, _columns, is_cut, used, _notes = Files(str(folder)).ask("select * from range(100000)", 5000)
    assert (len(frame), is_cut, used) == (5000, True, [])
    files = Files(str(folder))
    assert files.ask("select * from range(5000)", 5000)[2] is False and files.ask("select * from range(100000)", 5)[2] is True
    assert len(files.ask("from orders_2025")[0]) == 4 and files.columns("orders_2025")["row_count"] == 4         # the cut answer isn't in the way


def test_what_is_in_a_column():
    numbers = column_facts(pd.Series([1.0, 2, 3, 4, None]), "number")
    assert (numbers["filled"], numbers["blank"], numbers["different"], numbers["total"], numbers["average"], numbers["middle"]) == (4, 1, 4, 10, 2.5, 2.5) and sum(b["count"] for b in numbers["spread"]) == 4
    dates = column_facts(pd.Series(pd.to_datetime(["2025-01-01", "2025-06-01", None])), "date")
    assert (dates["lowest"], dates["highest"], sum(b["count"] for b in dates["spread"])) == ("2025-01-01", "2025-06-01", 2) and dates["spread"][-1]["to"] == "2025-06-01"
    assert column_facts(pd.Series(["a", "b", "a", None], dtype=object), "text")["common"] == [{"value": "a", "count": 2}, {"value": "b", "count": 1}]
    assert column_facts(pd.Series([None, None], dtype=object), "text") == {"kind": "text", "filled": 0, "blank": 2, "different": 0}
    assert column_facts(pd.Series([5, 5]), "number")["spread"][0]["count"] == 2


def test_the_answer_of_a_database():
    class Cursor:
        description = [("id",), ("price",), ("day",), ("at",), ("ok",), ("name",), ("empty",)]
        rows = [(1, decimal.Decimal("2.50"), datetime.date(2025, 1, 2), datetime.datetime(2025, 1, 2, 8, 30, tzinfo=datetime.timezone.utc), True, "a", None), (2, None, None, None, None, None, None), (3, 1, None, None, False, "b", None)]

        def fetchmany(self, count):
            return self.rows[:count]

    frame, columns, is_cut = frame_of(Cursor(), 2)
    assert [c["kind"] for c in columns] == ["number", "number", "date", "date and time", "yes or no", "text", "text"] and is_cut
    assert sql.rows_of(frame) == [[1, 2.5, "2025-01-02", "2025-01-02 08:30:00", True, "a", None], [2, None, None, None, None, None, None]]


def test_from_the_command_line(folder, python_exe):
    def run(*options):
        proc = subprocess.run([python_exe, str(SCRIPTS_DIR / "sql.py"), *options], cwd=folder, capture_output=True, text=True)
        return proc.returncode, json.loads(proc.stdout)

    query = "select region, sum(amount) as total from orders_2025 where region is not null group by region order by region"
    code, report = run(query, "--save", "Totals.csv")
    assert code == 0 and report["rows"] == [["North", 40.4], ["South", 20.2]] and report["files_used"] == ["orders 2025.csv"] and report["saved_file"] == "Totals.csv"
    assert (folder / "Totals.csv").read_text() == "Region,total\nNorth,40.4\nSouth,20.2\n"
    code, report = run(query, "--save", "Totals")
    assert code == 1 and "already is a file called 'Totals.csv'" in report["error"]
    assert run("select 1 as x", "--save", "Totals", "--replace")[0] == 0 and (folder / "Totals.csv").read_text() == "x\n1\n"
    assert run("select * from range(30)")[1]["rows_not_listed"] == 10 and run("select * from range(30)", "--limit", "5")[1]["limited_to"] == 5
    tables = run("--tables")[1]["tables"]
    assert [t["table"] for t in tables] == ["Totals", "orders_2025", "plan", "plan_Goals", "plan_Our_teams", "orders_2025_cleaned"] and tables[1]["columns"][3] == {"name": "ordered", "kind": "date"}
    assert "One query is needed" in run()[1]["error"]
