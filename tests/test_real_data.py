"""End-to-end tests on real, publicly available datasets in real_data/.

Every expected number here is either a documented property of the dataset
(e.g. Titanic has 891 passengers and 177 missing ages) or is recomputed from the
raw file with plain pandas inside the test, so the assertions do not depend on
the code under test. See real_data/README.md for sources and licences.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pandas as pd
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
REAL_DATA = REPO_ROOT / "real_data"


@pytest.fixture
def real(tmp_path):
    """Scratch copy of real_data/ so scripts can write *_results folders freely."""
    dest = tmp_path / "real_data"
    shutil.copytree(REAL_DATA, dest, ignore=shutil.ignore_patterns("*_results", "README.md"))
    return dest


def run(python_exe, script, *args, cwd):
    proc = subprocess.run([python_exe, str(script), *args], cwd=cwd, capture_output=True, text=True)
    try:
        return proc.returncode, json.loads(proc.stdout)
    except json.JSONDecodeError:
        pytest.fail(f"script did not print JSON.\nstdout={proc.stdout!r}\nstderr={proc.stderr!r}")


def question_mark_cells(df):
    return df.astype(str).apply(lambda s: s.str.strip() == "?")


# ---------------------------------------------------------------- Titanic (Kaggle / datasciencedojo)


def test_titanic_missing_values_are_filled_with_median_and_unknown(python_exe, scripts_dir, real):
    raw = pd.read_csv(real / "titanic.csv")
    code, r = run(python_exe, scripts_dir / "clean.py", "titanic.csv", cwd=real)
    assert code == 0, r

    assert r["original_row_count"] == 891
    assert r["final_row_count"] == 891  # no exact duplicates in the Titanic data
    assert r["duplicate_rows_removed"] == 0
    assert r["conflicting_duplicate_rows"] == 0  # PassengerId is unique
    assert r["columns_cleaned"]["Age"]["missing_values_filled"] == 177
    assert r["columns_cleaned"]["Cabin"]["missing_values_filled"] == 687
    assert r["columns_cleaned"]["Embarked"]["missing_values_filled"] == 2
    assert r["columns_cleaned"]["Sex"]["categories_standardized"] == 891
    assert r["rows_with_missing_values"] == int(raw.isna().any(axis=1).sum())

    cleaned = pd.read_excel(real / r["cleaned_file"])
    assert not cleaned.isna().any().any()
    assert cleaned.loc[raw["Age"].isna(), "Age"].unique().tolist() == [raw["Age"].median()]
    assert (cleaned.loc[raw["Cabin"].isna(), "Cabin"] == "Unknown").all()
    assert cleaned["Sex"].value_counts().to_dict() == {"Male": 577, "Female": 314}
    # Numeric columns must survive untouched.
    assert cleaned["Fare"].tolist() == raw["Fare"].tolist()
    # Original file is never modified.
    assert (real / "titanic.csv").read_bytes() == (REAL_DATA / "titanic.csv").read_bytes()


# ---------------------------------------------------------------- UCI Adult (census income)


def test_uci_adult_question_marks_and_padding(python_exe, scripts_dir, real):
    raw = pd.read_csv(real / "uci_adult_sample.csv")
    q = question_mark_cells(raw)
    code, r = run(python_exe, scripts_dir / "clean.py", "uci_adult_sample.csv", cwd=real)
    assert code == 0, r

    # Every " ?" cell becomes a real null, then gets filled.
    blank_like = sum(c.get("blank_like_converted_to_null", 0) for c in r["columns_cleaned"].values())
    assert blank_like == int(q.sum().sum()) == 244
    assert r["rows_with_missing_values"] == int(q.any(axis=1).sum()) == 133
    for col in ("workclass", "occupation", "native_country"):
        assert r["columns_cleaned"][col]["missing_values_filled"] == int(q[col].sum())

    # UCI pads every text cell with a leading space; all of them must be trimmed.
    text_cols = [c for c in raw.columns if raw[c].dtype == object]
    for col in text_cols:
        trimmed = r["columns_cleaned"][col]["whitespace_trimmed"]
        assert trimmed == int((raw[col].str.strip() != raw[col]).sum() - q[col].sum())

    # This slice of the data contains exactly one real duplicate row.
    assert r["duplicate_rows_removed"] == int(raw.duplicated().sum()) == 1
    assert r["final_row_count"] == 1499
    assert (real / r["duplicates_file"]).exists()

    cleaned = pd.read_excel(real / r["cleaned_file"])
    assert not cleaned.isna().any().any()
    assert not (cleaned["workclass"] == "?").any()
    assert (cleaned["education"] == cleaned["education"].str.strip()).all()
    assert cleaned["age"].sum() == raw.drop_duplicates()["age"].sum()


# ---------------------------------------------------------------- UCI Automobile (imports-85)


def test_uci_automobile_numeric_columns_recover_from_question_marks(python_exe, scripts_dir, real):
    raw = pd.read_csv(real / "uci_automobile.csv")
    code, r = run(python_exe, scripts_dir / "clean.py", "uci_automobile.csv", cwd=real)
    assert code == 0, r

    # Regression: "width" used to be treated as an ID column ("id" substring)
    # and produced 190 bogus "conflicting duplicate" rows.
    assert r["conflicting_duplicate_rows"] == 0
    assert "conflicts_file" not in r
    assert r["final_row_count"] == 205

    numeric_with_gaps = ["normalized_losses", "bore", "stroke", "horsepower", "peak_rpm", "price"]
    cleaned = pd.read_excel(real / r["cleaned_file"])
    for col in numeric_with_gaps:
        missing = int((raw[col] == "?").sum())
        assert r["columns_cleaned"][col]["blank_like_converted_to_null"] == missing
        assert r["columns_cleaned"][col]["converted_to_numeric"] == 205 - missing
        assert pd.api.types.is_numeric_dtype(cleaned[col]), col
        median = pd.to_numeric(raw[col], errors="coerce").median()
        assert cleaned.loc[raw[col] == "?", col].unique().tolist() == [median], col
    # A text column with "?" gets "Unknown", not a number.
    assert r["columns_cleaned"]["num_of_doors"]["missing_values_filled"] == 2
    assert (cleaned.loc[raw["num_of_doors"] == "?", "num_of_doors"] == "Unknown").all()
    assert not (cleaned.astype(str) == "?").any().any()


# ---------------------------------------------------------------- OpenFlights airlines


def test_openflights_backslash_n_is_a_null_marker(python_exe, scripts_dir, real):
    raw = pd.read_csv(real / "openflights_airlines.csv")
    code, r = run(python_exe, scripts_dir / "clean.py", "openflights_airlines.csv", cwd=real)
    assert code == 0, r

    assert r["original_row_count"] == 1500
    assert r["columns_cleaned"]["alias"]["blank_like_converted_to_null"] == int((raw["alias"] == r"\N").sum()) == 1496
    assert r["columns_cleaned"]["active"]["categories_standardized"] == 1500  # Y/N -> Yes/No
    assert r["conflicting_duplicate_rows"] == 0  # airline_id is unique

    cleaned = pd.read_excel(real / r["cleaned_file"])
    assert set(cleaned["active"].unique()) == {"Yes", "No"}
    assert not (cleaned.astype(str) == r"\N").any().any()
    assert cleaned["airline_id"].tolist() == raw["airline_id"].tolist()


# ---------------------------------------------------------------- Northwind (malformed CSV export)


def test_northwind_customers_malformed_lines_are_skipped_and_reported(python_exe, scripts_dir, real):
    code, r = run(python_exe, scripts_dir / "clean.py", "northwind_customers.csv", cwd=real)
    assert code == 0, r

    # 24 of the 91 customer lines have an unquoted comma in the company name.
    assert r["malformed_rows_skipped"] == 24
    assert r["malformed_row_numbers"][:3] == [8, 9, 10]
    assert r["original_row_count"] == 67
    # SQL "NULL" strings are treated as missing.
    assert r["columns_cleaned"]["region"]["missing_values_filled"] == 45
    assert r["conflicting_duplicate_rows"] == 0


def test_gather_northwind_joins_customers_to_orders(python_exe, scripts_dir, real):
    code, r = run(python_exe, scripts_dir / "gather.py", "northwind_customers.csv", "northwind_orders.csv", cwd=real)
    assert code == 0, r

    assert r["mode"] == "joined"
    assert r["join_column"] == "customerID"
    assert r["join_column_overlap_score"] == 1.0
    assert r["row_counts_per_file"] == {"northwind_customers.csv": 67, "northwind_orders.csv": 654}
    assert r["final_row_count"] == 654  # every order belongs to a loaded customer
    assert r["file_notes"]["northwind_orders.csv"]["malformed_rows_skipped"] == 176
    # Output goes next to the first input file, not into the working directory.
    assert r["output_folder"] == "northwind_customers_gathered_results"
    assert (real / r["gathered_file"]).exists()

    gathered = pd.read_excel(real / r["gathered_file"])
    assert len(gathered) == 654
    assert {"customerID", "companyName", "orderID", "orderDate"} <= set(gathered.columns)
    assert gathered["orderID"].is_unique


def test_gather_northwind_when_the_join_column_has_another_name(python_exe, scripts_dir, real):
    orders = (real / "northwind_orders.csv").read_text(encoding="utf-8")
    (real / "northwind_orders.csv").write_text(orders.replace("customerID", "cust_id", 1), encoding="utf-8")
    code, r = run(python_exe, scripts_dir / "gather.py", "northwind_customers.csv", "northwind_orders.csv", cwd=real)
    assert code == 0, r
    assert r["join_columns_per_file"] == {"northwind_customers.csv": "customerID", "northwind_orders.csv": "cust_id"}
    assert r["final_row_count"] == 654
    assert r["rows_without_a_match_per_file"] == {"northwind_customers.csv": 0, "northwind_orders.csv": 0}


def test_gather_northwind_orders_with_customers_and_employees(python_exe, scripts_dir, real):
    # The nine employees of the Northwind sample database.
    employees = pd.DataFrame({"employeeID": range(1, 10), "lastName": [
        "Davolio", "Fuller", "Leverling", "Peacock", "Buchanan", "Suyama", "King", "Callahan", "Dodsworth"]})
    employees.to_csv(real / "employees.csv", index=False)
    names = ["employees.csv", "northwind_customers.csv", "northwind_orders.csv"]
    code, r = run(python_exe, scripts_dir / "gather.py", *names, cwd=real)
    assert code == 0, r
    assert r["mode"] == "joined" and r["joined_starting_from"] == "northwind_orders.csv"
    assert {s["file"] for s in r["join_steps"]} == {"employees.csv", "northwind_customers.csv"}

    customers, orders = (pd.read_csv(real / name, engine="python", on_bad_lines="skip") for name in names[1:])
    expected = orders.merge(customers, on="customerID").merge(employees, on="employeeID").set_index("orderID")
    gathered = pd.read_excel(real / r["gathered_file"]).set_index("orderID")
    assert len(gathered) == r["final_row_count"] == len(orders) == 654
    for column in ("companyName", "lastName", "freight"):
        assert gathered[column].to_dict() == expected[column].to_dict(), column


def test_gather_by_month_and_country_together(python_exe, scripts_dir, real):
    orders = pd.read_csv(real / "northwind_orders.csv", engine="python", on_bad_lines="skip")
    orders["month"] = orders["orderDate"].str[:8] + "01"
    per_month = orders.groupby(["month", "shipCountry"])["freight"].agg(["size", "sum"]).reset_index()
    per_month[["month", "shipCountry", "size"]].to_csv(real / "orders_per_month.csv", index=False)
    shuffled = per_month[["shipCountry", "month", "sum"]].sample(frac=1, random_state=0)
    shuffled.to_csv(real / "freight_per_month.csv", index=False)
    code, r = run(python_exe, scripts_dir / "gather.py", "orders_per_month.csv", "freight_per_month.csv", cwd=real)
    assert code == 0, r
    assert r["join_column"] == "month + shipCountry" and r["join_column_overlap_score"] == 1.0
    pd.testing.assert_frame_equal(pd.read_excel(real / r["gathered_file"]), per_month)


def test_gather_all_sheets_of_one_workbook(python_exe, scripts_dir, real):
    with pd.ExcelWriter(real / "northwind.xlsx") as writer:
        for name in ("customers", "orders"):
            table = pd.read_csv(real / f"northwind_{name}.csv", engine="python", on_bad_lines="skip")
            table.to_excel(writer, sheet_name=name, index=False)
    code, r = run(python_exe, scripts_dir / "gather.py", "northwind.xlsx", cwd=real)
    assert code == 0, r
    assert (r["mode"], r["join_column"], r["final_row_count"]) == ("joined", "customerID", 654)
    assert r["output_folder"] == "northwind_gathered_results"
    code, r = run(python_exe, scripts_dir / "profile.py", "northwind.xlsx::orders", cwd=real)
    assert code == 0 and r["row_count"] == 654


def test_clean_after_gather_finds_no_false_conflicts(python_exe, scripts_dir, real):
    # Regression: customerID repeats on every order of the same customer, which used to
    # flag 653 of the 654 gathered orders as conflicting duplicates.
    run(python_exe, scripts_dir / "gather.py", "northwind_customers.csv", "northwind_orders.csv", cwd=real)
    code, r = run(python_exe, scripts_dir / "clean.py", cwd=real)
    assert code == 0, r
    assert r["original_row_count"] == 654
    assert r["conflicting_duplicate_rows"] == 0


def test_gather_unrelated_files_are_kept_as_separate_sheets(python_exe, scripts_dir, real):
    code, r = run(python_exe, scripts_dir / "gather.py", "titanic.csv", "uci_automobile.csv", cwd=real)
    assert code == 0, r
    assert r["mode"] == "linked_sheets"
    sheets = pd.read_excel(real / r["gathered_file"], sheet_name=None)
    assert set(sheets) == {"titanic", "uci_automobile"}
    assert len(sheets["titanic"]) == 891 and len(sheets["uci_automobile"]) == 205


def test_gather_writes_next_to_first_input_when_run_from_elsewhere(python_exe, scripts_dir, real, tmp_path):
    code, r = run(
        python_exe, scripts_dir / "gather.py", str(real / "northwind_customers.csv"), str(real / "northwind_orders.csv"),
        cwd=tmp_path,
    )
    assert code == 0, r
    assert Path(r["gathered_file"]).parent.parent == real
    assert not (tmp_path / "northwind_customers_gathered_results").exists()


# ---------------------------------------------------------------- the same data, written the European way


def test_a_european_csv_cleans_to_the_same_result(python_exe, scripts_dir, real):
    raw = pd.read_csv(real / "uci_automobile.csv", na_values="?")
    raw.to_csv(real / "european.csv", index=False, sep=";", decimal=",", na_rep="?")
    code, european = run(python_exe, scripts_dir / "clean.py", "european.csv", cwd=real)
    assert code == 0, european
    assert "separator_note" in european
    _, original = run(python_exe, scripts_dir / "clean.py", "uci_automobile.csv", cwd=real)
    pd.testing.assert_frame_equal(
        pd.read_excel(real / european["cleaned_file"]), pd.read_excel(real / original["cleaned_file"]), check_dtype=False
    )


def test_day_first_dates_clean_to_the_same_days(python_exe, scripts_dir, real):
    raw = pd.read_csv(real / "northwind_orders.csv", engine="python", on_bad_lines="skip")
    days = pd.to_datetime(raw["orderDate"])
    pd.DataFrame({"orderID": raw["orderID"], "day": days.dt.strftime("%d/%m/%Y")}).to_csv(real / "days.csv", index=False)
    code, r = run(python_exe, scripts_dir / "clean.py", "days.csv", cwd=real)
    assert code == 0, r
    cleaned = pd.read_excel(real / r["cleaned_file"])
    assert cleaned["day"].tolist() == days.dt.strftime("%Y-%m-%d").tolist()


# ---------------------------------------------------------------- validate


def test_validate_titanic_against_given_rules(python_exe, scripts_dir, real):
    raw = pd.read_csv(real / "titanic.csv")
    code, r = run(python_exe, scripts_dir / "validate.py", "titanic.csv", "--rule", "Fare > 0", "--rule", "Embarked in S, C",
                  "--rule", "PassengerId is unique", cwd=real)
    assert code == 0, r
    results = {result["rule"]: result for result in r["results"]}
    free = raw["Fare"] == 0
    assert results["Fare > 0"]["rows_failed"] == int(free.sum()) == 15
    assert results["Fare > 0"]["failed_row_numbers"] == [i + 2 for i in raw.index[free]]
    # The 2 passengers without a port aren't counted: a blank is not a wrong value.
    assert results["Embarked in S, C"]["rows_failed"] == int((raw["Embarked"] == "Q").sum()) == 77
    assert results["PassengerId is unique"]["status"] == "passed"
    failed = pd.read_excel(real / r["failed_rows_file"])
    assert len(failed) == r["rows_with_a_failure"] == int((free | (raw["Embarked"] == "Q")).sum())


@pytest.mark.parametrize(
    "name", ["titanic", "uci_adult_sample", "uci_automobile", "openflights_airlines", "northwind_orders"])
def test_automatic_checks_raise_no_false_alarms(python_exe, scripts_dir, real, name):
    code, r = run(python_exe, scripts_dir / "validate.py", f"{name}.csv", cwd=real)
    assert code == 0, r
    assert r["rules_source"] == "automatic" and r["rules_passed"] > 0
    assert r["rules_failed"] == 0, r["results"]


def test_failed_row_numbers_point_at_the_right_line_of_a_malformed_file(python_exe, scripts_dir, real):
    code, r = run(python_exe, scripts_dir / "validate.py", "northwind_customers.csv", "--rule", "region is required", cwd=real)
    assert code == 0, r
    assert r["results"][0]["rows_failed"] == 45
    lines = (real / "northwind_customers.csv").read_text(encoding="utf-8").splitlines()
    failed = pd.read_excel(real / r["failed_rows_file"])
    assert len(failed) == 45
    for row in failed.itertuples():
        assert lines[row.row - 1].startswith(row.customerID + ",")


# ---------------------------------------------------------------- compare


def test_compare_finds_exactly_what_clean_reported(python_exe, scripts_dir, real):
    _, cleaned = run(python_exe, scripts_dir / "clean.py", "titanic.csv", cwd=real)
    code, r = run(python_exe, scripts_dir / "compare.py", "titanic.csv", cleaned["cleaned_file"], cwd=real)
    assert code == 0, r
    assert r["matched_rows_by"] == ["PassengerId"]
    assert r["rows_added"] == r["rows_removed"] == 0
    reported = cleaned["columns_cleaned"]
    assert r["changed_cells_by_column"] == {
        "Sex": reported["Sex"]["categories_standardized"],
        **{column: reported[column]["missing_values_filled"] for column in ("Cabin", "Age", "Embarked")},
    }


def test_compare_without_an_id_matches_whole_rows(python_exe, scripts_dir, real):
    raw = pd.read_csv(real / "uci_automobile.csv")
    _, cleaned = run(python_exe, scripts_dir / "clean.py", "uci_automobile.csv", cwd=real)
    code, r = run(python_exe, scripts_dir / "compare.py", "uci_automobile.csv", cleaned["cleaned_file"], cwd=real)
    assert code == 0, r
    # Only the rows with a "?" were changed: 159 of the 205 cars are complete.
    assert r["matched_rows_by"] is None
    assert r["rows_identical"] == int((~question_mark_cells(raw).any(axis=1)).sum()) == 159


def test_compare_months_of_northwind_orders(python_exe, scripts_dir, real):
    raw = pd.read_csv(real / "northwind_orders.csv", engine="python", on_bad_lines="skip")
    by_month = raw.groupby(pd.to_datetime(raw["orderDate"]).dt.to_period("M"))
    code, r = run(python_exe, scripts_dir / "compare.py", "northwind_orders.csv", cwd=real)
    assert code == 0, r
    # The data stops on 6 May 1998, so May isn't compared with a full month.
    assert r["incomplete_periods_left_out"] == ["1998-05"]
    assert r["before"] == {"period": "1998-03", "row_count": int(by_month.size()["1998-03"])}
    assert r["after"] == {"period": "1998-04", "row_count": int(by_month.size()["1998-04"])}
    freight = next(n for n in r["numbers"] if n["column"] == "freight")
    assert freight["total"]["before"] == pytest.approx(by_month["freight"].sum()["1998-03"])
    assert freight["total"]["after"] == pytest.approx(by_month["freight"].sum()["1998-04"])
    assert freight["average"]["after"] == pytest.approx(by_month["freight"].mean()["1998-04"], abs=1e-4)
    countries = next(g for g in r["groups"] if g["group_by"] == "shipCountry")
    assert next(m for m in countries["movers"] if m["metric"] == "row count")["biggest_increase"]["group"] == "USA"


# ---------------------------------------------------------------- anomalies


def test_anomalies_finds_orders_whose_customer_is_missing(python_exe, scripts_dir, real):
    lines = (real / "northwind_customers.csv").read_text(encoding="utf-8").splitlines(keepends=True)
    (real / "customers.csv").write_text("".join(lines[:40]), encoding="utf-8")
    known = pd.read_csv(real / "customers.csv", engine="python", on_bad_lines="skip")["customerID"]
    orders = pd.read_csv(real / "northwind_orders.csv", engine="python", on_bad_lines="skip")
    lost = ~orders["customerID"].isin(known)

    code, r = run(python_exe, scripts_dir / "anomalies.py", "customers.csv", "northwind_orders.csv", cwd=real)
    assert code == 0, r
    relationship, = r["relationships"]
    assert relationship["from"]["file"] == "northwind_orders.csv"
    assert relationship["rows_without_a_match"] == int(lost.sum()) > 0
    flagged = pd.read_excel(real / r["anomalies_file"], sheet_name="northwind_orders")
    assert set(orders["orderID"][lost]) <= set(flagged["orderID"])


def test_anomalies_after_gather_checks_the_original_files(python_exe, scripts_dir, real):
    run(python_exe, scripts_dir / "gather.py", "northwind_customers.csv", "northwind_orders.csv", cwd=real)
    code, r = run(python_exe, scripts_dir / "anomalies.py", cwd=real)
    assert code == 0, r
    assert [f["row_count"] for f in r["files"]] == [67, 654]
    assert r["relationships"][0]["rows_without_a_match"] == 0
    timeline = r["per_file"]["northwind_orders.csv"]["timeline"]
    assert timeline["period"] == "month" and timeline["missing_periods"]["count"] == 0
