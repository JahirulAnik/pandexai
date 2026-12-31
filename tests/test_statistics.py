import math
import random

import numpy as np
import pandas as pd
import pytest
from chance import (
    averages,
    beta_part,
    by_rank,
    chi_chance,
    corrected,
    exactly,
    f_chance,
    plain_averages,
    ranks,
    rows_needed,
    several_averages,
    share_range,
    shares,
    t_chance,
    t_reach,
    table_chance,
)
from customers import customers_file
from difference import difference_file
from influences import influences_file
from openpyxl import load_workbook

# The sleep data of Student (1908), and what R says about it: t.test, wilcox.test, var.equal = TRUE.
FIRST, SECOND = [0.7, -1.6, -0.2, -1.2, -0.1, 3.4, 3.7, 0.8, 0.0, 2.0], [1.9, 0.8, 1.1, 0.1, -0.1, 4.4, 5.5, 1.6, 4.6, 3.4]


def test_published_tables():
    for t, freedom, chance in ((12.706, 1, 0.05), (2.228, 10, 0.05), (2.750, 30, 0.01), (1.960, 1e7, 0.05), (3.169, 10, 0.01)):
        assert t_chance(t, freedom) == pytest.approx(chance, rel=2e-3)
        assert t_reach(freedom, chance) == pytest.approx(t, abs=2e-3)
    for f, above, below, chance in ((4.103, 2, 10, 0.05), (2.534, 5, 24, 0.05620), (5.417, 3, 24, 0.0054)):
        assert f_chance(f, above, below) == pytest.approx(chance, rel=0.02)
    for chi, freedom, chance in ((3.841, 1, 0.05), (18.307, 10, 0.05), (6.635, 1, 0.01), (0.103, 2, 0.95), (124.342, 100, 0.05)):
        assert chi_chance(chi, freedom) == pytest.approx(chance, rel=2e-3)
    assert beta_part(2, 3, 0.4) == pytest.approx(0.5248)


def test_what_r_says_about_students_sleepers():
    found = averages(FIRST, SECOND)
    assert (found["difference"], found["low"], found["high"], found["chance"]) == pytest.approx((-1.58, -3.3654832, 0.2054832, 0.07939414), rel=1e-6)
    assert plain_averages([np.array(FIRST), np.array(SECOND)]) == pytest.approx(0.07918671, rel=1e-6)
    assert several_averages([FIRST, SECOND]) == pytest.approx(0.07939414, rel=1e-6)
    assert by_rank(FIRST, SECOND) == pytest.approx(0.06932758, rel=1e-6)


def test_tables_of_counts():
    assert exactly(3, 1, 1, 3) == pytest.approx(0.4857143) and exactly(1, 9, 11, 3) == pytest.approx(0.002759456)
    assert table_chance([[762, 327, 468], [484, 239, 477]]) == pytest.approx(2.953589e-07, rel=1e-5)  # chisq.test of the voters
    found = shares(56, 70, 48, 80)  # Newcombe 1998, table II (a)
    assert (found["difference"], found["low"], found["high"]) == pytest.approx((0.20, 0.0524, 0.3339), abs=2e-4)
    assert share_range(0, 10)[0] == 0 and share_range(10, 10)[1] == pytest.approx(1) and share_range(15, 148) == pytest.approx((0.0624, 0.1605), abs=2e-4)


def test_ranks_and_corrections():
    assert list(ranks([10, 20, 10, 30])[0]) == [1.5, 3, 1.5, 4]
    assert corrected([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06]) and corrected([0.9]) == [0.9]
    assert rows_needed(1, 2) == 63 and rows_needed(0, 2) is None


def test_chance_finds_something_as_often_as_it_should():
    chance = random.Random(3)
    found = sum(averages([chance.gauss(0, 1) for _ in range(12)], [chance.gauss(0, 3) for _ in range(30)])["chance"] < 0.05 for _ in range(1500))
    assert 45 < found < 108


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    chance, rows = random.Random(8), []
    for i in range(900):
        region, product, size = chance.choice(["North", "South", "East"]), chance.choice(["Chair", "Lamp"]), chance.randint(1, 20)
        amount = 100 + {"North": 30, "South": 0, "East": 1}[region] + (60 if product == "Chair" else 0) + 4 * size + chance.gauss(0, 25)
        rows.append({"id": i, "region": region, "product": product, "size": size, "amount": round(amount, 2), "cost": round(amount * 0.6, 2), "returned": "yes" if chance.random() < (0.3 if product == "Lamp" else 0.1) else "no", "status": chance.choice(["open", "sent", "paid"]), "noise": chance.random()})
    pd.DataFrame(rows).to_csv("orders.csv", index=False)
    return tmp_path


def test_groups_that_differ_and_groups_that_do_not(folder):
    report = difference_file("orders.csv", "amount", "region")
    assert report["compares"] == "averages" and report["overall"]["says"] == "real" and report["groups"][0]["group"] == "North"
    pairs = {frozenset((p["higher"], p["lower"])): p for p in report["pairs"]}
    assert pairs[frozenset(("North", "South"))]["says"] == "real" and pairs[frozenset(("South", "East"))]["says"] in ("chance", "open")
    assert pairs[frozenset(("South", "East"))]["rows_needed_in_each"] > 300
    first = pairs[frozenset(("North", "South"))]
    assert first["low"] < 30 < first["high"] and load_workbook(report["difference_file"]).sheetnames == ["groups", "pairs"]
    back = difference_file("orders.csv", "returned", "product")
    assert back["compares"] == "shares" and back["value"] == "yes" and back["groups"][0]["group"] == "Lamp" and back["pairs"][0]["says"] == "real"
    assert difference_file("orders.csv", "status", "region")["compares"] == "mix" and difference_file("orders.csv", "status", "region", value="paid")["compares"] == "shares"
    assert difference_file("orders.csv", "amount", "region", ["product = Lamp"])["rows_used"] < 500


@pytest.mark.parametrize(("what", "between", "why"), [("amount", "amount", "own groups"), ("nothing", "region", "no column called"), ("id", "nothing", "no column called"), ("status", "region", None)])
def test_questions_that_make_no_sense(folder, what, between, why):
    if why is None:
        with pytest.raises(ValueError, match="There is no 'lost'"):
            difference_file("orders.csv", what, between, value="lost")
    else:
        with pytest.raises(ValueError, match=why):
            difference_file("orders.csv", what, between)


def test_what_influences_a_number(folder):
    report = influences_file("orders.csv", "amount")
    found = {e["column"]: e for e in report["influences"]}
    order = [e["column"] for e in report["influences"]]
    assert order[:3] == ["product", "size", "region"] or order[:3] == ["size", "product", "region"]
    assert {"column": "cost", "why": "it is nearly the same as amount"} in report["columns_left_out"]
    values = {v["value"]: v["effect"] for v in found["product"]["values"]}
    assert values["Chair"] - values["Lamp"] == pytest.approx(60, abs=6) and found["size"]["direction"] == "up" and found["noise"]["says"] in ("chance", "open")
    assert sum(e["percent"] for e in report["influences"]) == pytest.approx(report["explained_percent"], abs=1.5) and abs(report["explained_percent"] - report["tried_out_percent"]) < 5
    # Real: 60² / 4 + 4² * 33.25 + the regions, against 25² of chance.
    assert 60 < report["explained_percent"] < 80
    best = report["segments"][0]
    assert {"column": "product", "is": "Chair"} in best["conditions"] and best["average"] > report["average"] + 40
    share = influences_file("orders.csv", "returned")
    assert share["is"] == "share" and share["value"] == "yes" and share["influences"][0]["column"] == "product"
    with pytest.raises(ValueError, match="doesn't hold numbers"):
        influences_file("orders.csv", "status")


def test_nothing_explains_pure_chance(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    chance = random.Random(1)
    pd.DataFrame({"a": [chance.gauss(0, 1) for _ in range(400)], "b": [chance.choice("xyz") for _ in range(400)], "c": [chance.random() for _ in range(400)]}).to_csv("x.csv", index=False)
    assert influences_file("x.csv", "a")["explained_percent"] < 3


def purchases(tmp_path):
    rows = []
    for k in range(20):
        times = 1 if k >= 14 else 12 if k < 4 else 5
        for n in range(times):
            day = pd.Timestamp("2025-01-05") + pd.Timedelta(days=(k % 5) * 20 + n * 30)
            if not (k == 1 and n > 5):
                rows.append({"order_id": f"o{k}-{n}", "order_date": day.date(), "customer_id": f"C{k:02}", "product": "ABCDEFGHIJ"[(k + n) % 10 if (k + n) % 3 == 0 else 0], "amount": 500 if k < 4 else 20})
    pd.DataFrame(rows).to_csv(tmp_path / "orders.csv", index=False)
    pd.DataFrame({"customer_id": [f"C{k:02}" for k in range(20)], "name": [f"Shop {k}" for k in range(20)]}).to_csv(tmp_path / "customers.csv", index=False)
    return pd.DataFrame(rows)


def test_customers(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rows = purchases(tmp_path)
    given = {"name": "orders", "tables": [{"name": "customers", "file": "customers.csv"}], "links": [["orders", "customer_id", "customers", "customer_id"]]}
    report = customers_file("orders.csv", model=given)
    assert (report["customer_column"], report["date_column"], report["amount_column"], report["order_column"], report["product_column"]) == ("customer_id", "order_date", "amount", "order_id", "product")
    assert report["customers"] == 20 and report["purchases"] == len(rows) and report["came_back"]["customers"] == 14 and report["came_back"]["usual_days_between"] == 30 and report["silent_after_days"] == 90
    groups = {g["group"]: g["customers"] for g in report["groups"]}
    assert groups["best"] == 3 and groups["best but silent"] == 1 and sum(groups.values()) == 20
    assert report["silent_best"][0]["customer"] == "Shop 1" and report["silent_best"][0]["id"] == "C01"
    assert report["customers_80"]["few"] == 3 and report["products"][0]["product"] == "A" and report["products"][0]["class"] == "A"
    cohorts = report["cohorts"]
    assert cohorts["unit"] == "month" and cohorts["rows"][0]["first"] == "2025-01" and cohorts["rows"][0]["percent_later"][0] > 50 and cohorts["rows"][-1]["percent_later"][-1] is None
    book = load_workbook(report["customers_file"])
    assert book.sheetnames == ["customers", "groups", "came back", "products"] and [c.value for c in book["customers"][1]][:4] == ["customer_id", "name", "group", "sales"] and book["customers"].max_row == 21
    assert customers_file("orders.csv", only=["product = A"])["rows_used"] == (rows["product"] == "A").sum()


def test_a_file_without_customers_or_dates(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    pd.DataFrame({"a": [1, 2], "b": ["x", "y"]}).to_csv("x.csv", index=False)
    with pytest.raises(ValueError, match="no column with customers"):
        customers_file("x.csv")
    with pytest.raises(ValueError, match="no date column"):
        customers_file("x.csv", "b")


def test_math_stays_finite():
    assert t_chance(1e9, 5) < 1e-20 and f_chance(1e12, 3, 50) < 1e-30 and chi_chance(5000, 3) < 1e-300 and math.isclose(chi_chance(0, 3), 1)
