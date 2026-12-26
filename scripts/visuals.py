"""What a dashboard shows: reading "total amount by month", choosing visuals when none are
given, and packing the numbers the page needs to answer every click by itself."""
import re

import pandas as pd
from cleaner import is_id_column, pick_row_key, read_date_column, standardize_casing, typed_view
from comparer import PERIODS, cell_text, complete_periods
from gatherer import IDENTIFIER_WORDS, is_row_counter, name_words
from validator import take_column

UNITS = tuple(PERIODS)
MAX_PACKED_ROWS = 200_000
MAX_SERIES = 5
BLANK = "(blank)"
EPOCH = pd.Timestamp("1970-01-01")

VISUAL_HELP = (
    "Visuals look like: total amount | number of rows | average price by region | total amount by month | "
    "total amount by month and region | total amount by customer top 10 | total profit / total amount by month in % | "
    "table of total amount, number of rows by region"
)
AGGREGATES = {
    "total": "total", "sum of": "total", "sum": "total", "average": "average", "mean": "average",
    "lowest": "lowest", "minimum": "lowest", "min": "lowest", "highest": "highest", "maximum": "highest", "max": "highest",
}
AGGREGATE = re.compile(rf"({'|'.join(sorted(AGGREGATES, key=len, reverse=True))})\b\s*(?:of\s+)?(.+)", re.IGNORECASE)
TYPES = {
    "line": "line", "columns": "columns", "column": "columns", "bars": "bars", "bar": "bars", "stacked": "stacked",
    "share": "share", "heatmap": "heatmap", "table": "table", "card": "card",
}
SIZES = ("narrow", "half", "wide", "full")
ADDITIVE = {"total", "rows"}

# Only columns named like an amount are added up. An average is never nonsense, a total often
# is: three people of 20 are not one of 60.
TOTAL_WORDS = [
    "revenue", "sales", "turnover", "umsatz", "amount", "total", "profit", "income", "cost", "fare", "freight",
    "quantity", "qty", "units", "sold", "spend", "spent", "expenses", "budget", "paid", "payment", "tax", "count", "orders",
    "visits", "visitors", "clicks", "views", "sessions", "hours", "downloads", "calls",
]
AVERAGE_WORDS = {
    "age", "average", "avg", "discount", "distance", "duration", "grade", "height", "index", "length", "margin", "mean",
    "percent", "percentage", "pct", "price", "rate", "rating", "ratio", "score", "speed", "stars", "temperature", "weight",
    "width",
}
CALENDAR_WORDS = {"year", "quarter", "month", "week", "weekday", "day", "hour"}
ENTITY_WORDS = {
    "article", "brand", "client", "company", "customer", "employee", "item", "make", "model", "product", "seller",
    "supplier", "title", "vendor",
}
PLACE_WORDS = {"country", "region", "city", "state", "store", "shop", "branch", "land", "stadt"}
SIDE_DATE_WORDS = {
    "birth", "birthday", "born", "dob", "due", "expiry", "expires", "modified", "required", "until", "updated", "valid",
}
CALENDAR = [
    ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"],
    ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"],
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
     "december"],
    ["januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september", "oktober", "november",
     "dezember"],
]
AGE_BAND = re.compile(r"[<>]?\s*(\d+)\s*(?:-|–|to\b|bis\b|\+|years|$).*")


# ---------------------------------------------------------------- the table behind it


def prepare(df):
    """The data as the dashboard sees it: markers like "?" are blanks, one spelling per
    category, and dates without their time of day. Returns (table, {date column: dates})."""
    table, dates = typed_view(df), {}
    for column in table.columns:
        parsed = read_date_column(table[column], column)
        if parsed is not None:
            dates[column] = parsed.dt.normalize()
        elif not pd.api.types.is_numeric_dtype(table[column]):
            table[column] = standardize_casing(table[column])[0]
    return table, dates


def main_date(dates):
    """The date most questions are about: when something happened, not when it was due."""
    return min(dates, key=lambda c: bool(set(name_words(c)) & SIDE_DATE_WORDS))


def pretty(name):
    """order_amount and orderAmount both read "order amount"."""
    text = str(name)
    if " " not in text:
        text = re.sub(r"([a-z0-9])([A-Z][a-z])", lambda m: f"{m[1]} {m[2].lower()}", text)
        text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text).replace("_", " ").strip()
    return re.sub(r"\b(id|Id)\b", "ID", text)


def _capital(text):
    return text[:1].upper() + text[1:]


def _plural(text):
    if text.endswith("s"):
        return text
    return text[:-1] + "ies" if re.search(r"[^aeiou]y$", text) else text + "s"


def _things(name):
    """customer_id is about "Customers"."""
    words = pretty(name).split()
    while len(words) > 1 and words[-1].lower() in IDENTIFIER_WORDS:
        words.pop()
    text = _capital(" ".join(words))
    return text if text.lower() in IDENTIFIER_WORDS else _plural(text)


# ---------------------------------------------------------------- reading a visual


def _listing(columns):
    return ", ".join(str(c) for c in columns)


def _read_measure(text, table):
    """Takes "total amount" off the front. Returns (measure, rest)."""
    if match := re.match(r"(?:number|count) of rows\b\s*(.*)", text, re.IGNORECASE):
        measure, rest = {"kind": "rows"}, match[1]
    elif match := re.match(r"number of (?:different|distinct|unique)\s+(.+)", text, re.IGNORECASE):
        found = take_column(match[1], table.columns)
        if found is None:
            raise ValueError(f"'{match[1]}' doesn't start with a column. The columns are: {_listing(table.columns)}.")
        measure, rest = {"kind": "different", "column": found[0]}, found[1]
    elif (match := AGGREGATE.match(text)) and (found := take_column(match[2], table.columns)):
        column, rest = found
        if not pd.api.types.is_numeric_dtype(table[column]):
            raise ValueError(
                f"'{column}' doesn't hold numbers, so it has no {AGGREGATES[match[1].lower()]}. "
                f"Use: number of different {column}"
            )
        measure = {"kind": AGGREGATES[match[1].lower()], "column": column}
    elif match:
        raise ValueError(f"'{match[2]}' doesn't start with a column. The columns are: {_listing(table.columns)}.")
    else:
        raise ValueError(f"'{text}' couldn't be understood. {VISUAL_HELP}")

    if divided := re.match(r"(?:/|divided by)\s*(.+)", rest):
        bottom, rest = _read_measure(divided[1], table)
        measure = {"kind": "ratio", "top": measure, "bottom": bottom}
    return measure, rest


def _read_dimension(text, table, dates):
    """Takes "region", "month" or "month of ship_date" off the front. Returns (dimension, rest)."""
    if found := take_column(text, table.columns):
        column, rest = found
        return ({"column": column, "unit": "auto"} if column in dates else {"column": column}), rest
    match = re.match(rf"({'|'.join(UNITS)}|date|time)s?\b\s*(.*)", text, re.IGNORECASE)
    if not match:
        raise ValueError(f"'{text}' doesn't start with a column. The columns are: {_listing(table.columns)}.")
    if not dates:
        raise ValueError(f"There is no date column in this file, so nothing can be shown by {match[1]}.")
    unit, rest, column = match[1].lower(), match[2], main_date(dates)
    if of := re.match(r"of\s+(.+)", rest, re.IGNORECASE):
        found = take_column(of[1], dates)
        if found is None:
            raise ValueError(f"'{of[1]}' doesn't start with a date column. The date columns are: {_listing(dates)}.")
        column, rest = found
    return {"column": column, "unit": unit if unit in UNITS else "auto"}, rest


def _is_additive(measure):
    return measure["kind"] in ADDITIVE


def parse_visual(text, table, dates):
    """Turns one written visual into {"text", "title", "type", "measures", "by", "top", "unit", "size"}."""
    text = text.strip()
    title, body = None, text
    if match := re.match(r"([^:\"]+):\s+(.+)", text):  # not the colon in "Unnamed: 0"
        title, body = match[1].strip(), match[2]
    visual = {"text": text, "title": title, "by": [], "top": None, "unit": None, "size": None}

    is_table = re.match(r"table of\s+(.+)", body, re.IGNORECASE)
    rest = is_table[1] if is_table else body
    measure, rest = _read_measure(rest, table)
    measures = [measure]
    while rest.startswith(",") and is_table:
        measure, rest = _read_measure(rest[1:].strip(), table)
        measures.append(measure)

    if match := re.match(r"by\s+(.+)", rest, re.IGNORECASE):
        dimension, rest = _read_dimension(match[1], table, dates)
        visual["by"].append(dimension)
        while match := re.match(r"(?:and|,)\s+(.+)", rest, re.IGNORECASE):
            dimension, rest = _read_dimension(match[1], table, dates)
            visual["by"].append(dimension)

    wanted = None
    while rest:
        if match := re.match(r"top\s+(\d+)\b\s*(.*)", rest, re.IGNORECASE):
            visual["top"], rest = max(1, int(match[1])), match[2]
        elif match := re.match(rf"as\s+(?:an?\s+)?({'|'.join(TYPES)})\b(?:\s+chart)?\s*(.*)", rest, re.IGNORECASE):
            wanted, rest = TYPES[match[1].lower()], match[2]
        elif match := re.match(r"in\s+(\S+)\s*(.*)", rest, re.IGNORECASE):
            visual["unit"], rest = match[1], match[2]
        elif match := re.match(rf"({'|'.join(SIZES)})\b\s*(.*)", rest, re.IGNORECASE):
            visual["size"], rest = match[1].lower(), match[2]
        else:
            raise ValueError(f"'{rest}' at the end of '{text}' couldn't be understood. {VISUAL_HELP}")

    visual["measures"] = measures
    visual["type"] = _pick_type(visual, "table" if is_table else wanted)
    return visual


def _pick_type(visual, wanted):
    by, text = visual["by"], visual["text"]
    if len(by) > 2:
        raise ValueError(f"'{text}' has more than two things after 'by'. Make it two visuals.")
    times = [d for d in by if "unit" in d]
    if len(times) == 2:
        raise ValueError(f"'{text}' has two dates after 'by'. Use one of them.")
    if times and by[0] is not times[0]:
        by.reverse()
    additive = all(map(_is_additive, visual["measures"]))

    if not by:
        natural = "card"
    elif times:
        natural = "line"
    elif len(by) == 1:
        natural = "bars"
    else:
        natural = "stacked" if additive else "heatmap"

    possible = {
        "card": {"card"},
        "line": {"line", "columns", "table"} if len(by) == 1 else {"line"},
        "bars": {"bars", "table", "share"} if additive else {"bars", "table"},
        "stacked": {"stacked", "heatmap"},
        "heatmap": {"heatmap"},
    }[natural]
    if wanted is None:
        return natural
    if wanted not in possible:
        why = " Only totals and numbers of rows add up to a whole." if wanted in ("share", "stacked") and not additive else ""
        raise ValueError(f"'{text}' can't be shown as {wanted}. It can be: {', '.join(sorted(possible))}.{why}")
    return wanted


def measure_label(measure):
    kind = measure["kind"]
    if kind == "rows":
        return "number of rows"
    if kind == "ratio":
        return f"{measure_label(measure['top'])} / {measure_label(measure['bottom'])}"
    name = pretty(measure["column"])
    return f"number of different {_plural(name)}" if kind == "different" else f"{kind} {name}"


def dimension_label(dimension):
    if dimension.get("unit") not in (None, "auto"):
        return dimension["unit"]
    return pretty(dimension["column"])


# ---------------------------------------------------------------- choosing visuals


def trend_unit(dates):
    """The unit that gives a readable number of points, about 8 to 60."""
    known = dates.dropna()
    days = (known.max() - known.min()).days if len(known) else 0
    for unit, longest in (("day", 45), ("week", 180), ("month", 1830), ("quarter", 5475)):
        if days <= longest:
            return unit
    return "year"


def _quoted(column):
    return str(column) if re.fullmatch(r"\w+", str(column)) else f'"{column}"'


def _is_code(name, values):
    """Whole numbers with a handful of values (shipping method 1, 2, 3) are categories,
    unless the name says that they are amounts. So are years and months."""
    words = name_words(name)
    if not (values % 1 == 0).all():
        return False
    is_calendar = bool(words) and words[-1] in CALENDAR_WORDS and "per" not in words
    return is_calendar or (values.nunique() <= 10 and not set(words) & {*TOTAL_WORDS, *AVERAGE_WORDS})


def usual_measure(column):
    """Whether a column is normally added up or averaged."""
    words = set(name_words(column))
    if words & {"total", "sum"}:
        return "total"
    return "total" if words & set(TOTAL_WORDS) and not words & AVERAGE_WORDS else "average"


def sort_columns(table, dates):
    """What each column is good for: {"amounts": [...], "categories": [...], "names": [...]}.
    Names are categories with many values, like customers, best shown as a top 10."""
    amounts, categories, names = [], [], []
    for column in table.columns:
        values = table[column].dropna()
        if column in dates or len(values) == 0 or is_row_counter(column):
            continue
        distinct, is_id = values.nunique(), is_id_column(column)
        is_number = pd.api.types.is_numeric_dtype(values) and not pd.api.types.is_bool_dtype(values)
        is_code = is_number and not is_id and _is_code(column, values)
        if is_number and not is_id and not is_code:
            amounts.append(column)
        elif not is_id and distinct <= max(12, 24 * is_code) and distinct <= max(len(values) / 2, 2):
            categories.append(column)
        elif distinct <= len(values) / 2:
            names.append(column)
    return {"amounts": amounts, "categories": categories, "names": names}


def suggest_dashboard(table, dates):
    """A sensible dashboard for data nobody has described: headline numbers, how the main
    amount develops, and what it is made of. Returns (visuals, filters) as text, in the same
    form the user or the AI would write them."""
    kinds = sort_columns(table, dates)

    leading = [*TOTAL_WORDS, "price", "salary", "rating", "score"]

    def importance(column):
        return min([leading.index(w) for w in name_words(column) if w in leading], default=len(leading))

    def readable(column):  # words before codes, and about five groups before two or twelve
        values = table[column].dropna()
        return pd.api.types.is_numeric_dtype(values), abs(values.nunique() - 5)

    amounts = sorted(kinds["amounts"], key=importance)
    categories = sorted((c for c in kinds["categories"] if table[c].nunique() > 1), key=readable)[:4]
    names = sorted(kinds["names"], key=lambda c: (
        not set(name_words(c)) & ENTITY_WORDS, is_id_column(c), not set(name_words(c)) & PLACE_WORDS))
    measures = [f"{usual_measure(c)} {_quoted(c)}" for c in amounts]
    main = measures[0] if measures else "number of rows"

    row_key = pick_row_key(table)
    rows = "number of rows"
    if row_key is not None and _things(row_key).lower() not in IDENTIFIER_WORDS:
        rows = f"{_things(row_key)}: number of rows"
    visuals = [rows, *measures[:2]]
    if main.startswith("total"):
        visuals.append(f"average {_quoted(amounts[0])}")
    others = [c for c in table.columns if is_id_column(c) and c != row_key and table[c].nunique() > 1]
    if others:
        visuals.append(f"{_things(others[0])}: number of different {_quoted(others[0])}")

    when = _quoted(main_date(dates)) if dates else None
    if when:
        visuals.append(f"{main} by {when}")
    visuals += [f"{main} by {_quoted(c)}" for c in categories[:2]]
    visuals += [f"{main} by {_quoted(c)} top 10" for c in names[:2]]
    if when and categories:
        visuals.append(f"{main} by {when} and {_quoted(categories[0])}")
    elif len(categories) > 1:
        visuals.append(f"{main} by {_quoted(categories[0])} and {_quoted(categories[1])}")
    if categories and measures:
        visuals.append(f"table of {', '.join([*measures[:3], 'number of rows'])} by {_quoted(categories[0])}")
    filters = [*categories, *(c for c in names if table[c].nunique() <= 50)][:4]
    return visuals, [str(c) for c in filters]


# ---------------------------------------------------------------- packing the numbers


def _in_order(column, values):
    """The values as they should be listed, and whether that order means something (months,
    age bands, 1 2 3) rather than just being alphabetical."""
    if pd.api.types.is_numeric_dtype(pd.Series(values)):
        return sorted(values), len(values) <= 24 and not is_id_column(column)
    texts = {v: str(v).strip().lower() for v in values}
    for names in CALENDAR:
        position = {name[:length]: i for i, name in enumerate(names) for length in (2, 3, len(name))}
        if all(t.rstrip(".") in position for t in texts.values()):
            return sorted(values, key=lambda v: position[texts[v].rstrip(".")]), True
    bands = {v: AGE_BAND.fullmatch(t) for v, t in texts.items()}
    if len(values) <= 24 and all(bands.values()):
        return sorted(values, key=lambda v: (int(bands[v][1]), texts[v])), True
    return sorted(values, key=lambda v: (texts[v], str(v))), False


def evaluate(table, dates, measure, groups):
    """A measure for every group, calculated from the rows themselves. groups holds one
    column of keys per dimension, or nothing for the whole table."""
    keys = groups or [pd.Series("all", index=table.index)]
    if measure["kind"] == "ratio":
        top, bottom = (evaluate(table, dates, measure[part], groups) for part in ("top", "bottom"))
        return (top / bottom.where(bottom != 0)).dropna()
    if measure["kind"] == "rows":
        return table.groupby(keys, observed=True).size()
    column = dates.get(measure["column"], table[measure["column"]]) if measure["kind"] == "different" else (
        table[measure["column"]].astype(float))
    grouped = column.groupby(keys, observed=True)
    result = {
        "total": lambda: grouped.sum(min_count=1), "average": grouped.mean, "lowest": grouped.min,
        "highest": grouped.max, "different": grouped.nunique,
    }[measure["kind"]]()
    return result.dropna()


def _columns_of(measure):
    if measure["kind"] == "ratio":
        return _columns_of(measure["top"]) + _columns_of(measure["bottom"])
    return [] if measure["kind"] == "rows" else [(measure["kind"], measure["column"])]


def _short(number):
    return float(f"{number:.12g}")


def pack(table, dates, visuals, filters, only_shown=False):
    """Everything the page needs to recalculate every visual for any filter, and to build new
    ones: the categories, days and amounts of every row. Rows that only differ in amounts
    are put together if there are too many, with their sums, counts and extremes, which is
    still exact for every measure. only_shown leaves out every column no visual needs."""
    timed = [d["column"] for v in visuals for d in v["by"] if "unit" in d]
    main = timed[0] if timed else main_date(dates) if dates else None
    needed = [c for v in visuals for m in v["measures"] for c in _columns_of(m)]
    dimensions = [
        *([main] if main is not None else []), *filters, *(d["column"] for v in visuals for d in v["by"]),
        *(column for kind, column in needed if kind == "different"),
    ]
    amounts = [column for kind, column in needed if kind != "different"]
    kinds = sort_columns(table, dates)
    offered = [c for c in [*dates, *kinds["categories"], *kinds["names"]] if c not in dimensions]
    # A code like 0 and 1 is a category, but its average is a share, so it is offered as both.
    more_amounts = [c for c in table.columns if c in kinds["amounts"] or (
        c in kinds["categories"] and pd.api.types.is_numeric_dtype(table[c]) and not pd.api.types.is_bool_dtype(table[c]))]

    if not only_shown and len(table) <= MAX_PACKED_ROWS:
        dimensions, amounts = [*dimensions, *offered], [*amounts, *more_amounts]
    lines = _pack_lines(table, dates, list(dict.fromkeys(dimensions)), list(dict.fromkeys(amounts)), _splitters(visuals))
    data = {**lines, "date": None, "filters": [_position(lines["dims"], c) for c in filters]}
    data["visuals"] = [_describe_visual(v, dates, lines) for v in visuals]
    if main is not None and dates[main].notna().any():
        days = pd.Series(sorted(dates[main].dropna().unique()))
        gap = days.diff().quantile(0.9) if len(days) > 1 else pd.Timedelta(0)
        data["date"] = _position(lines["dims"], main)
        data["unit"] = trend_unit(dates[main])
        data["days"] = [(day - EPOCH).days for day in (days.iloc[0], days.iloc[-1])]
        data["usualGap"] = gap / pd.Timedelta(days=1)
    return data


def _position(entries, column):
    return next(i for i, entry in enumerate(entries) if entry["name"] == str(column))


def _splitters(visuals):
    """For every column that splits a chart into colors, the amount that chart adds up."""
    amounts = {}
    for visual in visuals:
        measure = visual["measures"][0]
        if (len(visual["by"]) == 2 or visual["type"] == "share") and measure["kind"] == "total":
            amounts.setdefault(visual["by"][-1]["column"], measure["column"])
    return amounts


def _pack_lines(table, dates, dimensions, amounts, splitters):
    keys, dims = {}, []
    for i, column in enumerate(dimensions):
        entry = {"name": str(column), "label": _capital(pretty(column))}
        if column in dates:
            keys[f"d{i}"] = (dates[column] - EPOCH).dt.days
            dims.append({**entry, "type": "date", "unit": trend_unit(dates[column])})
            continue
        values, ordered = _in_order(column, list(table[column].dropna().unique()))
        labels = [cell_text(v) or str(v) for v in values]
        codes = table[column].map({v: code for code, v in enumerate(values)})
        blank = len(values) if codes.isna().any() else None
        codes = codes.fillna(len(values)).astype(int)
        keys[f"d{i}"] = codes
        dims.append({
            **entry, "type": "category", "values": labels if blank is None else [*labels, BLANK], "blank": blank,
            "ordered": ordered, "series": _series(codes, table[splitters[column]] if column in splitters else None),
        })

    frame = pd.DataFrame({**keys, **{f"a{i}": table[c].astype(float) for i, c in enumerate(amounts)}}, index=table.index)
    result = {
        "dims": dims, "step": "day",
        "amounts": [{"name": str(c), "label": _capital(pretty(c)), "usual": usual_measure(c)} for c in amounts],
    }
    if len(frame) <= MAX_PACKED_ROWS:
        result["counts"] = None  # every line is one row
        lines = frame
        for i, entry in enumerate(result["amounts"]):
            entry["values"] = [None if pd.isna(v) else _short(v) for v in frame[f"a{i}"]]
    else:
        lines = _pack_together(frame, table, dates, dimensions, result)
    for i, entry in enumerate(dims):
        entry["codes"] = [None if pd.isna(c) else int(c) for c in lines[f"d{i}"]]
    return result


def _pack_together(frame, table, dates, dimensions, result):
    """One line per combination of categories and days. Days become months if that is still
    too much."""
    keys = [c for c in frame.columns if c.startswith("d")] or [pd.Series(0, index=frame.index)]
    groups = frame.groupby(keys, dropna=False, sort=True)
    if groups.ngroups > MAX_PACKED_ROWS and dates:
        for i, column in enumerate(dimensions):
            if column in dates:
                frame[f"d{i}"] = (dates[column].dt.to_period("M").dt.start_time - EPOCH).dt.days
        result["step"], groups = "month", frame.groupby(keys, dropna=False, sort=True)
    if groups.ngroups > MAX_PACKED_ROWS:
        widest = max((c for c in dimensions if c not in dates), key=lambda c: table[c].nunique())
        raise ValueError(
            f"This dashboard would need {groups.ngroups:,} different combinations, more than the {MAX_PACKED_ROWS:,} a "
            f"page can handle. '{widest}' alone has {table[widest].nunique():,} different values. Leave it out."
        )
    counts = groups.size()
    result["counts"] = counts.tolist()
    for i, entry in enumerate(result["amounts"]):
        values = groups[f"a{i}"].agg(["sum", "count", "min", "max"])
        entry["count"] = values["count"].tolist()
        for part in ("sum", "min", "max"):
            entry[part] = [None if pd.isna(v) else _short(v) for v in values[part]]
    return counts.index.to_frame(index=False)


def _series(codes, amount):
    """The values that get a color of their own: those with the biggest amounts, or the most
    rows. Always the same ones, so that a color keeps its meaning whatever is filtered. The
    rest is shown as "Other"."""
    if codes.max() <= MAX_SERIES:
        return list(range(codes.max() + 1))
    sizes = codes.value_counts() if amount is None else amount.groupby(codes).sum().sort_values(ascending=False, kind="stable")
    return sorted(int(c) for c in sizes.head(MAX_SERIES).index)


def _describe_visual(visual, dates, lines):
    def measure_of(measure):
        if measure["kind"] == "ratio":
            return {"kind": "ratio", "top": measure_of(measure["top"]), "bottom": measure_of(measure["bottom"])}
        if measure["kind"] == "different":
            return {"kind": "different", "dim": _position(lines["dims"], measure["column"])}
        if measure["kind"] == "rows":
            return {"kind": "rows"}
        return {"kind": measure["kind"], "amount": _position(lines["amounts"], measure["column"])}

    by = [{"dim": _position(lines["dims"], d["column"])} for d in visual["by"]]
    for entry, dimension in zip(by, visual["by"]):
        if "unit" in dimension:
            entry["unit"] = trend_unit(dates[dimension["column"]]) if dimension["unit"] == "auto" else dimension["unit"]
    return {
        "type": visual["type"], "title": visual["title"], "measures": [measure_of(m) for m in visual["measures"]],
        "by": by, "top": visual["top"], "unit": visual["unit"], "size": visual["size"],
    }


# ---------------------------------------------------------------- facts for the AI


def _named(key):
    parts = key if isinstance(key, tuple) else (key,)
    return " + ".join(cell_text(p) or str(p) for p in parts)


def _ranked_facts(values):
    ranked = values.sort_values(ascending=False, kind="stable")
    listed = [{"group": _named(k), "value": v} for k, v in ranked.items()]
    return {"groups": len(listed), "highest": listed[:3], "lowest": listed[-1] if len(listed) > 3 else None}


def _time_facts(table, dates, measure, dimension):
    column = dimension["column"]
    unit = trend_unit(dates[column]) if dimension["unit"] == "auto" else dimension["unit"]
    values = evaluate(table, dates, measure, [dates[column].dt.to_period(PERIODS[unit])])
    if len(values) == 0:
        return {"period": unit, "periods": 0}
    _periods, complete = complete_periods(dates[column], unit)
    finished = values[[p for p in values.index if p in set(complete)]]
    facts = {
        "period": unit, "periods": len(values),
        "highest": {"period": str(values.idxmax()), "value": values.max()},
        "lowest": {"period": str(values.idxmin()), "value": values.min()},
        "incomplete_periods": [str(p) for p in values.index if p not in set(complete)],
    }
    if len(finished) >= 2:
        before, latest = finished.iloc[-2], finished.iloc[-1]
        facts["latest_complete"] = {
            "period": str(finished.index[-1]), "value": latest, "period_before": str(finished.index[-2]),
            "value_before": before, "percent_change": round((latest - before) / abs(before) * 100, 2) if before else None,
        }
    return facts


def visual_facts(visual, table, dates):
    """The main numbers of a visual, calculated from the data and not from the page, so the
    AI can say what the dashboard shows."""
    measure, by = visual["measures"][0], visual["by"]
    facts = {"visual": visual["text"], "shown_as": visual["type"]}
    if not by:
        whole = evaluate(table, dates, measure, [])
        facts["value"] = whole.iloc[0] if len(whole) else None
        if dates:
            latest = _time_facts(table, dates, measure, {"column": main_date(dates), "unit": "auto"}).get("latest_complete")
            return {**facts, "latest_complete": latest}
        return facts
    if len(by) == 1 and "unit" in by[0]:
        return {**facts, **_time_facts(table, dates, measure, by[0])}

    keys = []
    for dimension in by:
        if "unit" in dimension:
            unit = trend_unit(dates[dimension["column"]]) if dimension["unit"] == "auto" else dimension["unit"]
            keys.append(dates[dimension["column"]].dt.to_period(PERIODS[unit]))
        else:
            keys.append(table[dimension["column"]].astype(object).where(table[dimension["column"]].notna(), BLANK))
    return {**facts, **_ranked_facts(evaluate(table, dates, measure, keys))}
