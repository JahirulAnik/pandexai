import re

import pandas as pd
from analyze import find_group_columns, pick_period
from cleaner import is_id_column, parse_dates, read_date_column, standardize_casing
from gatherer import (
    combine_columns,
    combined_key,
    counts_from_one,
    distinct_share,
    is_measure,
    join_key,
    may_identify,
    normalize_col_name,
    overlap_shares,
    rank_join_columns,
)

MAX_EXAMPLES = 10
MAX_GROUP_METRICS = 5
PERIODS = {"day": "D", "week": "W", "month": "M", "quarter": "Q", "year": "Y"}


# ---------------------------------------------------------------- columns


def align_columns(before, after):
    """Renames after's columns to before's spelling where only case, spaces or underscores
    differ. Returns (after, shared columns, only in before, only in after)."""
    names = {normalize_col_name(c): c for c in reversed(before.columns)}
    renames = {}
    for column in after.columns:
        match = names.get(normalize_col_name(column))
        if match is not None and match not in renames.values() and match not in after.columns:
            renames[column] = match
    after = after.rename(columns=renames)
    shared = [c for c in before.columns if c in after.columns]
    return after, shared, [c for c in before.columns if c not in shared], [c for c in after.columns if c not in shared]


def _kind(series):
    if series.notna().sum() == 0:
        return "blank"
    if pd.api.types.is_numeric_dtype(series):
        return "number"
    return "date" if read_date_column(series) is not None else "text"


def changed_types(before, after, shared):
    changes = []
    for column in shared:
        kinds = _kind(before[column]), _kind(after[column])
        if kinds[0] != kinds[1] and "blank" not in kinds:
            changes.append({"column": str(column), "before": kinds[0], "after": kinds[1]})
    return changes


# ---------------------------------------------------------------- rows


def cell_text(value):
    """One spelling per value, so " a " equals "a", and 1.50, "1.5" and 1.5 are the same."""
    if pd.isna(value):
        return None
    if isinstance(value, str):
        value = value.strip()
        if value == "":
            return None
        if not re.fullmatch(r"-?(0|[1-9]\d*)(\.\d+)?", value):
            return value
        value = float(value) if "." in value else int(value)
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else f"{value:.12g}"
    return str(value)


def comparable_cells(before, after, shared):
    """Both tables with every shared cell in one spelling, dates included."""
    left, right = {}, {}
    for column in shared:
        dates = [read_date_column(df[column], column) for df in (before, after)]
        for df, parsed, cells in ((before, dates[0], left), (after, dates[1], right)):
            text = pd.Series([cell_text(v) for v in df[column]], index=df.index, dtype=object)
            if dates[0] is not None and dates[1] is not None:
                text = text.where(parsed.isna(), parsed.astype(str).str.removesuffix(" 00:00:00"))
            cells[column] = text
    return pd.DataFrame(left, index=before.index), pd.DataFrame(right, index=after.index)


def _same(left, right):
    return (left == right) | (left.isna() & right.isna())


def find_key(before, after, shared, cells):
    """The column that identifies the same row in both files, or None. Its values must
    appear in both and be unique. An ID may have some repeats, since duplicate rows are
    exactly what often differs between two versions."""
    options = []
    for column in shared:
        if any(is_measure(column, df[column]) or not may_identify(column, df[column]) for df in (before, after)):
            continue
        keys = [join_key(df[column]) for df in (before, after)]
        values = [set(k.dropna()) for k in keys]
        needed = 0.5 if is_id_column(column) else 1
        if min(map(distinct_share, keys)) < needed or not values[0] & values[1]:
            continue
        shares = overlap_shares(values)
        score = sum(shares) / 2
        if not is_id_column(column) and score < 0.5:
            continue
        # Two unrelated lists can both be numbered 1, 2, 3. If they really are the same rows, most cells agree.
        if any(counts_from_one(v) for v in values) and _agreement(cells, keys, column) < 0.5:
            continue
        options.append((not is_id_column(column), -score, len(options), column))
    return min(options)[-1] if options else None


def find_combined_key(before, after, names):
    """A date together with something else, like date and store, if both files have exactly
    one row for every combination. Returns [] if there is no such key."""
    singles = [c for c in rank_join_columns([before, after], names) if len(c["columns"][0]) == 1]
    for candidate in combine_columns([before, after], singles):
        columns = candidate["columns"][0]
        has_date = any(read_date_column(before[c], c) is not None for c in columns)
        if columns == candidate["columns"][1] and has_date and all(
            distinct_share(combined_key(df, columns)) == 1 for df in (before, after)
        ):
            return columns
    return []


def _agreement(cells, keys, key_column):
    first = [(k.notna() & ~k.duplicated()).to_numpy() for k in keys]
    left, right = (c.drop(columns=[key_column]).set_index(k)[f] for c, k, f in zip(cells, keys, first))
    matched = left.index.intersection(right.index)
    if left.shape[1] == 0:
        return 1.0
    return float(_same(left.loc[matched], right.loc[matched]).to_numpy().mean())


def key_values(df, columns, filename):
    """One key per row, from one or more columns. The second row with the same key gets a
    key of its own, so it only matches a second one in the other file. Raises ValueError
    if so many repeat that this isn't a key at all."""
    keys = combined_key(df, columns)
    copy = keys.groupby(keys).cumcount().reindex(keys.index)
    if distinct_share(keys) < 0.5:
        raise ValueError(
            f"'{', '.join(str(c) for c in columns)}' doesn't identify single rows in {filename}: {int((copy > 0).sum())} "
            "rows repeat an earlier value. Pick a column that is different on every row, or several separated by commas."
        )
    return keys.where(~(copy > 0), keys + "\x1f#" + copy.astype(str))


def diff_rows(before, after, cells, keys, key_columns, shared):
    """Matches rows by key. Returns (report, sheets), where sheets holds the changed
    cells and the added and removed rows as dataframes."""
    in_both = [k.notna() & k.isin(other.dropna()) for k, other in (keys, keys[::-1])]
    # Everything in the order of the newer file.
    position = pd.Series(after.index[in_both[1]], index=keys[1][in_both[1]])
    match = pd.Series(before.index[in_both[0]], index=keys[0][in_both[0]]).reindex(position.index)

    # A key column that happens to be called "before" mustn't be overwritten below.
    key_labels = {c: f"{c} (id)" for c in key_columns if c in ("column", "before", "after")}
    changed_cells, changed_rows = [], pd.Series(False, index=position.index)
    for column in [c for c in shared if c not in key_columns]:
        left, right = cells[0].loc[match, column], cells[1].loc[position, column]
        differs = ~_same(left.reset_index(drop=True), right.reset_index(drop=True)).to_numpy()
        changed_rows |= differs
        rows_before, rows_after = match[differs], position[differs]
        details = after.loc[rows_after, key_columns].rename(columns=key_labels).reset_index(drop=True)
        details["column"] = str(column)
        details["before"] = before.loc[rows_before, column].astype(object).to_numpy()
        details["after"] = after.loc[rows_after, column].astype(object).to_numpy()
        details["__order__"] = rows_after.to_numpy()
        changed_cells.append(details)
    changed = pd.concat(changed_cells, ignore_index=True) if changed_cells else pd.DataFrame({"column": []})
    if len(changed):
        changed = changed.sort_values("__order__", kind="stable", ignore_index=True)
    changed = changed.drop(columns="__order__", errors="ignore")

    sheets = {
        "changed": changed,
        "added": after[~in_both[1] & keys[1].notna()],
        "removed": before[~in_both[0] & keys[0].notna()],
    }
    counts = changed["column"].value_counts()
    report = {
        "rows_added": len(sheets["added"]),
        "rows_removed": len(sheets["removed"]),
        "rows_changed": int(changed_rows.sum()),
        "rows_unchanged": int((~changed_rows).sum()),
        "changed_cells_by_column": {str(c): int(n) for c, n in counts.items()},
        "changed_examples": changed.head(MAX_EXAMPLES).to_dict("records"),
    }
    without_key = sum(int(k.isna().sum()) for k in keys)
    if without_key:
        report["rows_without_a_key"] = without_key
    return report, sheets


def diff_whole_rows(before, after, cells):
    """For files without a key: which complete rows appear in only one of them."""
    keys = []
    for table in cells:
        row = table.fillna("\x1e").agg("\x1f".join, axis=1) if table.shape[1] else pd.Series("", index=table.index)
        keys.append(row + "\x1f" + row.groupby(row).cumcount().astype(str))  # the 2nd copy only matches a 2nd copy
    only_before, only_after = before[~keys[0].isin(keys[1])], after[~keys[1].isin(keys[0])]
    report = {
        "rows_identical": len(before) - len(only_before),
        "rows_only_in_before": len(only_before),
        "rows_only_in_after": len(only_after),
    }
    return report, {"only in before": only_before, "only in after": only_after}


# ---------------------------------------------------------------- totals


def _change(before, after):
    def tidy(number):
        return int(number) if number.is_integer() else round(number, 4)

    change = {"before": tidy(before), "after": tidy(after), "change": tidy(after - before)}
    change["percent_change"] = round((after - before) / abs(before) * 100, 2) if before else None
    return change


def compare_numbers(before, after, shared):
    """Total and average of every numeric column on both sides."""
    numbers = []
    for column in shared:
        if is_id_column(column) or _kind(before[column]) != "number" or _kind(after[column]) != "number":
            continue
        left, right = before[column].astype(float), after[column].astype(float)
        numbers.append({
            "column": str(column),
            "total": _change(float(left.sum()), float(right.sum())),
            "average": _change(float(left.mean()), float(right.mean())),
        })
    return numbers


def compare_groups(before, after, shared):
    """For every categorical column (region, product, ...): the group whose row count and
    totals grew most and fell most, and groups that are new or gone."""
    both = pd.concat([before[shared], after[shared]], ignore_index=True)
    is_after = pd.Series([False] * len(before) + [True] * len(after))
    numeric = [c for c in shared if pd.api.types.is_numeric_dtype(both[c]) and not is_id_column(c)]
    groups = []
    for column in find_group_columns(both, numeric):
        group = standardize_casing(both[column])[0] if not pd.api.types.is_numeric_dtype(both[column]) else both[column]
        seen = [set(group[side].dropna()) for side in (~is_after, is_after)]
        entry = {"group_by": str(column), "movers": []}
        metrics = {"row count": pd.Series(1, index=both.index), **{str(c): both[c] for c in numeric[:MAX_GROUP_METRICS]}}
        for metric, values in metrics.items():
            totals = values.groupby([group, is_after]).sum().unstack(fill_value=0).reindex(columns=[False, True], fill_value=0)
            change = totals[True] - totals[False]
            mover = {"metric": metric}
            for name, i in (("biggest_increase", change.idxmax()), ("biggest_decrease", change.idxmin())):
                if (change[i] > 0) if name == "biggest_increase" else (change[i] < 0):
                    mover[name] = {"group": str(i), **_change(float(totals.loc[i, False]), float(totals.loc[i, True]))}
            entry["movers"].append(mover)
        for name, only in (("new_groups", seen[1] - seen[0]), ("gone_groups", seen[0] - seen[1])):
            if only:
                entry[name] = {"count": len(only), "examples": sorted(map(str, only))[:MAX_EXAMPLES]}
        groups.append(entry)
    return groups


# ---------------------------------------------------------------- periods


def pick_date_column(df, requested=None):
    if requested is not None:
        column = next((c for c in df.columns if normalize_col_name(c) == normalize_col_name(requested)), None)
        if column is None:
            raise ValueError(
                f"There is no column called '{requested}' in this file. "
                f"Its columns are: {', '.join(str(c) for c in df.columns)}."
            )
        return column, parse_dates(df[column])
    for column in df.columns:
        dates = read_date_column(df[column], column)
        if dates is not None:
            return column, dates
    raise ValueError(
        "This file has no date column, so there are no periods to compare. To compare two files, "
        "give both: compare old.csv new.csv"
    )


def complete_periods(dates, unit):
    """Every period with data, and which of them the data covers from start to end. The
    first and last are often cut off (an export made on the 6th), and comparing 6 days
    with a whole month would look like a collapse."""
    known = dates.dropna()
    periods = sorted(known.dt.to_period(PERIODS[unit]).unique())
    days = pd.Series(sorted(known.dt.normalize().unique()))
    usual_gap = days.diff().quantile(0.9) if len(days) > 1 else pd.Timedelta(0)

    def is_complete(period):
        slack = max(usual_gap, (period.end_time - period.start_time) * 0.1)
        starts_late = period == periods[0] and days.iloc[0] - period.start_time > slack
        ends_early = period == periods[-1] and period.end_time.normalize() - days.iloc[-1] > slack
        return not (starts_late or ends_early)

    return periods, [p for p in periods if is_complete(p)]


def pick_periods(dates, unit=None):
    """The two most recent complete periods. Returns (before, after, unit, incomplete)."""
    known = dates.dropna()
    if len(known) == 0:
        raise ValueError("None of the values in the date column could be read as dates.")
    unit = unit or pick_period((known.max() - known.min()).days)[1]
    periods, complete = complete_periods(dates, unit)
    if len(periods) < 2:
        raise ValueError(f"All the dates fall in the same {unit} ({periods[0]}), so there is nothing to compare it with.")
    chosen = complete if len(complete) >= 2 else periods
    return chosen[-2], chosen[-1], unit, [str(p) for p in periods if p not in complete]


def rows_in(df, dates, period):
    return df[(dates >= period.start_time) & (dates <= period.end_time)]
