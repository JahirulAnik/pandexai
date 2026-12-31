"""The finished numbers of a chart, for files that can't calculate by themselves: slides, documents and mails. The
page of a dashboard works them out on its own (viewOf in dashboard_page.js), and tests compare the two."""
import pandas as pd
from comparer import PERIODS, cell_text, complete_periods
from forecaster import go_on
from pivoter import LAST, MONTHS, Pivot, in_words
from visuals import (
    BLANK,
    MAX_SERIES,
    PARTS_OF,
    UNITS,
    _between,
    _dates_for,
    _in_order,
    _is_additive,
    _measures_of,
    _tables_of,
    dimension_label,
    evaluate,
    main_date,
    measure_label,
    places_of,
    this_year,
    trend_unit,
)

MOST_GROUPS, MOST_BLOCKS, MOST_LINES = 10, 24, 500
A_YEAR = {"week": 52, "month": 12, "quarter": 4, "year": 1}


def view_of(visual, table, dates):
    """{"kind", ...}. A card has a value, "time" and "groups" have names and series, "grid" has a head, rows and
    totals. Units are the ones of the measures if the chart has none."""
    if visual["type"] == "text":
        return {"kind": "text", "words": visual["words"]}
    whole_dates = dates
    if hasattr(table, "belongs"):
        table, dates = table.part({t for m in _measures_of(visual) for t in _tables_of(m)})
    first = visual["measures"][0]
    unit, by = visual["unit"] or first.get("unit"), visual["by"]
    if visual["type"] == "card":
        return {**_card(visual, table, dates), "unit": unit}
    if visual["type"] == "spread":
        return _spread(table, first)
    if visual["type"] == "pivot":
        return _pivot(table, dates, visual)
    if visual["type"] == "scatter":
        return _scatter(visual, table, dates)
    if visual["type"] == "table":
        return _table(visual, table, dates, whole_dates)
    if visual["type"] in ("matrix", "heatmap"):
        return _matrix(visual, table, dates)
    if "unit" in by[0]:
        return {**(_course(visual, table, dates) if len(by) == 1 else _split_course(visual, table, dates)), "unit": "%" if visual["change"] else unit}
    return {**_groups(visual, table, dates), "unit": unit}


def _number(value):
    return None if value is None or pd.isna(value) else float(value)


def _whole(table, dates, measure):
    found = evaluate(table, dates, measure, []) if len(table) else []
    return _number(found.iloc[0]) if len(found) else None


def _counts_from_zero(measure):
    return _is_additive(measure) or measure["kind"] == "different"


# ---------------------------------------------------------------- over time


def unit_of(dimension, days):
    """What the periods of a chart are: a month chart of one month goes on to weeks or days."""
    unit = trend_unit(days) if dimension["unit"] == "auto" else dimension["unit"]
    known = days.dropna()
    while unit != "day" and len(known) and len(pd.period_range(known.min(), known.max(), freq=PERIODS[unit])) < 3:
        unit = UNITS[UNITS.index(unit) - 1]
    return unit


def over_time(table, dates, measure, column, unit):
    """The number of every period, also of those without any row: a week without an order had a total of 0,
    but an average it doesn't have. Returns (series, the finished periods)."""
    days = dates[column]
    if hasattr(table, "belongs"):
        days = days[table.belongs.isin(_tables_of(measure))]
    if not days.notna().any():
        return pd.Series(dtype=float), set()
    values = evaluate(table, dates, measure, [dates[column].dt.to_period(PERIODS[unit])])
    known = days.dropna()
    everything = pd.period_range(known.min(), known.max(), freq=PERIODS[unit])
    values = values.reindex(everything)
    return (values.fillna(0.0) if _counts_from_zero(measure) else values).astype(float), set(complete_periods(days, unit)[1])


def _a_year_before(period, unit):
    return (period.start_time - pd.DateOffset(years=1)).to_period("D") if unit == "day" else period - A_YEAR[unit]


def _course(visual, table, dates):
    measure, [dimension] = visual["measures"][0], visual["by"]
    column = dimension["column"]
    unit = unit_of(dimension, _dates_for({"measures": _measures_of(visual)}, dimension, table, dates))
    values, complete = over_time(table, dates, measure, column, unit)

    def treated(series):
        if visual["run"] == "year":
            series = series.groupby(series.index.year).cumsum()
        elif visual["run"]:
            series = series.cumsum()
        return series.rolling(visual["smooth"]).mean() if visual["smooth"] else series

    before, against = None, None
    if visual["against"]:
        against = over_time(table, dates, visual["against"], column, unit)[0]
        everything = values.index.union(against.index)
        values, against = values.reindex(everything), treated(against.reindex(everything))
        before = against
    plain, values = values, treated(values)
    if visual["versus"] == "year":
        earlier = {p: _a_year_before(p, unit) for p in values.index}
        old = treated(pd.Series([plain.get(earlier[p]) if earlier[p] in complete else None for p in values.index], index=values.index, dtype=float)) if visual["run"] != "year" else pd.Series(
            [values.get(earlier[p]) if earlier[p] in complete else None for p in values.index], index=values.index, dtype=float)
        before = old
    if visual["change"]:
        base = before if before is not None else values.shift(1)
        values, before = (values - base) / base.abs().where(base != 0), None
    names = [in_words(p, unit) for p in values.index]
    series = [{"name": _capital(measure_label(measure)), "values": [_number(v) for v in values]}]
    if before is not None:
        series.append({"name": _capital(measure_label(visual["against"])) if visual["against"] else "A year before", "role": "before", "values": [_number(v) for v in before]})
    view = {"kind": "time", "period": unit, "names": names, "short": [_short_name(p, unit) for p in values.index], "complete": [p in complete for p in values.index], "series": series}
    if visual["ahead"] and len(plain):
        past, _open, found = go_on(plain, dates[column], unit, None if visual["ahead"] == "auto" else visual["ahead"], _is_additive(measure))
        if found:
            periods = [pd.Period(p, freq=PERIODS[unit]) if unit != "week" else pd.Period(p.split("/")[0], freq=PERIODS[unit]) for p in found["periods"]]
            known = list(values.index)
            for period in [p for p in periods if p not in values.index]:
                known.append(period)
                view["names"].append(in_words(period, unit))
                view["short"].append(_short_name(period, unit))
                view["complete"].append(False)
            series[0]["values"] += [None] * (len(known) - len(series[0]["values"]))
            for role, name in (("values", "Forecast"), ("low", "Low"), ("high", "High")):
                guessed = dict(zip(periods, found[role]))
                series.append({"name": name, "role": {"values": "forecast"}.get(role, role), "values": [guessed.get(p) for p in known]})
    return view


def _short_name(period, unit):
    """(year, "Jan"): below an axis the year is only written once for all its months."""
    if unit == "year":
        return None, str(period.year)
    if unit == "quarter":
        return str(period.year), f"Q{period.quarter}"
    month = MONTHS[period.start_time.month - 1][:3]
    return str(period.start_time.year), month if unit == "month" else f"{period.start_time.day} {month}"


def _split_course(visual, table, dates):
    measure, [time, split] = visual["measures"][0], visual["by"]
    unit, column = unit_of(time, _dates_for(visual, time, table, dates)), time["column"]
    everything, complete = over_time(table, dates, measure, column, unit)
    series = []
    for name, rows in _parts(table, dates, measure, split["column"]):
        part = table.kept(rows) if hasattr(table, "belongs") else table[rows]
        found = evaluate(part, {c: d[rows] for c, d in dates.items()}, measure, [dates[column][rows].dt.to_period(PERIODS[unit])]) if rows.any() else pd.Series(dtype=float)
        values = found.reindex(everything.index)
        series.append({"name": name, "values": [_number(v) for v in (values.fillna(0.0) if _counts_from_zero(measure) else values)], **({"role": "rest"} if name == "Other" else {})})
    return {"kind": "time", "period": unit, "names": [in_words(p, unit) for p in everything.index], "short": [_short_name(p, unit) for p in everything.index], "complete": [p in complete for p in everything.index], "series": [s for s in series if any(s["values"])], "split": dimension_label(split)}


def _labels(table, column):
    values = table[column]
    return values.map(lambda v: cell_text(v) or str(v), na_action="ignore").astype(object).where(values.notna(), BLANK)


def _parts(table, dates, measure, column):
    """The values that get a color of their own, the biggest ones, and the rest together."""
    labels = _labels(table, column)
    if len(labels.unique()) <= MAX_SERIES:
        order = _sorted_labels(table, column, labels.unique())
        return [(name, labels == name) for name in order]
    sizes = evaluate(table, dates, measure, [labels]) if _is_additive(measure) else labels.value_counts()
    biggest = set(sizes.sort_values(ascending=False, kind="stable").head(MAX_SERIES).index)
    return [*((name, labels == name) for name in _sorted_labels(table, column, biggest)), ("Other", ~labels.isin(biggest))]


def _sorted_labels(table, column, wanted):
    values, _ordered = _in_order(column, list(table[column].dropna().unique()))
    return [name for name in [*dict.fromkeys(cell_text(v) or str(v) for v in values), BLANK] if name in set(wanted)]


# ---------------------------------------------------------------- groups


def _ranked(table, dates, measure, column, ordered_names):
    """[(name, value)], in the order that means something, or with the biggest first."""
    found = evaluate(table, dates, measure, [_labels(table, column)]) if len(table) else pd.Series(dtype=float)
    names = _sorted_labels(table, column, found.index)
    if not ordered_names:
        names.sort(key=lambda n: -found[n])
    return [(n, float(found[n])) for n in names]


def _is_ordered(table, column):
    return _in_order(column, list(table[column].dropna().unique()))[1]


def _groups(visual, table, dates):
    measure, by = visual["measures"][0], visual["by"]
    column, view = by[0]["column"], {"kind": "groups", "by": dimension_label(by[0])}
    if visual["type"] in ("share", "donut"):
        parts = [(name, _whole(table[rows], {c: d[rows] for c, d in dates.items()}, measure) or 0.0) for name, rows in _parts(table, dates, measure, column)]
        return {**view, "names": [n for n, _v in parts], "series": [{"name": _capital(measure_label(measure)), "values": [v for _n, v in parts]}], "whole": sum(v for _n, v in parts)}
    earlier, ordered, main = None, _is_ordered(table, column), main_date(dates) if dates else None
    if visual["versus"] == "year":
        now, before = this_year(dates[main])
        view["days"] = [f"{in_words(pd.Period(a, 'D'), 'day')} to {in_words(pd.Period(b, 'D'), 'day')}" for a, b in (now, before)]
        earlier = dict(_ranked(*_between(table, dates, main, before), measure, column, ordered))
        table, dates = _between(table, dates, main, now)
    elif visual["against"]:
        earlier = dict(_ranked(table, dates, visual["against"], column, ordered))
    ranked = _ranked(table, dates, measure, column, ordered)
    if earlier and _counts_from_zero(measure):
        ranked += [(n, 0.0) for n in earlier if n not in dict(ranked)]
    if visual["type"] == "map":
        found = places_of(column, table)
        limit = 24 if len(ranked) > 25 else len(ranked)
        view["lost"] = found["missing"][:20]
    else:
        limit = visual["top"] or (MOST_BLOCKS if visual["type"] == "treemap" or ordered else MOST_GROUPS)
    shown = ranked[:limit] if len(ranked) > limit + 1 or visual["top"] else ranked
    names = [n for n, _v in shown]
    view.update(names=names, hidden=len(ranked) - len(shown), whole=sum(v for _n, v in ranked) if _is_additive(measure) else None)
    if len(by) == 2:
        labels, series = _labels(table, column), []
        for name, rows in _parts(table, dates, measure, by[1]["column"]):
            found = evaluate(table[rows], {c: d[rows] for c, d in dates.items()}, measure, [labels[rows]]) if rows.any() else pd.Series(dtype=float)
            series.append({"name": name, "values": [float(found.get(n, 0.0)) for n in names], **({"role": "rest"} if name == "Other" else {})})
        return {**view, "series": series, "split": dimension_label(by[1])}
    series = [{"name": _capital(measure_label(measure)), "values": [v for _n, v in shown]}]
    if earlier is not None:
        series.append({"name": _capital(measure_label(visual["against"])) if visual["against"] else "A year before", "role": "before", "values": [earlier.get(n) for n in names]})
    return {**view, "series": series}


# ---------------------------------------------------------------- single numbers and tables


def _card(visual, table, dates):
    measure, view = visual["measures"][0], {"kind": "card"}
    main = main_date(dates) if dates else None
    if visual["against"]:
        value, old = _whole(table, dates, measure), _whole(table, dates, visual["against"])
        return {**view, "value": value, "before": old, "compared_with": measure_label(visual["against"]), "percent": _percent(value, old)}
    if visual["versus"] and main is not None:
        now, before = this_year(dates[main])
        value, old = (_whole(*_between(table, dates, main, span), measure) for span in (now, before))
        return {**view, "value": value, "before": old, "compared_with": "the same days a year before", "percent": _percent(value, old)}
    view["value"] = _whole(table, dates, measure)
    if visual["goal"]:
        view["goal"] = visual["goal"]
    if main is None or not dates[main].notna().any():
        return view
    unit = trend_unit(dates[main])
    values, complete = over_time(table, dates, measure, main, unit)
    finished = [(p, v) for p, v in values.items() if p in complete and not pd.isna(v)]
    view["past"] = [float(v) for _p, v in finished][-24:]
    if len(finished) >= 2:
        (old_period, old), (period, value) = finished[-2:]
        view.update(period=in_words(period, unit), latest=float(value), before=float(old), compared_with=in_words(old_period, unit), percent=_percent(value, old))
    return view


def _percent(value, old):
    return None if value is None or not old else (value - old) / abs(old) * 100


def _table(visual, table, dates, whole_dates):
    measures, [dimension] = visual["measures"], visual["by"]
    units = [visual["unit"] or m.get("unit") for m in measures]
    if visual["versus"] or visual["run"] or visual["change"] or visual["smooth"]:
        columns, names, shown_units = [], None, []
        for m, unit in zip(measures, units):
            view = (_course if "unit" in dimension else _groups)({**visual, "type": "columns", "measures": [m], "top": 10**6 if "unit" not in dimension else None}, table, dates)
            names = names or view["names"]
            for s in view["series"]:
                columns.append((s["name"], dict(zip(view["names"], s["values"]))))
                shown_units.append("%" if visual["change"] else unit)
            if len(view["series"]) == 2:
                now, old = (s["values"] for s in view["series"])
                columns.append(("Change", {n: (_percent(a, b) or 0) / 100 if b else None for n, a, b in zip(view["names"], now, old)}))
                shown_units.append("%")
        names = names[:visual["top"]] if visual["top"] and "unit" not in dimension else names
        return {"kind": "grid", "head": [_capital(dimension_label(dimension)), *(n for n, _v in columns)], "rows": [[n, *(values.get(n) for _c, values in columns)] for n in names], "units": shown_units, "hidden": 0}
    if "unit" in dimension:
        unit = unit_of(dimension, _dates_for(visual, dimension, table, dates))
        found = [over_time(table, dates, m, dimension["column"], unit)[0] for m in measures]
        periods = sorted(set().union(*(set(f.dropna().index) for f in found)))
        periods = [p for p in periods if any(p in evaluate(table, dates, m, [dates[dimension["column"]].dt.to_period(PERIODS[unit])]).index for m in measures)] if len(periods) <= MOST_LINES else periods
        rows = [[in_words(p, unit), *(_number(f.get(p)) for f in found)] for p in periods]
        head = _capital(unit)
    else:
        column = dimension["column"]
        ranked = _ranked(table, dates, measures[0], column, _is_ordered(table, column))
        others = [dict(_ranked(table, dates, m, column, True)) for m in measures[1:]]
        rows, head = [[n, v, *(o.get(n) for o in others)] for n, v in ranked], _capital(dimension_label(dimension))
    shown = rows[:visual["top"] or MOST_LINES]
    return {"kind": "grid", "head": [head, *(_capital(measure_label(m)) for m in measures)], "rows": shown, "total": ["All", *(_whole(table, dates, m) for m in measures)], "units": units, "hidden": len(rows) - len(shown)}


def _matrix(visual, table, dates):
    """Heatmaps and tables with totals, both as a pivot table of one thing against another."""
    down, across = visual["by"]
    if "unit" in down:
        down = {**down, "unit": unit_of(down, _dates_for(visual, down, table, dates))}
    pivot = Pivot(table, dates, {**visual, "type": "pivot", "by": [down, across], "across": 1, "part": None, "order": None, "top": None})
    ordered = "unit" in down or _is_ordered(table, down["column"])
    rows = [r["path"] for r in pivot.rows if "unit" not in down or r["path"][0] != LAST]
    if visual["type"] == "matrix" and not ordered:
        rows.sort(key=lambda path: -(pivot.plain(path, (), 0) or 0))
    most, columns = (visual["top"] or 60 if visual["type"] == "matrix" else 12), [c["path"] for c in pivot.columns][:12]
    shown = rows[-most:] if ordered and visual["type"] == "matrix" else rows[:most]
    totals = visual["type"] == "matrix"
    cells = [[pivot.label(0, r[0]), *(pivot.plain(r, c, 0) for c in columns), *([pivot.plain(r, (), 0)] if totals else [])] for r in shown]
    unit = visual["unit"] or visual["measures"][0].get("unit")
    return {
        "kind": "grid", "heat": not totals, "head": ["", *(pivot.label(1, c[0]) for c in columns), *(["All"] if totals else [])], "rows": cells, "units": [unit] * (len(columns) + totals),
        **({"total": ["All", *(pivot.plain((), c, 0) for c in columns), pivot.plain((), (), 0)]} if totals else {}), "hidden": len(rows) - len(shown) + len(pivot.columns) - len(columns)}


def _pivot(table, dates, visual):
    pivot = Pivot(table, dates, visual)
    columns = [*(c["path"] for c in pivot.columns), ()] if visual["across"] else [()]
    names = [_capital(measure_label(m)) for m in visual["measures"]]

    def head(path, m):
        text = " ".join(pivot.label(pivot.split + i, code) for i, code in enumerate(path)) or ("All" if visual["across"] else "")
        return ", ".join(filter(None, [text, names[m] if len(names) > 1 or not visual["across"] else ""]))

    def line(path):
        return [pivot.value(path, c, m) for c in columns for m in range(len(names))]

    shown = pivot.rows[:MOST_LINES]
    return {
        "kind": "grid", "head": [_capital(", ".join(pivot.heads()[:pivot.split])), *(head(c, m) for c in columns for m in range(len(names)))], "rows": [[pivot.label(r["level"] - 1, r["path"][-1]), *line(r["path"])] for r in shown],
        "levels": [r["level"] - 1 for r in shown], "groups": [r["is_group"] for r in shown], "total": ["All", *line(())], "units": [pivot.unit(m) for _c in columns for m in range(len(names))], "hidden": len(pivot.rows) - len(shown) + pivot.hidden}


def _scatter(visual, table, dates):
    a, b = visual["measures"]
    column = visual["by"][0]["column"]
    across, up = (dict(_ranked(table, dates, m, column, True)) for m in (a, b))
    points = sorted(((n, x, up[n]) for n, x in across.items() if n in up), key=lambda p: -p[1])
    most = visual["top"] or 500
    return {"kind": "scatter", "points": points[:most], "heads": [_capital(measure_label(a)), _capital(measure_label(b))], "units": [visual["unit"] or m.get("unit") for m in (a, b)], "by": dimension_label(visual["by"][0]), "hidden": max(0, len(points) - most)}


def _spread(table, measure):
    """How often which amounts are in the file, in steps that are easy to read."""
    import math

    values = sorted(table[measure["column"]].dropna().astype(float))
    if not values:
        return {"kind": "spread", "bins": []}
    low, high = values[0], values[-1]
    rough = (high - low) / min(24, max(5, math.ceil(math.sqrt(len(values))))) or 1
    power = 10 ** math.floor(math.log10(rough))
    step = next((f * power for f in (1, 2, 2.5, 5, 10) if f * power >= rough * 0.999), 10 * power)
    if all(v.is_integer() for v in values):
        step = max(1, round(step))
    start = math.floor(low / step + 1e-9)
    count = math.floor(high / step + 1e-9) - start + 1
    bins = [[float(f"{(start + i) * step:.12g}"), float(f"{(start + i + 1) * step:.12g}"), 0] for i in range(count)]
    for v in values:
        bins[min(count - 1, math.floor(v / step + 1e-9) - start)][2] += 1
    return {"kind": "spread", "bins": bins, "name": _capital(measure_label({"kind": "average", "column": measure["column"]}).replace("average ", ""))}


def _capital(text):
    return text[:1].upper() + text[1:]


def title_of(visual):
    """The heading of a chart, as the page writes it."""
    if visual["title"]:
        return visual["title"]
    if visual["type"] == "text":
        return ""
    if visual["type"] == "spread":
        return f"Spread of {measure_label({'kind': 'total', 'column': visual['measures'][0]['column']})[6:]}"
    names, by = [measure_label(m) for m in visual["measures"]], visual["by"]
    split = len(by) - visual["across"]
    what = f"{names[0]} and {names[1]}" if visual["type"] == "scatter" else ", ".join(names) if visual["type"] == "pivot" else "overview" if len(names) > 1 else names[0]
    text = what + (f" by {' and '.join(map(dimension_label, by[:split]))}" if by[:split] else "") + (f" for each {' and '.join(map(dimension_label, by[split:]))}" if visual["across"] else "")
    more = [
        {"year": "added up within the year", "all": "added up"}.get(visual["run"]), f"average of {visual['smooth']} periods" if visual["smooth"] else None,
        f"compared with {measure_label(visual['against'])}" if visual["against"] else "compared with last year" if visual["versus"] and not visual["change"] else None, "with a forecast" if visual["ahead"] else None, "in shares" if visual["part"] or visual["type"] == "share" and len(by) == 2 else None]
    text = ", ".join([text, *filter(None, more)])
    return _capital(f"growth of {text}" if visual["change"] else text)


__all__ = ["PARTS_OF", "over_time", "title_of", "view_of"]
