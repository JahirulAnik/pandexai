import pandas as pd
from analyze import pick_period
from cleaner import is_id_column, read_date_column
from comparer import PERIODS, cell_text, complete_periods
from gatherer import combined_key, is_row_counter, normalize_col_name, pick_join_columns

MAX_EXAMPLES = 5
MAX_PERIODS_LISTED = 20
MIN_PERIODS_FOR_SPIKES = 6


# ---------------------------------------------------------------- between files


def _value(df, i, columns):
    """What a row has in the linking column, or in several: "2024-01-05 + Rome"."""
    return df.loc[i, columns[0]] if len(columns) == 1 else " + ".join(str(cell_text(df.loc[i, c])) for c in columns)


def _disagreements(child, parent, child_key, parent_key, keys, child_name, parent_name, rows):
    """Columns both files have that nearly always agree for the same key, and the rows
    where they don't. Below 80% agreement they simply mean different things (an order's
    date and a customer's date), so nothing is reported."""
    found, reasons = [], []
    first = ~keys[1].duplicated() & keys[1].notna()
    parent_columns = {normalize_col_name(c): c for c in parent.columns if c not in parent_key}
    key_label = " + ".join(map(str, child_key))
    for column in child.columns:
        other = parent_columns.get(normalize_col_name(column))
        if column in child_key or other is None or is_row_counter(column):
            continue
        lookup = pd.Series([cell_text(v) for v in parent.loc[first, other]], index=keys[1][first], dtype=object)
        here = pd.Series([cell_text(v) for v in child[column]], index=child.index, dtype=object)
        there = pd.Series(lookup.reindex(keys[0].where(keys[0].notna(), "\x1e")).to_numpy(), index=child.index, dtype=object)
        comparable = here.notna() & there.notna()
        differs = comparable & (here.str.lower() != there.str.lower())
        if not differs.any() or differs.sum() / comparable.sum() > 0.2:
            continue
        found.append({
            "column": str(column),
            "rows": int(differs.sum()),
            "examples": [
                {"row": int(rows[i]), key_label: _value(child, i, child_key), child_name: here[i], parent_name: there[i]}
                for i in child.index[differs][:MAX_EXAMPLES]
            ],
        })
        reasons += [(i, f"{column} is '{here[i]}' here but '{there[i]}' in {parent_name}") for i in child.index[differs]]
    return found, reasons


def check_relationship(tables, names, row_numbers):
    """How well two files that share a key fit together. Returns (report, reasons), with
    reasons as {file name: [(row index, why it was flagged)]}, or (None, {}) if nothing
    reliably links them."""
    columns, _score = pick_join_columns(tables, names)
    if columns is None:
        return None, {}
    keys = [combined_key(df, c) for df, c in zip(tables, columns)]
    repeats = [int(k.dropna().duplicated().sum()) for k in keys]
    # The file where the key is unique is the list being referred to; the other one refers to it.
    order = [1, 0] if repeats[0] < repeats[1] or (repeats[0] == repeats[1] and len(tables[0]) >= len(tables[1])) else [0, 1]
    (child, parent), (child_key, parent_key) = [tables[i] for i in order], [columns[i] for i in order]
    (child_name, parent_name), keys = [names[i] for i in order], [keys[i] for i in order]
    rows = pd.Series(row_numbers[order[0]], index=child.index)

    orphan = keys[0].notna() & ~keys[0].isin(keys[1].dropna())
    unused = keys[1].notna() & ~keys[1].isin(keys[0].dropna())
    different, reasons = _disagreements(child, parent, child_key, parent_key, keys, child_name, parent_name, rows)
    key_label = " + ".join(map(str, child_key))
    report = {
        "from": {"file": child_name, "column": key_label},
        "to": {"file": parent_name, "column": " + ".join(map(str, parent_key))},
        "rows_without_a_match": int(orphan.sum()),
        "percent_without_a_match": round(float(orphan.mean() * 100), 2),
        "examples": [{"row": int(rows[i]), "value": _value(child, i, child_key)} for i in child.index[orphan][:MAX_EXAMPLES]],
        "rows_with_a_blank_link": int(keys[0].isna().sum()),
        "never_referred_to": int(unused.sum()),
        "never_referred_to_examples": [_value(parent, i, parent_key) for i in parent.index[unused][:MAX_EXAMPLES]],
        "repeated_in_the_list": int(keys[1].dropna().duplicated().sum()),
        "disagreements": different,
    }
    reasons = [
        (i, f"{key_label} '{_value(child, i, child_key)}' isn't in {parent_name}") for i in child.index[orphan]
    ] + reasons
    return report, {child_name: reasons}


# ---------------------------------------------------------------- inside one file


def _measures(df):
    return [c for c in df.select_dtypes(include="number").columns if not is_id_column(c) and not is_row_counter(c)]


def find_extreme_values(df, row_numbers):
    """Values more than three times the middle-half range beyond it: twice as far out as
    what analyze calls an outlier. Columns with only a few distinct values are codes."""
    rows = pd.Series(row_numbers, index=df.index)
    found, reasons = [], []
    for column in _measures(df):
        values = df[column].dropna()
        low, high = values.quantile(0.25), values.quantile(0.75)
        if values.nunique() < 10 or low == high:
            continue
        lower, upper = low - 3 * (high - low), high + 3 * (high - low)
        if lower < 0 <= values.min():
            lower = 0.0  # nothing here is ever negative, so "normal from -230" would only confuse
        extreme = values[(values < lower) | (values > upper)]
        if len(extreme) == 0:
            continue
        distance = (lower - extreme).clip(lower=0) + (extreme - upper).clip(lower=0)
        worst = distance.sort_values(ascending=False, kind="stable").index
        found.append({
            "column": str(column),
            "count": len(extreme),
            "percent": round(len(extreme) / len(values) * 100, 2),
            "normal_range": {"lower_bound": round(float(lower), 4), "upper_bound": round(float(upper), 4)},
            "examples": [{"row": int(rows[i]), "value": extreme[i]} for i in worst[:MAX_EXAMPLES]],
        })
        reasons += [(i, f"{column} {v:g} is far outside the usual range") for i, v in extreme.items()]
    return found, reasons


def _spikes(metric, per_period):
    """Periods far from their neighbours: the usual level is the median of the three
    periods on either side, so steady growth isn't mistaken for a spike."""
    usual = pd.Series(
        [per_period.iloc[[j for j in range(max(0, i - 3), min(len(per_period), i + 4)) if j != i]].median()
         for i in range(len(per_period))],
        index=per_period.index,
    )
    distance = per_period - usual
    spread = 1.4826 * distance.abs().median()
    unusual = distance.abs() > pd.concat([usual.abs() * 0.5, pd.Series(3.5 * spread, index=usual.index)], axis=1).max(axis=1)
    return [
        {
            "metric": metric,
            "period": str(period),
            "value": round(float(per_period[period]), 4),
            "usual": round(float(usual[period]), 4),
            "percent_difference": round(float(distance[period] / usual[period] * 100), 2) if usual[period] else None,
        }
        for period in per_period.index[unusual]
    ]


def check_timeline(df, unit=None):
    """Sudden spikes and drops, and periods with no rows at all. None without a date column."""
    date_column, dates = next(
        ((c, d) for c in df.columns if (d := read_date_column(df[c], c)) is not None), (None, None)
    )
    if date_column is None:
        return None
    unit = unit or pick_period((dates.max() - dates.min()).days)[1]
    periods, complete = complete_periods(dates, unit)
    every = pd.period_range(periods[0], periods[-1], freq=PERIODS[unit])
    missing = [p for p in every if p not in set(periods)]
    report = {
        "date_column": str(date_column),
        "period": unit,
        "periods_with_data": len(periods),
        "missing_periods": {
            "count": len(missing),
            "examples": [f"{p} ({p.start_time.day_name()})" if unit == "day" else str(p) for p in missing[:MAX_PERIODS_LISTED]],
        },
        "spikes": [],
    }
    if len(complete) < MIN_PERIODS_FOR_SPIKES:
        report["spikes_note"] = f"Only {len(complete)} complete {unit}s of data, too few to tell what is usual."
        return report

    by_period = df.groupby(dates.dt.to_period(PERIODS[unit]))
    report["spikes"] = _spikes("row count", by_period.size().astype(float).reindex(complete))
    for column in _measures(df):
        report["spikes"] += _spikes(f"total {column}", by_period[column].sum().astype(float).reindex(complete))
    return report
