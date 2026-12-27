import os

# What counts as a data file, and how one sheet of a workbook is written. This part doesn't need
# pandas, so the app can list a folder at once instead of waiting for pandas to load.

DATA_EXTENSIONS = {".csv", ".xlsx", ".xls", ".json"}
EXCEL_EXTENSIONS = (".xlsx", ".xls")
SETTINGS_FILES = {
    "package.json", "package-lock.json", "tsconfig.json", "jsconfig.json", "composer.json", "manifest.json",
}


def split_sheet(path):
    """"sales.xlsx::February" means the sheet February of sales.xlsx. Returns (file, sheet),
    with None for the sheet if there is none in the path. Excel doesn't allow ":" in names."""
    file, mark, sheet = path.rpartition("::")
    return (file, sheet) if mark and not os.path.exists(path) else (path, None)


def is_data_file(name):
    """Hidden files, the "~$" lock files Excel leaves while a workbook is open, and well-known
    settings files such as package.json are not data."""
    if name.startswith((".", "~$")) or name.lower() in SETTINGS_FILES:
        return False
    return os.path.splitext(name)[1].lower() in DATA_EXTENSIONS


def discover_data_files(directory):
    """Returns a sorted list of data-file names (CSV/Excel/JSON) directly inside `directory`.
    Not recursive. Used when "/pandex gather" is run with no filenames, to auto-combine every
    data file sitting in the current project, and by the app."""
    with os.scandir(directory) as entries:
        return sorted(entry.name for entry in entries if is_data_file(entry.name) and entry.is_file())
