"""Black-box tests of the JSON / exit-code contract that commands/*.md promise.

Dataset-level behaviour is tested on real public data in test_real_data.py. The
files in test_fixtures/ only cover failure paths that cannot be downloaded:
an empty file, a corrupted .xlsx, a latin-1 encoded export, and one hand-made
CSV (test_all_cases_v2.csv) that has a conflicting-ID row and a fully empty row
in the same file, which the public datasets do not.
"""
import importlib
import json
import subprocess

import pandas as pd
import pytest
from clean import friendly_error_message, run_command
from conftest import REAL_DATA_DIR


def not_json(constant):
    pytest.fail(f"{constant} is not valid JSON, and only Python would accept it")


def run(python_exe, script, *args, cwd):
    proc = subprocess.run([python_exe, str(script), *args], cwd=cwd, capture_output=True, text=True)
    try:
        payload = json.loads(proc.stdout, parse_constant=not_json)
    except json.JSONDecodeError:
        pytest.fail(f"script did not print JSON.\nstdout={proc.stdout!r}\nstderr={proc.stderr!r}")
    return proc.returncode, payload


def test_clean_report_contract_on_real_file(python_exe, scripts_dir, tmp_path):
    src = REAL_DATA_DIR / "titanic.csv"
    (tmp_path / "titanic.csv").write_bytes(src.read_bytes())
    code, report = run(python_exe, scripts_dir / "clean.py", "titanic.csv", cwd=tmp_path)
    assert code == 0, report
    for key in ("original_row_count", "final_row_count", "output_folder", "cleaned_file", "columns_cleaned",
                "duplicate_rows_removed", "conflicting_duplicate_rows", "rows_with_missing_values", "empty_rows_removed"):
        assert key in report
    out = tmp_path / report["cleaned_file"]
    assert out.suffix == ".xlsx" and out.exists()
    assert report["output_folder"] == "titanic_cleaned_results"
    # cleaned.xlsx has an AutoFilter spanning every column and row.
    from openpyxl import load_workbook

    ws = load_workbook(out).active
    assert ws.auto_filter.ref == f"A1:L{report['final_row_count'] + 1}"
    # Original file is untouched.
    assert (tmp_path / "titanic.csv").read_bytes() == src.read_bytes()


def test_clean_reports_conflicts_and_empty_rows(python_exe, scripts_dir, fixtures):
    code, r = run(python_exe, scripts_dir / "clean.py", "test_all_cases_v2.csv", cwd=fixtures)
    assert code == 0
    assert r["original_row_count"] == 6
    assert r["empty_rows_removed"] == 1
    assert r["conflicting_duplicate_rows"] == 2
    assert r["rows_with_missing_values"] == 3
    assert r["final_row_count"] == 5
    for key in ("conflicts_file", "missing_values_file", "empty_rows_file"):
        path = fixtures / r[key]
        assert path.exists()
        assert "reason" in pd.read_excel(path).columns


def test_clean_latin1_fallback_reports_encoding_note(python_exe, scripts_dir, fixtures):
    _, r = run(python_exe, scripts_dir / "clean.py", "mixed_encoding.csv", cwd=fixtures)
    assert "encoding_note" in r
    assert pd.read_excel(fixtures / r["cleaned_file"])["city"].tolist() == ["Zürich", "Café", "São Paulo"]


@pytest.mark.parametrize(
    "name, fragment",
    [
        ("empty_file.csv", "no columns or rows"),
        ("corrupted.xlsx", "valid Excel file"),
        ("does_not_exist.csv", "Couldn't find a file"),
    ],
)
def test_clean_friendly_errors(python_exe, scripts_dir, fixtures, name, fragment):
    code, r = run(python_exe, scripts_dir / "clean.py", name, cwd=fixtures)
    assert code == 1
    assert fragment in r["error"]


def test_clean_too_many_args_is_usage_error(python_exe, scripts_dir, fixtures):
    code, r = run(python_exe, scripts_dir / "clean.py", "a.csv", "b.csv", cwd=fixtures)
    assert code == 1 and "Usage" in r["error"]


def test_clean_no_filename_without_gathered_state_errors(python_exe, scripts_dir, fixtures):
    code, r = run(python_exe, scripts_dir / "clean.py", cwd=fixtures)
    assert code == 1
    assert "No filename was given" in r["error"]
    assert "gather" in r["error"]


def test_clean_no_filename_uses_last_gathered_file(python_exe, scripts_dir, tmp_path):
    # Northwind customers/orders share a real, high-cardinality customerID
    # join key - a sane real-world gather, unlike joining a file with itself.
    (tmp_path / "northwind_customers.csv").write_bytes((REAL_DATA_DIR / "northwind_customers.csv").read_bytes())
    (tmp_path / "northwind_orders.csv").write_bytes((REAL_DATA_DIR / "northwind_orders.csv").read_bytes())

    gather_code, gather_report = run(
        python_exe, scripts_dir / "gather.py", "northwind_customers.csv", "northwind_orders.csv", cwd=tmp_path
    )
    assert gather_code == 0, gather_report
    assert (tmp_path / ".pandex" / "state.json").exists()

    clean_code, clean_report = run(python_exe, scripts_dir / "clean.py", cwd=tmp_path)
    assert clean_code == 0, clean_report
    # resolve_input_path returns an absolute path (it has to, to open the file
    # regardless of cwd); the state file itself stores the relative path.
    expected = str(tmp_path / gather_report["gathered_file"])
    assert clean_report["used_last_gathered_file"] == expected
    assert clean_report["file"] == expected


def test_clean_no_filename_reports_missing_gathered_file(python_exe, scripts_dir, tmp_path):
    pandex_dir = tmp_path / ".pandex"
    pandex_dir.mkdir()
    (pandex_dir / "state.json").write_text('{"last_gathered": "does_not_exist_gathered_results/gathered.xlsx"}')

    code, r = run(python_exe, scripts_dir / "clean.py", cwd=tmp_path)
    assert code == 1
    assert "no longer exists" in r["error"]


def test_gather_requires_two_files(python_exe, scripts_dir, fixtures):
    code, r = run(python_exe, scripts_dir / "gather.py", "mixed_encoding.csv", cwd=fixtures)
    assert code == 1 and "at least 2 files" in r["error"]


def test_gather_no_filenames_autodiscovers_project_files(python_exe, scripts_dir, tmp_path):
    (tmp_path / "northwind_customers.csv").write_bytes((REAL_DATA_DIR / "northwind_customers.csv").read_bytes())
    (tmp_path / "northwind_orders.csv").write_bytes((REAL_DATA_DIR / "northwind_orders.csv").read_bytes())
    # A hidden file and a non-data file should be ignored by discovery.
    (tmp_path / ".hidden.csv").write_text("a,b\n1,2\n")
    (tmp_path / "notes.txt").write_text("not a data file")

    code, r = run(python_exe, scripts_dir / "gather.py", cwd=tmp_path)
    assert code == 0, r
    assert sorted(r["auto_discovered_files"]) == ["northwind_customers.csv", "northwind_orders.csv"]
    assert r["mode"] == "joined"


def test_gather_no_filenames_needs_at_least_two_discovered(python_exe, scripts_dir, tmp_path):
    (tmp_path / "only_one.csv").write_text("a,b\n1,2\n")
    code, r = run(python_exe, scripts_dir / "gather.py", cwd=tmp_path)
    assert code == 1
    assert "found 1" in r["error"]


def test_profile_reports_real_column_statistics(python_exe, scripts_dir, tmp_path):
    src = REAL_DATA_DIR / "titanic.csv"
    (tmp_path / "titanic.csv").write_bytes(src.read_bytes())
    code, r = run(python_exe, scripts_dir / "profile.py", "titanic.csv", cwd=tmp_path)
    assert code == 0
    raw = pd.read_csv(src)
    assert r["row_count"] == 891 and r["column_count"] == 12
    assert r["columns"]["Age"]["null_count"] == 177
    assert r["columns"]["Age"]["median"] == raw["Age"].median()
    assert r["columns"]["Fare"]["max"] == raw["Fare"].max()
    assert r["columns"]["Sex"]["unique_count"] == 2


def test_analyze_includes_every_profile_field_plus_its_own(python_exe, scripts_dir, tmp_path):
    src = REAL_DATA_DIR / "titanic.csv"
    (tmp_path / "titanic.csv").write_bytes(src.read_bytes())
    profile_code, profile_report = run(python_exe, scripts_dir / "profile.py", "titanic.csv", cwd=tmp_path)
    analyze_code, analyze_report = run(python_exe, scripts_dir / "analyze.py", "titanic.csv", cwd=tmp_path)
    assert profile_code == 0 and analyze_code == 0
    for key in profile_report:
        assert analyze_report[key] == profile_report[key]
    for key in ("correlations", "trends", "group_comparisons", "outliers"):
        assert key in analyze_report
    # Original file is untouched - analyze is read-only, no results folder.
    assert (tmp_path / "titanic.csv").read_bytes() == src.read_bytes()
    assert not (tmp_path / "titanic_analyzed_results").exists()


def test_analyze_correlations_on_real_data(python_exe, scripts_dir, tmp_path):
    src = REAL_DATA_DIR / "uci_automobile.csv"
    (tmp_path / "uci_automobile.csv").write_bytes(src.read_bytes())
    code, r = run(python_exe, scripts_dir / "analyze.py", "uci_automobile.csv", cwd=tmp_path)
    assert code == 0, r
    top = r["correlations"][0]
    # city_mpg and highway_mpg are, correctly, almost perfectly correlated in this dataset.
    assert {top["column_a"], top["column_b"]} == {"city_mpg", "highway_mpg"}
    assert top["correlation"] > 0.9
    assert top["strength"] == "strong positive"
    # Sorted strongest-first, and capped rather than dumping every pair on a
    # dataset with this many numeric columns.
    magnitudes = [abs(pair["correlation"]) for pair in r["correlations"]]
    assert magnitudes == sorted(magnitudes, reverse=True)
    assert len(r["correlations"]) <= 15


def test_analyze_trends_on_real_dated_data(python_exe, scripts_dir, tmp_path):
    src = REAL_DATA_DIR / "northwind_orders.csv"
    (tmp_path / "northwind_orders.csv").write_bytes(src.read_bytes())
    code, r = run(python_exe, scripts_dir / "analyze.py", "northwind_orders.csv", cwd=tmp_path)
    assert code == 0, r
    assert r["trends"] is not None
    assert r["trends"]["date_column"] == "orderDate"
    assert r["trends"]["period"] in ("month", "year")
    assert "freight" in r["trends"]["columns"]
    assert r["trends"]["columns"]["freight"]["direction"] in ("increasing", "decreasing", "flat")
    # freight has real outliers in this dataset (large one-off shipments).
    assert "freight" in r["outliers"]
    assert r["outliers"]["freight"]["outlier_count"] > 0
    # shipRegion/shipCountry are real categorical columns worth comparing by.
    group_by_columns = {c["group_by"] for c in r["group_comparisons"]}
    assert "shipCountry" in group_by_columns


def test_analyze_trends_is_null_without_a_date_column(python_exe, scripts_dir, tmp_path):
    src = REAL_DATA_DIR / "titanic.csv"
    (tmp_path / "titanic.csv").write_bytes(src.read_bytes())
    code, r = run(python_exe, scripts_dir / "analyze.py", "titanic.csv", cwd=tmp_path)
    assert code == 0, r
    assert r["trends"] is None


def test_analyze_too_many_args_is_usage_error(python_exe, scripts_dir, fixtures):
    code, r = run(python_exe, scripts_dir / "analyze.py", "a.csv", "b.csv", cwd=fixtures)
    assert code == 1
    assert "Usage: python analyze.py" in r["error"]


def test_analyze_no_filename_without_gathered_state_errors(python_exe, scripts_dir, fixtures):
    code, r = run(python_exe, scripts_dir / "analyze.py", cwd=fixtures)
    assert code == 1
    assert "No filename was given" in r["error"]
    assert "gather" in r["error"]


def test_analyze_no_filename_uses_last_gathered_file(python_exe, scripts_dir, tmp_path):
    (tmp_path / "northwind_customers.csv").write_bytes((REAL_DATA_DIR / "northwind_customers.csv").read_bytes())
    (tmp_path / "northwind_orders.csv").write_bytes((REAL_DATA_DIR / "northwind_orders.csv").read_bytes())

    gather_code, gather_report = run(
        python_exe, scripts_dir / "gather.py", "northwind_customers.csv", "northwind_orders.csv", cwd=tmp_path
    )
    assert gather_code == 0, gather_report

    analyze_code, analyze_report = run(python_exe, scripts_dir / "analyze.py", cwd=tmp_path)
    assert analyze_code == 0, analyze_report
    expected = str(tmp_path / gather_report["gathered_file"])
    assert analyze_report["used_last_gathered_file"] == expected
    assert analyze_report["file"] == expected


def test_analyze_friendly_errors(python_exe, scripts_dir, fixtures):
    code, r = run(python_exe, scripts_dir / "analyze.py", "does_not_exist.csv", cwd=fixtures)
    assert code == 1
    assert "Couldn't find a file" in r["error"]


def test_analyze_warns_on_zero_row_file_instead_of_crashing(python_exe, scripts_dir, tmp_path):
    (tmp_path / "headers_only.csv").write_text("a,b,c\n")
    code, r = run(python_exe, scripts_dir / "analyze.py", "headers_only.csv", cwd=tmp_path)
    assert code == 0
    assert "warning" in r
    assert r["correlations"] == [] and r["trends"] is None and r["group_comparisons"] == [] and r["outliers"] == {}


ONE_FILE_COMMANDS = ["clean", "profile", "analyze", "validate", "compare", "anomalies"]


@pytest.fixture
def run_here(monkeypatch, capsys):
    """Like run(), but inside this process: much faster, for checks repeated over every command."""

    def run_script(command, *args, cwd):
        monkeypatch.chdir(cwd)
        monkeypatch.setattr("sys.argv", [f"{command}.py", *args])
        code = 0
        try:
            run_command(importlib.import_module(command).main)
        except SystemExit as e:
            code = e.code
        return code, json.loads(capsys.readouterr().out, parse_constant=not_json)

    return run_script


@pytest.mark.parametrize("command", ONE_FILE_COMMANDS)
def test_every_command_without_a_filename_uses_the_last_gathered_file(run_here, tmp_path, command):
    pd.DataFrame({"day": ["2024-01-01", "2024-01-02", "2024-01-03"], "v": [1, 2, 3]}).to_excel(tmp_path / "g.xlsx", index=False)
    (tmp_path / ".pandex").mkdir()
    (tmp_path / ".pandex" / "state.json").write_text('{"last_gathered": "g.xlsx"}')
    code, r = run_here(command, cwd=tmp_path)
    assert code == 0, r
    assert "g.xlsx" in str(r.get("used_last_gathered_file") or r["used_last_gathered_files"])


@pytest.mark.parametrize("command", ONE_FILE_COMMANDS)
def test_every_command_explains_what_went_wrong_in_plain_english(run_here, fixtures, command):
    for args, message in (
        (["nope.csv"], "Couldn't find a file at 'nope.csv'"),
        (["corrupted.xlsx"], "'corrupted.xlsx' doesn't look like a valid Excel file"),
        (["mixed_encoding.csv", "--huh"], "Unrecognized arguments: --huh. Usage: python"),
    ):
        code, r = run_here(command, *args, cwd=fixtures)
        assert code == 1 and message in r["error"], (args, r)


def test_a_bug_in_the_tool_is_not_blamed_on_the_file():
    message = friendly_error_message(KeyError("x"), "sales.csv")
    assert "inside PandexAI" in message and "KeyError" in message


@pytest.mark.parametrize("command", ["profile", "analyze"])
def test_excel_dates_and_blanks_in_repeated_rows_are_valid_json(python_exe, scripts_dir, tmp_path, command):
    # Regression: the repeated rows are shown as examples, and their dates used to break the report.
    table = pd.DataFrame({"day": pd.to_datetime(["2024-01-05", "2024-01-05", None]), "v": [None, None, 3]})
    table.to_excel(tmp_path / "dates.xlsx", index=False)
    code, r = run(python_exe, scripts_dir / f"{command}.py", "dates.xlsx", cwd=tmp_path)
    assert code == 0, r
    assert r["duplicate_rows"]["example_rows"][0] == {"day": "2024-01-05", "v": None}


def test_analyze_includes_number_columns_that_contain_question_marks(python_exe, scripts_dir, tmp_path):
    raw = pd.read_csv(REAL_DATA_DIR / "uci_automobile.csv")
    raw.to_csv(tmp_path / "cars.csv", index=False)
    code, r = run(python_exe, scripts_dir / "analyze.py", "cars.csv", cwd=tmp_path)
    assert code == 0, r
    assert "price" in r["text_columns_read_as_numbers"]
    pair = next(c for c in r["correlations"] if {c["column_a"], c["column_b"]} == {"engine_size", "price"})
    price = pd.to_numeric(raw["price"], errors="coerce")
    assert pair["correlation"] == pytest.approx(price.corr(raw["engine_size"]), abs=1e-4)


def test_clean_fill_options(python_exe, scripts_dir, tmp_path):
    raw = pd.read_csv(REAL_DATA_DIR / "titanic.csv")
    raw.to_csv(tmp_path / "titanic.csv", index=False)
    code, r = run(python_exe, scripts_dir / "clean.py", "titanic.csv", "--fill", "age=mean", "--fill", "Cabin=leave", cwd=tmp_path)
    assert code == 0, r
    assert r["columns_cleaned"]["Age"]["filled_with"] == {"strategy": "mean", "value": raw["Age"].mean()}
    assert r["columns_cleaned"]["Cabin"] == {"missing_values_left_blank": 687}
    cleaned = pd.read_excel(tmp_path / r["cleaned_file"])
    assert cleaned["Cabin"].isna().sum() == 687 and cleaned["Age"].isna().sum() == 0


def test_gathering_two_cleaned_files_loses_neither(python_exe, scripts_dir, tmp_path):
    # Regression: both are called cleaned.xlsx, and one used to overwrite the other.
    for name, column in (("sales", "a"), ("cost", "b")):
        pd.DataFrame({column: [1, 2, 3]}).to_csv(tmp_path / f"{name}.csv", index=False)
        run(python_exe, scripts_dir / "clean.py", f"{name}.csv", cwd=tmp_path)
    code, r = run(python_exe, scripts_dir / "gather.py", "sales_cleaned_results/cleaned.xlsx",
                  "cost_cleaned_results/cleaned.xlsx", cwd=tmp_path)
    assert code == 0, r
    assert list(r["row_counts_per_file"].values()) == [3, 3]
    assert list(pd.read_excel(tmp_path / r["gathered_file"], sheet_name=None)) == ["sales", "cost"]


def test_text_that_looks_like_a_formula_stays_text(python_exe, scripts_dir, tmp_path):
    from openpyxl import load_workbook

    pd.DataFrame({"note": ["=1+1", "ok"], "v": [1, 2]}).to_csv(tmp_path / "notes.csv", index=False)
    _, r = run(python_exe, scripts_dir / "clean.py", "notes.csv", cwd=tmp_path)
    cell = load_workbook(tmp_path / r["cleaned_file"]).active["A2"]
    assert (cell.value, cell.data_type) == ("=1+1", "s")


def test_validate_uses_the_projects_rules_file(python_exe, scripts_dir, tmp_path):
    pd.DataFrame({"amount": [5, -3], "city": ["Rome", None]}).to_csv(tmp_path / "sales.csv", index=False)
    (tmp_path / "pandex-rules.txt").write_text("# my rules\n\namount >= 0\nother_column is unique\n")
    code, r = run(python_exe, scripts_dir / "validate.py", "sales.csv", cwd=tmp_path)
    assert code == 0, r
    assert r["rules_source"] == "pandex-rules.txt"
    assert (r["rules_passed"], r["rules_failed"], r["rules_not_checked"]) == (0, 1, 1)
    assert r["results"][0]["examples"] == [{"row": 3, "amount": -3}]
    failed = pd.read_excel(tmp_path / r["failed_rows_file"])
    assert failed["reason"].tolist() == ["Breaks: amount >= 0"] and failed["row"].tolist() == [3]

    # A mistyped column in a rule given directly is an error, not something to skip.
    code, r = run(python_exe, scripts_dir / "validate.py", "sales.csv", "--rule", "amuont >= 0", cwd=tmp_path)
    assert code == 1 and "amount, city" in r["error"]


def test_compare_takes_at_most_two_files(python_exe, scripts_dir, fixtures):
    code, r = run(python_exe, scripts_dir / "compare.py", "a.csv", "b.csv", "c.csv", cwd=fixtures)
    assert code == 1 and "two files" in r["error"] and "Usage" in r["error"]


def test_every_sheet_gets_its_own_results(run_here, tmp_path):
    with pd.ExcelWriter(tmp_path / "year.xlsx") as writer:
        for name in ("Jan", "Feb"):
            pd.DataFrame({"month": [name, name], "v": [1, None]}).to_excel(writer, sheet_name=name, index=False)
    folders = [run_here("clean", f"year.xlsx::{name}", cwd=tmp_path)[1]["output_folder"] for name in ("Jan", "Feb")]
    assert folders == ["year_Jan_cleaned_results", "year_Feb_cleaned_results"]
    assert pd.read_excel(tmp_path / folders[1] / "cleaned.xlsx")["month"].tolist() == ["Feb", "Feb"]


def test_a_result_that_is_too_long_for_excel_is_a_csv_file(tmp_path, monkeypatch):
    import clean
    import gather
    import prepare
    from discovery import discover_results

    monkeypatch.setattr(clean, "MAX_EXCEL_ROWS", 5)
    monkeypatch.chdir(tmp_path)
    days = pd.date_range("2025-01-01", periods=8).strftime("%Y-%m-%d")
    pd.DataFrame({"id": range(1, 9), "code": [f"{i:03d}" for i in range(8)], "day": days, "amount": [1.5, None, *range(6)]}).to_csv("a.csv", index=False)
    pd.DataFrame({"id": range(11, 14), "code": ["x", "y", "z"], "day": days[:3], "amount": [1, 2, 3]}).to_csv("b.csv", index=False)
    for made, key in ((clean.clean_file("a.csv"), "cleaned_file"), (gather.gather_files(["a.csv", "b.csv"]), "gathered_file"), (prepare.prepare_file("a.csv", ["sort by amount"]), "prepared_file")):
        assert made[key].endswith(f"{key[:-5]}.csv") and made["too_long_for_excel"] is True
        assert pd.read_csv(made[key], dtype=str)["code"].tolist()[0] in ("000", "001", "002")
    # What is short stays an Excel file, and the longer version of before is gone.
    assert clean.clean_file("b.csv")["cleaned_file"].endswith("cleaned.xlsx")
    pd.DataFrame({"id": [1, 2], "code": ["a", "b"], "day": days[:2], "amount": [1, 2]}).to_csv("a.csv", index=False)
    report = clean.clean_file("a.csv")
    assert report["cleaned_file"].endswith("cleaned.xlsx") and "too_long_for_excel" not in report
    assert discover_results(tmp_path) == [
        ("a_cleaned_results/cleaned.xlsx", "a", ["cleaned"]), ("a_gathered_results/gathered.csv", "a", ["gathered"]), ("a_prepared_results/prepared.csv", "a", ["prepared"]), ("b_cleaned_results/cleaned.xlsx", "b", ["cleaned"])]


def test_a_join_may_be_long_but_not_explode(monkeypatch):
    import gatherer

    monkeypatch.setattr(gatherer, "MAX_EXCEL_ROWS", 10)
    orders = pd.DataFrame({"order_id": range(100, 130), "customer_id": [f"C{i % 6}" for i in range(30)], "amount": range(30)})
    customers = pd.DataFrame({"customer_id": [f"C{i}" for i in range(6)], "city": list("abcdef")})
    assert len(gatherer.gather_dataframes([orders, customers], ["orders.csv", "customers.csv"], ["customer_id"])[1]) == 30
    with pytest.raises(ValueError, match="would give 180 rows"):
        gatherer.gather_dataframes([orders, pd.concat([customers] * 6)], ["orders.csv", "customers.csv"], ["customer_id"])
