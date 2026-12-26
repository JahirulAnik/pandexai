"""Unit tests for scripts/comparer.py and compare.py's two modes."""
import pandas as pd
import pytest
from compare import compare_files, compare_periods
from comparer import cell_text, pick_periods


@pytest.fixture
def files(tmp_path):
    def write(**tables):
        paths = []
        for name, table in tables.items():
            paths.append(str(tmp_path / f"{name}.csv"))
            pd.DataFrame(table).to_csv(paths[-1], index=False)
        return paths
    return write


@pytest.mark.parametrize(
    "a, b, same",
    [(" x ", "x", True), ("1.50", 1.5, True), (7, 7.0, True), (0.1 + 0.2, 0.3, True), (None, "", True),
     ("north", "North", False), ("01067", 1067, False), (None, "Unknown", False),
     ("12345678901234567890", "12345678901234567891", False)],
)
def test_only_real_differences_count(a, b, same):
    assert (cell_text(a) == cell_text(b)) is same


def test_rows_are_matched_by_id_whatever_their_order(files):
    old, new = files(
        old={"order_id": [100, 200, 300, 400], "amount": [1, 2, 3, 4], "city": ["Rome", "Oslo", "Bonn", "Bern"]},
        new={"City": ["Bern", "Bonn", "Oslo", "Kiel"], "order_id": [400, 300, 200, 500], "amount": [4, 30, 2, 5]},
    )
    report = compare_files(old, new)
    assert report["matched_rows_by"] == ["order_id"]
    counts = {k: report[k] for k in ("rows_added", "rows_removed", "rows_changed", "rows_unchanged")}
    assert counts == {"rows_added": 1, "rows_removed": 1, "rows_changed": 1, "rows_unchanged": 2}
    assert report["changed_cells_by_column"] == {"amount": 1}
    assert report["changed_examples"] == [{"order_id": 300, "column": "amount", "before": 3, "after": 30}]
    assert report["columns_added"] == report["columns_removed"] == []  # city and City are the same column

    sheets = pd.read_excel(report["comparison_file"], sheet_name=None)
    assert sheets["added"]["order_id"].tolist() == [500] and sheets["removed"]["order_id"].tolist() == [100]


def test_identical_files_write_nothing(files):
    old, new = files(old={"id": [5, 6], "v": [1, 2]}, new={"id": [5, 6], "v": [1, 2]})
    report = compare_files(old, new)
    assert report["rows_unchanged"] == 2 and "comparison_file" not in report


def test_lists_that_are_both_numbered_from_one_are_not_matched(files):
    january, february = files(
        january={"id": [1, 2, 3, 4], "region": ["N", "S", "N", "S"], "total": [10, 20, 30, 40]},
        february={"id": [1, 2, 3, 4], "region": ["S", "E", "S", "N"], "total": [11, 21, 31, 1]},
    )
    report = compare_files(january, february)
    assert report["matched_rows_by"] is None and "comparison_file" not in report
    assert report["numbers"][0]["total"] == {"before": 100, "after": 64, "change": -36, "percent_change": -36.0}
    region = report["groups"][0]
    assert region["new_groups"] == {"count": 1, "examples": ["E"]}
    total = next(m for m in region["movers"] if m["metric"] == "total")
    assert total["biggest_decrease"] == {"group": "N", "before": 40, "after": 1, "change": -39, "percent_change": -97.5}


def test_without_an_id_whole_rows_are_compared_including_repeats(files):
    old, new = files(old={"a": ["x", "x", "y"], "b": [1, 1, 2]}, new={"a": ["x", "y", "z"], "b": [1, 2, 3]})
    report = compare_files(old, new)
    assert (report["rows_identical"], report["rows_only_in_before"], report["rows_only_in_after"]) == (2, 1, 1)


def test_key_can_be_several_columns(files):
    days, regions = ["2024-01-01", "2024-01-01", "2024-01-02"], ["N", "S", "N"]
    old, new = files(old={"day": days, "region": regions, "v": [1, 2, 3]}, new={"day": days, "region": regions, "v": [1, 2, 4]})
    report = compare_files(old, new, key="day,region")
    assert report["changed_examples"] == [{"day": "2024-01-02", "region": "N", "column": "v", "before": 3, "after": 4}]


def test_a_key_that_mostly_repeats_is_refused(files):
    old, new = files(old={"city": ["Rome"] * 4, "v": [1, 2, 3, 4]}, new={"city": ["Rome"] * 4, "v": [1, 2, 3, 5]})
    with pytest.raises(ValueError, match="doesn't identify single rows in old.csv: 3 rows"):
        compare_files(old, new, key="city")


def test_a_duplicate_that_was_cleaned_away_is_a_removed_row(files):
    # Regression: the repeated id used to disqualify the column, and rows were matched by amount.
    old, new = files(
        old={"id": [101, 102, 103, 103], "amount": ["5", "?", "7", "7"], "s": list("abcc")},
        new={"id": [101, 102, 103], "amount": ["5", "6", "7"], "s": list("abc")},
    )
    report = compare_files(old, new)
    assert report["matched_rows_by"] == ["id"]
    assert report["rows_repeating_an_id"] == {"old.csv": 1, "new.csv": 0}
    assert (report["rows_removed"], report["rows_added"], report["rows_changed"]) == (1, 0, 1)
    assert report["changed_examples"] == [{"id": 102, "column": "amount", "before": "?", "after": 6}]


def test_an_unfinished_month_is_not_compared_with_a_whole_one(files):
    days = pd.date_range("2024-01-01", "2024-04-06").strftime("%Y-%m-%d")
    path, = files(sales={"day": days, "v": 1})
    report = compare_periods(path)
    assert (report["before"]["period"], report["after"]["period"]) == ("2024-02", "2024-03")
    assert report["incomplete_periods_left_out"] == ["2024-04"]
    assert report["numbers"][0]["total"] == {"before": 29, "after": 31, "change": 2, "percent_change": 6.9}

    report = compare_periods(path, between=["2024-01", "2024-04"])
    assert report["after"] == {"period": "2024-04", "row_count": 6}


def test_a_month_that_ends_on_a_friday_is_complete():
    days = pd.Series(pd.bdate_range("2024-01-01", "2024-03-29"))  # 30 and 31 March are a weekend
    before, after, unit, incomplete = pick_periods(days, "month")
    assert (str(before), str(after), incomplete) == ("2024-02", "2024-03", [])


def test_once_a_month_data_is_complete():
    days = pd.Series(pd.date_range("2024-01-01", periods=6, freq="MS"))
    assert pick_periods(days, "month")[3] == []


def test_a_column_that_became_text_is_named(files):
    old, new = files(old={"id": [5, 6], "v": [1, 2]}, new={"id": [5, 6], "v": ["one", "two"]})
    assert compare_files(old, new)["columns_type_changed"] == [{"column": "v", "before": "number", "after": "text"}]


def test_rows_without_an_id_are_counted_apart(files):
    old, new = files(old={"id": [5, 6, None], "v": [1, 2, 3]}, new={"id": [5, 6, None], "v": [1, 2, 4]})
    report = compare_files(old, new)
    assert report["rows_without_a_key"] == 2
    assert (report["rows_unchanged"], report["rows_added"], report["rows_removed"]) == (2, 0, 0)


def test_with_nothing_else_to_compare_an_unfinished_month_is_flagged(files):
    days = [*pd.date_range("2024-01-01", "2024-02-06").strftime("%Y-%m-%d"), None]
    path, = files(sales={"day": days, "v": 1})
    report = compare_periods(path, unit="month")
    assert (report["before"]["period"], report["after"]["period"]) == ("2024-01", "2024-02")
    assert report["incomplete_periods_compared"] == ["2024-02"]
    assert report["rows_without_a_date"] == 1


def test_a_date_with_a_store_identifies_rows_on_its_own(files):
    table = {"day": ["2024-01-01", "2024-01-01", "2024-01-02", "2024-01-02"], "store": ["N", "S"] * 2, "v": [1, 2, 3, 4]}
    old, new = files(old=table, new={**table, "v": [1, 2, 3, 5]})
    report = compare_files(old, new)
    assert report["matched_rows_by"] == ["day", "store"]
    assert report["changed_examples"] == [{"day": "2024-01-02", "store": "S", "column": "v", "before": 4, "after": 5}]


def test_a_combination_without_a_date_is_not_trusted(files):
    table = {"make": ["A", "A", "B", "B"], "body": ["x", "y"] * 2, "v": [1, 2, 3, 4]}
    old, new = files(old=table, new={**table, "v": [1, 2, 3, 5]})
    assert compare_files(old, new)["matched_rows_by"] is None
