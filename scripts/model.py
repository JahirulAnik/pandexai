"""Several tables behind one dashboard, connected like in Power BI: an order finds its customer, and the
customer its country. Every number is counted in its own table, so nothing is ever counted twice. The
other tables lend their columns, to group and filter by."""
import re
from copy import copy

import pandas as pd
from cleaner import is_id_column
from gatherer import (
    MIN_OVERLAP,
    MOSTLY_UNIQUE,
    _name_match,
    counts_from_one,
    distinct_share,
    is_measure,
    is_row_counter,
    join_key,
    may_identify,
)

DATE = "date"  # each table's own date, when several tables are counted
OFFERED_ROWS = 20_000  # a table that no chart uses is only put into the page if it is small


# ---------------------------------------------------------------- which columns belong together


def key_of(table, dates, column):
    """The values of a column as they can be compared with those of another table."""
    if column in dates:
        return dates[column].dt.strftime("%Y-%m-%d").astype(object).where(dates[column].notna(), None)
    return join_key(table[column])


def identifying_columns(table, dates):
    """The columns that could connect a table with another one: {column: {"values", "unique", "counter"}}."""
    found = {}
    for column in table.columns:
        if is_measure(column, table[column]) or not may_identify(column, table[column]) or pd.api.types.is_bool_dtype(table[column]):
            continue
        keys = key_of(table, dates, column).dropna()
        if len(keys) and (distinct := set(keys)):
            found[column] = {"values": distinct, "unique": distinct_share(keys) >= MOSTLY_UNIQUE, "counter": counts_from_one(distinct)}
    return found


def suggest_links(tables):
    """The links that suggest themselves between tables, the surest first. tables holds (name,
    identifying_columns) for each. A link says which rows look something up: {"table", "column", "to",
    "to_column", "matching"}, where the column is unique in the second table, or "both_repeat"."""
    strength, found = {"same": 0, "known": 1, "alike": 2}, []
    for i, (name_a, columns_a) in enumerate(tables):
        for j, (name_b, columns_b) in enumerate(tables[i + 1:], start=i + 1):
            candidates = []
            for a, one in columns_a.items():
                for b, other in columns_b.items():
                    match = _name_match(a, name_a, b, name_b)
                    if match is None or not (one["unique"] or other["unique"]) and (is_id_column(a) or is_row_counter(a)):
                        continue
                    shared = one["values"] & other["values"]
                    shares = [len(shared) / len(side["values"]) for side in (one, other)]
                    is_proof = not (one["counter"] or other["counter"]) or match != "alike" and not (is_row_counter(a) and is_row_counter(b))
                    if sum(shares) / 2 < MIN_OVERLAP or match != "same" and max(shares) < 0.5 or not is_proof:
                        continue
                    # A name such as "id" belongs to its own table, so customer_id is a better match for it.
                    own_id = match == "same" and is_row_counter(a)
                    candidates.append(((own_id, not (one["unique"] or other["unique"]), strength[match], -round(sum(shares), 3)), a, b, one, other, shares))
            if candidates:
                _order, a, b, one, other, shares = min(candidates, key=lambda c: c[0])
                looks_up = other["unique"] and (not one["unique"] or len(one["values"]) <= len(other["values"]))
                here, there = ((i, a, shares[0]), (j, b)) if looks_up or not one["unique"] else ((j, b, shares[1]), (i, a))
                found.append({"table": here[0], "column": here[1], "to": there[0], "to_column": there[1], "matching": here[2], **({} if one["unique"] or other["unique"] else {"both_repeat": True})})
    return sorted(found, key=lambda link: ("both_repeat" in link, -link["matching"]))


def read_link(text, tables):
    """"orders.customer_id = customers.id", or "customer_id = id" if that is clear enough. tables holds
    (name, columns). Returns (table, column, table, column) as numbers and names."""
    sides = re.split(r"\s*=\s*", text.strip())
    if len(sides) not in (1, 2):
        raise ValueError(f"'{text}' isn't a link. It is written like this: orders.customer_id = customers.id")
    options = [[(i, column) for i, (name, columns) in enumerate(tables) for column in columns if side.strip("\"'").lower() in (str(column).lower(), f"{name}.{column}".lower())] for side in sides]
    options = options if len(options) == 2 else [options[0], options[0]]
    pairs = [(a, b) for a in options[0] for b in options[1] if a[0] != b[0]]
    if not pairs:
        listing = "; ".join(f"{name}: {', '.join(map(str, columns))}" for name, columns in tables)
        raise ValueError(f"No two tables can be connected by '{text}'. The columns are - {listing}.")
    (a, b) = pairs[0]
    return a[0], a[1], b[0], b[1]


# ---------------------------------------------------------------- the connected tables


class Model:
    """What visuals.py reads a chart with, instead of one table. tables holds (name, table, dates), the
    main one first. links holds (table, column, table, column)."""

    def __init__(self, tables, links):
        self.names = [name for name, _table, _dates in tables]
        self.tables, self.table_dates = [table for _name, table, _dates in tables], [dates for _name, _table, dates in tables]
        self.links = [self._look_at(*link) for link in links]
        self._find_paths()
        self._name_fields()
        self.dates = {name: self.table_dates[t][column] for name, (t, column) in self.owner.items() if column in self.table_dates[t]}
        self.wide = {}

    def _look_at(self, a, column_a, b, column_b):
        keys = [key_of(self.tables[t], self.table_dates[t], column) for t, column in ((a, column_a), (b, column_b))]
        return {"tables": (a, b), "columns": (column_a, column_b), "keys": keys, "unique": [distinct_share(k) >= MOSTLY_UNIQUE for k in keys]}

    def _lookups_from(self, t):
        """(other table, link, side of the other one) for every table in which a row of t finds one row."""
        for link in self.links:
            for side in (0, 1):
                if link["tables"][1 - side] == t and link["unique"][side]:
                    yield link["tables"][side], link, side

    def _find_paths(self):
        """For every table the others it can look something up in, the nearest first: [(table, from
        where, link, side)]. If there are two ways to a table, the shorter one counts."""
        self.paths = []
        for start in range(len(self.tables)):
            reached, steps = [start], []
            for t in reached:
                for other, link, side in self._lookups_from(t):
                    if other not in reached:
                        reached.append(other)
                        steps.append((other, t, link, side))
            self.paths.append(steps)

    def _name_fields(self):
        """A column that is linked with another one is the same field for both, so that a filter works
        for both tables. A name that two tables use for different things gets its table in front."""
        group = {(t, column): (t, column) for t, table in enumerate(self.tables) for column in table.columns}

        def first(member):
            while group[member] != member:
                member = group[member]
            return member

        order = [0, *(step[0] for step in self.paths[0])]
        order += [t for t in range(len(self.tables)) if t not in order]
        for link in self.links:
            ends = sorted((first((t, column)) for t, column in zip(link["tables"], link["columns"])), key=lambda m: order.index(m[0]))
            group[ends[1]] = ends[0]
        self.field_of, self.owner, self.members = {}, {}, {}
        roots = [(t, column) for t in order for column in self.tables[t].columns if first((t, column)) == (t, column)]
        plain = {}
        for t, column in roots:
            plain.setdefault(str(column).lower(), []).append(t)
        for t, column in roots:
            users = plain[str(column).lower()]
            name = column if len(users) == 1 or t == 0 else f"{self.names[t]}.{column}"
            while name in self.owner:
                name = f"{name}_2"
            self.owner[name] = (t, column)
        names = {member: name for name, member in self.owner.items()}
        self.field_of = {member: names[first(member)] for member in group}
        for member, name in self.field_of.items():
            self.members.setdefault(name, []).append(member)
        # Where a field can be used: in the tables that have it, and in those that can look it up.
        self.known = {name: {t for t, _column in members} for name, members in self.members.items()}
        for t, steps in enumerate(self.paths):
            for other, *_step in steps:
                for column in self.tables[other].columns:
                    self.known[self.field_of[other, column]].add(t)
        self.real = {str(name).lower(): name for name in self.owner}
        for (t, column), name in self.field_of.items():
            self.real.setdefault(f"{self.names[t]}.{column}".lower(), name)
        # A name alone is enough if it can only mean one field.
        meant = {}
        for (_t, column), name in self.field_of.items():
            meant.setdefault(str(column).lower(), dict.fromkeys([name])).setdefault(name)
        self.unclear = {column: list(names) for column, names in meant.items() if len(names) > 1 and column not in self.real}
        self.real.update({column: next(iter(names)) for column, names in meant.items() if len(names) == 1 and column not in self.real})

    # What a table has, as far as visuals.py asks for it while it reads a chart.

    @property
    def columns(self):
        return list(self.owner)

    def __getitem__(self, name):
        t, column = self.owner[name]
        return self.tables[t][column]

    def __len__(self):
        return len(self.tables[0])

    def take(self, text, take_column, columns=None):
        """take_column that also understands customers.city, and "city" if there is only one."""
        names = [name for name in self.real if columns is None or self.real[name] in columns]
        found = take_column(text, names)
        unclear = take_column(text, self.unclear)
        if unclear and (not found or len(found[1]) > len(unclear[1])):
            raise ValueError(f"'{self._written(unclear[0])}' is in several tables. Write {' or '.join(self.unclear[unclear[0]])}.")
        return (self.real[found[0]], found[1]) if found else None

    def _written(self, name):
        return next(str(column) for _t, column in self.field_of if str(column).lower() == name)

    def take_table(self, text, take_column):
        """The table that "number of rows in customers" is about."""
        found = take_column(text, self.names)
        return (self.names.index(found[0]), found[1]) if found else None

    def main_date_of(self, t):
        from visuals import main_date

        dates = self.table_dates[t]
        return self.field_of[t, main_date(dates)] if dates else None

    def table_of(self, measure):
        if measure["kind"] == "rows":
            return measure.get("table", 0)
        if measure["kind"] == "different" and 0 in self.known[measure["column"]]:
            return 0
        return self.owner[measure["column"]][0]

    def place(self, measure, parts_of):
        """Writes down which table each part of a number is counted in. Returns these tables."""
        if measure["kind"] in parts_of:
            return set().union(*(self.place(measure[part], parts_of) for part in parts_of[measure["kind"]]))
        if measure["kind"] == "number":
            return set()
        measure["table"] = self.table_of(measure)
        return {measure["table"]}

    def settle(self, visual, parts_of):
        """Writes down which table each number is counted in, and makes sure that this table knows what
        the chart is grouped by."""
        tables = sorted({t for measure in [*visual["measures"], *([visual["against"]] if visual.get("against") else [])] for t in self.place(measure, parts_of)})
        for dimension in visual["by"]:
            column = dimension["column"]
            if "unit" in dimension and (dimension.pop("is_main", False) or tables and all(column == self.main_date_of(t) for t in tables)):
                without = [self.names[t] for t in tables if not self.table_dates[t]]
                if without:
                    raise ValueError(f"'{visual['text']}' can't be shown over time, because there is no date column in {without[0]}.")
                dimension["column"], dimension["own"] = self.main_date_of(tables[0] if tables else 0), True
                continue
            for t in tables:
                if t not in self.known[column]:
                    raise ValueError(f"'{visual['text']}' doesn't fit together. {self.names[t]} has no link to {self.names[self.owner[column][0]]}, where '{self.owner[column][1]}' is.")
        if (visual["versus"] == "year" or visual["run"] or visual["change"]) and any(not self.table_dates[t] for t in tables):
            raise ValueError(f"There is no date column in {next(self.names[t] for t in tables if not self.table_dates[t])}, so '{visual['text']}' has no year before.")
        return visual

    # ---------------------------------------------------------------- the rows

    def wide_table(self, t):
        """A table with everything it can look up in others, under the names of the fields."""
        if t not in self.wide:
            table = self.tables[t]
            found = {self.field_of[t, column]: table[column].reset_index(drop=True) for column in table.columns}
            dates = {self.field_of[t, column]: values.reset_index(drop=True) for column, values in self.table_dates[t].items()}
            rows, missing = {t: pd.Series(range(len(table)), dtype="Int64")}, {}
            for other, origin, link, side in self.paths[t]:
                here, there = link["keys"][1 - side].reset_index(drop=True), link["keys"][side].reset_index(drop=True)
                there = there.dropna()
                place = pd.Series(there.index, index=there.to_numpy()).groupby(level=0).first()
                target = here.map(place).astype("Int64")
                rows[other] = rows[origin].map(target).astype("Int64") if origin != t else target
                missing[other] = int((rows[other].isna() & here.notna()).sum()) if origin == t else int(rows[other].isna().sum())
                for column in self.tables[other].columns:
                    name = self.field_of[other, column]
                    if name not in found:
                        found[name] = self._fetch(self.tables[other][column], rows[other])
                        if column in self.table_dates[other]:
                            dates[name] = self._fetch(self.table_dates[other][column], rows[other])
            wide = pd.DataFrame(found)
            wide.attrs["lent"] = [name for name in wide.columns if self.owner[name][0] != t]
            wide.attrs["owners"] = {name: (self.names[o], column) for name, (o, column) in self.owner.items()}
            wide.attrs["through"] = {self.field_of[t, link["columns"][1 - side]]: self.names[other] for other, origin, link, side in self.paths[t] if origin == t}
            self.wide[t] = (wide, dates, missing)
        return self.wide[t]

    @staticmethod
    def _fetch(values, rows):
        fetched = values.reset_index(drop=True).reindex(pd.Index(rows.fillna(-1).astype("int64")))
        return fetched.reset_index(drop=True)

    def tables_in(self, visuals, parts_of):
        """The tables that charts count something in."""
        def of(measure):
            return set().union(*(of(measure[part]) for part in parts_of[measure["kind"]])) if measure["kind"] in parts_of else {measure["table"]} if "table" in measure else set()

        return {0}.union(*(of(m) for v in visuals for m in [*v["measures"], *([v["against"]] if v.get("against") else [])]))

    def gather(self, visuals, parts_of, only_used, most_rows):
        """The rows of all counted tables below each other. Returns (table, dates, visuals): a normal
        table if it is only one, otherwise a Stack."""
        used = self.tables_in(visuals, parts_of)
        total = sum(len(self.tables[t]) for t in used)
        for t, table in enumerate(self.tables):
            if t not in used and not only_used and len(table) <= OFFERED_ROWS and total + len(table) <= most_rows:
                used, total = used | {t}, total + len(table)
        if used == {0}:
            return *self.wide_table(0)[:2], visuals
        stack = Stack(self, sorted(used), self.tables_in(visuals, parts_of))
        for visual in visuals:
            for dimension in visual["by"]:
                if dimension.pop("own", False) and stack.date:
                    dimension["column"] = stack.date
        return stack, stack.dates, visuals


def restrict(table, dates, conditions, strict=False):
    """Only the rows that meet every condition, such as "region = North". Returns (table, dates). A table
    that doesn't have the column stays as it is, or, if strict, loses all its rows: whoever may only see the
    North must not see rows of which nobody knows where they belong."""
    from calculate import UnknownColumn, UnknownValue, select_rows

    if any(isinstance(condition, dict) for condition in conditions):
        return _only_values(table, dates, conditions)
    if not hasattr(table, "belongs"):
        keep, _described = select_rows(conditions, table, dates)
        attrs, table = table.attrs, table[keep]
        table.attrs.update(attrs)
        return table, {c: d[keep] for c, d in dates.items()}
    keep, knows = pd.Series(True, index=table.index), set()
    for t in table.tables:
        rows = table.belongs == t
        part, own = table.part({t})
        for text in conditions:
            try:
                keep[rows] &= select_rows([text], part, own)[0]
                knows.add(text)
            except UnknownColumn:
                if strict:
                    keep[rows] = False
            except UnknownValue:  # the others may have this value
                keep[rows] = False
    for text in set(conditions) - knows:
        select_rows([text], table.frame, dates)  # says what is wrong with it
        raise ValueError(f"No table has what '{text}' asks for.")
    return table.kept(keep), {c: d[keep] for c, d in dates.items()}


def _only_values(table, dates, conditions):
    """For private rows: {"column", "values"} is compared as it is, so nothing in a name can change what a
    condition means. A table without the column loses all its rows."""
    from comparer import cell_text

    keep, everything = pd.Series(True, index=table.index), hasattr(table, "belongs")
    for condition in conditions:
        column = next((c for c in table.columns if str(c).lower() == condition["column"].lower()), None)
        if column is None:
            raise ValueError(f"There is no column '{condition['column']}' here.")
        wanted = {" ".join(str(v).split()).lower() for v in condition["values"]}
        keep &= table[column].map(lambda v: " ".join((cell_text(v) or str(v)).split()).lower() in wanted, na_action="ignore").fillna(False).astype(bool)
        if everything:
            keep &= table.knows(column)
    return (table.kept(keep) if everything else table[keep]), {c: d[keep] for c, d in dates.items()}


class Stack:
    """The rows of several tables below each other. A row only has the fields that its own table knows."""

    def __init__(self, model, tables, used):
        self.model, self.tables = model, tables
        parts, dates, belongs = [], [], []
        for t in tables:
            frame, found, _missing = model.wide_table(t)
            parts.append(frame.astype(object) if len(frame) == 0 else frame)
            dates.append(found)
            belongs += [t] * len(frame)
        self.frame = pd.concat(parts, ignore_index=True)
        self.belongs = pd.Series(belongs, index=self.frame.index)
        self.dates = {}
        for name in dict.fromkeys(name for found in dates for name in found):
            self.dates[name] = pd.concat([pd.to_datetime(found[name]) if name in found else pd.Series(pd.NaT, index=part.index, dtype="datetime64[ns]") for found, part in zip(dates, parts)], ignore_index=True)
        # The date that is meant by "by month": for every row the one of its own table.
        dated = [t for t in tables if model.table_dates[t]]
        self.date = None
        if len(dated) > 1:
            self.date = DATE
            while self.date in self.frame.columns and self.date != model.main_date_of(0):
                self.date += "_2"
            own = [found[model.main_date_of(t)] if t in dated else pd.Series(pd.NaT, index=part.index, dtype="datetime64[ns]") for t, found, part in zip(tables, dates, parts)]
            merged = pd.concat([pd.to_datetime(values) for values in own], ignore_index=True)
            # Every table's own date is this one now. Looked up in another table, it stays what it is.
            for t in dated:
                name = model.main_date_of(t)
                if model.known[name] & set(tables) == {t} and name != self.date:
                    self.dates.pop(name)
                    self.frame = self.frame.drop(columns=name)
            self.dates = {self.date: merged, **{k: v for k, v in self.dates.items() if k != self.date}}
            self.frame[self.date] = merged
        elif dated:
            self.date = model.main_date_of(dated[0])
        self.date_label = model.main_date_of(0) if len([t for t in used if model.table_dates[t]]) < 2 else None

    @property
    def columns(self):
        return self.frame.columns

    @property
    def index(self):
        return self.frame.index

    def __len__(self):
        return len(self.frame)

    def __getitem__(self, key):
        return self.frame[key]

    def knows(self, name):
        """For every row whether its table has this field at all."""
        if name == self.date:
            return self.belongs.isin([t for t in self.tables if self.model.table_dates[t]])
        return self.belongs.isin(self.model.known[name])

    def rows_of_main(self):
        return int((self.belongs == 0).sum())

    def kept(self, keep):
        """The same with fewer rows."""
        smaller = copy(self)
        smaller.frame, smaller.belongs, smaller.dates = self.frame[keep], self.belongs[keep], {c: d[keep] for c, d in self.dates.items()}
        return smaller

    def owner_of(self, name):
        """The table that a column really belongs to. None for the date of all of them."""
        return None if name == self.date and name not in self.model.owner else self.model.owner[name][0]

    def counted(self, measure):
        """The rows that a number is counted in."""
        return self.frame[self.belongs == measure["table"]] if "table" in measure else self.frame

    def part(self, tables):
        """Only the rows of some tables: (table, dates)."""
        if len(tables) == 1:
            keep = self.belongs == next(iter(tables))
            names = [c for c in self.frame.columns if self.knows(c)[keep].all()]
            return self.frame.loc[keep, names], {c: d[keep] for c, d in self.dates.items() if c in names}
        return self, self.dates
