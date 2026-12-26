import os

import pandas as pd
from clean import (
    MAX_EXCEL_ROWS,
    CommandLine,
    open_table,
    resolve_input_path,
    results_folder,
    run_command,
    write_workbook,
)
from cleaner import typed_view
from comparer import (
    PERIODS,
    align_columns,
    changed_types,
    comparable_cells,
    compare_groups,
    compare_numbers,
    diff_rows,
    diff_whole_rows,
    find_combined_key,
    find_key,
    key_values,
    pick_date_column,
    pick_periods,
    rows_in,
)
from gatherer import columns_named, display_names


def _side(label, name, df):
    return {label: name, "row_count": len(df)}


def compare_files(before_path, after_path, key=None):
    """What changed between two versions of a file. If they turn out to be different data
    in the same layout (January and February), only the totals are compared."""
    tables = [open_table(path) for path in (before_path, after_path)]
    names = display_names([before_path, after_path])
    (before, _dup, _notes), (after, _dup, _notes) = tables
    report = {
        "mode": "files",
        "before": _side("file", before_path, before),
        "after": _side("file", after_path, after),
        "row_count_change": len(after) - len(before),
    }
    file_notes = {name: notes for name, (_df, _dup, notes) in zip(names, tables) if notes}
    if file_notes:
        report["file_notes"] = file_notes

    empty = [name for name, df in zip(names, (before, after)) if len(df) == 0]
    if empty:
        return {**report, "warning": f"{' and '.join(empty)} has columns but zero data rows - there is nothing to compare."}

    after, shared, removed, added = align_columns(before, after)
    if not shared:
        raise ValueError(f"{names[0]} and {names[1]} have no columns in common, so they can't be compared.")
    typed_before, typed_after = typed_view(before), typed_view(after)
    report["columns_added"] = list(map(str, added))
    report["columns_removed"] = list(map(str, removed))
    report["columns_type_changed"] = changed_types(typed_before, typed_after, shared)

    cells = comparable_cells(before, after, shared)
    if key:
        key_columns = columns_named([before[shared]], ["both files"], key)[0]
    else:
        found = find_key(typed_before, typed_after, shared, cells)
        key_columns = [found] if found is not None else find_combined_key(typed_before[shared], typed_after[shared], names)

    if key_columns:
        report["matched_rows_by"] = list(map(str, key_columns))
        keys = [key_values(df, key_columns, name) for df, name in zip((before, after), names)]
        repeated = {name: int(k.str.contains("\x1f#", regex=False, na=False).sum()) for name, k in zip(names, keys)}
        if any(repeated.values()):
            report["rows_repeating_an_id"] = repeated
        details, sheets = diff_rows(before, after, cells, keys, key_columns, shared)
    else:
        report["matched_rows_by"] = None
        details, sheets = diff_whole_rows(before, after, cells)
        if details["rows_identical"] == 0:
            sheets = {}
    report.update(details)
    report["numbers"] = compare_numbers(typed_before, typed_after, shared)
    if not key_columns:
        report["groups"] = compare_groups(typed_before, typed_after, shared)

    sheets = {name: rows for name, rows in sheets.items() if len(rows)}
    if sheets:
        too_long = [name for name, rows in sheets.items() if len(rows) > MAX_EXCEL_ROWS]
        if too_long:
            report["file_cut_short"] = f"Excel holds {MAX_EXCEL_ROWS:,} rows per sheet, so '{too_long[0]}' stops there."
        report["output_folder"] = results_folder(after_path, "compared")
        report["comparison_file"] = os.path.join(report["output_folder"], "comparison.xlsx")
        write_workbook(report["comparison_file"], {name: rows.head(MAX_EXCEL_ROWS) for name, rows in sheets.items()})
    return report


def compare_periods(path, date_column=None, unit=None, between=None):
    """How one file's newest complete period (month, year, ...) differs from the one before."""
    df, _duplicate_column_names, notes = open_table(path)
    if len(df) == 0:
        return {"file": path, "warning": "This file has columns but zero data rows - there is nothing to compare.", **notes}

    typed = typed_view(df)
    column, dates = pick_date_column(typed, date_column)
    report = {"mode": "periods", "file": path, "date_column": str(column)}
    if between:
        try:
            before, after = (pd.Period(text) for text in between)
        except ValueError:
            raise ValueError("Write the two periods like 2024 2025, 2024Q1 2025Q1, 2024-03 2024-04 or 2024-03-01 2024-03-02.")
    else:
        before, after, report["period"], incomplete = pick_periods(dates, unit)
        if incomplete:
            used = [p for p in incomplete if p in (str(before), str(after))]
            report["incomplete_periods_compared" if used else "incomplete_periods_left_out"] = used or incomplete

    sides = [rows_in(typed, dates, period) for period in (before, after)]
    for period, rows in zip((before, after), sides):
        if len(rows) == 0:
            raise ValueError(f"There are no rows in {period}. The dates run from {dates.min():%Y-%m-%d} to {dates.max():%Y-%m-%d}.")
    report["before"] = _side("period", str(before), sides[0])
    report["after"] = _side("period", str(after), sides[1])
    report["row_count_change"] = len(sides[1]) - len(sides[0])
    undated = int(dates.isna().sum())
    if undated:
        report["rows_without_a_date"] = undated

    shared = [c for c in typed.columns if c != column]
    report["numbers"] = compare_numbers(*sides, shared)
    report["groups"] = compare_groups(*sides, shared)
    report.update(notes)
    return report


def main(argv):
    parser = CommandLine(
        "compare.py",
        "<old file> <new file> [--key <column>], or <file> [--date <column>] "
        f"[--period {'|'.join(PERIODS)}] [--between <period> <period>]",
    )
    parser.add_argument("--key")
    parser.add_argument("--date")
    parser.add_argument("--period", choices=PERIODS)
    parser.add_argument("--between", nargs=2)
    args = parser.parse_args(argv)

    if len(args.files) == 2:
        return compare_files(*args.files, args.key)
    if len(args.files) > 2:
        parser.error("compare works on two files, or on the periods inside one file")
    path = resolve_input_path(args.files, os.getcwd(), script_name="compare.py")
    report = compare_periods(path, args.date, args.period, args.between)
    if not args.files:
        report["used_last_gathered_file"] = path
    return report


if __name__ == "__main__":
    run_command(main)
