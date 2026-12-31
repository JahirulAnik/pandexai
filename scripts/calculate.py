import difflib
import os
import re

import pandas as pd
from clean import CommandLine, open_table, resolve_input_path, results_folder, run_command, write_workbook
from cleaner import insert_first
from comparer import PERIODS, cell_text, complete_periods
from loaders import source_row_numbers
from validator import EQUALS, OPERATORS, check_rule, parse_rule, take_column
from visuals import (
    ADDITIVE,
    BLANK,
    evaluate,
    main_date,
    measure_label,
    prepare,
    read_dimension,
    read_measure,
    trend_unit,
)

# Answers one question exactly: a number, a ranking, or the rows that meet some conditions. What to
# calculate is written as for a dashboard and conditions as for a rule, so whoever knows those
# knows this.

MAX_GROUPS = 100
MAX_ROWS = 20
MAX_NAMES = 12
COUNTING = {"rows", "different"}

WHAT_HELP = (
    "What to calculate looks like: total amount | average price | number of rows | number of different customer_id | "
    "highest amount | total profit / total amount"
)
CONDITION_HELP = (
    "Conditions look like: region = North | amount >= 100 | status in open, shipped | order_date >= 2025-03-01 | "
    "month = 2025-03 | year between 2023 and 2024 | product contains chair | email is blank"
)
BLANK_TEST = re.compile(r"(?:is|are)\s+(?:blank|empty|missing)", re.IGNORECASE)
IS_VALUE = re.compile(r"is\s+(not\s+)?([^=<>]+)", re.IGNORECASE)
CONTAINS = re.compile(r"(does\s*(?:not|n't)\s+)?contains?\s+(.+)", re.IGNORECASE)
# 2025, 2025Q1, 2025-03, 2025-03-05, and a week as 2025-03-03/2025-03-09
PERIOD = r"\d{4}(?:Q[1-4]|-\d{1,2}(?:-\d{1,2})?)?(?:/\d{4}-\d\d-\d\d)?"
BETWEEN_PERIODS = re.compile(r"\s*,\s*|\s+and\s+", re.IGNORECASE)
TIME_TEST = re.compile(rf"(?:is\s+)?(>=|<=|!=|==|=|>|<|in\b|between\b)\s*({PERIOD}(?:(?:\s*,\s*|\s+and\s+){PERIOD})*)", re.IGNORECASE)
UNIT = re.compile(rf"(?:{'|'.join(PERIODS)})s?\b\s*(?:of\s+)?(.+)", re.IGNORECASE)


# ---------------------------------------------------------------- which rows


def _days_of(period):
    """The first and the last day of a period."""
    first, _slash, last = period.partition("/")
    try:
        return pd.Period(first).start_time.normalize(), pd.Period(last or first).end_time.normalize()
    except ValueError as e:
        raise ValueError(f"'{period}' isn't a date. Write a day as 2025-03-05, a month as 2025-03 and a year as 2025.") from e


def _in_time(days, test, text):
    """Whether each day meets a test such as ">= 2025-03". A period counts as a whole: "<= 2025-03"
    includes the 31st, and "> 2025" starts in 2026."""
    spans = [_days_of(period) for period in BETWEEN_PERIODS.split(text)]
    if test == "between" and len(spans) == 2:
        return (days >= spans[0][0]) & (days <= spans[1][1])
    if test in ("in", *EQUALS):
        inside = pd.Series(False, index=days.index)
        for first, last in spans:
            inside |= (days >= first) & (days <= last)
        return ~inside & days.notna() if test == "!=" else inside
    if test == "between" or len(spans) > 1:
        raise ValueError(f"'{test} {text}' couldn't be understood. {CONDITION_HELP}")
    first, last = spans[0]
    return OPERATORS[test](days, first if test in (">=", "<") else last)


def _time_condition(text, table, dates):
    """Reads "order_date >= 2025-03", "month = 2025-03" and "year of ship_date in 2024, 2025".
    Returns (date column, test, periods), or None if the condition isn't about time."""
    found = take_column(text, table.columns)
    if found is None:
        match = UNIT.fullmatch(text)
        if match is None or not dates:
            return None
        found = take_column(match[1], dates) or (main_date(dates), match[1])
    column, rest = found
    match = TIME_TEST.fullmatch(rest) if column in dates else None
    return (column, match[1].lower(), match[2]) if match else None


class UnknownColumn(ValueError):
    """A condition is about a column that the table doesn't have."""


class UnknownValue(ValueError):
    """A condition asks for a value that the column doesn't have."""


def _as_written(value, column, values):
    """The value the way the file spells it. One that isn't in the file is refused: the answer would
    be 0, and nobody could tell that from a real 0."""
    known = {}
    for actual in values.dropna().unique():
        text = cell_text(actual) or str(actual)
        known.setdefault(text.lower(), text)
    wanted = value.strip().lower()
    if wanted in known:
        return known[wanted]
    close = [known[k] for k in difflib.get_close_matches(wanted, known, 5, 0.6)]
    names = close or sorted(known.values(), key=str.lower)
    listed = ", ".join(names[:MAX_NAMES]) + (f" and {len(names) - MAX_NAMES:,} more" if len(names) > MAX_NAMES else "")
    raise UnknownValue(f"There is no '{value.strip()}' in '{column}'. {'Similar ones are' if close else 'It has'}: {listed}.")


def find_rows(text, table, dates):
    """The rows that meet a condition, and the ones where that can't be told because the value is
    missing, as two True/False columns."""
    time = _time_condition(text, table, dates)
    if time:
        column, test, periods = time
        return _in_time(dates[column], test, periods), dates[column].isna()

    found = take_column(text, table.columns)
    if found is None:
        names = ", ".join(map(str, table.columns))
        raise UnknownColumn(f"The condition '{text}' doesn't start with a column. The columns are: {names}. {CONDITION_HELP}")
    column, rest = found
    values = table[column]
    if BLANK_TEST.fullmatch(rest):
        return values.isna(), pd.Series(False, index=table.index)
    if match := CONTAINS.fullmatch(rest):
        part = match[2].strip().strip("\"'").lower()
        has = pd.Series([part in str(v).lower() for v in values], index=table.index, dtype=bool)
        return (~has if match[1] else has) & values.notna(), values.isna()

    try:
        rule = parse_rule(text, table.columns)
    except ValueError as e:
        if match := IS_VALUE.fullmatch(rest):  # "region is North" is how people say it
            return find_rows(f'"{column}" {"!=" if match[1] else "="} {match[2]}', table, dates)
        raise ValueError(f"The condition '{text}' couldn't be understood. {CONDITION_HELP}") from e
    if rule["check"] in ("in", "not in"):
        rule["values"] = {_as_written(v, column, values) for v in rule["values"]}
    elif rule["check"] == "compare":
        if any(kind == "number" for _sign, kind, _value in rule["comparisons"]) and pd.to_numeric(values, errors="coerce").isna().all():
            raise ValueError(f"'{column}' doesn't hold numbers, so '{text}' can't be checked.")
        rule["comparisons"] = [
            (sign, kind, _as_written(value, column, values) if kind == "text" else value) for sign, kind, value in rule["comparisons"]]
    applies, failed = check_rule(table, rule)
    return applies & ~failed, ~applies


def select_rows(conditions, table, dates):
    """The rows that meet every condition, as a True/False column, and what each condition did."""
    chosen, described = pd.Series(True, index=table.index), []
    for text in map(str.strip, conditions):
        meets, unknown = find_rows(text, table, dates)
        chosen &= meets
        described.append({"condition": text, "rows_that_meet_it": int(meets.sum())})
        if unknown.any():
            described[-1]["rows_left_out_because_blank"] = int(unknown.sum())
    return chosen, described


# ---------------------------------------------------------------- the question


def _read_groups(text, table, dates):
    dimension, rest = read_dimension(text.strip(), table, dates)
    found = [dimension]
    while match := re.match(r"(?:,|and\s)\s*(.+)", rest, re.IGNORECASE):
        dimension, rest = read_dimension(match[1], table, dates)
        found.append(dimension)
    return found, rest


def read_question(what, by, table, dates):
    """Returns (measures, groups, number to show). "total amount by month top 10", the way a chart
    is written, works in one go too."""
    measures, dimensions, top = [], [], None
    for text in what:
        measure, rest = read_measure(text.strip(), table)
        measures.append(measure)
        while match := re.match(r"(?:,|and\s)\s*(.+)", rest, re.IGNORECASE):
            measure, rest = read_measure(match[1], table)
            measures.append(measure)
        if match := re.match(r"by\s+(.+)", rest, re.IGNORECASE):
            found, rest = _read_groups(match[1], table, dates)
            dimensions += found
        if match := re.fullmatch(r"top\s+(\d+)", rest, re.IGNORECASE):
            top, rest = int(match[1]), ""
        if rest:
            raise ValueError(f"'{rest}' at the end of '{text}' couldn't be understood. {WHAT_HELP}")
    for text in by:
        found, rest = _read_groups(text, table, dates)
        if rest:
            raise ValueError(f"'{rest}' at the end of '{text}' couldn't be understood. Groups look like: region | month | year of ship_date")
        dimensions += found
    if len(dimensions) > 2:
        raise ValueError("Two groups are the most, such as month and region.")
    return measures or [{"kind": "rows"}], dimensions, top


# ---------------------------------------------------------------- the answer


def tidy(number):
    """Exact to four decimals. Smaller numbers keep four digits that mean something."""
    if number is None or pd.isna(number):
        return None
    number = float(number)
    if number.is_integer():
        return int(number)
    return round(number, 4) if abs(number) >= 1 else float(f"{number:.4g}")


def _overall(table, dates, measure):
    value = evaluate(table, dates, measure, [])
    if len(value):
        return tidy(value.iloc[0])
    return 0 if measure["kind"] in COUNTING or measure["kind"] == "total" and len(table) == 0 else None


def group_lines(table, dates, measures, dimensions):
    """One line per group with every measure, in the order of time, or with the biggest first.
    Returns (lines, names of the groups, names of the measures)."""
    keys, names = [], []
    for dimension in dimensions:
        column = dimension["column"]
        if "unit" in dimension:
            name = dimension["unit"] = trend_unit(dates[column]) if dimension["unit"] == "auto" else dimension["unit"]
            key = dates[column].dt.to_period(PERIODS[name])
        else:
            name, key = str(column), table[column].astype(object).where(table[column].notna(), BLANK)
        keys.append(key.rename(f"group {len(keys)}"))
        names.append(f"{name} of {column}" if name in names else name)
    lines = pd.concat([evaluate(table, dates, m, keys) for m in measures], axis=1, keys=range(len(measures)))
    timed = next((i for i, d in enumerate(dimensions) if "unit" in d), None)
    if timed is None:
        lines = lines.sort_values(0, ascending=False, kind="stable", na_position="last")
    elif len(keys) > 1:
        lines = lines.sort_index(level=timed, sort_remaining=False, kind="stable")
    elif keys[0].notna().any():
        # A month without any row had 0 rows and a total of 0. An average it doesn't have.
        gaps = pd.period_range(keys[0].min(), keys[0].max()).difference(pd.PeriodIndex(keys[0].dropna().unique()))
        lines = lines.reindex(lines.index.union(gaps)).sort_index()
        for i, measure in enumerate(measures):
            if measure["kind"] in COUNTING or measure["kind"] == "total":
                lines.loc[gaps, i] = 0
    frame = lines.index.to_frame(index=False)
    frame.columns = names
    for i, name in enumerate(names):
        frame[name] = [str(v) if i == timed else cell_text(v) or str(v) for v in frame[name]]
    columns = []
    for i, measure in enumerate(measures):
        label = measure_label(measure)
        columns.append(f"{label} (calculated)" if label in frame.columns else label)
        frame[columns[-1]] = lines[i].to_numpy()
    return frame, names, columns


def _about_time(lines, name, column, dimension, all_dates, dates):
    """Which periods the file covers only in part, and how the newest complete one did."""
    days, unit = all_dates[dimension["column"]], dimension["unit"]
    facts = {"period": unit, "date_column": str(dimension["column"])}
    undated = int(dates[dimension["column"]].isna().sum())
    if undated:
        facts["rows_without_a_date"] = undated
    # Goes by all rows of the file: a customer who bought nothing lately doesn't make a month incomplete.
    periods, complete = complete_periods(days, unit) if days.notna().any() else ([], [])
    cut_off = {str(p) for p in periods if p not in complete} & set(lines[name])
    if cut_off:
        facts["incomplete_periods"] = sorted(cut_off)
    finished = lines[~lines[name].isin(cut_off) & lines[column].notna()]
    if not lines[name].duplicated().any() and len(finished) >= 2:
        (before, value_before), (latest, value) = finished[[name, column]].iloc[-2:].itertuples(index=False)
        facts["latest_complete"] = {
            "period": latest, "value": tidy(value), "period_before": before, "value_before": tidy(value_before),
            "percent_change": round((value - value_before) / abs(value_before) * 100, 2) if value_before else None,
        }
    return facts


def _units(measures):
    """A key figure can have a unit of its own: 0.342 in % is 34.2%."""
    units = {measure_label(m): m["unit"] for m in measures if m.get("unit")}
    return {"units": units} if units else {}


def _groups(lines, names):
    return [{k: v if k in names else tidy(v) for k, v in line.items()} for line in lines.to_dict("records")]


def answer_question(table, all_dates, chosen, measures, dimensions, top=None, bottom=None):
    """Returns (report, everything that was calculated as a table)."""
    used, dates = table[chosen], {column: days[chosen] for column, days in all_dates.items()}
    overall = {measure_label(m): _overall(used, dates, m) for m in measures}
    if not dimensions:
        return {"overall": overall, **_units(measures)}, pd.DataFrame({"what": list(overall), "value": list(overall.values())})

    lines, names, columns = group_lines(used, dates, measures, dimensions)
    first, total = columns[0], next(iter(overall.values()))
    report = {"overall": overall, **_units(measures), "grouped_by": names, "measures": columns, "group_count": len(lines)}
    timed = next((i for i, d in enumerate(dimensions) if "unit" in d), None)
    if timed is not None:
        report.update(_about_time(lines, names[timed], first, dimensions[timed], all_dates, dates))
    # A share only means something if the parts add up to the whole and none of them is negative.
    if len(names) == 1 and measures[0]["kind"] in ADDITIVE and total and (lines[first].dropna() >= 0).all():
        lines["percent of all"] = (lines[first] / total * 100).round(2)
    is_ranked = bool(top or bottom)
    if is_ranked:
        # Orders without a customer aren't the best customer, however many there are.
        blank = lines[names].eq(BLANK).any(axis=1)
        if blank.any():
            report["blank_groups_left_out"] = _groups(lines[blank].head(3), names)
        lines = lines[~blank].sort_values(first, ascending=bool(bottom), kind="stable", na_position="last").head(top or bottom)
    report["order"] = f"{first}, {'lowest' if bottom else 'highest'} first" if is_ranked or timed is None else f"{names[timed]}, oldest first"
    # Too many for one look: then the newest periods, or the biggest groups.
    shown = lines.head(MAX_GROUPS) if is_ranked or timed is None else lines.tail(MAX_GROUPS)
    report["groups"] = _groups(shown, names)
    if len(lines) > len(shown):
        report["groups_not_listed"] = len(lines) - len(shown)
    return report, lines


def list_rows(listed, table, dates, chosen, sort=None, top=None, bottom=None):
    """The rows as they are in the file. Returns (report, all of them as a table)."""
    listed, order = listed[chosen], "as in the file"
    if sort:
        found = take_column(sort.strip(), table.columns)
        if found is None or found[1]:
            raise ValueError(f"There is no column called '{sort}'. The columns are: {', '.join(map(str, table.columns))}.")
        values = dates.get(found[0], table[found[0]])[chosen]
        listed = listed.loc[values.sort_values(ascending=bool(bottom), kind="stable", na_position="last").index]
        order = f"{found[0]}, {'lowest' if bottom else 'highest'} first"
    elif bottom:
        raise ValueError("--bottom needs --sort here, such as --sort amount --bottom 10.")
    listed = listed.head(top or bottom) if top or bottom else listed
    # A column with blanks holds its IDs as 5041.0. People know them as 5041.
    shown = [{str(k): tidy(v) if isinstance(v, float) else v for k, v in row.items()} for row in listed.head(MAX_ROWS).to_dict("records")]
    report = {"order": order, "rows": shown}
    if len(listed) > MAX_ROWS:
        report["rows_not_listed"] = len(listed) - MAX_ROWS
    return report, listed


def _save(path, name, result):
    """The whole result as a workbook, under the name the person gave it."""
    name = re.sub(r'[\x00-\x1f<>:"/\\|?*]', " ", re.sub(r"\.xlsx$", "", name, flags=re.IGNORECASE))
    name = re.sub(r"\s+", " ", name).strip(" .")[:80] or "result"
    folder = results_folder(path, "calculated")
    saved = os.path.join(folder, f"{name}.xlsx")
    write_workbook(saved, {"result": result})
    return {"output_folder": folder, "saved_file": saved}


def calculate_file(path, what=(), by=(), only=(), top=None, bottom=None, rows=False, sort=None, save=None):
    df, _duplicate_column_names, notes = open_table(path)
    if len(df) == 0:
        return {"file": path, "warning": "This file has columns but zero data rows - there is nothing to calculate yet.", **notes}

    table, dates = prepare(df)
    chosen, conditions = select_rows(only, table, dates)
    report = {"file": path, "row_count": len(df), "rows_used": int(chosen.sum())}
    if conditions:
        report["conditions"] = conditions
    if rows:
        insert_first(df, "row", source_row_numbers(path, len(df)))
        answer, result = list_rows(df, table, dates, chosen, sort, top, bottom)
    else:
        measures, dimensions, first_ones = read_question(what, by, table, dates)
        top = None if bottom else top or first_ones
        if (top or bottom) and not dimensions:
            raise ValueError("--top and --bottom rank groups or rows, so they need --by, such as --by customer, or --rows.")
        answer, result = answer_question(table, dates, chosen, measures, dimensions, top, bottom)
    saved = _save(path, save, result) if save else {}
    return {**report, **answer, **saved, **notes}


def main(argv):
    parser = CommandLine(
        "calculate.py",
        "<path-to-file> [--what <measure>] [--by <column or period>] [--only <condition>] [--top <n> | --bottom <n>] "
        "[--rows] [--sort <column>] [--save <name>]",
    )
    parser.add_argument("--what", action="append", default=[])
    parser.add_argument("--by", action="append", default=[])
    parser.add_argument("--only", action="append", default=[])
    parser.add_argument("--top", type=int)
    parser.add_argument("--bottom", type=int)
    parser.add_argument("--rows", action="store_true")
    parser.add_argument("--sort")
    parser.add_argument("--save")
    args = parser.parse_args(argv)
    if args.top is not None and args.bottom is not None:
        parser.error("--top and --bottom can't be used together")
    if any(n is not None and n < 1 for n in (args.top, args.bottom)):
        parser.error("--top and --bottom need a number from 1 upwards")
    if args.rows and (args.what or args.by):
        parser.error("--rows shows the rows themselves, so it can't be used with --what or --by")
    if args.sort and not args.rows:
        parser.error("--sort belongs to --rows. Groups are ranked with --top or --bottom")

    path = resolve_input_path(args.files, os.getcwd(), script_name="calculate.py")
    report = calculate_file(path, args.what, args.by, args.only, args.top, args.bottom, args.rows, args.sort, args.save)
    if not args.files:
        report["used_last_gathered_file"] = path
    return report


if __name__ == "__main__":
    run_command(main)
