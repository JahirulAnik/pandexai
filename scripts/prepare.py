import os

from clean import CommandLine, open_table, resolve_input_path, results_folder, run_command, write_result
from cleaner import exact_view
from preparer import STEP_HELP, do_steps

# Changes a table step by step: renames, splits, joins and calculates columns, keeps or removes rows,
# turns columns into rows and back. The steps are kept next to the result and can be done again.


def open_exactly(path):
    return exact_view(open_table(path)[0])[0]


def read_steps(path):
    """One step per line. Lines that begin with # are notes."""
    with open(path, encoding="utf-8-sig") as f:
        return [line.strip() for line in f if line.strip() and not line.strip().startswith("#")]


def prepare_file(path, steps):
    df, _duplicate_names, notes = open_table(path)
    table, odd = exact_view(df)
    before = {"row_count_before": len(table), "column_count_before": len(table.columns)}
    table, done = do_steps(table, steps, open_exactly)
    if len(table.columns) == 0 or len(table) == 0:
        raise ValueError("After these steps nothing is left of the table. " + (f"The last row disappeared in step {next(i for i, s in enumerate(done, start=1) if s['row_count'] == 0)}." if len(table) == 0 and done else ""))
    folder = results_folder(path, "prepared")
    prepared = write_result(folder, "prepared", table)
    with open(os.path.join(folder, "steps.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join([f"# What was done with {os.path.basename(path)}. Do it again with: prepare.py <file> --steps steps.txt", *steps, ""]))
    if prepared.endswith(".csv"):
        notes["too_long_for_excel"] = True
    if odd:
        notes["not_all_dates"] = {str(c): n for c, n in odd.items()}
    return {
        "file": path, "output_folder": folder, "prepared_file": prepared, **before, "row_count": len(table), "column_count": len(table.columns),
        "columns": [str(c) for c in table.columns], "steps": done, **notes,
    }


def main(argv):
    parser = CommandLine("prepare.py", '<path-to-file> --step "<step>" [--step "<step>" ...] | --steps <file with one step per line>')
    parser.add_argument("--step", action="append", default=[])
    parser.add_argument("--steps")
    args = parser.parse_args(argv)
    steps = (read_steps(args.steps) if args.steps else []) + args.step
    if not steps:
        parser.error(f"at least one step is needed. {STEP_HELP}")
    path = resolve_input_path(args.files, os.getcwd(), script_name="prepare.py")
    report = prepare_file(path, steps)
    if not args.files:
        report["used_last_gathered_file"] = path
    return report


if __name__ == "__main__":
    run_command(main)
