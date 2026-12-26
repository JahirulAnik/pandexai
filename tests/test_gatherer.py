"""Unit tests for scripts/gatherer.py join-column detection and merging."""
import pandas as pd
import pytest
from gatherer import gather_dataframes, pick_join_columns, short_labels


def test_join_column_is_case_insensitive_and_scored_by_real_value_overlap():
    a = pd.DataFrame({"Order_ID": [11, 12, 13], "x": [1, 1, 1]})
    b = pd.DataFrame({"order_id": [12, 13, 14], "y": [1, 1, 1]})
    columns, score = pick_join_columns([a, b])
    assert columns == [["Order_ID"], ["order_id"]]
    assert abs(score - (2 / 3)) < 1e-9


def test_pick_join_column_rejects_coincidental_name_match():
    a = pd.DataFrame({"notes": ["foo", "bar"], "id": [1, 2]})
    b = pd.DataFrame({"notes": ["baz", "qux"], "id": [9, 8]})
    columns, score = pick_join_columns([a, b])
    assert columns is None
    assert score < 0.3


def test_gather_joins_on_strong_column_with_outer_join():
    sales = pd.DataFrame({"order_id": [1, 2, 3], "amount": [10, 20, 30]})
    cost = pd.DataFrame({"order_id": [2, 3, 4], "ship": [1, 2, 3]})
    mode, result, report = gather_dataframes([sales, cost], ["sales.csv", "cost.csv"])
    assert mode == "joined"
    assert report["join_column"] == "order_id"
    assert report["final_row_count"] == 4  # outer join keeps every order
    assert list(result.columns) == ["order_id", "amount", "ship"]


def test_gather_falls_back_to_linked_sheets():
    a = pd.DataFrame({"a": [1]})
    b = pd.DataFrame({"b": [2]})
    mode, result, report = gather_dataframes([a, b], ["first.csv", "second.csv"])
    assert mode == "linked_sheets"
    assert set(result.keys()) == {"first", "second"}
    assert "reason" in report


def test_equally_good_columns_are_always_chosen_in_the_same_order():
    a = pd.DataFrame({"sku": ["a", "b", "c"], "ean": ["1x", "2x", "3x"], "p": [1, 2, 3]})
    b = pd.DataFrame({"sku": ["a", "b", "c"], "ean": ["3x", "1x", "2x"], "q": [1, 2, 3]})
    # It used to change from run to run which of the two was joined on.
    assert pick_join_columns([a, b])[0] == [["sku"], ["sku"]]
    assert pick_join_columns([b, a])[0] == [["sku"], ["sku"]]


CUSTOMERS = pd.DataFrame({"id": range(1, 21), "name": [f"C{i}" for i in range(1, 21)]})
ORDERS = pd.DataFrame({"id": range(1, 61), "customer_id": [i * 7 % 20 + 1 for i in range(60)], "total": range(60)})


@pytest.mark.parametrize("order", [["customers.csv", "orders.csv"], ["orders.csv", "customers.csv"]])
def test_every_order_gets_its_own_customer_not_the_one_on_the_same_line(order):
    tables = {"customers.csv": CUSTOMERS, "orders.csv": ORDERS}
    mode, result, report = gather_dataframes([tables[f] for f in order], order)
    assert mode == "joined"
    assert report["join_columns_per_file"] == {"customers.csv": "id", "orders.csv": "customer_id"}
    assert report["join_column"] == "customer_id"
    assert len(result) == 60
    assert (result["name"] == "C" + result["customer_id"].astype(str)).all()


@pytest.mark.parametrize("name", ["cust_id", "CustomerNo", "Customer Number", "customers_id"])
def test_differently_written_names_for_the_same_thing_match(name):
    customers = CUSTOMERS.rename(columns={"id": "customer_id"})
    orders = ORDERS.drop(columns="id").rename(columns={"customer_id": name})
    mode, result, report = gather_dataframes([customers, orders], ["a.csv", "b.csv"])
    assert mode == "joined" and len(result) == 60
    assert report["join_columns_per_file"] == {"a.csv": "customer_id", "b.csv": name}


def test_unrelated_files_numbered_from_one_are_not_joined():
    products = pd.DataFrame({"id": range(1, 21), "title": "x"})
    mode, _, report = gather_dataframes([CUSTOMERS, products], ["customers.csv", "products.csv"])
    assert mode == "linked_sheets"
    assert "1, 2, 3" in report["columns_considered"][0]["why_not"]

    # Unless the user says they belong together.
    mode, result, _ = gather_dataframes([CUSTOMERS, products], ["customers.csv", "products.csv"], join_on="id")
    assert mode == "joined" and len(result) == 20


def test_a_repeating_status_column_is_never_joined_on():
    a = pd.DataFrame({"status": ["open", "closed"] * 100, "a": range(200)})
    b = pd.DataFrame({"status": ["open", "closed"] * 100, "b": range(200)})
    mode, _, report = gather_dataframes([a, b], ["a.csv", "b.csv"])
    assert mode == "linked_sheets"
    assert "20,000 rows" in report["columns_considered"][0]["why_not"]


def test_quantities_are_never_joined_on():
    a = pd.DataFrame({"product": ["x", "y", "z"], "stock": [5, 10, 20]})
    b = pd.DataFrame({"warehouse": ["n", "s", "e"], "stock": [5, 10, 20]})
    assert gather_dataframes([a, b], ["a.csv", "b.csv"])[0] == "linked_sheets"


def test_quantities_with_a_missing_marker_are_still_quantities():
    a = pd.DataFrame({"product": ["x", "y", "z"], "price": ["5", "10", "?"]})
    b = pd.DataFrame({"warehouse": ["n", "s", "e"], "price": ["5", "10", "?"]})
    assert gather_dataframes([a, b], ["a.csv", "b.csv"])[0] == "linked_sheets"


def test_numbers_are_only_an_identifier_if_the_column_is_named_like_one():
    a = pd.DataFrame({"page": ["x", "y", "z"], "visitors": [510, 520, 530]})
    b = pd.DataFrame({"city": ["n", "s", "e"], "visitors": [510, 520, 530]})
    mode, _, report = gather_dataframes([a, b], ["a.csv", "b.csv"])
    assert mode == "linked_sheets"
    assert "nothing in its name" in report["columns_considered"][0]["why_not"]
    a, b = (df.rename(columns={"visitors": "invoice"}) for df in (a, b))
    assert gather_dataframes([a, b], ["a.csv", "b.csv"])[0] == "joined"


def test_keys_match_whatever_their_case_spacing_or_number_type():
    a = pd.DataFrame({"code": ["alfki ", "BONAP"], "x": [1, 2]})
    b = pd.DataFrame({"code": ["ALFKI", "bonap"], "y": [3, 4]})
    result = gather_dataframes([a, b], ["a.csv", "b.csv"])[1]
    assert result[["x", "y"]].values.tolist() == [[1, 3], [2, 4]]

    whole = pd.DataFrame({"order_id": [7, 8, 9], "x": [1, 2, 3]})
    with_blank = pd.DataFrame({"order_id": [7.0, None, 9.0], "y": [4, 5, 6]})  # a blank turns the column into floats
    result, report = gather_dataframes([whole, with_blank], ["a.csv", "b.csv"])[1:]
    assert len(result) == 4
    assert report["rows_without_a_match_per_file"] == {"a.csv": 1, "b.csv": 1}


def test_missing_keys_are_not_matched_with_each_other():
    a = pd.DataFrame({"key": ["a", "b", "c", "d", None, None, None], "x": range(7)})
    b = pd.DataFrame({"key": ["a", "b", "c", "d", None, "N/A"], "y": range(6)})
    result, report = gather_dataframes([a, b], ["a.csv", "b.csv"])[1:]
    assert len(result) == report["final_row_count"] == 4 + 3 + 2


def test_three_files_keep_every_row_and_tell_same_named_columns_apart():
    files = [pd.DataFrame({"order_id": ids, "note": note}) for ids, note in (([10, 11], "a"), ([11, 12], "b"), ([12, 13], "c"))]
    files[1]["extra"] = 1
    result = gather_dataframes(files, ["one.csv", "two.csv", "three.csv"], join_on="order_id")[1]
    assert result["order_id"].tolist() == [10, 11, 12, 13]
    assert list(result.columns) == ["order_id", "note", "note_two", "extra", "note_three"]


def test_monthly_files_are_stacked():
    january = pd.DataFrame({"order_id": [10248, 10249, 10250, 10251], "region": list("NSNS"), "Total": [1, 2, 3, 4]})
    february = pd.DataFrame({"region": list("SNSN"), "order_id": [10251, 10252, 10253, 10254], "total": [5, 6, 7, 8]})
    mode, result, report = gather_dataframes([january, february], ["jan.csv", "feb.csv"])
    assert mode == "stacked"
    assert list(result.columns) == ["source_file", "order_id", "region", "Total"]
    assert result["source_file"].tolist() == ["jan"] * 4 + ["feb"] * 4
    assert result["Total"].tolist() == [1, 2, 3, 4, 5, 6, 7, 8]
    assert report["ids_in_more_than_one_file"] == {"column": "order_id", "count": 1}


def test_same_layout_with_one_row_per_date_is_still_joined():
    dates = ["2024-01-05", "2024-01-06", "2024-01-07"]
    sales, cost = (pd.DataFrame({"date": dates, "amount": amounts}) for amounts in ([1, 2, 3], [4, 5, 6]))
    mode, result, _ = gather_dataframes([sales, cost], ["sales.csv", "cost.csv"])
    assert mode == "joined"
    assert list(result.columns) == ["date", "amount", "amount_cost"]


def test_join_on_a_missing_column_lists_the_real_ones():
    with pytest.raises(ValueError, match="no column called 'nope' in customers.csv.*id, name"):
        gather_dataframes([CUSTOMERS, ORDERS], ["customers.csv", "orders.csv"], join_on="nope")


def test_short_labels_are_unique_and_valid_sheet_names():
    assert short_labels(["sales_cleaned_results/cleaned.xlsx", "cost_cleaned_results\\cleaned.xlsx"]) == ["sales", "cost"]
    assert short_labels(["north/data.csv", "south/data.csv"]) == ["north_data", "south_data"]
    assert short_labels(["a [final].csv"]) == ["a _final_"]
    long = short_labels([f"{'x' * 40}{i}.csv" for i in range(3)])
    assert len(set(long)) == 3 and max(map(len, long)) == 31


def test_a_few_repeated_ids_on_both_sides_are_reported():
    customers = pd.concat([CUSTOMERS.rename(columns={"id": "customer_id"}),
                           pd.DataFrame({"customer_id": [5], "name": ["C5 again"]})], ignore_index=True)
    mode, _, report = gather_dataframes([customers, ORDERS], ["customers.csv", "orders.csv"])
    assert mode == "joined"
    assert report["values_repeated_in_several_files"] == {"customers.csv": 1, "orders.csv": 20}


# ---------------------------------------------------------------- files linked through different columns


SHOP = {
    "customers.csv": pd.DataFrame({"id": [1, 2, 3], "name": ["Ann", "Bob", "Cid"], "country": ["DE", "FR", "DE"]}),
    "products.csv": pd.DataFrame({"id": [1, 2], "name": ["Pen", "Cup"]}),
    "countries.csv": pd.DataFrame({"country": ["DE", "FR"], "capital": ["Berlin", "Paris"]}),
    "orders.csv": pd.DataFrame(
        {"id": range(1, 8), "customer_id": [1, 2, 1, 2, 1, 9, None], "product_id": [2, 2, 1, 1, 2, 1, 2]}),
    "payments.csv": pd.DataFrame({"payment": range(500, 507), "customer_id": [1, 1, 2, 2, 3, 3, 1]}),
}


def gather_shop(*names, **options):
    return gather_dataframes([SHOP[n] for n in names], list(names), **options)


@pytest.mark.parametrize("names", [
    ("orders.csv", "customers.csv", "products.csv", "countries.csv"),
    ("countries.csv", "products.csv", "customers.csv", "orders.csv"),
])
def test_orders_are_joined_with_everything_they_refer_to(names):
    mode, result, report = gather_shop(*names)
    assert mode == "joined"
    assert report["joined_starting_from"] == "orders.csv"
    steps = {s["file"]: (s["joined_to"], s["columns"]) for s in report["join_steps"]}
    assert steps == {
        "customers.csv": ("orders.csv", {"orders.csv": "customer_id", "customers.csv": "id"}),
        "products.csv": ("orders.csv", {"orders.csv": "product_id", "products.csv": "id"}),
        "countries.csv": ("customers.csv", {"customers.csv": "country", "countries.csv": "country"}),
    }
    by_order = result.dropna(subset="id").set_index("id")
    assert by_order["name_customers"].tolist()[:5] == ["Ann", "Bob", "Ann", "Bob", "Ann"]
    assert by_order["name_products"].tolist() == ["Cup", "Cup", "Pen", "Pen", "Cup", "Pen", "Cup"]
    assert by_order["capital"].tolist()[:5] == ["Berlin", "Paris", "Berlin", "Paris", "Berlin"]
    # Nothing is dropped: Cid never ordered anything, and orders 6 and 7 have no known customer.
    assert len(result) == report["final_row_count"] == 8
    assert result["name_customers"].iloc[-1] == "Cid" and result["customer_id"].iloc[-1] == 3
    unmatched = next(s for s in report["join_steps"] if s["file"] == "customers.csv")["rows_without_a_match"]
    assert unmatched == {"orders.csv": 2, "customers.csv": 1}


def test_two_lists_about_the_same_customers_are_not_multiplied():
    mode, sheets, report = gather_shop("customers.csv", "orders.csv", "payments.csv")
    assert mode == "joined"
    # Ann has 3 orders and 3 payments. In one table that would be 9 rows, with every amount counted 3 times.
    assert {name: len(rows) for name, rows in sheets.items()} == {"gathered": 8, "payments": 7}
    kept, = report["files_kept_separate"]
    assert kept["file"] == "payments.csv" and "several rows for the same customer_id" in kept["why"]


def test_an_unrelated_file_gets_its_own_sheet():
    weather = pd.DataFrame({"day": ["Mon", "Tue"], "rain": [1, 0]})
    mode, sheets, report = gather_dataframes(
        [weather, SHOP["orders.csv"], SHOP["customers.csv"]], ["weather.csv", "orders.csv", "customers.csv"])
    assert mode == "joined" and list(sheets) == ["gathered", "weather"]
    assert report["files_kept_separate"] == [{"file": "weather.csv", "why": "Nothing connects it to the other files."}]


def test_monthly_files_are_stacked_before_they_are_joined():
    orders = SHOP["orders.csv"]
    mode, result, report = gather_dataframes(
        [orders.iloc[:4], SHOP["customers.csv"], orders.iloc[4:]], ["orders_jan.csv", "customers.csv", "orders_feb.csv"])
    assert mode == "joined"
    assert report["stacked_first"] == [{"files": ["orders_jan.csv", "orders_feb.csv"], "row_count": 7}]
    # Two tables are left, linked by one column.
    assert report["join_columns_per_file"] == {"orders_jan.csv + orders_feb.csv": "customer_id", "customers.csv": "id"}
    assert result["source_file"].tolist()[:7] == ["orders_jan"] * 4 + ["orders_feb"] * 3
    assert result["name"].tolist()[:5] == ["Ann", "Bob", "Ann", "Bob", "Ann"]


def test_monthly_files_are_also_stacked_when_the_column_is_named():
    orders = SHOP["orders.csv"]
    parts = [orders.iloc[:4], orders.iloc[4:].assign(customer_id=[1, 1, 2]), SHOP["customers.csv"].rename(columns={"id": "customer_id"})]
    result, report = gather_dataframes(parts, ["jan.csv", "feb.csv", "customers.csv"], join_on="customer_id")[1:]
    assert report["stacked_first"][0]["files"] == ["jan.csv", "feb.csv"]
    assert len(result) == 8  # 7 orders, and Cid who has none


def test_links_can_be_named_when_the_columns_are_called_something_else():
    orders = SHOP["orders.csv"].rename(columns={"product_id": "article"})
    tables, names = [orders, SHOP["customers.csv"], SHOP["products.csv"]], ["orders.csv", "customers.csv", "products.csv"]
    assert gather_dataframes(tables, names)[2]["files_kept_separate"][0]["file"] == "products.csv"
    report = gather_dataframes(tables, names, join_on=["article=id"])[2]
    assert {s["file"] for s in report["join_steps"]} == {"customers.csv", "products.csv"}
    with pytest.raises(ValueError, match="No two files can be connected by 'nope'.*orders.csv: id, customer_id, article"):
        gather_dataframes(tables, names, join_on=["nope"])


# ---------------------------------------------------------------- several columns together


DAYS = pd.date_range("2024-01-01", periods=6).strftime("%Y-%m-%d")
SOLD = pd.DataFrame([(d, s, i) for i, d in enumerate(DAYS) for s in ("Rome", "Oslo")], columns=["date", "store", "sold"])


def test_date_and_store_together_connect_two_files():
    cost = SOLD.rename(columns={"sold": "cost", "store": "Store"})[["Store", "cost", "date"]].iloc[::-1]
    mode, result, report = gather_dataframes([SOLD, cost.iloc[:11]], ["sold.csv", "cost.csv"])
    assert mode == "joined"
    assert report["join_column"] == "date + store"
    assert report["rows_without_a_match_per_file"] == {"sold.csv": 1, "cost.csv": 0}
    assert list(result.columns) == ["date", "store", "sold", "cost"]
    assert result["cost"].tolist()[1:] == result["sold"].tolist()[1:] and pd.isna(result["cost"][0])


def test_a_date_that_is_unique_by_accident_is_not_enough():
    # The costs only cover Rome, so their dates are unique. Oslo must not get Rome's costs.
    rome = SOLD[SOLD["store"] == "Rome"].rename(columns={"sold": "cost"})
    result, report = gather_dataframes([SOLD, rome], ["sold.csv", "cost.csv"])[1:]
    assert report["join_column"] == "date + store"
    assert result[result["store"] == "Oslo"]["cost"].isna().all()


def test_line_numbers_count_together_with_the_order_but_never_alone():
    items = pd.DataFrame({"order_id": [70, 70, 71, 71], "line_no": [1, 2, 1, 2], "item": list("abcd")})
    shipped = items.rename(columns={"item": "box"}).iloc[::-1]
    report = gather_dataframes([items, shipped], ["items.csv", "shipped.csv"])[2]
    assert report["join_column"] == "order_id + line_no"

    # Two lists numbered 1, 2, 3 don't become related because everyone in them is from Germany.
    a = pd.DataFrame({"id": range(1, 9), "country": "DE", "x": 1})
    b = pd.DataFrame({"id": range(1, 9), "country": "DE", "y": 1})
    assert gather_dataframes([a, b], ["a.csv", "b.csv"])[0] == "linked_sheets"


def test_several_columns_can_be_named():
    renamed = SOLD.rename(columns={"date": "day", "sold": "cost"})
    for request in ("date=day,store", ["date=day", "store"]):
        result, report = gather_dataframes([SOLD, renamed], ["a.csv", "b.csv"], join_on=request)[1:]
        assert len(result) == 12
        assert report["join_columns_per_file"] == {"a.csv": "date + store", "b.csv": "day + store"}


def test_sheets_go_by_their_own_name():
    assert short_labels(["year.xlsx::Jan", "year.xlsx::Feb"]) == ["Jan", "Feb"]
    assert short_labels(["2023.xlsx::Jan", "2024.xlsx::Jan"]) == ["2023_Jan", "2024_Jan"]
