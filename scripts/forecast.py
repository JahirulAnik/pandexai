import os

import pandas as pd
from calculate import _time_condition, select_rows, tidy
from clean import CommandLine, open_table, resolve_input_path, results_folder, run_command, write_workbook
from comparer import PERIODS
from dashboard import plain_page
from forecaster import FEWEST, MOST_STEPS, SEASON, USUAL_STEPS, by_period, go_on, tried_out, usual_course, without_gaps
from visuals import (
    _is_additive,
    evaluate,
    main_measure,
    measure_label,
    parse_visual,
    prepare,
    suggest_dashboard,
    trend_unit,
)

# How a number will probably go on. The guess is honest about itself: it comes with the range in which most
# results should lie, and with how far off it would have been in the past.

SHOWN = 36


def forecast_file(path, what=None, per=None, steps=None, only=()):
    df, _duplicate_column_names, notes = open_table(path)
    if len(df) == 0:
        return {"file": path, "warning": "This file has columns but zero data rows - there is nothing to go by yet.", **notes}
    table, dates = prepare(df)
    if not dates:
        raise ValueError("There is no date column in this file, so there is nothing that could go on.")
    chosen, conditions = select_rows(only, table, dates)
    if not chosen.any():
        raise ValueError("No row meets the condition, so there is nothing to go by.")
    # The past is as long as the file: a customer who bought nothing lately doesn't end it. A condition about
    # the time does.
    all_dates = {c: d[chosen] for c, d in dates.items()} if any(_time_condition(c.strip(), table, dates) for c in only) else dates
    attrs, table, dates = table.attrs, table[chosen], {c: d[chosen] for c, d in dates.items()}
    table.attrs.update(attrs)
    text = what or main_measure(table, dates)
    visual = parse_visual((text if " by " in f" {text}" else f"{text} by {per or 'date'}") + f" forecast {steps or ''}".rstrip(), table, dates)
    if visual["type"] != "line" or len(visual["by"]) != 1:
        raise ValueError(f"'{text}' isn't one number over time. A forecast looks like: total amount by month")
    measure, [dimension] = visual["measures"][0], visual["by"]
    column, unit = dimension["column"], dimension["unit"] if dimension["unit"] != "auto" else per if per in PERIODS else trend_unit(dates[dimension["column"]])
    dimension["unit"], steps = unit, min(steps or USUAL_STEPS[unit], MOST_STEPS)
    visual["ahead"] = steps
    label, adds_up = measure_label(measure), _is_additive(measure)
    past, unfinished, found = go_on(by_period(evaluate, table, dates, measure, column, unit), all_dates[column], unit, steps, adds_up)
    report = {"file": path, "row_count": len(df), "rows_used": len(table), **({"conditions": conditions} if conditions else {}), "what": label, **({"unit": measure["unit"]} if measure.get("unit") else {}), "per": unit, "steps": steps, "date_column": str(column)}
    if undated := int(dates[column].isna().sum()):
        report["rows_without_a_date"] = undated
    if not found:
        raise ValueError(f"There are {len(past)} finished {unit}s in this file, and that is too little for a forecast. It takes {FEWEST} at least. Try a shorter period, such as --per week.")

    values = without_gaps([v for _p, v in past])
    tried = tried_out(values, unit, steps)
    lines = [{"period": p, "value": tidy(v), "low": tidy(a), "high": tidy(b)} for p, v, a, b in zip(found["periods"], found["values"], found["low"], found["high"])]
    report.update(
        past=[{"period": p, "value": tidy(v)} for p, v in past[-SHOWN:]], finished_periods=len(past), **({"unfinished": unfinished} if unfinished else {}),
        forecast=lines, **_together(lines[-steps:], dict(past), unit, adds_up), season_found=found["season"], usual_course=usual_course(found, past, unit),
        tried_out={"times": tried["times"], "periods_each": tried["steps"], "percent_off": round(tried["off"] * 100, 1), "percent_off_if_simply_the_same_as_before": round(tried["simple_off"] * 100, 1), "percent_inside_the_range": round(tried["inside"] * 100)} if tried else None,
    )
    if not found["season"] and SEASON[unit] > 1 and len(past) < 2 * SEASON[unit]:
        report["too_short_for_a_season"] = True
    folder = results_folder(path, "forecast")
    saved = os.path.join(folder, "forecast.xlsx")
    _save(saved, label, past, unfinished, by_period(evaluate, table, dates, measure, column, unit), lines)
    page = os.path.join(folder, "forecast.html")
    filters = [c for c in suggest_dashboard(table, dates)[1] if c in map(str, table.columns)][:3]
    with open(page, "w", encoding="utf-8", newline="\n") as f:
        f.write(plain_page(table, dates, [{**visual, "size": "full"}], [c for c in table.columns if str(c) in filters], title=f"{label[:1].upper()}{label[1:]}, with a forecast", source=path))
    return {**report, "output_folder": folder, "forecast_file": saved, "page_file": page, **notes}


def _together(lines, past, unit, adds_up):
    """The coming periods next to the same ones a year before, or to as many before them."""
    season, periods = SEASON[unit], [pd.Period(line["period"]) for line in lines]
    for name, back in (("the same time a year before", {"day": 364, "week": 52, "month": 12, "quarter": 4, "year": 1}[unit]), ("the time right before", len(lines))):
        before = [past.get(str(p - back)) for p in periods]
        if all(v is not None for v in before) and (season > 1 or back == len(lines) or unit == "year"):
            break
    else:
        return {}
    size = 1 if adds_up else len(lines)
    now, old = sum(line["value"] for line in lines) / size, sum(before) / size
    return {"together": {"from": lines[0]["period"], "to": lines[-1]["period"], "is": "total" if adds_up else "average", "value": tidy(now), "before": tidy(old), "compared_with": name, "percent_change": round((now - old) / abs(old) * 100, 1) if old else None}}


def _save(path, label, past, unfinished, numbers, lines):
    """All of it as a workbook, with a chart that can be changed there."""
    from openpyxl import load_workbook
    from openpyxl.chart import LineChart, Reference

    known = dict(past)
    if unfinished:
        known[unfinished] = numbers.get(pd.Period(unfinished))
    guessed = {line["period"]: line for line in lines}
    label = label if label not in ("period", "forecast", "low", "high") else f"{label} (known)"
    rows = [{"period": p, label: known.get(p), **{k: guessed.get(p, {}).get(k) for k in ("forecast", "low", "high")}, **({"forecast": guessed[p]["value"]} if p in guessed else {})} for p in dict.fromkeys([*known, *guessed])]
    write_workbook(path, {"forecast": pd.DataFrame(rows)})
    book = load_workbook(path)
    sheet, chart = book["forecast"], LineChart()
    chart.add_data(Reference(sheet, min_col=2, max_col=5, min_row=1, max_row=len(rows) + 1), titles_from_data=True)
    chart.set_categories(Reference(sheet, min_col=1, min_row=2, max_row=len(rows) + 1))
    chart.width, chart.height, chart.title = 26, 12, None
    for series, color, dash in zip(chart.series, ("0C7A74", "C4502B", "B9C9C5", "B9C9C5"), (None, "dash", "sysDot", "sysDot")):
        series.graphicalProperties.line.solidFill, series.graphicalProperties.line.dashStyle, series.smooth = color, dash, False
    chart.x_axis.delete = chart.y_axis.delete = False
    sheet.add_chart(chart, "G2")
    book.save(path)


def main(argv):
    parser = CommandLine("forecast.py", "<path-to-file> [--what <measure>] [--per <day|week|month|quarter|year>] [--steps <n>] [--only <condition>]")
    parser.add_argument("--what")
    parser.add_argument("--per", choices=list(PERIODS))
    parser.add_argument("--steps", type=int)
    parser.add_argument("--only", action="append", default=[])
    args = parser.parse_args(argv)
    if args.steps is not None and args.steps < 1:
        parser.error("--steps needs a number from 1 upwards")
    path = resolve_input_path(args.files, os.getcwd(), script_name="forecast.py")
    report = forecast_file(path, args.what, args.per, args.steps, args.only)
    if not args.files:
        report["used_last_gathered_file"] = path
    return report


if __name__ == "__main__":
    run_command(main)
