"""Unit tests for scripts/validator.py: what each rule means, and what happens when a
rule can't be understood or checked."""
import pandas as pd
import pytest
from cleaner import typed_view
from validator import UnknownColumn, parse_rule, suggest_rules, validate_dataframe

TABLE = pd.DataFrame({
    "order_id": [1, 2, 2, 4],
    "amount": ["10", "-5", "N/A", "abc"],
    "limit": [10, 10, 10, 10],
    "status": ["open", "Open", "closed", None],
    "order date": ["2024-01-31 13:00", "2024-02-01 09:00", "2024-02-02 10:00", None],
    "ship_date": ["2024-01-31", "2024-01-30", None, "2024-02-05"],
    "email": ["a@b.de", "a@b", "x y@z.com", None],
    "zip": ["01067", "1067", "10115", "99"],
})


def failed_rows(*rules, table=TABLE):
    typed = typed_view(table)
    results, broken = validate_dataframe(typed, [parse_rule(r, typed.columns) for r in rules], [2, 3, 4, 5])
    return results, broken


@pytest.mark.parametrize(
    "rule, checked, rows",
    [
        ("amount >= 0", 3, [3, 5]),  # the blank isn't checked, "abc" can't be >= 0
        ("amount != 10", 3, [2]),
        ("amount is a number", 3, [5]),
        ("amount <= limit", 3, [5]),
        ("order_id is unique", 4, [3, 4]),
        ("status is required", 4, [5]),
        ("status in open, closed", 3, [3]),
        ('status must be one of "open", "Open"', 3, [4]),
        ("status not in closed", 3, [4]),
        ("status = open", 3, [3, 4]),
        ("order_id in 1, 2", 4, [5]),
        ("order_id between 1 and 3", 4, [5]),
        ('"order date" <= 2024-01-31', 3, [3, 4]),  # includes the whole of 31 January
        ("ship_date >= order date", 2, [3]),  # shipped the same day is fine
        ('ship_date >= "order date"', 2, [3]),
        ("ship_date between 2024-01-31 and 2024-02-28", 3, [3]),
        ("ship_date <= today", 3, []),
        ("email is an email", 3, [3, 4]),
        (r"zip matches \d{5}", 4, [3, 5]),
        ("AMOUNT > -100", 3, [5]),
    ],
)
def test_rules(rule, checked, rows):
    (result,), broken = failed_rows(rule)
    assert result["rows_checked"] == checked
    assert result.get("failed_row_numbers", []) == rows
    assert result["status"] == ("failed" if rows else "passed")
    assert result.get("percent_failed", 0) == round(len(rows) / checked * 100, 2)
    assert [row for row, rules in zip([2, 3, 4, 5], broken) if rules] == rows


def test_examples_show_every_column_the_rule_is_about():
    (result,), _ = failed_rows("ship_date >= order date")
    assert result["examples"] == [{"row": 3, "ship_date": "2024-01-30", "order date": "2024-02-01 09:00"}]


def test_contradictory_dates_are_not_checked_rather_than_guessed():
    table = pd.DataFrame({"day": ["13/06/2024", "06/13/2024", "01/02/2024", "02/02/2024"]})
    (result,), _ = failed_rows("day >= 2024-01-01", table=table)
    assert result["status"] == "not checked" and "month/day/year" in result["why"]


@pytest.mark.parametrize(
    "rule, message",
    [("amount is nice", "couldn't be understood"), ("amount > lots", "neither a number"), ("zip matches [", "isn't valid")],
)
def test_rules_that_make_no_sense_are_explained(rule, message):
    with pytest.raises(ValueError, match=message):
        parse_rule(rule, TABLE.columns)


def test_unknown_column_lists_the_real_ones():
    with pytest.raises(UnknownColumn, match="amounts > 0.*order_id, amount"):
        parse_rule("amounts > 0", TABLE.columns)


def test_suggested_rules_are_cautious():
    table = typed_view(pd.DataFrame({
        "order_id": [10, 11, 12, 13], "customer_id": [1, 1, 1, 2], "unit price": [1, 2, 3, 4], "refund": [-1, 0, 0, 0],
        "price_change": [-1, 2, 3, 4], "age": [30, 40, 50, 60], "email": ["a@b.de"] * 4,
        "order_date": ["2024-01-01"] * 4, "shipped_date": ["2024-01-02"] * 4,
    }))
    assert suggest_rules(table) == [
        "order_id is unique", "order_id is required", '"unit price" >= 0', "age between 0 and 120", "email is an email",
        "order_date is a date", "shipped_date is a date", "shipped_date >= order_date",
    ]
