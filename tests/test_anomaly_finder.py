"""Unit tests for scripts/anomaly_finder.py and anomalies.py's choice of files."""
import pandas as pd
import pytest
from anomalies import find_anomalies, pick_files
from anomaly_finder import check_timeline, find_extreme_values
from gather import write_last_gathered_state


@pytest.fixture
def shop(tmp_path):
    customers = pd.DataFrame({
        "customer_id": [f"C{i}" for i in range(10)], "country": ["DE", "FR"] * 5, "created": "2020-01-01"})
    orders = pd.DataFrame({
        "order_id": range(100, 130), "customer_id": [f"C{i % 9}" for i in range(28)] + ["C99", None],
        "created": "2024-05-05"})
    orders = orders.merge(customers[["customer_id", "country"]], how="left")
    orders.loc[3, "country"] = "IT"
    customers.to_csv(tmp_path / "customers.csv", index=False)
    orders.to_csv(tmp_path / "orders.csv", index=False)
    return tmp_path


def test_references_that_lead_nowhere(shop):
    report = find_anomalies([str(shop / "customers.csv"), str(shop / "orders.csv")])
    relationship, = report["relationships"]
    assert relationship["from"] == {"file": "orders.csv", "column": "customer_id"}
    assert relationship["to"] == {"file": "customers.csv", "column": "customer_id"}
    assert relationship["rows_without_a_match"] == 1
    assert relationship["examples"] == [{"row": 30, "value": "C99"}]
    assert relationship["percent_without_a_match"] == round(1 / 30 * 100, 2)
    assert relationship["rows_with_a_blank_link"] == 1
    assert relationship["repeated_in_the_list"] == 0
    assert (relationship["never_referred_to"], relationship["never_referred_to_examples"]) == (1, ["C9"])


def test_disagreements_only_where_the_files_normally_agree(shop):
    report = find_anomalies([str(shop / "orders.csv"), str(shop / "customers.csv")])
    # Both files have a "created" date too, but an order's and a customer's are never the same thing.
    disagreement, = report["relationships"][0]["disagreements"]
    assert (disagreement["column"], disagreement["rows"]) == ("country", 1)
    assert disagreement["examples"] == [{"row": 5, "customer_id": "C3", "orders.csv": "IT", "customers.csv": "FR"}]

    flagged = pd.read_excel(report["anomalies_file"], sheet_name="orders")
    assert flagged["row"].tolist() == [5, 30]
    assert flagged["reason"].tolist() == [
        "country is 'IT' here but 'FR' in customers.csv", "customer_id 'C99' isn't in customers.csv"]


def test_files_with_nothing_in_common_are_named(tmp_path):
    pd.DataFrame({"a": [1]}).to_csv(tmp_path / "a.csv", index=False)
    pd.DataFrame({"b": [1]}).to_csv(tmp_path / "b.csv", index=False)
    report = find_anomalies([str(tmp_path / "a.csv"), str(tmp_path / "b.csv")])
    assert report["files_without_a_link"] == [["a.csv", "b.csv"]]
    assert report["rows_flagged"] == 0 and "anomalies_file" not in report


def test_extreme_values_come_worst_first_with_their_row():
    df = pd.DataFrame({"order_id": range(20), "price": [*range(10, 28), 500, 9000], "stars": [1, 5] * 10})
    found, reasons = find_extreme_values(df, range(2, 22))
    assert [f["column"] for f in found] == ["price"]
    assert found[0]["examples"] == [{"row": 21, "value": 9000}, {"row": 20, "value": 500}]
    assert found[0]["normal_range"]["lower_bound"] == 0
    assert [i for i, _why in reasons] == [18, 19]


def test_spikes_and_gaps_but_not_steady_growth():
    months = pd.period_range("2023-01", "2024-06", freq="M").delete(4)  # nothing in May 2023
    totals = [100 + 10 * i for i in range(len(months))]
    totals[9] = 900
    df = pd.DataFrame({"day": months.to_timestamp().strftime("%Y-%m-%d"), "amount": totals})
    timeline = check_timeline(df)
    assert timeline["missing_periods"] == {"count": 1, "examples": ["2023-05"]}
    spike, = timeline["spikes"]
    assert (spike["metric"], spike["period"], spike["value"]) == ("total amount", "2023-11", 900)
    # The three months before and after it had 160, 170, 180 and 200, 210, 220.
    assert (spike["usual"], spike["percent_difference"]) == (190, round((900 - 190) / 190 * 100, 2))


def test_missing_days_come_with_their_weekday():
    df = pd.DataFrame({"day": ["2024-01-04", "2024-01-05", "2024-01-08"], "amount": [1, 2, 3]})
    assert check_timeline(df)["missing_periods"]["examples"] == ["2024-01-06 (Saturday)", "2024-01-07 (Sunday)"]


def test_too_little_history_is_said_rather_than_judged():
    df = pd.DataFrame({"day": ["2024-01-01", "2024-02-01", "2024-03-01", "2024-04-01"], "amount": [1, 1, 1, 99]})
    timeline = check_timeline(df)
    assert timeline["spikes"] == [] and "too few" in timeline["spikes_note"]


def test_without_filenames_the_original_files_are_checked(shop):
    write_last_gathered_state("customers_gathered_results/gathered.xlsx", shop, ["customers.csv", "orders.csv"])
    assert pick_files([], str(shop)) == [str(shop / "customers.csv"), str(shop / "orders.csv")]
    (shop / "orders.csv").unlink()
    with pytest.raises(ValueError, match="no longer exists"):
        pick_files([], str(shop))


def test_references_made_of_two_columns(tmp_path):
    plan = pd.DataFrame({"day": ["2024-01-01", "2024-01-01", "2024-01-02", "2024-01-02"], "store": ["N", "S"] * 2, "plan": 1})
    sold = pd.DataFrame({"day": [*plan["day"], "2024-01-03"], "store": [*plan["store"], "N"], "sold": 2})
    plan.to_csv(tmp_path / "plan.csv", index=False)
    sold.to_csv(tmp_path / "sold.csv", index=False)
    relationship, = find_anomalies([str(tmp_path / "sold.csv"), str(tmp_path / "plan.csv")])["relationships"]
    counts = {relationship["from"]["file"]: relationship["rows_without_a_match"],
              relationship["to"]["file"]: relationship["never_referred_to"]}
    assert counts == {"sold.csv": 1, "plan.csv": 0}
    assert relationship["from"]["column"] == "day + store"
