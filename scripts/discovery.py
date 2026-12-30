import os
import re

# What counts as a data file, and how one sheet of a workbook is written. This part doesn't need
# pandas, so the app can list a folder at once instead of waiting for pandas to load.

# What a folder is searched for when nobody names a file.
USUAL_EXTENSIONS = {".csv", ".tsv", ".xlsx", ".xlsm", ".xls", ".xlsb", ".ods", ".json", ".jsonl", ".parquet"}
# These can be data too, but in many folders they are something else.
DATA_EXTENSIONS = USUAL_EXTENSIONS | {".tab", ".ndjson", ".xml", ".db", ".sqlite", ".sqlite3", ".dta", ".sas7bdat"}
EXCEL_EXTENSIONS = (".xlsx", ".xlsm", ".xls", ".xlsb")
DATABASE_EXTENSIONS = (".db", ".sqlite", ".sqlite3")
# Files that can hold several tables. Each one is called a sheet, whatever the program calls it.
BOOK_EXTENSIONS = (*EXCEL_EXTENSIONS, ".ods", *DATABASE_EXTENSIONS)
SETTINGS_FILES = {
    "package.json", "package-lock.json", "tsconfig.json", "jsconfig.json", "composer.json", "manifest.json",
}


def split_sheet(path):
    """"sales.xlsx::February" means the sheet February of sales.xlsx. Returns (file, sheet),
    with None for the sheet if there is none in the path. Excel doesn't allow ":" in names."""
    file, mark, sheet = path.rpartition("::")
    return (file, sheet) if mark and not os.path.exists(path) else (path, None)


def is_data_file(name, extensions=DATA_EXTENSIONS):
    """Hidden files, the "~$" lock files Excel leaves while a workbook is open, and well-known
    settings files such as package.json are not data."""
    if name.startswith((".", "~$")) or name.lower() in SETTINGS_FILES:
        return False
    return os.path.splitext(name)[1].lower() in extensions


# Results that are data again, and can be used as the next input. Each one is an Excel file, or a CSV
# file if it has more rows than Excel can hold.
REUSABLE = ("cleaned", "gathered", "prepared")


def discover_results(directory):
    """The cleaned, combined and prepared versions in a folder, and the ones made from those. Returns
    [(path, name of the file it began with, steps)]. The path is written with "/" on every system."""
    found = []

    def search(parent, steps):
        with os.scandir(os.path.join(directory, parent)) as entries:
            folders = sorted(entry.name for entry in entries if entry.is_dir() and entry.name.endswith("_results"))
        for folder in folders:
            place = f"{parent}/{folder}" if parent else folder
            for step in REUSABLE:
                result = next((n for n in (f"{step}.xlsx", f"{step}.csv") if os.path.isfile(os.path.join(directory, place, n))), None)
                if result and folder.endswith(f"_{step}_results"):
                    name = re.sub(rf"_({'|'.join(REUSABLE)})_results$", "", place.split("/")[0])
                    found.append((f"{place}/{result}", name, [*steps, step]))
                    if len(steps) < 3:
                        search(place, [*steps, step])

    search("", [])
    return found


def discover_data_files(directory, extensions=USUAL_EXTENSIONS):
    """Returns a sorted list of the data files directly inside `directory`. Not recursive. Used when
    "/pandex gather" is run with no filenames, to auto-combine every data file sitting in the
    current project, and by the app, which shows the less usual kinds too."""
    with os.scandir(directory) as entries:
        return sorted(entry.name for entry in entries if is_data_file(entry.name, extensions) and entry.is_file())
