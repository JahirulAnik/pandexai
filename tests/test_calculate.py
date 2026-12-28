"""Every expected number here is worked out with plain pandas from the raw file, so that calculate
isn't checked against itself."""
import json
import subprocess

import pandas as pd
import pytest
from calculate import calculate_file
from conftest import REAL_DATA_DIR, SCRIPTS_DIR


@pytest.fixture(scope="module")
def titanic(tmp_path_factory):
    path = tmp_path_factory.mktemp("calculate") / "titanic.csv"
    path.write_bytes((REAL_DATA_DIR / "titanic.csv").read_bytes())
    return str(path), pd.read_csv(path)


@pytest.fixture
def shop(tmp_path):
    """Nothing was ordered in March. "north" and "North " are one region, and order 8 has no amount."""
    path = tmp_path / "shop.csv"
    path.write_text(
        "order,order_date,ship_date,region,amount,product name\n"
        "1,2025-01-01,2025-01-03,North,100,Red chair\n2,2025-01-31,2025-02-02,north,50,Table\n"
        "3,2025-02-01,2025-02-01,South,200,Blue Chair\n4,2025-02-28,2025-03-01,\"North \",25.5,Lamp\n"
        "5,2025-04-01,2025-04-05,South,10,Lamp\n6,2025-04-30,2025-05-02,East,70,Table\n"
        "7,2025-05-09,2025-05-10,,40,Lamp\n8,2025-05-02,,South,,Chair\n", encoding="utf-8")
    return str(path)


def test_one_number(titanic):
    path, raw = titanic
    report = calculate_file(path, ["average Age, highest Fare", "number of different Ticket"])
    assert report["overall"] == {
        "average Age": round(raw["Age"].mean(), 4), "highest Fare": round(raw["Fare"].max(), 4),
        "number of different Tickets": raw["Ticket"].nunique(),
    }
    assert calculate_file(path)["overall"] == {"number of rows": len(raw)}
    ratio = calculate_file(path, ["total Fare / number of rows"], only=["Pclass = 3"])["overall"]
    assert list(ratio.values()) == [round(raw[raw["Pclass"] == 3]["Fare"].mean(), 4)]


def test_a_ranking_with_shares(titanic):
    path, raw = titanic
    report = calculate_file(path, ["total Fare", "number of rows"], ["Pclass"], ["Sex = FEMALE", "Age >= 18"])
    women = raw[(raw["Sex"] == "female") & (raw["Age"] >= 18)]
    expected = women.groupby("Pclass")["Fare"].agg(["sum", "size"]).sort_values("sum", ascending=False)
    assert [(g["Pclass"], g["total Fare"], g["number of rows"]) for g in report["groups"]] == [
        (str(k), round(v["sum"], 4), v["size"]) for k, v in expected.iterrows()]
    assert [g["percent of all"] for g in report["groups"]] == list((expected["sum"] / expected["sum"].sum() * 100).round(2))
    assert report["rows_used"] == len(women) and report["order"] == "total Fare, highest first"
    assert report["conditions"][1] == {
        "condition": "Age >= 18", "rows_that_meet_it": int((raw["Age"] >= 18).sum()),
        "rows_left_out_because_blank": int(raw["Age"].isna().sum())}


def test_the_ends_of_a_ranking(titanic):
    path, raw = titanic
    average = raw.groupby("Embarked")["Fare"].mean()
    best = calculate_file(path, ["average Fare by Embarked top 1"])
    assert [g["Embarked"] for g in best["groups"]] == [average.idxmax()]
    # The two passengers without a harbor paid more than that, but "(blank)" isn't a harbor.
    assert best["blank_groups_left_out"] == [{"Embarked": "(blank)", "average Fare": raw[raw["Embarked"].isna()]["Fare"].mean()}]
    lowest = calculate_file(path, ["average Fare"], ["Embarked"], bottom=1)
    assert lowest["groups"] == [{"Embarked": average.idxmin(), "average Fare": round(average.min(), 4)}]
    assert lowest["group_count"] == 4 and "lowest first" in lowest["order"]
    many = calculate_file(path, by=["Ticket"])
    assert (len(many["groups"]), many["groups_not_listed"]) == (100, raw["Ticket"].nunique() - 100)


def test_months(shop, tmp_path):
    report = calculate_file(shop, ["total amount", "average amount"], ["month"])
    assert [(g["month"], g["total amount"], g["average amount"]) for g in report["groups"]] == [
        ("2025-01", 150, 75), ("2025-02", 225.5, 112.75), ("2025-03", 0, None), ("2025-04", 80, 40), ("2025-05", 40, 40)]
    assert (report["period"], report["date_column"], report["order"]) == ("month", "order_date", "month, oldest first")
    shipped = calculate_file(shop, by=["month of ship_date"])
    assert shipped["rows_without_a_date"] == 1 and shipped["groups"][1] == {"month": "2025-02", "number of rows": 2, "percent of all": 25}

    # One row a day until the 9th of March. A month that isn't over mustn't look like a collapse.
    days = pd.DataFrame({"day": pd.date_range("2025-01-01", "2025-03-09").strftime("%Y-%m-%d"), "shop": "A"})
    days.loc[days["day"] > "2025-02-20", "shop"] = "B"
    days.to_csv(tmp_path / "days.csv", index=False)
    report = calculate_file(str(tmp_path / "days.csv"), by=["month"])
    assert report["incomplete_periods"] == ["2025-03"]
    assert report["latest_complete"] == {
        "period": "2025-02", "value": 28, "period_before": "2025-01", "value_before": 31, "percent_change": -9.68}
    # Shop A closed in February. That doesn't make the file end there.
    assert "incomplete_periods" not in calculate_file(str(tmp_path / "days.csv"), by=["month"], only=["shop = A"])


def test_two_groups(shop):
    report = calculate_file(shop, ["total amount by month and region"])
    assert report["grouped_by"] == ["month", "region"] and "percent of all" not in report["groups"][0]
    assert [(g["month"], g["region"], g["total amount"]) for g in report["groups"]] == [
        ("2025-01", "North", 150), ("2025-02", "North", 25.5), ("2025-02", "South", 200), ("2025-04", "East", 70),
        ("2025-04", "South", 10), ("2025-05", "(blank)", 40)]


@pytest.mark.parametrize(("condition", "orders"), [
    ("region = NORTH", [1, 2, 4]), ("region is north", [1, 2, 4]), ("region is not north", [3, 5, 6, 8]), ("region != North", [3, 5, 6, 8]),
    ("region in south, East", [3, 5, 6, 8]), ("region not in South", [1, 2, 4, 6]), ("region is blank", [7]), ("region is not blank", [1, 2, 3, 4, 5, 6, 8]),
    ("amount >= 70", [1, 3, 6]), ("amount between 25 and 50", [2, 4, 7]), ("amount is blank", [8]), ("amount = 25.5", [4]),
    ("product name contains chair", [1, 3, 8]), ('"product name" doesn\'t contain chair', [2, 4, 5, 6, 7]),
    ("order_date = 2025-02", [3, 4]), ("month = 2025-02", [3, 4]), ("order_date <= 2025-02", [1, 2, 3, 4]), ("order_date > 2025-02", [5, 6, 7, 8]),
    ("order_date < 2025-02", [1, 2]), ("order_date >= 2025-05-02", [7, 8]), ("month != 2025-02", [1, 2, 5, 6, 7, 8]), ("quarter = 2025Q2", [5, 6, 7, 8]),
    ("year in 2024, 2025", [1, 2, 3, 4, 5, 6, 7, 8]), ("month between 2025-02 and 2025-04", [3, 4, 5, 6]), ("month of ship_date = 2025-02", [2, 3]),
    ("week = 2025-04-28/2025-05-04", [6, 8]), ("ship_date > order_date", [1, 2, 4, 5, 6, 7]), ("order_date <= today", [1, 2, 3, 4, 5, 6, 7, 8]),
])
def test_conditions(shop, condition, orders):
    report = calculate_file(shop, only=[condition], rows=True)
    assert [row["order"] for row in report["rows"]] == orders and report["rows_used"] == len(orders)


@pytest.mark.parametrize(("question", "message"), [
    ({"only": ["region = Nort"]}, "There is no 'Nort' in 'region'. Similar ones are: North."),
    ({"only": ["region = Mars"]}, "It has: East, North, South."),
    ({"only": ["region = 5"]}, "'region' doesn't hold numbers"),
    ({"only": ["order_date = 2025-13"]}, "isn't a date"),
    ({"only": ["order_date between 2025-01"]}, "couldn't be understood"),
    ({"only": ["town = Rome"]}, "doesn't start with a column. The columns are: order, order_date"),
    ({"only": ["amount maybe 5"]}, "Conditions look like"),
    ({"what": ["total region"]}, "doesn't hold numbers"),
    ({"what": ["total amount please"]}, "'please' at the end"),
    ({"what": ["the best customer"]}, "couldn't be understood"),
    ({"by": ["region", "month", "order"]}, "Two groups are the most"),
    ({"by": ["region please"]}, "Groups look like"),
    ({"top": 3}, "need --by"),
    ({"rows": True, "bottom": 3}, "needs --sort"),
    ({"rows": True, "sort": "town"}, "no column called 'town'"),
])
def test_what_can_not_be_answered_is_refused_and_never_0(shop, question, message):
    with pytest.raises(ValueError) as refused:
        calculate_file(shop, **question)
    assert message in str(refused.value)


def test_the_rows_themselves(titanic):
    path, raw = titanic
    report = calculate_file(path, only=["Survived = 1"], rows=True, sort="Fare", top=3)
    best = raw[raw["Survived"] == 1].sort_values("Fare", ascending=False, kind="stable").head(3)
    assert [row["Name"] for row in report["rows"]] == list(best["Name"])
    assert [row["row"] for row in report["rows"]] == [i + 2 for i in best.index]
    everybody = calculate_file(path, rows=True)
    assert (len(everybody["rows"]), everybody["rows_not_listed"]) == (20, len(raw) - 20)


def test_nothing_meets_the_conditions(shop):
    report = calculate_file(shop, ["total amount", "average amount"], ["month"], ["amount > 9999"])
    assert (report["rows_used"], report["groups"], report["overall"]) == (0, [], {"total amount": 0, "average amount": None})
    assert calculate_file(shop, only=["amount > 9999"], rows=True, sort="amount")["rows"] == []


def test_a_result_can_be_kept_as_a_file(titanic):
    path, raw = titanic
    report = calculate_file(path, ["total Fare"], ["Ticket"], save="../Fares: by ticket.xlsx")
    assert report["saved_file"].endswith("Fares by ticket.xlsx") and "titanic_calculated_results" in report["saved_file"]
    saved = pd.read_excel(report["saved_file"], dtype={"Ticket": str})
    assert len(saved) == raw["Ticket"].nunique() and saved["total Fare"].sum() == pytest.approx(raw["Fare"].sum())
    rows = calculate_file(path, only=["Pclass = 1"], rows=True, save="First class")
    assert len(pd.read_excel(rows["saved_file"])) == (raw["Pclass"] == 1).sum()


def test_from_the_command_line(shop, python_exe, tmp_path):
    def run(*options):
        proc = subprocess.run([python_exe, str(SCRIPTS_DIR / "calculate.py"), *options], cwd=tmp_path, capture_output=True, text=True)
        return proc.returncode, json.loads(proc.stdout)

    code, report = run("shop.csv", "--what", "total amount", "--by", "region", "--only", "year = 2025", "--top", "1")
    assert code == 0 and report["groups"] == [{"region": "South", "total amount": 210, "percent of all": 42.38}]
    for wrong in (["--top", "1", "--bottom", "1"], ["--top", "0"], ["--rows", "--by", "region"], ["--sort", "amount"]):
        code, report = run("shop.csv", *wrong)
        assert code == 1 and "Usage" in report["error"], wrong
