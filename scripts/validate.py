import os

from clean import CommandLine, open_table, resolve_input_path, results_folder, run_command, write_workbook
from cleaner import insert_first, typed_view
from loaders import source_row_numbers
from validator import UnknownColumn, parse_rule, suggest_rules, validate_dataframe

RULES_FILE = "pandex-rules.txt"


def read_rules_file(path):
    """One rule per line. Blank lines and lines starting with # are ignored."""
    with open(path, encoding="utf-8-sig") as f:
        return [line.strip() for line in f if line.strip() and not line.strip().startswith("#")]


def validate_file(path, rules=None, rules_path=None):
    """Checks a file against the given rules, or the ones in rules_path, or (with neither)
    the automatic checks. A rules file can cover several datasets, so its rules about
    columns this file doesn't have are reported as not checked instead of refused."""
    df, _duplicate_column_names, notes = open_table(path)
    if len(df) == 0:
        return {
            "file": path,
            "warning": "This file has columns but zero data rows - there is nothing to validate yet.",
            **notes,
        }

    typed = typed_view(df)
    if rules:
        source, texts = "command", rules
    elif rules_path:
        source, texts = rules_path, read_rules_file(rules_path)
        if not texts:
            raise ValueError(f"'{rules_path}' has no rules in it. Write one rule per line, like: amount >= 0")
    else:
        source, texts = "automatic", suggest_rules(typed)

    parsed, not_checked = [], []
    for text in texts:
        try:
            parsed.append(parse_rule(text, typed.columns))
        except UnknownColumn:
            if source == "command":
                raise
            not_checked.append({"rule": text, "status": "not checked", "why": "This file has no such column."})

    row_numbers = source_row_numbers(path, len(df))
    results, broken = validate_dataframe(typed, parsed, row_numbers)
    results += not_checked

    count = {status: sum(r["status"] == status for r in results) for status in ("passed", "failed", "not checked")}
    has_failed = broken.map(bool)
    report = {
        "file": path,
        "row_count": len(df),
        "rules_source": source,
        "rules_passed": count["passed"],
        "rules_failed": count["failed"],
        "rules_not_checked": count["not checked"],
        "rows_with_a_failure": int(has_failed.sum()),
        "results": sorted(results, key=lambda r: ("failed", "not checked", "passed").index(r["status"])),
        **notes,
    }

    if has_failed.any():
        failed_rows = df[has_failed].copy()
        insert_first(failed_rows, "reason", ["Breaks: " + " | ".join(texts) for texts in broken[has_failed]])
        insert_first(failed_rows, "row", [n for n, failed in zip(row_numbers, has_failed) if failed])
        report["output_folder"] = results_folder(path, "validated")
        report["failed_rows_file"] = os.path.join(report["output_folder"], "failed_rows.xlsx")
        write_workbook(report["failed_rows_file"], {"failed rows": failed_rows})
    return report


def main(argv):
    parser = CommandLine("validate.py", "<path-to-file> [--rule <rule>] [--rules <rules file>]")
    parser.add_argument("--rule", action="append")
    parser.add_argument("--rules")
    args = parser.parse_args(argv)

    path = resolve_input_path(args.files, os.getcwd(), script_name="validate.py")
    rules_path = args.rules or (RULES_FILE if os.path.exists(RULES_FILE) else None)
    report = validate_file(path, args.rule, rules_path)
    if not args.files:
        report["used_last_gathered_file"] = path
    return report


if __name__ == "__main__":
    run_command(main)
