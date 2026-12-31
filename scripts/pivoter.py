"""Pivot tables: a number for each group of rows and of columns, and for everything above them. Each total is
calculated from the rows again, so an average of the whole is one, and not an average of averages."""
import pandas as pd
from comparer import PERIODS, cell_text
from visuals import BLANK, _in_order, _is_additive, evaluate, is_cyclic, measure_label, pretty, trend_unit

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
UNDATED = "(no date)"
LAST = 10**9


class Pivot:
    """rows and columns are the groups in the order they are shown, as {"level", "path"}. value(row path,
    column path, number of the measure) is what stands in a cell. The empty path means everything."""

    def __init__(self, table, dates, visual):
        self.visual, self.measures, self.split = visual, visual["measures"], len(visual["by"]) - visual["across"]
        keys, names = [], []
        for dimension in visual["by"]:
            key, name = _key_of(table, dates, visual["by"], dimension)
            keys.append(key.rename(len(keys)))
            names.append(name)
        self.names, self.cells, self.hidden = names, {}, 0
        for r in range(self.split + 1):
            for c in range(visual["across"] + 1):
                chosen = [*keys[:r], *keys[self.split:self.split + c]]
                for m, measure in enumerate(self.measures):
                    for key, value in evaluate(table, dates, measure, chosen).items():
                        path = () if not chosen else key if isinstance(key, tuple) else (key,)
                        self.cells[path[:r], path[r:], m] = float(value)
        found = _paths(table, keys[:self.split], self.measures), _paths(table, keys[self.split:], self.measures)
        self.rows, self.columns = self._list(found[0], True), self._list(found[1], False)

    def plain(self, row, column, measure):
        return self.cells.get((row, column, measure))

    def value(self, row, column, measure):
        own, part = self.plain(row, column, measure), self.visual["part"]
        if not part or own is None or not _is_additive(self.measures[measure]):
            return own
        whole = self.plain(row if part == "row" else (), column if part == "column" else (), measure)
        return own / whole if whole else None

    def is_share(self, measure):
        return bool(self.visual["part"]) and _is_additive(self.measures[measure])

    def unit(self, measure):
        return "%" if self.is_share(measure) else self.visual["unit"] or self.measures[measure].get("unit")

    def _list(self, tree, is_row):
        found, order, top = [], self.visual["order"], self.visual["top"]

        def arrange(children, direction):
            def rank(path):
                value = self.plain(path, (), 0)
                return (value is None, value * direction if value is not None else 0)
            return sorted(children, key=rank)

        def walk(path):
            children = sorted(tree.get(path, ()), key=lambda p: p[-1])
            if is_row and top and len(path) == self.split - 1:
                children = arrange(children, 1 if order == "low" else -1)
                self.hidden += max(0, len(children) - top)
                children = children[:top]
            if is_row and order:
                children = arrange(children, 1 if order == "low" else -1)
            for child in children:
                entry = {"level": len(child), "path": child, "is_group": child in tree}
                if is_row:
                    found.append(entry)
                walk(child)
                if not is_row and (child not in tree or len(tree[child]) > 1):
                    found.append(entry)

        walk(())
        return found

    def label(self, position, code):
        """What a group is called. position counts the rows first and then the columns."""
        return self.names[position](code)

    def heads(self):
        return [_name_of(d) for d in self.visual["by"]]


def _name_of(dimension):
    unit = dimension.get("unit")
    return (unit if unit != "auto" else pretty(dimension["column"])) if unit else pretty(dimension["column"])


def _key_of(table, dates, by, dimension):
    """The group of every row as a number, so that they sort the way they are read, and its name."""
    column = dimension["column"]
    if "unit" not in dimension:
        values, _ordered = _in_order(column, list(table[column].dropna().unique()))
        labels = [cell_text(v) or str(v) for v in values]
        codes = table[column].map({v: i for i, v in enumerate(values)}).astype(float)
        return codes.fillna(LAST).astype("int64"), lambda code: BLANK if code == LAST else labels[code]
    days, unit = dates[column], dimension["unit"] if dimension["unit"] != "auto" else trend_unit(dates[column])
    if is_cyclic(by, dimension):
        part = {"weekday": days.dt.day_of_week, "month": days.dt.month, "quarter": days.dt.quarter, "day": days.dt.day}[unit]
        name = {"weekday": lambda c: WEEKDAYS[c], "month": lambda c: MONTHS[c - 1], "quarter": lambda c: f"Q{c}", "day": str}[unit]
        return part.astype(float).fillna(LAST).astype("int64"), lambda code: UNDATED if code == LAST else name(code)
    periods = days.dt.to_period(PERIODS[unit])
    numbers = pd.Series([LAST if pd.isna(p) else p.ordinal for p in periods], index=periods.index, dtype="int64")
    return numbers, lambda code: UNDATED if code == LAST else in_words(pd.Period(ordinal=code, freq=PERIODS[unit]), unit)


def in_words(period, unit):
    if unit == "month":
        return f"{MONTHS[period.month - 1]} {period.year}"
    if unit == "quarter":
        return f"Q{period.quarter} {period.year}"
    if unit == "year":
        return str(period.year)
    day = period.start_time
    return f"{'Week of ' if unit == 'week' else ''}{day.day} {MONTHS[day.month - 1]} {day.year}"


def _paths(table, keys, measures):
    """{group: [the groups in it]}, for all groups that have a row in one of the counted tables."""
    if not keys:
        return {}
    frame = pd.concat(keys, axis=1)
    if hasattr(table, "belongs"):
        from visuals import _tables_of

        frame = frame[table.belongs.isin({t for m in measures for t in _tables_of(m)})]
    tree = {}
    for path in frame.drop_duplicates().itertuples(index=False, name=None):
        for depth in range(len(path)):
            tree.setdefault(path[:depth], set()).add(path[:depth + 1])
    return tree


def pivot_facts(table, dates, visual, most=40):
    """The table in few words, for the AI and for the report: its heads, the lines, and the totals."""
    pivot = Pivot(table, dates, visual)
    columns = [*pivot.columns, {"level": 0, "path": ()}] if visual["across"] else [{"level": 0, "path": ()}]
    names = [measure_label(m) for m in visual["measures"]]

    def head(column, m):
        path = " ".join(pivot.label(pivot.split + i, code) for i, code in enumerate(column["path"])) or ("all" if visual["across"] else "")
        return " ".join(filter(None, [path, names[m] if len(names) > 1 or not visual["across"] else ""]))

    def line(path):
        found = {head(c, m): pivot.value(path, c["path"], m) for c in columns for m in range(len(names))}
        return {k: v for k, v in list(found.items())[:60] if v is not None}

    listed = pivot.rows[:most]
    facts = {
        "lines": [{"group": " / ".join(pivot.label(i, code) for i, code in enumerate(r["path"])), **line(r["path"])} for r in listed], "all": line(()),
        "line_count": len(pivot.rows), **({"in_shares_of": visual["part"]} if visual["part"] else {})}
    if len(pivot.rows) > most:
        facts["lines_not_listed"] = len(pivot.rows) - most
    if pivot.hidden:
        facts["groups_left_out"] = pivot.hidden
    return facts
