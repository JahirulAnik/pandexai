import os
from itertools import combinations

from anomaly_finder import check_relationship, check_timeline, find_extreme_values
from clean import (
    CommandLine,
    open_table,
    read_gather_state,
    resolve_input_path,
    results_folder,
    run_command,
    write_workbook,
)
from cleaner import insert_first, typed_view
from comparer import PERIODS
from discovery import split_sheet
from gatherer import display_names, same_layout, short_labels
from loaders import source_row_numbers


def find_anomalies(paths, unit=None):
    """Looks for what doesn't fit: references between files that lead nowhere, values far
    from the rest, and sudden jumps or gaps over time."""
    names = display_names(paths)
    raw, tables, row_numbers, file_notes = [], [], [], {}
    for path, name in zip(paths, names):
        df, _duplicate_column_names, notes = open_table(path)
        raw.append(df)
        tables.append(typed_view(df))
        row_numbers.append(source_row_numbers(path, len(df)))
        if notes:
            file_notes[name] = notes

    flagged = {name: [] for name in names}
    report = {"files": [{"file": path, "row_count": len(df)} for path, df in zip(paths, raw)]}
    if len(paths) > 1:
        report["relationships"], report["files_without_a_link"] = [], []
        for a, b in combinations(range(len(paths)), 2):
            pair = [tables[a], tables[b]]
            relationship, reasons = (None, {}) if same_layout(pair) or not all(map(len, pair)) else check_relationship(
                pair, [names[a], names[b]], [row_numbers[a], row_numbers[b]]
            )
            if relationship is None:
                report["files_without_a_link"].append([names[a], names[b]])
                continue
            report["relationships"].append(relationship)
            for name, found in reasons.items():
                flagged[name] += found

    report["per_file"] = {}
    for name, df, rows in zip(names, tables, row_numbers):
        if len(df) == 0:
            report["per_file"][name] = {"warning": "This file has columns but zero data rows."}
            continue
        extreme, reasons = find_extreme_values(df, rows)
        flagged[name] += reasons
        report["per_file"][name] = {"extreme_values": extreme, "timeline": check_timeline(df, unit)}
    if file_notes:
        report["file_notes"] = file_notes

    sheets = {}
    for name, label, df, rows in zip(names, short_labels(names), raw, row_numbers):
        why = {}
        for index, reason in flagged[name]:
            why.setdefault(index, []).append(reason)
        if why:
            found = df.loc[sorted(why)].copy()
            insert_first(found, "reason", [" | ".join(why[i]) for i in sorted(why)])
            insert_first(found, "row", [rows[i] for i in sorted(why)])
            sheets[label] = found
    report["rows_flagged"] = sum(map(len, sheets.values()))
    if sheets:
        report["output_folder"] = results_folder(paths[0], "anomalies")
        report["anomalies_file"] = os.path.join(report["output_folder"], "anomalies.xlsx")
        write_workbook(report["anomalies_file"], sheets)
    return report


def pick_files(files, cwd):
    """The files given, or else the ones gather last combined - the original files rather
    than the joined result, since the joined one no longer shows what didn't match."""
    if files:
        return files
    sources = [os.path.normpath(os.path.join(cwd, f)) for f in read_gather_state(cwd).get("source_files", [])]
    if sources and all(os.path.exists(split_sheet(f)[0]) for f in sources):
        return sources
    return [resolve_input_path([], cwd, script_name="anomalies.py")]


def main(argv):
    parser = CommandLine("anomalies.py", f"[<file1> <file2> ...] [--period {'|'.join(PERIODS)}]")
    parser.add_argument("--period", choices=PERIODS)
    args = parser.parse_args(argv)
    paths = pick_files(args.files, os.getcwd())
    report = find_anomalies(paths, args.period)
    if not args.files:
        report["used_last_gathered_files"] = paths
    return report


if __name__ == "__main__":
    run_command(main)
