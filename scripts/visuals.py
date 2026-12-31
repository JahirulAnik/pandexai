"""What a dashboard shows: reading "total amount by month", choosing visuals when none are
given, and packing the numbers the page needs to answer every click by itself."""
import re

import figures
import meanings
import pandas as pd
from cleaner import is_id_column, pick_row_key, read_date_column, standardize_casing, typed_view
from comparer import PERIODS, cell_text, complete_periods
from forecaster import MOST_STEPS, by_period, go_on
from gatherer import IDENTIFIER_WORDS, is_row_counter, name_words
from validator import take_column

UNITS = tuple(PERIODS)
MAX_PACKED_ROWS = 200_000
MAX_SERIES = 5
BLANK = "(blank)"
# What can be written after a visual, and isn't there unless somebody writes it.
NOTHING_MORE = {"top": None, "unit": None, "size": None, "versus": None, "against": None, "run": None, "change": False, "smooth": None, "goal": None, "ahead": None, "across": 0, "part": None, "order": None}
EPOCH = pd.Timestamp("1970-01-01")

VISUAL_HELP = (
    "Visuals look like: total amount | number of rows | average price by region | total amount by month | "
    "total amount by month and region | total amount by customer top 10 | total profit / total amount by month in % | "
    "(total sales - total cost) / total sales in % | total amount by month vs last year | total amount by month running within the year | total amount by month forecast 3 | "
    "pivot of total amount, average price by region, product across year | "
    "table of total amount, number of rows by region | map of total amount by country | scatter of total sales, total profit by customer | spread of amount"
)
AGGREGATES = {
    "total": "total", "sum of": "total", "sum": "total", "average": "average", "mean": "average",
    "lowest": "lowest", "minimum": "lowest", "min": "lowest", "highest": "highest", "maximum": "highest", "max": "highest",
}
AGGREGATE = re.compile(rf"({'|'.join(sorted(AGGREGATES, key=len, reverse=True))})\b\s*(?:of\s+)?(.+)", re.IGNORECASE)
TYPES = {
    "line": "line", "lines": "line", "area": "area", "columns": "columns", "column": "columns", "bars": "bars", "bar": "bars", "stacked": "stacked",
    "share": "share", "donut": "donut", "doughnut": "donut", "pie": "donut", "treemap": "treemap", "funnel": "funnel", "waterfall": "waterfall",
    "heatmap": "heatmap", "matrix": "matrix", "table": "table", "card": "card", "map": "map",
}
SIZES = ("narrow", "half", "wide", "full")
ADDITIVE = {"total", "rows"}
# Only what adds up to a whole can be shown as parts of it.
OF_A_WHOLE = {"share", "stacked", "area", "donut", "treemap", "funnel", "waterfall"}
SIGNS = {"+": "plus", "plus": "plus", "-": "minus", "\u2212": "minus", "minus": "minus", "*": "times", "\u00d7": "times", "times": "times", "/": "ratio", "divided by": "ratio"}
PARTS_OF = {"ratio": ("top", "bottom"), "plus": ("a", "b"), "minus": ("a", "b"), "times": ("a", "b")}

# Only columns named like an amount are added up. An average is never nonsense, a total often
# is: three people of 20 are not one of 60.
TOTAL_WORDS = [
    "revenue", "sales", "turnover", "umsatz", "amount", "total", "profit", "income", "cost", "fare", "freight",
    "quantity", "qty", "units", "sold", "spend", "spent", "expenses", "budget", "paid", "payment", "tax", "count", "orders",
    "visits", "visitors", "clicks", "views", "sessions", "hours", "downloads", "calls", "rows",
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


def _take(text, table, columns=None):
    """take_column for one table, or for several that are linked (model.py)."""
    return table.take(text, take_column, columns) if hasattr(table, "take_table") else take_column(text, table.columns if columns is None else columns)


def _take_table(text, table):
    """The table in "number of rows in customers", if there are several. "in €" is a unit."""
    match = re.match(r"(?:in|of|from)\s+(.+)", text, re.IGNORECASE)
    return table.take_table(match[1], take_column) if match and hasattr(table, "take_table") else None


def read_measure(text, table, inside=()):
    """Takes "total amount" or "(total sales - total cost) / total sales" off the front. Returns (measure, rest).
    inside are the key figures that are being explained right now."""
    def single(t, _table):
        return _read_single(t, table, inside)

    return _read_chain(text, table, r"\+|-|\u2212|plus\b|minus\b", lambda t, _table: _read_chain(t, table, r"/|\*|\u00d7|times\b|divided by\b", single))


def _take_figure(text, table, inside):
    """A key figure that the project has defined (figures.py), by its name. Its measure is the whole formula,
    so everything else works as if it had been written out. Returns (measure, rest) or None."""
    found = figures.take(text)
    if found is None:
        return None
    (figure, rest), name = found, found[0]["name"]
    if (match := AGGREGATE.fullmatch(name)) and (own := _take(match[2], table)) and not own[1]:
        raise ValueError(f"'{name}' is a key figure in {figures.FILE}, and also the {AGGREGATES[match[1].lower()]} of the column '{own[0]}'. Give the key figure another name.")
    if name.lower() in inside:
        raise ValueError(f"The key figure '{name}' is explained with itself.")
    try:
        measure, more = read_measure(figure["formula"], table, (*inside, name.lower()))
        unit = re.fullmatch(r"in\s+(\S+)", more, re.IGNORECASE)
        if more and not unit:
            raise ValueError(f"'{more}' at the end couldn't be understood.")
        if not _has_data(measure):
            raise ValueError("There is nothing from the data in it.")
    except ValueError as e:
        raise ValueError(f"The key figure '{name}' ({figure['formula']}) doesn't work here. {e}") from e
    return {**{k: v for k, v in measure.items() if k != "unit"}, "figure": name, **({"unit": unit[1]} if unit else {})}, rest


def _read_chain(text, table, signs, read_part):
    """a + b - c, from the left to the right."""
    measure, rest = read_part(text, table)
    while match := re.match(rf"({signs})\s*(.+)", rest, re.IGNORECASE):
        right, rest = read_part(match[2], table)
        kind = SIGNS[match[1].lower()]
        first, second = PARTS_OF[kind]
        measure = {"kind": kind, first: measure, second: right}
    return measure, rest


def _read_single(text, table, inside=()):
    if found := _take_figure(text, table, inside):
        return found
    if text.startswith("("):
        measure, rest = read_measure(text[1:].strip(), table, inside)
        if not rest.startswith(")"):
            raise ValueError(f"A bracket in '{text}' isn't closed.")
        return measure, rest[1:].strip()
    if match := re.match(r"(\d+(?:\.\d+)?)(%)?(?![\w.])\s*(.*)", text):
        return {"kind": "number", "value": float(match[1]) / (100 if match[2] else 1)}, match[3]
    if match := re.match(r"(?:number|count) of rows\b\s*(.*)", text, re.IGNORECASE):
        measure, rest = {"kind": "rows"}, match[1]
        if found := _take_table(rest, table):
            measure["table"], rest = found
    elif (match := re.match(r"(?:number|count) (of\s+.+)", text, re.IGNORECASE)) and (found := _take_table(match[1], table)):
        measure, rest = {"kind": "rows", "table": found[0]}, found[1]
    elif match := re.match(r"number of (?:different|distinct|unique)\s+(.+)", text, re.IGNORECASE):
        found = _take(match[1], table)
        if found is None:
            raise ValueError(f"'{match[1]}' doesn't start with a column. The columns are: {_listing(table.columns)}.")
        measure, rest = {"kind": "different", "column": found[0]}, found[1]
    elif (match := AGGREGATE.match(text)) and (found := _take(match[2], table)):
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
    return measure, rest


def read_dimension(text, table, dates):
    """Takes "region", "month" or "month of ship_date" off the front. Returns (dimension, rest)."""
    found = _take(text, table)
    # "by month" means the time, even if another table has a column with this name, and so does "day of order_date".
    if found and re.match(rf"(?:{'|'.join(UNITS)})s?\s+of\s+\S", text, re.IGNORECASE) and re.match(r"of\s", found[1], re.IGNORECASE):
        found = None
    if found and not (hasattr(table, "take_table") and table.owner[found[0]][0] and re.fullmatch("|".join([*UNITS, "date", "time"]), str(table.owner[found[0]][1]), re.IGNORECASE)):
        column, rest = found
        return ({"column": column, "unit": "auto"} if column in dates else {"column": column}), rest
    match = re.match(rf"({'|'.join(UNITS)}|date|time)s?\b\s*(.*)", text, re.IGNORECASE)
    if not match:
        raise ValueError(f"'{text}' doesn't start with a column. The columns are: {_listing(table.columns)}.")
    if not dates:
        raise ValueError(f"There is no date column in this file, so nothing can be shown by {match[1]}.")
    unit, rest, column, is_main = match[1].lower(), match[2], main_date(dates), hasattr(table, "take_table")
    if of := re.match(r"of\s+(.+)", rest, re.IGNORECASE):
        found = _take(of[1], table, dates)
        if found is None and is_main and (own := re.match(r"date\b\s*(.*)", of[1], re.IGNORECASE)):
            return {"column": column, "unit": unit if unit in UNITS else "auto", "is_main": True}, own[1]
        if found is None:
            raise ValueError(f"'{of[1]}' doesn't start with a date column. The date columns are: {_listing(dates)}.")
        (column, rest), is_main = found, False
    return {"column": column, "unit": unit if unit in UNITS else "auto", **({"is_main": True} if is_main else {})}, rest


def _is_additive(measure):
    """Whether the results of the parts add up to the result of the whole. A total does, and so does a
    difference of two totals, or a total times 1.19."""
    kind = measure["kind"]
    if kind in ("plus", "minus"):
        return _is_additive(measure["a"]) and _is_additive(measure["b"])
    if kind in ("times", "ratio"):
        first, second = (measure[part] for part in PARTS_OF[kind])
        return second["kind"] == "number" and _is_additive(first) or kind == "times" and first["kind"] == "number" and _is_additive(second)
    return kind in ADDITIVE


def _has_data(measure):
    return any(_has_data(measure[part]) for part in PARTS_OF[measure["kind"]]) if measure["kind"] in PARTS_OF else measure["kind"] != "number"


def read_visuals(texts, table, dates):
    """Reads several lines. "page: Details" begins a new page, and "text: ..." is a note. Returns (visuals,
    names of the pages, [(line, why it doesn't fit)])."""
    visuals, pages, problems = [], [], []
    for text in texts:
        if match := re.fullmatch(r"page:\s*(.+)", text.strip(), re.IGNORECASE):
            if visuals and not pages:
                pages.append("Overview")
            pages.append(match[1].strip()[:60])
            continue
        try:
            visuals.append({**parse_visual(text, table, dates), "page": max(len(pages) - 1, 0)})
        except ValueError as e:
            problems.append((text, str(e)))
    return visuals, pages, problems


MOST_ROWS_OF_PIVOT, MOST_COLUMNS_OF_PIVOT, MOST_VALUES_OF_PIVOT = 4, 3, 8


def _read_pivot(text, table, dates, visual):
    """"total amount, Margin by region, product across year as share of the row top 5 highest first". What is
    after "across" are the columns: the last ones of "by"."""
    def dimension(rest):
        if re.match(r"weekdays?\b", rest, re.IGNORECASE) and not _take(rest, table):
            unit = next(u for u in UNITS if not _take(u, table))  # any will do, as long as it isn't a column
            found, rest = read_dimension(re.sub(r"^weekdays?", unit, rest, flags=re.IGNORECASE), table, dates)
            return {**found, "unit": "weekday"}, rest
        return read_dimension(rest, table, dates)

    def several(read, rest):
        found, rest = read(rest)
        found = [found]
        while match := re.match(r"(?:,|and\b)\s*(.+)", rest, re.IGNORECASE):
            one, rest = read(match[1])
            found.append(one)
        return found, rest

    measures, rest = several(lambda t: read_measure(t, table), text)
    rows, columns = [], []
    if match := re.match(r"by\s+(.+)", rest, re.IGNORECASE):
        rows, rest = several(dimension, match[1])
    if match := re.match(r"across\s+(.+)", rest, re.IGNORECASE):
        columns, rest = several(dimension, match[1])
    while rest:
        if match := re.match(r"as\s+(?:a\s+)?shares?\s+of\s+(?:the\s+|each\s+)?(all|whole|total|row|column)s?\b\s*(.*)", rest, re.IGNORECASE):
            visual["part"], rest = {"row": "row", "column": "column"}.get(match[1].lower(), "all"), match[2]
        elif match := re.match(r"(highest|lowest)\s+first\b\s*(.*)", rest, re.IGNORECASE):
            visual["order"], rest = {"highest": "high", "lowest": "low"}[match[1].lower()], match[2]
        elif match := re.match(r"top\s+(\d+)\b\s*(.*)", rest, re.IGNORECASE):
            visual["top"], rest = max(1, int(match[1])), match[2]
        elif match := re.match(r"in\s+(\S+)\s*(.*)", rest, re.IGNORECASE):
            visual["unit"], rest = match[1], match[2]
        elif match := re.match(rf"({'|'.join(SIZES)})\b\s*(.*)", rest, re.IGNORECASE):
            visual["size"], rest = match[1].lower(), match[2]
        else:
            raise ValueError(f"'{rest}' at the end of '{visual['text']}' couldn't be understood. A pivot table looks like: pivot of total amount, number of rows by region, product across year as share of the row")
    for some, most, what in ((measures, MOST_VALUES_OF_PIVOT, "numbers"), (rows, MOST_ROWS_OF_PIVOT, "things after 'by'"), (columns, MOST_COLUMNS_OF_PIVOT, "things after 'across'")):
        if len(some) > most:
            raise ValueError(f"A pivot table can have {most} {what} at the most.")
    names = [(d["column"], d.get("unit")) for d in [*rows, *columns]]
    if twice := next((column for i, (column, unit) in enumerate(names) if (column, unit) in names[:i]), None):
        raise ValueError(f"'{twice}' is in this pivot table twice.")
    if not all(map(_has_data, measures)):
        raise ValueError(f"'{visual['text']}' has nothing from the file in it.")
    if visual["part"] and not any(map(_is_additive, measures)):
        raise ValueError("Only totals and numbers of rows add up to a whole, so only they can be shown as a share.")
    return {**visual, "type": "pivot", "measures": measures, "by": [*rows, *columns], "across": len(columns)}


# With a year next to it, "month" means January to December, so that the years can stand side by side.
CYCLES = {"month": ("quarter", "year"), "quarter": ("year",), "day": ("month",)}


def is_cyclic(by, dimension):
    unit = dimension.get("unit")
    return unit == "weekday" or any(d["column"] == dimension["column"] and d.get("unit") in CYCLES.get(unit, ()) for d in by)


def _read_spread(text, table, visual):
    found = _take(text, table)
    if found is None or not pd.api.types.is_numeric_dtype(table[found[0]]) or pd.api.types.is_bool_dtype(table[found[0]]):
        raise ValueError(f"'{text}' doesn't start with a column that holds numbers. It is written like this: spread of amount")
    if len(table) > MAX_PACKED_ROWS:
        raise ValueError(f"The spread of a column can only be shown for files with up to {MAX_PACKED_ROWS:,} rows.")
    if found[1] and not re.fullmatch(rf"(?:{'|'.join(SIZES)})", found[1], re.IGNORECASE):
        raise ValueError(f"'{found[1]}' at the end of '{visual['text']}' couldn't be understood.")
    return {**visual, "measures": [{"kind": "total", "column": found[0]}], "type": "spread", "size": found[1].lower() or None}


def parse_visual(text, table, dates):
    """Turns one written visual into {"text", "title", "type", "measures", "by", "top", "unit", "size"}, and
    what it is compared with: "versus", "run", "change", "smooth" and "goal"."""
    text = text.strip()
    title, body = None, text
    if match := re.match(r"text:\s*(.+)", text, re.IGNORECASE):
        return {**NOTHING_MORE, "text": text, "title": None, "type": "text", "words": match[1], "measures": [], "by": []}
    if match := re.match(r"([^:\"]+):\s+(.+)", text):  # not the colon in "Unnamed: 0"
        title, body = match[1].strip(), match[2]
    visual = {"text": text, "title": title, "by": [], **NOTHING_MORE}

    if match := re.match(r"(?:spread|distribution|histogram) of\s+(.+)", body, re.IGNORECASE):
        return _settled(_read_spread(match[1], table, visual), table)
    if match := re.match(r"pivot of\s+(.+)", body, re.IGNORECASE):
        return _settled(_read_pivot(match[1], table, dates, visual), table)
    listed = re.match(r"(table|scatter|map) of\s+(.+)", body, re.IGNORECASE)
    rest, on_map = listed[2] if listed else body, bool(listed) and listed[1].lower() == "map"
    listed = None if on_map else listed
    measure, rest = read_measure(rest, table)
    measures = [measure]
    while rest.startswith(",") and listed:
        measure, rest = read_measure(rest[1:].strip(), table)
        measures.append(measure)
    if not listed and (found := _read_against(rest, table)):
        visual["versus"], (visual["against"], rest) = "measure", found

    if match := re.match(r"by\s+(.+)", rest, re.IGNORECASE):
        dimension, rest = read_dimension(match[1], table, dates)
        visual["by"].append(dimension)
        while match := re.match(r"(?:and|,)\s+(.+)", rest, re.IGNORECASE):
            dimension, rest = read_dimension(match[1], table, dates)
            visual["by"].append(dimension)

    wanted = None
    while rest:
        if match := re.match(r"top\s+(\d+)\b\s*(.*)", rest, re.IGNORECASE):
            visual["top"], rest = max(1, int(match[1])), match[2]
        elif match := re.match(rf"as\s+(?:an?\s+)?({'|'.join(TYPES)})\b(?:\s+chart)?\s*(.*)", rest, re.IGNORECASE):
            wanted, rest = TYPES[match[1].lower()], match[2]
        elif match := re.match(r"as\s+(?:growth|change)\b\s*(.*)", rest, re.IGNORECASE):
            visual["change"], rest = True, match[1]
        elif match := re.match(r"(?:compared\s+(?:with|to)|versus|vs\.?)\s+(?:the\s+)?(?:last|previous|prior)\s+year\b\s*(.*)", rest, re.IGNORECASE):
            visual["versus"], rest = "year", match[1]
        elif not visual["versus"] and (found := _read_against(rest, table)):
            visual["versus"], (visual["against"], rest) = "measure", found
        elif match := re.match(r"running\b(?:\s+(within the year|per year))?\s*(.*)", rest, re.IGNORECASE):
            visual["run"], rest = "year" if match[1] else "all", match[2]
        elif match := re.match(r"smoothed(?:\s+over\s+(\d+))?\b\s*(.*)", rest, re.IGNORECASE):
            visual["smooth"], rest = min(max(int(match[1] or 3), 2), 60), match[2]
        elif match := re.match(r"(?:with\s+(?:an?\s+)?)?forecast\b(?:\s+(?:of\s+|for\s+)?(\d+)(?:\s+(?:day|week|month|quarter|year)s?\b)?)?\s*(.*)", rest, re.IGNORECASE):
            visual["ahead"], rest = min(max(int(match[1]), 1), MOST_STEPS) if match[1] else "auto", match[2]
        elif match := re.match(r"(?:goal|target)\s+(-?\d[\d,]*(?:\.\d+)?)(%)?(?!\w)\s*(.*)", rest, re.IGNORECASE):
            visual["goal"], rest = float(match[1].replace(",", "")) / (100 if match[2] else 1), match[3]
        elif match := re.match(r"in\s+(\S+)\s*(.*)", rest, re.IGNORECASE):
            visual["unit"], rest = match[1], match[2]
        elif match := re.match(rf"({'|'.join(SIZES)})\b\s*(.*)", rest, re.IGNORECASE):
            visual["size"], rest = match[1].lower(), match[2]
        else:
            raise ValueError(f"'{rest}' at the end of '{text}' couldn't be understood. {VISUAL_HELP}")

    if not all(map(_has_data, measures)):
        raise ValueError(f"'{text}' has nothing from the file in it. {VISUAL_HELP}")
    visual["measures"] = measures
    visual["type"] = _pick_type(visual, listed[1].lower() if listed else "map" if on_map else wanted)
    if visual["type"] == "map":
        places_of(visual["by"][0]["column"], table)  # says so if there is nothing to show
    _check_comparison(visual, dates)
    return _settled(visual, table)


def _settled(visual, table):
    return table.settle(visual, PARTS_OF) if hasattr(table, "settle") else visual


def _read_against(text, table):
    """"vs total target": another number to compare with. None if it is something else."""
    match = re.match(r"(?:compared\s+(?:with|to)|versus|vs\.?)\s+(.+)", text, re.IGNORECASE)
    if not match or re.match(r"(?:the\s+)?(?:last|previous|prior)\s+year\b", match[1], re.IGNORECASE):
        return None
    try:
        return read_measure(match[1], table)
    except ValueError:
        return None


def _check_comparison(visual, dates):
    """Growth needs a time before it, and a goal something it can be drawn into."""
    text, by, kind = visual["text"], visual["by"], visual["type"]
    is_time = bool(by) and "unit" in by[0]
    if (visual["run"] or visual["change"] or visual["smooth"]) and (not is_time or len(by) > 1 or kind not in ("line", "columns", "table")):
        raise ValueError(f"'{text}' needs one thing after 'by', and that has to be a day, week, month, quarter or year, shown as a line, columns or a table.")
    if visual["run"] and not all(map(_is_additive, visual["measures"])):
        raise ValueError(f"'{text}' can't be a running total. Only totals and numbers of rows add up.")
    if visual["versus"] == "measure" and (len(by) > 1 or kind not in ("card", "line", "columns", "bars")):
        raise ValueError(f"'{text}' can compare two numbers as one number, a line, columns or bars, with at most one thing after 'by'. In a table they are listed: table of ..., ...")
    if visual["versus"] == "year":
        if not dates:
            raise ValueError("There is no date column in this file, so nothing can be compared with last year.")
        if len(by) > 1 or kind not in ("card", "line", "columns", "bars", "table"):
            raise ValueError(f"'{text}' can be compared with last year as one number, a line, columns, bars or a table, with at most one thing after 'by'.")
    if visual["ahead"] and (not is_time or len(by) > 1 or kind not in ("line", "columns") or visual["run"] or visual["smooth"] or visual["change"] or visual["versus"]):
        raise ValueError(f"'{text}' can't have a forecast. It works for one number over time as a line or columns, such as: total amount by month forecast 3")
    if visual["goal"] is not None and (len(by) > 1 or kind not in ("card", "line", "columns", "bars")):
        raise ValueError(f"'{text}' can have a goal as one number, a line, columns or bars.")


def possible_types(by, additive):
    """What a visual can be shown as, the usual choice first. The page has the same rules."""
    if not by:
        return ["card"]
    if "unit" in by[0]:
        if len(by) == 1:
            return ["line", "columns", *(["waterfall"] if additive else []), "table"]
        return ["line", *(["columns", "area", "share"] if additive else []), "matrix"]
    if len(by) == 1:
        return ["bars", "columns", *(["share", "donut", "treemap", "funnel", "waterfall"] if additive else []), "table"]
    return [*(["stacked"] if additive else []), "heatmap", "matrix"]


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
    if wanted == "scatter":
        if len(visual["measures"]) != 2 or len(by) != 1 or times:
            raise ValueError(f"'{text}' needs two numbers and one thing after 'by'. It is written like this: scatter of total sales, total profit by customer")
        return wanted
    possible = possible_types(by, additive)
    if wanted is None:
        return possible[0]
    if wanted == "map":
        if len(by) != 1 or times:
            raise ValueError(f"'{text}' needs one thing after 'by' for a map, such as country, state or city. It is written like this: map of total sales by country")
        return wanted
    if wanted not in possible:
        why = " Only totals and numbers of rows add up to a whole." if wanted in OF_A_WHOLE and not additive else ""
        raise ValueError(f"'{text}' can't be shown as {wanted}. It can be: {', '.join(sorted(possible))}.{why}")
    return wanted


def places_of(column, table, is_wish=True):
    """Where the values of a column are on the map. Positions in the file itself come first, then the names
    of countries, regions and cities. If it is only a try, None says that they are no places."""
    import places

    whole = table.tables[table.owner[column][0]] if hasattr(table, "owner") and not hasattr(table, "belongs") else table.frame if hasattr(table, "belongs") else table
    values = table[column].dropna()
    labels = [cell_text(v) or str(v) for v in dict.fromkeys(values)]
    if len(labels) > places.MOST_POINTS:
        if is_wish:
            raise ValueError(f"'{column}' has {len(labels):,} different values. A map can show {places.MOST_POINTS:,} at the most.")
        return None
    found, positions = None, places.position_columns(whole.columns)
    if positions and column not in positions:
        keys = whole[table.owner[column][1] if hasattr(table, "owner") and not hasattr(table, "belongs") else column].map(lambda v: cell_text(v) or str(v), na_action="ignore")
        if (is_wish or places.hint_of(column)) and keys.notna().any():
            found = places.from_positions(labels, keys, whole[positions[0]], whole[positions[1]])
            found = found if found and len(found["places"]) >= len(labels) / 2 else None
    found = found or (places.locate(labels, column, 0.01 if is_wish else 0.6) if is_wish or places.hint_of(column) else None)
    if found is None and is_wish:
        raise ValueError(f"None of the values in '{column}' is a country, a region or a city that PandexAI knows, such as {', '.join(labels[:4])}. Columns with latitude and longitude work too.")
    return found


def measure_label(measure):
    if measure.get("figure"):
        return measure["figure"]
    kind = measure["kind"]
    if kind == "rows":
        return f"number of {_plural(pretty(measure['of']))}" if measure.get("of") else "number of rows"
    if kind == "number":
        return f"{measure['value']:.12g}"
    if kind in PARTS_OF:
        sign = {"ratio": "/", "times": "*", "plus": "+", "minus": "-"}[kind]
        first, second = (measure[part] for part in PARTS_OF[kind])
        return f"{_in_brackets(first, kind, False)} {sign} {_in_brackets(second, kind, True)}"
    name = pretty(measure["column"])
    return f"number of different {_plural(name)}" if kind == "different" else f"{kind} {name}"


def measure_text(measure, name=None, rows=lambda table: "number of rows"):
    """A number as it is read by read_measure. rows says how the rows of a table are called."""
    kind = measure["kind"]
    if measure.get("figure") and not name:
        return measure["figure"]
    if kind in PARTS_OF:
        first, second = (measure[part] for part in PARTS_OF[kind])
        return f"({measure_text(first, name, rows)}) {({'ratio': '/', 'times': '*', 'plus': '+', 'minus': '-'})[kind]} ({measure_text(second, name, rows)})"
    if kind == "number":
        return f"{measure['value']:.12g}"
    if kind == "rows":
        return rows(measure.get("table", 0))
    column = str(name(measure["column"]) if name else measure["column"])
    return f"{'number of different' if kind == 'different' else kind} {column if re.fullmatch(r'[a-zA-Z0-9_]+', column) else chr(34) + column + chr(34)}"


def visual_line(visual, name=None, rows="number of rows"):
    """A chart as the line it is read from, the way the page writes it. name says what a column is called
    where the line is going to be used. Key figures are written out then: there they would mean other columns."""
    def quoted(column):
        text = str(name(column) if name else column)
        return text if re.fullmatch(r"\w+", text) else f'"{text}"'

    def of(measure):
        return measure_text(measure, name, lambda _table: rows)

    kind, by = visual["type"], visual["by"]
    if kind == "text":
        return visual["text"]
    if kind == "pivot":
        return pivot_line(visual, of, quoted)
    listed = kind in ("table", "scatter")
    line = f"spread of {quoted(visual['measures'][0]['column'])}" if kind == "spread" else (f"{kind} of " if listed else "") + ", ".join(map(of, visual["measures"]))
    if by:
        line += " by " + " and ".join(f"{d['unit']} of {quoted(d['column'])}" if d.get("unit", "auto") != "auto" else quoted(d["column"]) for d in by)
    line += f" top {visual['top']}" if visual["top"] else ""
    line += f" as {kind}" if not listed and kind not in ("spread", "card") else ""
    line += {"year": " running within the year", "all": " running"}.get(visual["run"], "")
    line += f" smoothed over {visual['smooth']}" if visual["smooth"] else ""
    line += f" vs {of(visual['against'])}" if visual["against"] else " vs last year" if visual["versus"] else ""
    line += " as growth" if visual["change"] else ""
    line += {None: "", "auto": " forecast"}.get(visual["ahead"], f" forecast {visual['ahead']}")
    line += f" goal {visual['goal']:.12g}" if visual["goal"] is not None else ""
    first = visual["measures"][0]
    unit = visual["unit"] or name and first.get("unit")
    line += (f" in {unit}" if unit else "") + (f" {visual['size']}" if visual["size"] else "")
    title = visual["title"] or name and first.get("figure") and not by and first["figure"]
    return f"{title}: {line}" if title else line


def pivot_line(visual, of, quoted):
    def dimensions(some):
        return ", ".join(f"{d['unit']} of {quoted(d['column'])}" if d.get("unit", "auto") != "auto" else quoted(d["column"]) for d in some)

    split = len(visual["by"]) - visual["across"]
    rows, columns = visual["by"][:split], visual["by"][split:]
    line = f"pivot of {', '.join(map(of, visual['measures']))}" + (f" by {dimensions(rows)}" if rows else "") + (f" across {dimensions(columns)}" if columns else "")
    line += f" as share of the {visual['part']}".replace("the all", "all") if visual["part"] else ""
    line += {"high": " highest first", "low": " lowest first"}.get(visual["order"], "") + (f" top {visual['top']}" if visual["top"] else "")
    line += (f" in {visual['unit']}" if visual["unit"] else "") + (f" {visual['size']}" if visual["size"] else "")
    return f"{visual['title']}: {line}" if visual["title"] else line


def suggest_pivot(table, dates):
    """A first pivot table: the main number for the best category, and for each year or month next to it."""
    kinds, main = sort_columns(table, dates), main_measure(table, dates)
    counted = counting_column(table)
    groups = [c for c in [*sorted(kinds["categories"], key=lambda c: (pd.api.types.is_numeric_dtype(table[c]), abs(table[c].nunique() - 5))), *kinds["names"]] if c != counted and table[c].nunique() > 1]
    # In a small table hardly anything repeats often enough to be a category.
    groups = groups or [c for c in table.columns if c not in dates and not pd.api.types.is_numeric_dtype(table[c]) and 1 < table[c].nunique() < len(table)]
    rows = f" by {_quoted(groups[0])}" if groups else ""
    if dates and dates[main_date(dates)].nunique() > 1:
        when, days = main_date(dates), dates[main_date(dates)].dropna()
        unit = next((u for u in ("year", "quarter", "month") if 2 <= days.dt.to_period(PERIODS[u]).nunique() <= 14), "month")
        return f"pivot of {main}{rows} across {unit} of {_quoted(when)}" if groups else f"pivot of {main} by month of {_quoted(when)} across year of {_quoted(when)}"
    return f"pivot of {main}{rows}" + (f" across {_quoted(groups[1])}" if len(groups) > 1 and table[groups[1]].nunique() <= 24 else "")


def suggest_chart(table, dates):
    """One chart for the answer to a question: over time if there is a date, otherwise a bar for each thing."""
    kinds = sort_columns(table, dates)
    numbers = [c for c in table.columns if c not in dates and pd.api.types.is_numeric_dtype(table[c]) and not pd.api.types.is_bool_dtype(table[c]) and not is_id_column(c)]
    # In an answer with a few rows every number is an amount, unless it is what the rows are about.
    amounts = [c for c in numbers if c in kinds["amounts"]] or [c for c in numbers if name_words(c) and name_words(c)[-1] not in CALENDAR_WORDS]
    groups = [c for c in table.columns if c not in dates and c not in amounts and 1 < table[c].nunique()]
    measure = f"{usual_measure(amounts[0])} {_quoted(amounts[0])}" if amounts else "number of rows"
    if len(table) == 1 or not dates and not groups:
        return measure
    if dates and dates[main_date(dates)].nunique() > 1:
        when = _quoted(main_date(dates))
        split = next((c for c in groups if table[c].nunique() <= 8 and len(table) > dates[main_date(dates)].nunique()), None)
        return f"{measure} by {when} and {_quoted(split)}" if split else f"{measure} by {when}"
    if not groups:
        return measure
    first = max(groups, key=lambda c: table[c].nunique() * (1 if table[c].nunique() <= 60 else 0.01)) if len(groups) > 1 else groups[0]
    second = next((c for c in groups if c != first and table[c].nunique() <= 8 and len(table) > table[first].nunique()), None)
    return f"{measure} by {_quoted(first)}" + (f" and {_quoted(second)}" if second else f" top {20}" if table[first].nunique() > 24 else "")


def _in_brackets(measure, inside, is_second):
    """a - (b + c) and (a + b) / c need them, a + b * c doesn't."""
    needs = not measure.get("figure") and (measure["kind"] in ("plus", "minus") and (inside in ("ratio", "times") or is_second) or measure["kind"] in ("ratio", "times") and inside in ("ratio", "times") and is_second)
    return f"({measure_label(measure)})" if needs else measure_label(measure)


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


def counting_column(table):
    """The column that says how many rows are behind each one, if a database has added them up before
    (sums_query in sources.py). Then the number of rows is its total, and an average has to be divided by it."""
    for column in table.columns:
        values = table[column].dropna() if str(column).lower() == "rows" else ()
        if len(values) and pd.api.types.is_numeric_dtype(values) and (values % 1 == 0).all() and (values >= 1).all():
            return column
    return None


def leading_amounts(table, dates, amounts=None):
    """The columns with amounts, those that most questions are about first: sales before the discount."""
    leading, lent = [*TOTAL_WORDS, "price", "salary", "rating", "score"], table.attrs.get("lent", ())

    def importance(column):
        return min([leading.index(w) for w in name_words(column) if w in leading], default=len(leading))

    # A price that is looked up in the list of products isn't an amount of an order.
    return sorted((c for c in (sort_columns(table, dates)["amounts"] if amounts is None else amounts) if c not in lent), key=importance)


def main_measure(table, dates):
    """What somebody most likely wants to know, if they only name a file: "total amount"."""
    counted = counting_column(table)
    amounts = [c for c in leading_amounts(table, dates) if c != counted]
    if not amounts:
        return f"total {_quoted(counted)}" if counted is not None else "number of rows"
    usual = usual_measure(amounts[0])
    return f"total {_quoted(amounts[0])} / total {_quoted(counted)}" if counted is not None and usual == "average" else f"{usual} {_quoted(amounts[0])}"


def suggest_dashboard(table, dates):
    """A sensible dashboard for data nobody has described: headline numbers, how the main
    amount develops, and what it is made of. Returns (visuals, filters) as text, in the same
    form the user or the AI would write them."""
    counted = counting_column(table)
    lent, owners = table.attrs.get("lent", ()), table.attrs.get("owners", {})
    own = {str(owners[c][1]).lower() for c in owners if c in table.columns and c not in lent}
    # The region of a customer would only repeat the region of the order.
    skipped = {counted, *(c for c in lent if str(owners[c][1]).lower() in own)}
    kinds = {kind: [c for c in columns if c not in skipped] for kind, columns in sort_columns(table, dates).items()}
    each = f" / total {_quoted(counted)}" if counted is not None else ""

    def readable(column):  # words before codes, and about five groups before two or twelve
        values = table[column].dropna()
        return pd.api.types.is_numeric_dtype(values), abs(values.nunique() - 5)

    amounts = leading_amounts(table, dates, kinds["amounts"])
    categories = sorted((c for c in kinds["categories"] if table[c].nunique() > 1), key=readable)
    names = sorted(kinds["names"], key=lambda c: (
        not set(name_words(c)) & ENTITY_WORDS, is_id_column(c), not set(name_words(c)) & PLACE_WORDS))
    # With the list of customers linked, their names say more than their numbers.
    through = table.attrs.get("through", {})
    names = [c for c in names if not (c in through and is_id_column(c) and any(
        owners[n][0] == through[c] and not is_id_column(n) and table[n].nunique() >= 0.9 * table[c].nunique() for n in [*categories, *names] if n in lent))]
    places, categories = [*categories, *names[:4]], categories[:4]
    measures = [f"total {_quoted(c)}{each}" if each and usual_measure(c) == "average" else f"{usual_measure(c)} {_quoted(c)}" for c in amounts]
    count = f"total {_quoted(counted)}" if counted is not None else "number of rows"
    main = measures[0] if measures else count

    row_key = pick_row_key(table)
    rows = f"Number of rows: {count}" if counted is not None else count
    if counted is None and row_key is not None and _things(row_key).lower() not in IDENTIFIER_WORDS:
        rows = f"{_things(row_key)}: number of rows"
    visuals = [rows, *(f"Average {pretty(c)}: {m}" if each and m.endswith(each) else m for c, m in zip(amounts[:2], measures))]
    if counted is not None:
        if amounts and not main.endswith(each):
            visuals.append(f"Average {pretty(amounts[0])}: {main}{each}")
    elif main.startswith("total"):
        visuals.append(f"average {_quoted(amounts[0])}")
    others = [c for c in table.columns if is_id_column(c) and c != row_key and table[c].nunique() > 1]
    if others:
        visuals.append(f"{_things(others[0])}: number of different {_quoted(others[0])}")

    when = _quoted(main_date(dates)) if dates else None
    if when:
        visuals.append(f"{main} by {when}")
    from places import hint_of

    # What is on the map doesn't need bars as well.
    place = next((c for c in places if hint_of(c) and places_of(c, table, False)), None)
    visuals += [f"{main} by {_quoted(c)}" for c in [c for c in categories if c != place][:2]]
    visuals += [f"{main} by {_quoted(c)} top 10" for c in [c for c in names if c != place][:2]]
    if place is not None:
        visuals.append(f"map of {main} by {_quoted(place)}")
    if when and categories:
        visuals.append(f"{main} by {when} and {_quoted(categories[0])}")
    elif len(categories) > 1:
        visuals.append(f"{main} by {_quoted(categories[0])} and {_quoted(categories[1])}")
    if categories and measures:
        visuals.append(f"table of {', '.join([*measures[:3], count])} by {_quoted(categories[0])}")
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
    column of keys per dimension, or nothing for the whole table. Of several tables, each number
    is counted in the rows of its own one."""
    keys = groups or [pd.Series("all", index=table.index)]
    rows = table.counted(measure) if hasattr(table, "counted") else table
    if measure["kind"] == "ratio":
        top, bottom = (evaluate(table, dates, measure[part], groups) for part in ("top", "bottom"))
        return (top / bottom.where(bottom != 0)).dropna()
    if measure["kind"] in PARTS_OF:
        a, b = (evaluate(table, dates, measure[part], groups) for part in ("a", "b"))
        if measure["kind"] == "times":
            return (a * b).dropna()
        # Where there is nothing to take away, the rest stays as it is.
        index = a.index.union(b.index)
        a, b = a.reindex(index).fillna(0), b.reindex(index).fillna(0)
        return a + b if measure["kind"] == "plus" else a - b
    if measure["kind"] in ("rows", "number"):
        size = rows.groupby(keys, observed=True).size()
        return size if measure["kind"] == "rows" else pd.Series(measure["value"], index=size.index)
    column = dates.get(measure["column"], table[measure["column"]])[rows.index] if measure["kind"] == "different" else (
        rows[measure["column"]].astype(float))
    grouped = column.groupby(keys, observed=True)
    result = {
        "total": lambda: grouped.sum(min_count=1), "average": grouped.mean, "lowest": grouped.min,
        "highest": grouped.max, "different": grouped.nunique,
    }[measure["kind"]]()
    return result.dropna()


def _columns_of(measure):
    if measure["kind"] in PARTS_OF:
        return [found for part in PARTS_OF[measure["kind"]] for found in _columns_of(measure[part])]
    return [] if measure["kind"] in ("rows", "number") else [(measure["kind"], measure["column"])]


def _measures_of(visual):
    return [*visual["measures"], *([visual["against"]] if visual["against"] else [])]


def _short(number):
    return float(f"{number:.12g}")


def pack(table, dates, visuals, filters, only_shown=False):
    """Everything the page needs to recalculate every visual for any filter, and to build new
    ones: the categories, days and amounts of every row. Rows that only differ in amounts
    are put together if there are too many, with their sums, counts and extremes, which is
    still exact for every measure. only_shown leaves out every column no visual needs."""
    several = hasattr(table, "belongs")  # the rows of several tables, see model.py
    main = table.date if several and table.date else page_date(visuals, dates)
    own = [] if only_shown else own_figures(table)
    needed = [c for m in [*(m for v in visuals for m in _measures_of(v)), *(own if len(table) <= MAX_PACKED_ROWS else [])] for c in _columns_of(m)]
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
    # What was only looked up in another table is an amount of that one. Here it would be counted many times.
    lent = [c for c in table.columns if table.owner_of(c) not in table.tables] if several else table.attrs.get("lent", ())
    more_amounts = [c for c in more_amounts if c not in lent]

    if not only_shown and len(table) <= MAX_PACKED_ROWS:
        dimensions, amounts = [*dimensions, *offered], [*amounts, *more_amounts]
    lines = _pack_lines(table, dates, list(dict.fromkeys(dimensions)), list(dict.fromkeys(amounts)), _splitters(visuals))
    data = {**lines, "date": None, "filters": [_position(lines["dims"], c) for c in filters]}
    data["visuals"] = [_describe_visual(v, dates, lines, table) for v in visuals]
    packed = {entry["name"] for entry in [*lines["dims"], *lines["amounts"]]}
    if own := [_describe_measure(m, lines, table) for m in own if all(str(c) in packed for _kind, c in _columns_of(m))]:
        data["figures"] = own
    maps = _maps(table, visuals, lines["dims"], only_shown)
    if maps:
        data["maps"] = maps
    if several:
        data["tables"] = [{**entry, "lines": count} for entry, count in zip(_describe_tables(table, dates), data.pop("lines"))]
        if table.date_label:  # the only date that a chart uses keeps its name
            next(d for d in data["dims"] if d["name"] == str(main))["label"] = _capital(pretty(table.date_label))
    if main is not None and dates[main].notna().any():
        own = dates[main][table.belongs == 0] if several and dates[main][table.belongs == 0].notna().any() else dates[main]
        data.update(date=_position(lines["dims"], main), unit=trend_unit(own), **_span_of(own))
    return data


def own_figures(table):
    """The key figures of the project that can be calculated from this table, as measures."""
    model, lent, found = getattr(table, "model", None), set(table.attrs.get("lent", ())) if not hasattr(table, "model") else set(), []
    for figure in figures.known().values():
        try:
            measure, _rest = read_measure(figure["name"], model or table)
        except ValueError:
            continue  # it is about another table
        if model:
            model.place(measure, PARTS_OF)
        columns = {column for _kind, column in _columns_of(measure)}
        if columns <= set(table.columns) and not columns & lent and (not model or set(_tables_of(measure)) <= set(table.tables)):
            found.append(measure)
    return found


def _maps(table, visuals, dims, only_shown):
    """The drawings behind the maps, by the number of the column. The editor can also show two more columns
    whose names sound like places."""
    import places

    wanted, found = [v["by"][0]["column"] for v in visuals if v["type"] == "map"], {}
    offered = [] if only_shown else [d["name"] for d in dims if d["type"] == "category" and d["name"] not in map(str, wanted) and len(d["values"]) > 1 and places.hint_of(d["name"])][:2]
    names = {str(c): c for c in table.columns}
    for column in dict.fromkeys([*map(str, wanted), *offered]):
        located, number = places_of(names[column], table, column not in offered), _position(dims, column)
        if located:
            found[str(number)] = places.draw(located, dims[number]["values"])
    return found


def _span_of(dates):
    """The first and the last day, and how far apart the days usually are."""
    days = pd.Series(sorted(dates.dropna().unique()))
    gap = days.diff().quantile(0.9) if len(days) > 1 else pd.Timedelta(0)
    return {"days": [(day - EPOCH).days for day in (days.iloc[0], days.iloc[-1])], "usualGap": gap / pd.Timedelta(days=1)}


def _describe_tables(table, dates):
    """For the page: which lines belong to which table, and whether a date filter means them."""
    found = []
    for t in table.tables:
        rows, name = table.belongs == t, table.model.names[t]
        own = dates[table.date][rows] if table.date and table.model.table_dates[t] else None
        span = _span_of(own) if own is not None and own.notna().any() else None
        found.append({
            "name": name, "label": _capital(pretty(name)), "rowCount": int(rows.sum()), "dated": own is not None, "usualGap": span["usualGap"] if span else 0,
            "date": _capital(pretty(table.model.main_date_of(t))) if own is not None else None})
    return found


def _position(entries, column):
    return next(i for i, entry in enumerate(entries) if entry["name"] == str(column))


def _splitters(visuals):
    """For every column that splits a chart into colors, the amount that chart adds up."""
    amounts = {}
    for visual in visuals:
        measure = visual["measures"][0] if visual["measures"] else {"kind": None}
        if (len(visual["by"]) == 2 or visual["type"] in ("share", "donut")) and measure["kind"] == "total":
            amounts.setdefault(visual["by"][-1]["column"], measure["column"])
    return amounts


def _pack_lines(table, dates, dimensions, amounts, splitters):
    keys, dims, several = {}, [], hasattr(table, "belongs")
    for i, column in enumerate(dimensions):
        entry = {"name": str(column), "label": _label_of(column, table), **_origin_of(column, table), **_meaning(column)}
        if column in dates:
            keys[f"d{i}"] = (dates[column] - EPOCH).dt.days
            dims.append({**entry, "type": "date", "unit": trend_unit(dates[column])})
            continue
        values, ordered = _in_order(column, list(table[column].dropna().unique()))
        labels = [cell_text(v) or str(v) for v in values]
        codes = table[column].map({v: code for code, v in enumerate(values)})
        known = table.knows(column) if several else pd.Series(True, index=table.index)
        blank = len(values) if codes[known].isna().any() else None
        codes = codes.fillna(len(values)).astype(int)
        keys[f"d{i}"] = codes.astype("Int64").where(known) if several else codes
        dims.append({
            **entry, "type": "category", "values": labels if blank is None else [*labels, BLANK], "blank": blank,
            "ordered": ordered, "series": _series(codes[known], table[splitters[column]][known] if column in splitters else None),
        })

    def amount(column):
        values = table[column].astype(float)
        return values.where(table.belongs == table.owner_of(column)) if several else values

    frame = pd.DataFrame({**keys, **{f"a{i}": amount(c) for i, c in enumerate(amounts)}}, index=table.index)
    result = {
        "dims": dims, "step": "day",
        "amounts": [{"name": str(c), "label": _label_of(c, table), "usual": usual_measure(c), **_meaning(c)} for c in amounts],
    }
    if several:
        frame.insert(0, "t", table.belongs)
        for entry, column in zip(dims, dimensions):
            entry["tables"] = [i for i, t in enumerate(table.tables) if table.knows(column)[table.belongs == t].any()]
        for entry, column in zip(result["amounts"], amounts):
            entry["table"] = table.tables.index(table.owner_of(column))
    if len(frame) <= MAX_PACKED_ROWS:
        result["counts"] = None  # every line is one row
        lines = frame
        for i, entry in enumerate(result["amounts"]):
            entry["values"] = [None if pd.isna(v) else _short(v) for v in frame[f"a{i}"]]
    else:
        lines = _pack_together(frame, table, dates, dimensions, result)
    for i, entry in enumerate(dims):
        entry["codes"] = [None if pd.isna(c) else int(c) for c in lines[f"d{i}"]]
    if several:
        counts = lines["t"].value_counts()
        result["lines"] = [int(counts.get(t, 0)) for t in table.tables]
    return result


def _meaning(column):
    """What somebody has written down about a column. The page shows it next to the charts that use it."""
    meaning = meanings.meaning_of(column)
    return {"meaning": meaning} if meaning else {}


def _origin_of(column, table):
    """With linked tables, the one that a column is from, so that the editor can list them by table."""
    if hasattr(table, "model"):
        owner = table.owner_of(column)
        return {"of": _capital(pretty(table.model.names[owner or 0]))}
    owner = table.attrs.get("owners", {}).get(column)
    return {"of": _capital(pretty(owner[0]))} if owner else {}


def _label_of(column, table):
    """"customers.region" reads "Region (customers)"."""
    owner = table.model.owner.get(column) if hasattr(table, "model") else table.attrs.get("owners", {}).get(column)
    if owner and str(column) != str(owner[1]):
        name = table.model.names[owner[0]] if hasattr(table, "model") else owner[0]
        return f"{_capital(pretty(owner[1]))} ({pretty(name)})"
    return _capital(pretty(column))


def _pack_together(frame, table, dates, dimensions, result):
    """One line per combination of categories and days. Days become months if that is still
    too much."""
    keys = [c for c in frame.columns if c.startswith("d") or c == "t"] or [pd.Series(0, index=frame.index)]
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


def _describe_measure(measure, lines, table):
    named = {part: measure[part] for part in ("figure", "unit") if part in measure}
    if note := figures.known().get(measure.get("figure", "").lower(), {}).get("note"):
        named["note"] = note
    if measure["kind"] in PARTS_OF:
        return {"kind": measure["kind"], **{part: _describe_measure(measure[part], lines, table) for part in PARTS_OF[measure["kind"]]}, **named}
    if measure["kind"] == "number":
        return dict(measure)
    own = {"table": table.tables.index(measure["table"])} if hasattr(table, "belongs") else {}
    if measure["kind"] == "different":
        return {"kind": "different", "dim": _position(lines["dims"], measure["column"]), **own, **named}
    if measure["kind"] == "rows":
        return {"kind": "rows", **own, **named}
    return {"kind": measure["kind"], "amount": _position(lines["amounts"], measure["column"]), **own, **named}


def _describe_visual(visual, dates, lines, table):
    def measure_of(measure):
        return _describe_measure(measure, lines, table)

    by = [{"dim": _position(lines["dims"], d["column"])} for d in visual["by"]]
    for entry, dimension in zip(by, visual["by"]):
        if "unit" in dimension:
            entry["unit"] = trend_unit(_dates_for(visual, dimension, table, dates)) if dimension["unit"] == "auto" else dimension["unit"]
    return {
        **{name: visual[name] for name in NOTHING_MORE}, "type": visual["type"], "title": visual["title"], "measures": [measure_of(m) for m in visual["measures"]],
        "by": by, "page": visual.get("page", 0), "against": measure_of(visual["against"]) if visual["against"] else None, **({"words": visual["words"]} if "words" in visual else {}),
    }


def _dates_for(visual, dimension, table, dates):
    """The dates of the table that a chart is about. The others may go on for longer."""
    days = dates[dimension["column"]]
    return days[table.belongs == _tables_of(visual["measures"][0])[0]] if hasattr(table, "belongs") else days


def _tables_of(measure):
    if measure["kind"] in PARTS_OF:
        return sorted({t for part in PARTS_OF[measure["kind"]] for t in _tables_of(measure[part])})
    return [measure["table"]] if "table" in measure else []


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


def _over_time(table, dates, measure, column, unit):
    return evaluate(table, dates, measure, [dates[column].dt.to_period(PERIODS[unit])])


def _against_last_year(table, dates, measure, column, unit):
    """The newest complete period next to the same one a year before."""
    values, complete = _over_time(table, dates, measure, column, unit), set(complete_periods(dates[column], unit)[1])
    steps = {"day": None, "week": 52, "month": 12, "quarter": 4, "year": 1}[unit]
    for period in reversed([p for p in values.index if p in complete]):
        before = (period.start_time - pd.DateOffset(years=1)).to_period("D") if steps is None else period - steps
        if before in complete and before in values.index:
            value, old = values[period], values[before]
            return {"period": str(period), "value": value, "a_year_before": old, "percent_change": round((value - old) / abs(old) * 100, 2) if old else None}
    return None


def this_year(days):
    """The days that categories are compared by: the newest year as far as it goes, and the same days a
    year before."""
    last = days.max()
    first = pd.Timestamp(last.year, 1, 1)
    return (first, last), (first - pd.DateOffset(years=1), last - pd.DateOffset(years=1))


def _between(table, dates, column, span):
    keep = dates[column].between(*span)
    return table[keep], {c: d[keep] for c, d in dates.items()}


def page_date(visuals, dates):
    """The date that the filter at the top of the page is about."""
    timed = [d["column"] for v in visuals for d in v["by"] if "unit" in d]
    return timed[0] if timed else main_date(dates) if dates else None


def tidy_facts(value):
    """103979.70999999999 is 103979.71 for everybody who reads it."""
    if isinstance(value, dict):
        return {k: tidy_facts(v) for k, v in value.items()}
    if isinstance(value, list):
        return [tidy_facts(v) for v in value]
    return _short(value) if isinstance(value, float) else value


def visual_facts(visual, table, dates, main=None):
    """The main numbers of a visual, calculated from the data and not from the page, so the
    AI can say what the dashboard shows."""
    facts = {"visual": visual["text"], "shown_as": visual["type"]}
    if visual["type"] == "text":
        return facts
    if hasattr(table, "belongs"):
        main = table.date or main
        table, dates = table.part({t for m in _measures_of(visual) for t in _tables_of(m)})
    if main not in dates:
        main = main_date(dates) if dates else None
    measure, by = visual["measures"][0], visual["by"]
    if visual["versus"] == "measure":
        plain = {**visual, "versus": None, "against": None}
        return {
            **visual_facts(plain, table, dates, main), "compared_with": measure_label(visual["against"]),
            "that_one": {k: v for k, v in visual_facts({**plain, "measures": [visual["against"]]}, table, dates, main).items() if k not in ("visual", "shown_as")}}
    if visual["type"] == "pivot":
        from pivoter import pivot_facts

        return {**facts, **pivot_facts(table, dates, visual)}
    if visual["type"] == "spread":
        values = table[measure["column"]].dropna()
        return {**facts, "filled": len(values), "lowest": values.min(), "quarter_below": values.quantile(0.25), "middle": values.median(), "quarter_above": values.quantile(0.75), "highest": values.max()}
    if visual["versus"] and by and "unit" in by[0]:
        unit = by[0]["unit"] if by[0]["unit"] != "auto" else trend_unit(dates[by[0]["column"]])
        facts["against_last_year"] = _against_last_year(table, dates, measure, by[0]["column"], unit)
    elif visual["versus"]:
        now, before = this_year(dates[main])
        facts["days"], facts["days_a_year_before"] = ([str(day.date()) for day in span] for span in (now, before))
        old = evaluate(*_between(table, dates, main, before), measure, [table[by[0]["column"]]] if by else [])
        table, dates = _between(table, dates, main, now)
        if not by:
            value = evaluate(table, dates, measure, [])
            value, old = (series.iloc[0] if len(series) else None for series in (value, old))
            return {**facts, "value": value, "a_year_before": old, "percent_change": round((value - old) / abs(old) * 100, 2) if value is not None and old else None}
        facts["a_year_before"] = {_named(k): v for k, v in old.sort_values(ascending=False).head(10).items()}
    if visual["type"] == "map" and (lost := places_of(by[0]["column"], table)["missing"]):
        facts["places_not_found"] = lost[:20]
    if not by:
        whole = evaluate(table, dates, measure, [])
        facts["value"] = whole.iloc[0] if len(whole) else None
        if dates:
            latest = _time_facts(table, dates, measure, {"column": main, "unit": "auto"}).get("latest_complete")
            return {**facts, "latest_complete": latest}
        return facts
    if len(by) == 1 and "unit" in by[0]:
        facts.update(_time_facts(table, dates, measure, by[0]))
        if visual["ahead"] and facts["periods"]:
            column, unit = by[0]["column"], facts["period"]
            found = go_on(by_period(evaluate, table, dates, measure, column, unit), dates[column], unit, None if visual["ahead"] == "auto" else visual["ahead"], _is_additive(measure))[2]
            facts["forecast"] = [{"period": p, "value": v, "low": a, "high": b} for p, v, a, b in zip(found["periods"], found["values"], found["low"], found["high"])] if found else "There are too few finished periods for a forecast."
        return facts

    keys = []
    for dimension in by:
        if "unit" in dimension:
            unit = trend_unit(dates[dimension["column"]]) if dimension["unit"] == "auto" else dimension["unit"]
            keys.append(dates[dimension["column"]].dt.to_period(PERIODS[unit]))
        else:
            keys.append(table[dimension["column"]].astype(object).where(table[dimension["column"]].notna(), BLANK))
    return {**facts, **_ranked_facts(evaluate(table, dates, measure, keys))}
