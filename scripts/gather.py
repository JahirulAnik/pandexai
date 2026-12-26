import json
import os

from clean import CommandLine, open_table, results_folder, run_command, write_workbook
from gatherer import display_names, gather_dataframes
from loaders import EXCEL_EXTENSIONS, sheets_with_data, split_sheet

DATA_EXTENSIONS = {".csv", ".xlsx", ".xls", ".json"}
SETTINGS_FILES = {
    "package.json", "package-lock.json", "tsconfig.json", "jsconfig.json", "composer.json", "manifest.json",
}

def discover_data_files(directory):
    """Returns a sorted list of data-file names (CSV/Excel/JSON) directly
    inside `directory`. Not recursive, and skips hidden files/folders, the
    "~$" lock files Excel leaves while a workbook is open, and well-known
    settings files such as package.json - used when "/pandex gather" is run
    with no filenames, to auto-combine every data file sitting in the current
    project."""
    found = []
    for entry in os.scandir(directory):
        if not entry.is_file():
            continue
        if entry.name.startswith((".", "~$")) or entry.name.lower() in SETTINGS_FILES:
            continue
        if os.path.splitext(entry.name)[1].lower() in DATA_EXTENSIONS:
            found.append(entry.name)
    return sorted(found)

def expand_sheets(paths, cwd):
    """Replaces "book.xlsx::*" by every sheet of the workbook that has data. A single
    workbook on its own means all of its sheets too."""
    expanded = []
    for path in paths:
        file, sheet = split_sheet(path)
        is_only_workbook = len(paths) == 1 and sheet is None and file.lower().endswith(EXCEL_EXTENSIONS)
        if sheet == "*" or is_only_workbook:
            expanded += [f"{file}::{name}" for name in sheets_with_data(os.path.join(cwd, file))]
        else:
            expanded.append(path)
    return expanded

def resolve_input_paths(argv, cwd):
    """Given sys.argv[1:] and the current working directory, returns the
    list of files gather should combine, or raises ValueError with a
    message meant to be shown to the user as-is.

    - 2+ filenames given: use them, same as always.
    - Exactly 1 filename given: combine the sheets if it's a workbook with
      several, else it's an error, gather needs at least 2.
    - No filenames given: auto-discover every data file in the project
      folder and combine those instead.
    """
    if len(argv) >= 1:
        paths = expand_sheets(argv, cwd)
        if len(paths) < 2:
            raise ValueError(
                "gather needs at least 2 files to combine, or a workbook with "
                "at least 2 sheets. Either list the files (python gather.py "
                "file1.csv file2.csv), or run it with no filenames to "
                "auto-combine every data file in this folder."
            )
        return paths

    discovered = discover_data_files(cwd)
    if len(discovered) == 1:
        discovered = expand_sheets(discovered, cwd)
    if len(discovered) < 2:
        raise ValueError(
            f"No filenames were given, so gather looked for data files in "
            f"this folder and found {len(discovered)}. It needs at least "
            f"2 to combine. Add more data files here, or list files "
            f"explicitly: python gather.py file1.csv file2.csv"
        )
    return discovered

def write_last_gathered_state(gathered_file_path, cwd, source_files=None):
    """Records the most recent successful gather output (and the files it was
    made from) so that commands run with no filename can automatically pick up
    where gather left off. Best-effort: if this can't be written for any
    reason, gather still succeeds, it just won't be chainable."""
    if not gathered_file_path:
        return
    try:
        state_dir = os.path.join(cwd, ".pandex")
        os.makedirs(state_dir, exist_ok=True)
        state = {"last_gathered": gathered_file_path}
        if source_files:
            state["source_files"] = source_files
        with open(os.path.join(state_dir, "state.json"), "w", encoding="utf-8") as f:
            json.dump(state, f)
    except OSError:
        pass

def gather_files(paths, join_on=()):
    dataframes = []
    filenames = display_names(paths)
    file_notes = {}
    for path, filename in zip(paths, filenames):
        df, _dup_cols, notes = open_table(path)
        dataframes.append(df)
        if notes:
            file_notes[filename] = notes

    _mode, result, report = gather_dataframes(dataframes, filenames, join_on)
    if file_notes:
        report["file_notes"] = file_notes

    # Next to the first input file, not in the current working directory.
    output_folder = results_folder(split_sheet(paths[0])[0], "gathered")
    output_path = os.path.join(output_folder, "gathered.xlsx")
    write_workbook(output_path, result if isinstance(result, dict) else {"gathered": result})

    report["file"] = ", ".join(paths)
    report["output_folder"] = output_folder
    report["gathered_file"] = output_path
    return report

def main(argv):
    parser = CommandLine(
        "gather.py", "<file1> <file2> [file3 ...] [--on <column> | --on <column1>=<column2> | --on <column>,<column>]"
    )
    parser.add_argument("--on", action="append", default=[])
    args = parser.parse_args(argv)

    paths = resolve_input_paths(args.files, os.getcwd())
    report = gather_files(paths, args.on)
    if not args.files:
        report["auto_discovered_files"] = paths
    write_last_gathered_state(report["gathered_file"], os.getcwd(), paths)
    return report

if __name__ == "__main__":
    run_command(main)
