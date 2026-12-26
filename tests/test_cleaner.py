"""Unit tests for the pure-pandas transforms in scripts/cleaner.py."""
import numpy as np
import pandas as pd
import pytest
from cleaner import (
    clean_dataframe,
    coerce_numeric,
    day_month_order,
    fill_missing,
    is_id_column,
    normalize_blank_like,
    parse_fill_rules,
    pick_row_key,
    standardize_casing,
    standardize_dates,
    standardize_known_categories,
    trim_whitespace,
)


def test_trim_whitespace_counts_only_real_changes():
    s = pd.Series([" a", "b", np.nan, "c "])
    out, changed = trim_whitespace(s)
    assert out.tolist()[:2] == ["a", "b"]
    assert pd.isna(out.iloc[2])
    # Regression: NaN cells must not be counted as "trimmed" (NaN != NaN is True).
    assert changed == 2


def test_normalize_blank_like():
    s = pd.Series(["x", "N/A", "", "-", "null", " none ", "ok"])
    out, changed = normalize_blank_like(s)
    assert changed == 5
    assert out.isna().sum() == 5
    assert out.iloc[0] == "x" and out.iloc[6] == "ok"


def test_standardize_casing_picks_most_common_variant():
    s = pd.Series(["North", "north", "North", "NORTH", "South"])
    out, changed = standardize_casing(s)
    assert out.tolist() == ["North"] * 4 + ["South"]
    assert changed == 2


def test_standardize_known_categories_gender():
    s = pd.Series(["M", "male", "f", "Female", np.nan])
    out, changed = standardize_known_categories(s)
    assert out.tolist()[:4] == ["Male", "Male", "Female", "Female"]
    assert changed == 3


def test_standardize_known_categories_leaves_unrelated_alone():
    s = pd.Series(["apple", "banana"])
    out, changed = standardize_known_categories(s)
    assert changed == 0
    assert out.tolist() == ["apple", "banana"]


def test_standardize_dates_mixed_formats():
    s = pd.Series(["2024-01-05", "01/06/2024", "Jan 8 2024", np.nan])
    out, changed = standardize_dates(s, "signup_date")
    assert out.tolist()[:3] == ["2024-01-05", "2024-01-06", "2024-01-08"]
    assert changed == 2


def test_standardize_dates_skips_id_columns():
    s = pd.Series(["2024-01-05", "01/06/2024"])
    _, changed = standardize_dates(s, "order_id")
    assert changed == 0


def test_fill_missing_numeric_uses_median_text_uses_unknown():
    num, n = fill_missing(pd.Series([1.0, np.nan, 3.0]))
    assert n == 1 and num.tolist() == [1.0, 2.0, 3.0]
    txt, t = fill_missing(pd.Series(["a", None]))
    assert t == 1 and txt.tolist() == ["a", "Unknown"]


def test_clean_dataframe_end_to_end():
    df = pd.DataFrame(
        {
            "customer_id": [1, 2, 2, 3, 4, 4],
            "region": ["North", "south", "South", "South", None, None],
            "amount": [100.0, 200.0, 200.0, None, None, None],
            "gender": ["M", "Male", "Female", "f", None, None],
        }
    )
    cleaned, report, dups, missing, empty, conflicts = clean_dataframe(df)

    assert report["original_row_count"] == 6
    # Rows 5 and 6 are blank apart from the ID -> removed as empty.
    assert report["empty_rows_removed"] == 2
    assert len(empty) == 2
    # customer_id 2 appears twice with differing gender -> conflict, not duplicate.
    assert report["conflicting_duplicate_rows"] == 2
    assert "gender" in conflicts["reason"].iloc[0]
    assert report["duplicate_rows_removed"] == 0
    # Row 4 has a missing amount.
    assert report["rows_with_missing_values"] == 1
    assert report["final_row_count"] == 4
    # No NaN survives in the cleaned output.
    assert not cleaned.isna().any().any()
    assert set(cleaned["region"]) == {"North", "South"}
    assert set(cleaned["gender"]) == {"Male", "Female"}


def test_clean_dataframe_removes_exact_duplicates():
    df = pd.DataFrame({"id": [1, 1], "v": ["x", "x "]})
    cleaned, report, dups, *_ = clean_dataframe(df)
    assert report["duplicate_rows_removed"] == 1
    assert len(dups) == 2  # both members of the group are reported for review
    assert len(cleaned) == 1


def test_is_id_column_matches_whole_words_only():
    for name in ("id", "ID", "order_id", "Order ID", "customerID", "PassengerId", "airline_id", "id_number"):
        assert is_id_column(name), name
    # Regression: these contain "id" as a substring and used to be treated as IDs.
    for name in ("width", "valid", "paid", "holiday", "residence", "symboling"):
        assert not is_id_column(name), name


def test_coerce_numeric_recovers_columns_broken_by_missing_markers():
    s = pd.Series(["12", " 7.5", np.nan, "3"])
    out, changed = coerce_numeric(s)
    assert changed == 3
    assert pd.api.types.is_numeric_dtype(out)
    assert out.tolist()[:2] == [12.0, 7.5]

    # Leading zeros mean codes (postal codes, "007"), not numbers: leave as text.
    codes, changed = coerce_numeric(pd.Series(["05021", "12209", np.nan]))
    assert changed == 0 and not pd.api.types.is_numeric_dtype(codes)
    # Mixed text stays text.
    mixed, changed = coerce_numeric(pd.Series(["12", "twelve"]))
    assert changed == 0


def test_normalize_blank_like_knows_real_world_markers():
    s = pd.Series(["?", " ? ", "\\N", "NULL", "#N/A", "--", "ok"])
    out, changed = normalize_blank_like(s)
    assert changed == 6 and out.iloc[6] == "ok"


@pytest.mark.parametrize(
    "values, order, expected",
    [
        # 13 can't be a month, so 01/06 in the same column is 1 June.
        (["13/06/2024", "01/06/2024"], "day first", ["2024-06-13", "2024-06-01"]),
        (["06/13/2024", "01/06/2024"], "month first", ["2024-06-13", "2024-01-06"]),
        (["05.01.2024", "06.01.2024"], "day first", ["2024-01-05", "2024-01-06"]),
        (["2024-01-05", "13/06/24"], "day first", ["2024-01-05", "2024-06-13"]),
        # Contradictory: guessing would silently get some of them wrong.
        (["13/06/2024", "06/13/2024"], "mixed", ["13/06/2024", "06/13/2024"]),
    ],
)
def test_day_month_order_is_worked_out_from_the_whole_column(values, order, expected):
    series = pd.Series(values)
    assert day_month_order(series) == order
    assert standardize_dates(series, "day")[0].tolist() == expected


def test_unclear_day_month_order_is_reported_and_can_be_overridden():
    df = pd.DataFrame({"day": ["01/06/2024", "02/06/2024"], "v": [1, 2]})
    cleaned, report, *_ = clean_dataframe(df)
    assert cleaned["day"].tolist() == ["2024-01-06", "2024-02-06"]
    assert report["columns_cleaned"]["day"]["date_order_assumed"] == "month/day/year"

    cleaned, report, *_ = clean_dataframe(df, day_first=True)
    assert cleaned["day"].tolist() == ["2024-06-01", "2024-06-02"]
    assert "date_order_assumed" not in report["columns_cleaned"]["day"]


def test_month_names_and_days_without_a_year_are_not_dates():
    # Regression: with pandas 3, a month column with "Jan" and "Feb" became 0001-01-01 and 0001-02-01.
    for values in (["Jan", "Feb"], ["January", "May"], ["5 March", "6 March"]):
        assert standardize_dates(pd.Series(values), "month")[0].tolist() == values


def test_standardize_dates_keeps_the_time_of_day():
    out, _ = standardize_dates(pd.Series(["01/05/2024 13:45", "2024-01-06 08:10:00"]), "when")
    assert out.tolist() == ["2024-01-05 13:45:00", "2024-01-06 08:10:00"]


def test_standardize_dates_leaves_time_zones_alone():
    values = ["2024-01-05T10:00:00+01:00", "2024-07-05T10:00:00+02:00"]
    out, changed = standardize_dates(pd.Series(values), "when")
    assert out.tolist() == values and changed == 0


def test_a_lone_letter_is_only_a_category_if_the_column_name_says_so():
    metres = pd.Series(["m", "m"])
    assert standardize_known_categories(metres, "unit")[1] == 0
    assert standardize_known_categories(metres, "gender")[0].tolist() == ["Male", "Male"]


def test_ids_are_never_made_up():
    df = pd.DataFrame({"order_id": [1, 2, 3], "customer_id": [7, None, 9], "v": [1.0, None, 3.0], "x": "y"})
    cleaned, report, *_ = clean_dataframe(df)
    assert pd.isna(cleaned["customer_id"].iloc[1])
    assert report["columns_cleaned"]["customer_id"] == {"missing_values_left_blank": 1}
    assert cleaned["v"].tolist() == [1.0, 2.0, 3.0]


def test_filling_a_blank_never_makes_two_different_rows_look_the_same():
    df = pd.DataFrame({"name": ["Ann", "Ann", "Bob", "Cid"], "age": [None, 28, 20, 40]})  # median 28
    cleaned, report, *_ = clean_dataframe(df)
    assert report["duplicate_rows_removed"] == 0
    assert cleaned["name"].tolist() == ["Ann", "Ann", "Bob", "Cid"]


FILLED = pd.DataFrame({"age": [10.0, 20.0, 20.0, 40.0, None], "city": ["Rome", "Rome", "Oslo", None, "Bonn"]})


@pytest.mark.parametrize(
    "options, age, city",
    [
        ([], 20.0, "Unknown"),
        (["mean"], 22.5, "Unknown"),  # a number-only choice leaves text on its default
        (["mode"], 20.0, "Rome"),
        (["leave"], None, None),
        (["age=zero", "city=value:Paris"], 0.0, "Paris"),
        (["leave", "AGE=mean"], 22.5, None),  # a column's own rule wins, whatever its case
        (["value:7"], 7.0, "7"),
    ],
)
def test_fill_strategies(options, age, city):
    cleaned, report, *_ = clean_dataframe(FILLED, parse_fill_rules(options, FILLED.columns))
    got = [None if pd.isna(v) else v for v in (cleaned["age"].iloc[4], cleaned["city"].iloc[3])]
    assert got == [age, city]
    if age is not None:
        assert report["columns_cleaned"]["age"]["filled_with"]["value"] == age
    else:
        assert report["columns_cleaned"]["age"]["missing_values_left_blank"] == 1


@pytest.mark.parametrize(
    "option, message",
    [("nope=mean", "no column called 'nope'"), ("age=average", "isn't a way to fill"), ("city=mean", "holds text"),
     ("age=unknown", "holds numbers"), ("age=value:old", "holds numbers")],
)
def test_impossible_fill_choices_are_explained(option, message):
    with pytest.raises(ValueError, match=message):
        clean_dataframe(FILLED, parse_fill_rules([option], FILLED.columns))


def test_a_repeating_reference_is_not_the_rows_own_key():
    orders = pd.DataFrame({"customer_id": [1, 1, 1, 2], "order_id": [10, 11, 12, 13], "v": [1, 2, 3, 4]})
    assert pick_row_key(orders) == "order_id"
    assert clean_dataframe(orders)[1]["conflicting_duplicate_rows"] == 0
    assert pick_row_key(orders[["customer_id", "v"]].head(3)) is None


def test_conflict_next_to_an_exact_duplicate_names_the_difference():
    df = pd.DataFrame({"id": [1, 2, 2, 2, 3, 4], "v": ["a", "b", "b", "c", "d", "e"]})
    _, report, duplicates, _, _, conflicts = clean_dataframe(df)
    assert report["duplicate_rows_removed"] == 1 and len(duplicates) == 2
    assert conflicts["v"].tolist() == ["b", "c"]
    assert conflicts["reason"].unique().tolist() == ["Same id as another row, but differs in: v"]


def test_a_column_called_reason_is_kept():
    df = pd.DataFrame({"reason": ["late", "late", None], "v": [1, 1, 2]})
    _, _, duplicates, missing, *_ = clean_dataframe(df)
    assert duplicates["reason"].tolist() == ["late", "late"]
    assert missing["pandex_reason"].tolist() == ["Missing values in: reason"]


def test_report_counts_what_changed_in_each_column():
    df = pd.DataFrame({"region": ["North", "north", "North"], "day": ["01/25/2024", "2024-01-26", "2024-01-27"]})
    changes = clean_dataframe(df)[1]["columns_cleaned"]
    assert changes == {"region": {"casing_standardized": 1}, "day": {"dates_standardized": 1}}


def test_contradictory_dates_are_left_alone_and_reported():
    df = pd.DataFrame({"day": ["13/06/2024", "06/13/2024"], "v": [1, 2]})
    cleaned, report, *_ = clean_dataframe(df)
    assert cleaned["day"].tolist() == ["13/06/2024", "06/13/2024"]
    assert "none were changed" in report["columns_cleaned"]["day"]["dates_left_alone"]
