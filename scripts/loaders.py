import csv
import io
import json
import os
import warnings

import pandas as pd

# Tried in this order, so a file that uses "," is never split on anything else.
SEPARATORS = {",": "commas", ";": "semicolons (;)", "\t": "tabs", "|": "vertical bars (|)"}

LEADING_ZERO_NUMBER = r"\s*0\d+\s*"
# 1,50 and 1.234,56 - how numbers are written in most of Europe.
DECIMAL_COMMA_NUMBER = r"-?(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d+)?"


EXCEL_EXTENSIONS = (".xlsx", ".xls")


def split_sheet(path):
    """"sales.xlsx::February" means the sheet February of sales.xlsx. Returns (file, sheet),
    with None for the sheet if there is none in the path. Excel doesn't allow ":" in names."""
    file, mark, sheet = path.rpartition("::")
    return (file, sheet) if mark and not os.path.exists(path) else (path, None)


def load_dataframe(path):
    """Reads a CSV, Excel, or JSON file into a pandas DataFrame. For a workbook this is its
    first sheet, or the one named in the path (see split_sheet).
    Returns (dataframe, list_of_duplicate_column_names, notes) where notes is a
    dict that may contain:
      encoding_note            - the file was not UTF-8 and was read as Windows text
      separator_note           - the CSV separates its columns with something other than ","
      malformed_rows_skipped   - number of CSV lines with too many fields
      malformed_row_numbers    - their 1-based line numbers (first 20)
      sheet_note               - the workbook has more sheets, only the first was read
      header_note              - the first row doesn't seem to hold the column names
    """
    path, sheet = split_sheet(path)
    ext = os.path.splitext(path)[1].lower()
    if sheet is not None and ext not in EXCEL_EXTENSIONS:
        raise ValueError(f"'{os.path.basename(path)}' isn't an Excel workbook, so it has no sheet '{sheet}'.")

    if ext == ".csv":
        return _load_csv(path)
    if ext in EXCEL_EXTENSIONS:
        df, notes = _load_excel(path, sheet)
        unnamed = sum(str(c).startswith("Unnamed: ") for c in df.columns)
        if unnamed > len(df.columns) / 2:
            notes["header_note"] = (
                f"{unnamed} of the {len(df.columns)} columns have no name in the first row. If there is a title "
                "above the table, the results are not usable: delete the rows above the column names and try again."
            )
    elif ext == ".json":
        df, notes = _load_json(path), {}
    else:
        raise ValueError(
            f"Unsupported file type '{ext}'. PandexAI currently supports .csv, .xlsx, and .json files."
        )

    if df.empty and len(df.columns) == 0:
        raise ValueError("This file has no columns or rows - there is no data to profile.")
    return df, _find_duplicates(df.columns), notes


def _load_csv(path):
    if os.path.getsize(path) == 0:
        raise ValueError("This file is empty (0 bytes) - there is no data to profile.")

    notes = {}
    encoding = _find_encoding(path)
    if encoding != "utf-8-sig":
        notes["encoding_note"] = (
            "This file is not standard UTF-8 text (common with CSVs exported from Excel). "
            f"It was read using {encoding} encoding instead. Some special characters may not "
            "display correctly."
        )
    separator = _find_separator(path, encoding)
    if separator != ",":
        notes["separator_note"] = f"This file separates its columns with {SEPARATORS[separator]} instead of commas."

    with open(path, encoding=encoding, newline="") as f:
        records = (record for record in csv.reader(f, delimiter=separator) if record)
        header = next(records, [])
        first_row = next(records, [])

    source = path
    options = {"encoding": encoding, "sep": separator}
    try:
        # pandas doesn't reject a first row that is too long: it shifts every column instead.
        if _has_extra_fields(first_row, len(header)):
            raise pd.errors.ParserError(f"Expected {len(header)} fields")
        df = _read_csv(source, **options)
    except pd.errors.EmptyDataError:
        raise ValueError("This file has no columns or rows - there is no data to profile.")
    except pd.errors.ParserError as e:
        if "Expected" not in str(e):
            raise
        source, bad_rows = _drop_malformed_rows(path, encoding, separator)
        options = {}
        df = _read_csv(source)
        notes["malformed_rows_skipped"] = len(bad_rows)
        notes["malformed_row_numbers"] = bad_rows[:20]

    df = _keep_leading_zeros(df, source, options)
    if separator == ";":
        df = _read_decimal_commas(df)
    return df, _find_duplicates(name for name in header if name), notes


def _open_workbook(path):
    try:
        return pd.ExcelFile(path)
    except ImportError:
        raise ValueError(
            f"'{os.path.basename(path)}' is an old-style .xls file, which can't be read directly. Open it in Excel, "
            "choose Save As, pick 'Excel Workbook (.xlsx)', and use that file instead."
        )


def sheets_with_data(path):
    """The names of a workbook's sheets, without the empty ones."""
    with _open_workbook(path) as workbook:
        return [
            name for name in workbook.sheet_names
            if len(pd.read_excel(workbook, sheet_name=name, nrows=1).columns) > 0
        ]


def _load_excel(path, sheet):
    notes = {}
    with _open_workbook(path) as workbook:
        names = workbook.sheet_names
        if sheet is None:
            chosen = names[0]
            if len(names) > 1:
                notes["sheet_note"] = (
                    f"This workbook has {len(names)} sheets. Only the first one, '{chosen}', was read. "
                    f"Not read: {', '.join(names[1:])}. To use another one, add its name to the file name, "
                    f"like {os.path.basename(path)}::{names[1]}"
                )
        else:
            wanted = [n for n in names if n == sheet] or [n for n in names if n.strip().lower() == sheet.strip().lower()]
            if not wanted:
                raise ValueError(
                    f"There is no sheet called '{sheet}' in {os.path.basename(path)}. Its sheets are: {', '.join(names)}."
                )
            chosen = wanted[0]
        # dtype=object keeps text cells as text: by default pandas turns the code "01067" into 1067.
        df = pd.read_excel(workbook, sheet_name=chosen, dtype=object).infer_objects()
    return df, notes


def _load_json(path):
    try:
        df = pd.read_json(path, dtype=False)
    except ValueError as e:
        with open(path, encoding="utf-8-sig") as f:
            json.load(f)  # raises its own clear error if the file isn't valid JSON at all
        raise ValueError(
            "This JSON file isn't laid out as a table. PandexAI needs a list of records, "
            'like [{"name": "A", "price": 1}, {"name": "B", "price": 2}].'
        ) from e

    for col in df.columns:
        if isinstance(df[col].dtype, pd.DatetimeTZDtype):
            df[col] = df[col].dt.tz_localize(None)
        elif df[col].map(lambda v: isinstance(v, (list, dict))).any():
            df[col] = df[col].map(lambda v: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v)
    return df


def source_row_numbers(path, row_count):
    """The row number of every loaded row in the original file, as Excel shows it
    (the header is row 1). Blank and skipped lines still take up a row there. For
    JSON it is simply the position of the record."""
    path = split_sheet(path)[0]
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        return list(range(1, row_count + 1))
    if ext == ".csv":
        encoding = _find_encoding(path)
        with open(path, encoding=encoding, newline="") as f:
            reader = csv.reader(f, delimiter=_find_separator(path, encoding))
            records = [(number, record) for number, record in enumerate(reader, start=1) if record]
        if records:
            width = len(records[0][1])
            numbers = [number for number, record in records[1:] if not _has_extra_fields(record, width)]
            if len(numbers) == row_count:
                return numbers
    return list(range(2, row_count + 2))


def _find_encoding(path):
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            with open(path, encoding=encoding) as f:
                while f.read(1 << 20):
                    pass
            return encoding
        except UnicodeDecodeError:
            continue
    return "latin-1"


def _find_separator(path, encoding):
    """Excel in much of Europe saves "CSV" files with semicolons, because the comma
    is the decimal mark there. Goes by whichever separator the header uses most."""
    with open(path, encoding=encoding) as f:
        header = next((line for line in f if line.strip()), "")
    unquoted = "".join(header.split('"')[::2])
    return max(SEPARATORS, key=unquoted.count)


def _read_csv(source, **options):
    if hasattr(source, "seek"):
        source.seek(0)
    with warnings.catch_warnings():
        # Raised for a harmless separator at the end of every line.
        warnings.simplefilter("ignore", pd.errors.ParserWarning)
        return pd.read_csv(source, index_col=False, low_memory=False, **options)


def _has_extra_fields(record, width):
    return any(field.strip() for field in record[width:])


def _drop_malformed_rows(path, encoding, separator):
    """Real-world CSVs often have a few lines with an unquoted comma inside a
    value. Rather than refusing the whole file, leave those lines out and return
    their line numbers so the user can fix them by hand."""
    kept, kept_rows, bad_rows, width = io.StringIO(), 0, [], None
    writer = csv.writer(kept)
    with open(path, encoding=encoding, newline="") as f:
        for number, record in enumerate(csv.reader(f, delimiter=separator), start=1):
            if width is None and record:
                width = len(record)
            if record and _has_extra_fields(record, width):
                bad_rows.append(number)
            else:
                writer.writerow(record[:width])
                kept_rows += bool(record)
    if kept_rows == 1:
        raise ValueError(
            "Every line in this file has more values than the first line has column names, so it isn't "
            "clear which value belongs to which column. Check that the first line names every column."
        )
    return kept, bad_rows


def _keep_leading_zeros(df, source, options):
    """pandas reads the postcode 01067 as the number 1067. Codes must keep their
    zeros, so a column that contains any is read again as text."""
    positions = [i for i, dtype in enumerate(df.dtypes) if pd.api.types.is_numeric_dtype(dtype)]
    if not positions:
        return df
    as_text = _read_csv(source, usecols=positions, dtype=str, **options)
    for i, position in enumerate(positions):
        text = as_text.iloc[:, i]
        if text.str.fullmatch(LEADING_ZERO_NUMBER).any():
            df[df.columns[position]] = text.str.strip()
    return df


def _read_decimal_commas(df):
    for col in df.columns:
        if pd.api.types.is_numeric_dtype(df[col]):
            continue
        text = df[col].astype(str).str.strip().where(df[col].notna())
        is_number = text.str.fullmatch(DECIMAL_COMMA_NUMBER, na=False)
        if not text[is_number].str.contains(",").any():
            continue
        text = text.where(~is_number, text.str.replace(".", "", regex=False).str.replace(",", ".", regex=False))
        numbers = pd.to_numeric(text, errors="coerce")
        df[col] = numbers if numbers.notna().equals(text.notna()) else text
    return df


def _find_duplicates(names):
    seen = {}
    duplicates = []
    for name in names:
        seen[name] = seen.get(name, 0) + 1
        if seen[name] == 2:
            duplicates.append(name)
    return duplicates
