import json
import math
import os
import re
import sys

import pandas as pd
from cleaner import clean_dataframe, parse_fill_rules
from command import CommandLine
from discovery import split_sheet
from extras import MissingExtra
from loaders import load_dataframe

# Besides cleaning, this file holds what every other command shares: opening a
# file, writing a workbook, finding the last gathered file, and printing the report.

MAX_EXCEL_ROWS = 1_048_575


def results_folder(path, kind):
    """<name>_<kind>_results next to the input file, created if it isn't there yet. A chosen
    sheet is part of the name, so that the results of two sheets don't overwrite each other."""
    file, sheet = split_sheet(path)
    name = os.path.splitext(file)[0]
    if sheet:
        name += "_" + re.sub(r'[<>"|]', "_", sheet).strip(" .")
    folder = f"{name}_{kind}_results"
    os.makedirs(folder, exist_ok=True)
    return folder


def _excel_ready(series):
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

    if pd.api.types.is_datetime64_any_dtype(series):
        known = series.dropna()
        # Days without a time are written as days. Excel would show 2025-01-31 00:00:00 otherwise.
        return series.dt.date.astype(object).where(series.notna(), None) if (known == known.dt.normalize()).all() else series
    if pd.api.types.is_numeric_dtype(series):
        return series
    return series.map(lambda v: ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v)


def write_workbook(path, sheets):
    """Writes {sheet name: dataframe} to an .xlsx file, with AutoFilter dropdowns and
    auto-sized columns on every sheet."""
    from openpyxl.utils import get_column_letter

    longest = max(map(len, sheets.values()))
    if longest > MAX_EXCEL_ROWS:
        raise ValueError(
            f"The result has {longest:,} rows, more than the {MAX_EXCEL_ROWS:,} an Excel sheet can hold. "
            "Split the file into smaller ones first."
        )
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for name, df in sheets.items():
            df.apply(_excel_ready).to_excel(writer, sheet_name=name, index=False)
            worksheet = writer.sheets[name]
            worksheet.auto_filter.ref = f"A1:{get_column_letter(max(len(df.columns), 1))}{len(df) + 1}"
            for number, col in enumerate(df.columns, start=1):
                sample = [str(col), *(str(v) for v in df[col].head(199) if pd.notna(v))]
                worksheet.column_dimensions[get_column_letter(number)].width = min(max(map(len, sample)) + 2, 60)
                # Text like "=1+1" has to stay text instead of turning into a live formula.
                if any(isinstance(v, str) and v.startswith("=") for v in [col, *df[col]]):
                    for (cell,) in worksheet.iter_rows(min_col=number, max_col=number):
                        cell.data_type = "s" if cell.data_type == "f" else cell.data_type


def write_result(folder, name, result):
    """Saves a result that other commands can go on with, a table or {name of the sheet: table}. It is
    <name>.xlsx, or <name>.csv if it has more rows than Excel can hold. Only one of the two is ever there."""
    sheets = result if isinstance(result, dict) else {name: result}
    is_long = len(sheets) == 1 and max(map(len, sheets.values())) > MAX_EXCEL_ROWS
    path, other = (os.path.join(folder, f"{name}.{kind}") for kind in (("csv", "xlsx") if is_long else ("xlsx", "csv")))
    if is_long:
        next(iter(sheets.values())).to_csv(path, index=False, encoding="utf-8")
    else:
        write_workbook(path, sheets)
    if os.path.exists(other):
        os.remove(other)
    return path


def open_table(path):
    """load_dataframe, with any failure turned into one plain sentence about this file."""
    try:
        return load_dataframe(path)
    except Exception as e:
        raise ValueError(friendly_error_message(e, path)) from e


def clean_file(path, fill=(), day_first=False):
    df, duplicate_column_names, notes = open_table(path)

    if len(df) == 0:
        return {
            "file": path,
            "warning": "This file has columns but zero data rows - nothing to clean.",
            **notes,
        }

    fill_rules = parse_fill_rules(fill, df.columns)
    cleaned_df, report, duplicates_df, missing_df, empty_rows_df, conflicts_df = clean_dataframe(
        df, fill_rules, day_first
    )

    # The cleaned file, and all review files, are saved as .xlsx with AutoFilter
    # dropdowns on every column and auto-sized widths - so the user can filter/sort
    # by region, date, gender, status, etc. directly in Excel, regardless of what
    # format the original input file was. Only what is too long for Excel is a .csv.
    output_folder = results_folder(path, "cleaned")
    cleaned_path = write_result(output_folder, "cleaned", cleaned_df)
    report["file"] = path
    report["output_folder"] = output_folder
    report["cleaned_file"] = cleaned_path
    if cleaned_path.endswith(".csv"):
        report["too_long_for_excel"] = True

    review_files = {
        "duplicates": duplicates_df,
        "conflicts": conflicts_df,
        "missing_values": missing_df,
        "empty_rows": empty_rows_df,
    }
    for name, rows in review_files.items():
        if len(rows) > 0:
            report[f"{name}_file"] = write_result(output_folder, name, rows)

    if duplicate_column_names:
        report["duplicate_column_names_found"] = duplicate_column_names
    report.update(notes)

    return report


def friendly_error_message(e, path):
    path = getattr(e, "filename", None) or path
    if isinstance(e, FileNotFoundError):
        return f"Couldn't find a file at '{path}'. Check the file name and make sure it's in this folder."

    if isinstance(e, PermissionError):
        return f"Couldn't open '{path}' - it might be open in another program (like Excel). Close it and try again."

    if isinstance(e, pd.errors.EmptyDataError):
        return "This file has no columns or rows - there is no data to clean."

    if isinstance(e, pd.errors.ParserError):
        return f"'{path}' doesn't look like a valid, well-formed file. It may be corrupted or use an unusual format."

    if isinstance(e, UnicodeDecodeError):
        return f"Couldn't read the text in '{path}' - it may use an unusual character encoding."

    if isinstance(e, IsADirectoryError):
        return f"'{path}' is a folder, not a file. Point this at a specific file instead."

    if isinstance(e, json.JSONDecodeError):
        return f"'{path}' doesn't look like valid JSON. Check the file's formatting."

    message = str(e)
    lower_message = message.lower()
    if "zip file" in lower_message or "not a zip file" in lower_message or "file format cannot be determined" in lower_message or "engine manually" in lower_message:
        return f"'{path}' doesn't look like a valid Excel file. It may be corrupted or actually a different file type with a .xlsx extension."
    if not isinstance(e, (ValueError, OSError)):
        return (
            f"Something went wrong inside PandexAI, probably not because of your file ({type(e).__name__}: {message}). "
            "Please report it at https://github.com/jahirulanik/pandexai/issues"
        )
    return message

def read_gather_state(cwd):
    """Best-effort read of what gather last did (see write_last_gathered_state in
    gather.py). Returns {} if there's no record yet, or it can't be read for any
    reason."""
    state_path = os.path.join(cwd, ".pandex", "state.json")
    try:
        with open(state_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}

def read_last_gathered_state(cwd):
    return read_gather_state(cwd).get("last_gathered")

def resolve_input_path(argv, cwd, script_name="clean.py"):
    """Given sys.argv[1:] and the current working directory, returns the
    file the command should operate on, or raises ValueError with a message
    meant to be shown to the user as-is.

    - One filename given: use it.
    - No filename given: fall back to whatever gather last combined, so
      the command can pick up straight where "/pandex gather" left off.
    - Anything else (2+ filenames): these commands only ever work on one
      file at a time, so this is a usage error.

    `script_name` lets other commands (analyze.py) reuse this exact
    fallback behavior while keeping their own name in the error text.
    """
    if len(argv) == 1:
        return argv[0]

    if len(argv) > 1:
        raise ValueError(f"Usage: python {script_name} <path-to-file>")

    last_gathered = read_last_gathered_state(cwd)
    if not last_gathered:
        raise ValueError(
            "No filename was given, and there's no record of a previous "
            f"gather to fall back on. Run 'python {script_name} <path-to-file>', "
            "or run gather first."
        )

    candidate = last_gathered if os.path.isabs(last_gathered) else os.path.join(cwd, last_gathered)
    candidate = os.path.normpath(candidate)
    if not os.path.exists(candidate):
        raise ValueError(
            f"No filename was given, and the last gathered file "
            f"('{last_gathered}') no longer exists. Run "
            f"'python {script_name} <path-to-file>' instead."
        )
    return candidate

def json_safe(value):
    """Dates, numpy numbers and missing values in a form every JSON reader accepts."""
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if hasattr(value, "item"):
        value = value.item()
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    return None if pd.isna(value) else str(value).removesuffix(" 00:00:00")


def missing_package(e):
    """{"needs": ...} if an error goes back to a package that isn't there, so that the app can get it."""
    while e is not None:
        if isinstance(e, MissingExtra):
            return {"needs": e.module}
        e = e.__cause__
    return {}


def run_command(command):
    """Runs command(argv) and prints its report as one JSON object, or exits 1 with
    {"error": "plain English reason"}."""
    try:
        report = command(sys.argv[1:])
    except Exception as e:
        print(json.dumps({"error": friendly_error_message(e, "this file"), **missing_package(e)}))
        sys.exit(1)
    print(json.dumps(json_safe(report), indent=2))


def main(argv):
    parser = CommandLine("clean.py", "<path-to-file> [--fill <strategy> | --fill <column>=<strategy>] [--day-first]")
    parser.add_argument("--fill", action="append", default=[])
    parser.add_argument("--day-first", action="store_true")
    args = parser.parse_args(argv)

    path = resolve_input_path(args.files, os.getcwd())
    report = clean_file(path, args.fill, args.day_first)
    if not args.files:
        report["used_last_gathered_file"] = path
    return report


if __name__ == "__main__":
    run_command(main)
