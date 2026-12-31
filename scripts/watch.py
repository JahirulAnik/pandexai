"""One number and how it went on over time. This is what an alert looks at."""
import pandas as pd
from calculate import tidy
from clean import open_table
from comparer import PERIODS, complete_periods
from dashboard import connect_files
from model import restrict
from visuals import MAX_PACKED_ROWS, PARTS_OF, _is_additive, evaluate, measure_label, parse_visual, prepare

SHOWN = 60
ENOUGH = 8  # so many periods are needed to say what is usual


def watched(path, what, only=(), per=None, given=None):
    """The newest value of something written like a key figure ("total amount"), and with per ("week")
    its value in every week. given are the linked tables, as for a dashboard."""
    df, _names, _notes = open_table(path)
    if len(df) == 0:
        raise ValueError("This file has no rows yet.")
    table, dates = prepare(df)
    paths = [path, *(t["file"] for t in given["tables"])] if given else [path]
    model = connect_files(paths, table, dates, given)
    visual = parse_visual(f"{what} by {per}" if per else what, model or table, model.dates if model else dates)
    if len(visual["measures"]) != 1 or visual["type"] == "text" or not per and visual["by"]:
        raise ValueError(f"'{what}' isn't a single number.")
    if model:
        table, dates, [visual] = model.gather([visual], PARTS_OF, True, MAX_PACKED_ROWS)
    if only:
        table, dates = restrict(table, dates, only)
    measure = visual["measures"][0]
    found = {"what": measure_label(measure), "rows": len(table), "adds_up": bool(_is_additive(measure)), **({"unit": measure["unit"]} if measure.get("unit") else {})}
    if not per:
        whole = evaluate(table, dates, measure, []) if len(table) else []
        return {**found, "value": tidy(whole.iloc[0]) if len(whole) else 0 if found["adds_up"] else None, "periods": []}

    days = dates[visual["by"][0]["column"]]
    if not days.notna().any():
        return {**found, "value": None, "periods": []}
    values = evaluate(table, dates, measure, [days.dt.to_period(PERIODS[per])])
    periods, complete = complete_periods(days, per)
    # A week without an order had a total of 0. An average it doesn't have.
    everything = pd.period_range(min(periods), max(periods))
    if found["adds_up"] or measure["kind"] == "different":
        values = values.reindex(everything).fillna(0)
    first, last = (min(complete), max(complete)) if complete else (None, None)
    listed = [{"period": str(p), "value": tidy(v), "complete": bool(complete) and first <= p <= last} for p, v in values.sort_index().items()][-SHOWN:]
    finished = [p for p in listed if p["complete"] and p["value"] is not None]
    return {**found, "value": finished[-1]["value"] if finished else None, "period": finished[-1]["period"] if finished else None, "periods": listed, "usual": usual_range([p["value"] for p in finished[:-1]])}


def usual_range(values):
    """Between which values something usually is, going by the middle half of them. A few odd weeks in the
    past don't change it. None if there is too little to tell."""
    if len(values) < ENOUGH:
        return None
    known = pd.Series(values, dtype=float)
    low, high = known.quantile(0.25), known.quantile(0.75)
    width = max(high - low, abs(known.median()) * 0.05)
    return [tidy(low - 1.8 * width), tidy(high + 1.8 * width)]
