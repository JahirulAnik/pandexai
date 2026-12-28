import re

import numpy as np
import pandas as pd


def _count_changes(before, after):
    """Number of cells whose value actually changed. Null cells are never counted:
    comparing NaN to NaN (or pandas NA) reports "different", which used to inflate
    the counts in the JSON report."""
    changed = 0
    for a, b in zip(before.tolist(), after.tolist()):
        if isinstance(a, str) and a != b:
            changed += 1
    return changed

def standardize_casing(series):
    non_null = series.dropna().astype(str)
    if len(non_null) == 0:
        return series, 0

    counts = non_null.value_counts()
    lower_to_best = {}
    for val, count in counts.items():
        key = val.lower()
        if key not in lower_to_best or count > lower_to_best[key][1]:
            lower_to_best[key] = (val, count)

    replacements = {}
    changed_count = 0
    for val in non_null.unique():
        key = val.lower()
        best_val = lower_to_best[key][0]
        if val != best_val:
            replacements[val] = best_val
            changed_count += int((non_null == val).sum())

    if not replacements:
        return series, 0

    cleaned = series.apply(lambda v: replacements.get(v, v) if isinstance(v, str) else v)
    return cleaned, changed_count

# Markers that real-world exports use for "no value": pandas' own defaults plus
# "?" (UCI datasets), "\N" (MySQL/OpenFlights dumps), "NULL" (SQL exports), "--".
BLANK_LIKE_VALUES = {"", "n/a", "n.a.", "#n/a", "na", "null", "none", "nil", "-", "--", "?", "\\n",
                     "nan", "unknown", "missing"}

def normalize_blank_like(series):
    def convert(v):
        if isinstance(v, str) and v.strip().lower() in BLANK_LIKE_VALUES:
            return np.nan
        return v
    converted = series.apply(convert)
    changed_count = int((converted.isna() & ~series.isna()).sum())
    return converted, changed_count

def trim_whitespace(series):
    def trim(v):
        if isinstance(v, str):
            return v.strip()
        return v
    trimmed = series.apply(trim)
    return trimmed, _count_changes(series, trimmed)

KNOWN_CATEGORY_GROUPS = [
    {"m": "Male", "male": "Male", "f": "Female", "female": "Female"},
    {"y": "Yes", "yes": "Yes", "n": "No", "no": "No"},
    {"true": "True", "t": "True", "false": "False", "f": "False"},
]

GENDER_NAME = re.compile(r"sex|gender|geschlecht", re.IGNORECASE)

def standardize_known_categories(series, column_name=""):
    non_null = series.dropna().astype(str)
    if len(non_null) == 0:
        return series, 0

    lowered_unique = set(v.strip().lower() for v in non_null.unique())
    if not lowered_unique:
        return series, 0
    # A column holding only "m" may be metres or a shirt size, and only "f" may mean false.
    if len(lowered_unique) == 1 and len(min(lowered_unique)) == 1 and not GENDER_NAME.search(str(column_name)):
        return series, 0

    for group in KNOWN_CATEGORY_GROUPS:
        if lowered_unique.issubset(group.keys()):
            def convert(v):
                if isinstance(v, str):
                    key = v.strip().lower()
                    if key in group:
                        return group[key]
                return v
            converted = series.apply(convert)
            changed_count = _count_changes(series, converted)
            if changed_count:
                return converted, changed_count
            return series, 0

    return series, 0

DATE_LIKE_PATTERN = re.compile(
    r"\d{1,4}[-/]\d{1,2}[-/]\d{1,4}|\b\d{1,2}\.\d{1,2}\.\d{4}\b"
    r"|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b",
    re.IGNORECASE
)
# 05/01/2024, 5-1-24 or 05.01.2024: with the year last, either of the first two can be the month.
YEAR_LAST_DATE = re.compile(r"^(\d{1,2})([-/.])(\d{1,2})\2(\d{4}|\d{2})(?!\d)(.*)$")
TIME_ZONE = re.compile(r"(?<=:\d\d)(\.\d+)?\s*(?:Z|[+-]\d{2}:?\d{2})$")


def day_month_order(series):
    """How dates like 05/01/2024 in this column have to be read, going by the values
    that only work one way (a 25 can't be a month): "day first", "month first",
    "unclear" if every value works both ways, "mixed" if they contradict each other,
    or None if the column has no such dates."""
    parts = series.dropna().astype(str).str.strip().str.extract(YEAR_LAST_DATE).dropna(subset=[0])
    if len(parts) == 0:
        return None
    first, second = parts[0].astype(int), parts[2].astype(int)
    day_first = ((first > 12) & (second <= 12)).any()
    month_first = ((second > 12) & (first <= 12)).any()
    if day_first and month_first:
        return "mixed"
    if month_first:
        return "month first"
    if day_first or (parts[1] == ".").any():  # 05.01.2024 is only ever written day first
        return "day first"
    return "unclear"


def parse_dates(series, day_first=False):
    """Reads a column as dates whatever mix of formats it uses. Values that aren't
    dates come back as null. When the day/month order is unclear, month first is
    assumed unless day_first is set."""
    if pd.api.types.is_datetime64_any_dtype(series):
        return series
    text = series.dropna().astype(str).str.strip().str.replace(TIME_ZONE, r"\1", regex=True)
    order = day_month_order(text)
    if order == "mixed":
        return pd.Series(pd.NaT, index=series.index)
    if order is not None:
        # Rewritten as year-month-day here because pandas' own dayfirst option also flips 2024-01-05.
        parts = text.str.extract(YEAR_LAST_DATE).dropna(subset=[0])
        day, month = (0, 2) if day_first or order == "day first" else (2, 0)
        year = parts[3].where(parts[3].str.len() == 4, parts[3].map(lambda y: f"{'20' if str(y) < '69' else '19'}{y}"))
        text.loc[parts.index] = year + "-" + parts[month].str.zfill(2) + "-" + parts[day].str.zfill(2) + parts[4]
    try:
        dates = pd.to_datetime(text, errors="coerce", format="mixed")
    except ValueError:  # time zone names pandas can't combine
        return pd.Series(pd.NaT, index=series.index)
    # "Feb" and "5 March" have no year. pandas reads them as dates in the year 1.
    return dates.where(dates.dt.year >= 1000).reindex(series.index)


def read_date_column(series, column_name="", day_first=False):
    """The column as dates, or None if it isn't a date column. At least half the
    values must look like dates and 90% must really be dates."""
    if pd.api.types.is_datetime64_any_dtype(series):
        return series
    if is_id_column(column_name) or pd.api.types.is_numeric_dtype(series):
        return None
    non_null = normalize_blank_like(series)[0].dropna()
    if len(non_null) == 0 or non_null.astype(str).str.contains(DATE_LIKE_PATTERN, na=False).mean() < 0.5:
        return None
    dates = parse_dates(non_null, day_first)
    if dates.notna().mean() < 0.9:
        return None
    return dates.reindex(series.index)


def standardize_dates(series, column_name, day_first=False):
    dates = read_date_column(series, column_name, day_first)
    if dates is None:
        return series, 0

    known = dates.dropna()
    has_time_of_day = (known != known.dt.normalize()).any()
    if has_time_of_day and any(TIME_ZONE.search(str(v).strip()) for v in series.dropna()):
        return series, 0  # rewriting these would silently drop their time zone
    written = dates.dt.strftime("%Y-%m-%d %H:%M:%S" if has_time_of_day else "%Y-%m-%d")
    converted = series.astype(object).where(dates.isna(), written)
    return converted, _count_changes(series, converted)


LEADING_ZERO_PATTERN = re.compile(r"^-?0\d")


def coerce_numeric(series):
    """A column that pandas read as text only because of markers like "?" (now
    null) becomes numeric again, so it is filled with a median, not "Unknown".
    Codes with leading zeros (postal codes, "007") are left as text."""
    if pd.api.types.is_numeric_dtype(series):
        return series, 0
    non_null = series.dropna()
    if len(non_null) == 0 or not all(isinstance(v, str) for v in non_null):
        return series, 0
    stripped = non_null.str.strip()
    if stripped.str.contains(LEADING_ZERO_PATTERN).any():
        return series, 0
    numeric = pd.to_numeric(stripped, errors="coerce")
    if numeric.isna().any():
        return series, 0
    converted = pd.to_numeric(series.where(series.isna(), series.astype(str).str.strip()), errors="coerce")
    return converted, int(len(non_null))


FILL_STRATEGIES = ("median", "mean", "mode", "zero", "unknown", "leave")
NUMBER_ONLY_STRATEGIES = ("median", "mean", "zero")


def parse_fill_rules(options, columns):
    """Turns ["mean", "city=leave"] into {None: "mean", "city": "leave"}. The None
    entry applies to every column that has no rule of its own."""
    rules = {}
    for option in options:
        matches = [c for c in columns if option.lower().startswith(f"{c}=".lower())]
        if matches:
            column = max(matches, key=lambda c: len(str(c)))
            strategy = option[len(str(column)) + 1:]
        elif "=" in option and not option.lower().startswith("value:"):
            raise ValueError(
                f"There is no column called '{option.split('=')[0]}' in this file. "
                f"Its columns are: {', '.join(str(c) for c in columns)}."
            )
        else:
            column, strategy = None, option
        strategy = strategy.strip()
        if not strategy.lower().startswith("value:"):
            strategy = strategy.lower()
            if strategy not in FILL_STRATEGIES:
                raise ValueError(
                    f"'{strategy}' isn't a way to fill blanks. Use {', '.join(FILL_STRATEGIES)}, or value:<something>."
                )
        rules[column] = strategy
    return rules


def pick_fill_strategy(series, column, rules):
    """The rule for this column: its own, else the general one if it suits the column's
    type, else the default (median for numbers, "Unknown" for text). ID columns stay
    blank unless they have their own rule, because a made-up ID points at the wrong record."""
    is_number = pd.api.types.is_numeric_dtype(series)
    default = "median" if is_number else "unknown"

    def suits(strategy):
        if strategy.lower().startswith("value:"):
            return not is_number or pd.notna(pd.to_numeric(strategy[6:], errors="coerce"))
        return strategy != "unknown" if is_number else strategy not in NUMBER_ONLY_STRATEGIES

    if column in rules:
        if not suits(rules[column]):
            holds, instead = ("numbers", "median, mean, mode, zero, leave, or value:<number>") if is_number else (
                "text", "mode, unknown, leave, or value:<something>")
            raise ValueError(f"Can't fill '{column}' with '{rules[column]}' because it holds {holds}. Use {instead}.")
        return rules[column]
    if is_id_column(column):
        return "leave"
    return rules[None] if None in rules and suits(rules[None]) else default


def fill_value_for(series, strategy=None):
    """The value that replaces this column's blanks, or None to leave them blank."""
    is_number = pd.api.types.is_numeric_dtype(series)
    strategy = strategy or ("median" if is_number else "unknown")
    if strategy == "median":
        value = series.median()
    elif strategy == "mean":
        value = series.mean()
    elif strategy == "mode":
        value = next(iter(series.mode()), None)
    elif strategy == "zero":
        value = 0
    elif strategy == "unknown":
        value = "Unknown"
    elif strategy == "leave":
        value = None
    else:
        value = strategy[6:].strip()
        value = float(value) if is_number else value
    return None if pd.isna(value) else value


def fill_missing(series, strategy=None):
    null_count = int(series.isnull().sum())
    if null_count == 0:
        return series, 0
    value = fill_value_for(series, strategy)
    if value is None:
        return series, 0
    return series.fillna(value), null_count


CAMEL_ID_PATTERN = re.compile(r"[a-z](Id|ID)$")


def is_id_column(name):
    """True for names like id, order_id, "Order ID", customerID, PassengerId.
    A plain substring test ("id" in name) wrongly matched width, valid, paid,
    holiday, residence... which made real datasets report bogus conflicts."""
    name = str(name).strip()
    tokens = re.split(r"[\s_\-.]+", name.lower())
    return "id" in tokens or bool(CAMEL_ID_PATTERN.search(name))


def find_id_column(columns):
    for col in columns:
        if is_id_column(col):
            return col
    return None


def pick_row_key(df):
    """The ID column that identifies each row: the one with the most distinct values.
    An ID that repeats in more than half the rows (customer_id in a list of orders)
    points at something else, so it is never the row's own key."""
    best, best_share = None, 0.5
    for col in df.columns:
        values = df[col].dropna()
        if not is_id_column(col) or len(values) == 0:
            continue
        share = values.nunique() / len(values)
        if share > best_share or (best is None and share == best_share):
            best, best_share = col, share
    return best


def typed_view(df):
    """A copy for calculations only: markers like "?" become nulls and numbers stored
    as text become numbers. Nothing is filled in or removed."""
    typed = df.copy()
    for col in typed.columns:
        if pd.api.types.is_numeric_dtype(typed[col]) or pd.api.types.is_datetime64_any_dtype(typed[col]):
            continue
        series = trim_whitespace(normalize_blank_like(typed[col])[0])[0]
        typed[col] = series if is_id_column(col) else coerce_numeric(series)[0]
    return typed


def exact_view(df):
    """A table whose columns have their real types, without hiding anything: text only becomes a number or
    a date if every value in the column is one. Returns (table, {column: how many values are no date})."""
    typed, table, odd = typed_view(df), df.copy(), {}
    for col in table.columns:
        values = typed[col]
        if pd.api.types.is_float_dtype(values):
            known = values.dropna()
            is_whole = len(known) > 0 and (known % 1 == 0).all() and known.abs().max() < 2**53
            table[col] = values.astype("Int64") if is_whole else values
        elif pd.api.types.is_numeric_dtype(values) or pd.api.types.is_datetime64_any_dtype(values):
            table[col] = values
        else:
            dates = read_date_column(values, col)
            strange = 0 if dates is None else int((dates.isna() & values.notna()).sum())
            if dates is not None and not strange:
                table[col] = dates
                continue
            if strange:
                odd[col] = strange
            table[col] = pd.Series([_plain_text(v) for v in df[col]], index=df.index, dtype=object)
    return table, odd


def _plain_text(value):
    if isinstance(value, str):
        return value if value.strip() else None
    if pd.isna(value):
        return None
    return str(int(value)) if isinstance(value, float) and value.is_integer() else str(value).removesuffix(" 00:00:00")


def insert_first(df, name, values):
    """Adds a review column such as "reason" in front, without clashing with a
    column of that name in the user's own data."""
    df.insert(0, name if name not in df.columns else f"pandex_{name}", values)


def clean_dataframe(df, fill_rules=None, day_first=False):
    report = {
        "original_row_count": len(df),
        "columns_cleaned": {}
    }

    original_df = df.copy()
    working = df.copy()
    id_col = find_id_column(working.columns)

    for col in working.columns:
        series = working[col]
        col_report = {}

        if not pd.api.types.is_numeric_dtype(series):
            series, blank_changed = normalize_blank_like(series)
            if blank_changed:
                col_report["blank_like_converted_to_null"] = blank_changed

            series, trim_changed = trim_whitespace(series)
            if trim_changed:
                col_report["whitespace_trimmed"] = trim_changed

            date_order = day_month_order(series)
            series, date_changed = standardize_dates(series, str(col), day_first)
            if date_changed:
                col_report["dates_standardized"] = date_changed
                if date_order == "unclear" and not day_first:
                    col_report["date_order_assumed"] = "month/day/year"
            elif date_order == "mixed" and series.dropna().astype(str).str.contains(DATE_LIKE_PATTERN).mean() >= 0.9:
                col_report["dates_left_alone"] = (
                    "Some dates here are written day/month/year and others month/day/year, so none were changed."
                )

            series, category_changed = standardize_known_categories(series, col)
            if category_changed:
                col_report["categories_standardized"] = category_changed

            series, casing_changed = standardize_casing(series)
            if casing_changed:
                col_report["casing_standardized"] = casing_changed

            if not is_id_column(col):
                series, numeric_changed = coerce_numeric(series)
                if numeric_changed:
                    col_report["converted_to_numeric"] = numeric_changed

        working[col] = series
        if col_report:
            report["columns_cleaned"][str(col)] = col_report

    # A row counts as "fully empty" if every non-ID column is blank.
    non_id_cols = [c for c in working.columns if c != id_col]
    check_cols = non_id_cols if non_id_cols else list(working.columns)
    is_empty_row = working[check_cols].isna().all(axis=1)
    empty_rows_df = original_df[is_empty_row].copy()
    working = working[~is_empty_row].copy()
    original_df = original_df[~is_empty_row].copy()
    if len(empty_rows_df) > 0:
        insert_first(empty_rows_df, "reason", "All fields empty except the ID")

    names = np.array([str(c) for c in working.columns], dtype=object)
    is_blank = working.isna()
    has_missing = is_blank.any(axis=1)
    missing_df = original_df[has_missing].copy()
    if len(missing_df) > 0:
        reasons = ["Missing values in: " + ", ".join(names[row]) for row in is_blank[has_missing].to_numpy()]
        insert_first(missing_df, "reason", reasons)

    # Exact duplicates: every column matches (after normalization, before filling -
    # otherwise a filled-in blank could make two different rows look the same).
    comparable = working.astype(object).where(~is_blank, "__PANDEX_NULL__")
    dup_mask = comparable.duplicated(keep=False)
    is_extra_copy = comparable.duplicated(keep="first")
    duplicates_df = original_df[dup_mask].copy()
    if len(duplicates_df) > 0:
        group = comparable[dup_mask].groupby(list(comparable.columns), sort=False).ngroup() + 1
        copies = group.map(group.value_counts())
        insert_first(duplicates_df, "reason", [
            f"Exact duplicate - matches {n - 1} other row(s) (group {g})" for g, n in zip(group, copies)
        ])

    # Conflicting duplicates: same ID, but at least one other column differs.
    conflicts_df = pd.DataFrame()
    row_key = pick_row_key(working)
    if row_key is not None:
        distinct_rows = comparable[~is_extra_copy & ~is_blank[row_key]]
        conflicting = distinct_rows[distinct_rows[row_key].duplicated(keep=False)]
        conflicts_df = original_df.loc[conflicting.index].copy()
        if len(conflicts_df) > 0:
            same_id = conflicting.groupby(row_key, sort=False)
            other_cols = [c for c in working.columns if c != row_key]
            differs = np.column_stack([same_id[c].transform("nunique").to_numpy() > 1 for c in other_cols])
            other_names = np.array([str(c) for c in other_cols], dtype=object)
            insert_first(conflicts_df, "reason", [
                f"Same {row_key} as another row, but differs in: " + ", ".join(other_names[row]) for row in differs
            ])

    for col in working.columns:
        strategy = pick_fill_strategy(working[col], col, fill_rules or {})
        blank_count = int(is_blank[col].sum())
        if blank_count == 0:
            continue
        col_report = report["columns_cleaned"].setdefault(str(col), {})
        value = fill_value_for(working[col], strategy)
        working[col], fill_changed = fill_missing(working[col], strategy)
        if fill_changed:
            col_report["missing_values_filled"] = fill_changed
            col_report["filled_with"] = {"strategy": strategy, "value": value}
        else:
            col_report["missing_values_left_blank"] = blank_count

    cleaned = working[~is_extra_copy].reset_index(drop=True)

    report["empty_rows_removed"] = int(is_empty_row.sum())
    report["rows_with_missing_values"] = int(len(missing_df))
    report["duplicate_rows_removed"] = int(is_extra_copy.sum())
    report["conflicting_duplicate_rows"] = int(len(conflicts_df))
    report["final_row_count"] = len(cleaned)

    return cleaned, report, duplicates_df, missing_df, empty_rows_df, conflicts_df
