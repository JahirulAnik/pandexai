import operator
import re

import pandas as pd
from cleaner import day_month_order, is_id_column, parse_dates, pick_row_key, read_date_column
from gatherer import name_words

MAX_ROW_NUMBERS = 20
MAX_EXAMPLES = 5

RULE_HELP = (
    "Rules look like: amount >= 0 | age between 0 and 120 | order_id is unique | email is required | "
    "status in open, closed | ship_date >= order_date | price is a number | email is an email | "
    "postcode matches \\d{5}"
)
OPERATORS = {
    ">=": operator.ge, "<=": operator.le, ">": operator.gt, "<": operator.lt,
    "=": operator.eq, "==": operator.eq, "!=": operator.ne,
}
EQUALS = ("=", "==", "!=")
COMPARISON = re.compile(r"(>=|<=|!=|==|=|>|<)\s*(.+)")
BETWEEN = re.compile(r"between\s+(.+?)\s+and\s+(.+)", re.IGNORECASE)
ONE_OF = re.compile(r"(not\s+)?(?:in|one of)\s+(.+)", re.IGNORECASE)
MATCHES = re.compile(r"matches\s+(.+)", re.IGNORECASE)
KINDS = {
    "unique": "unique", "required": "required", "not blank": "required", "not empty": "required",
    "number": "number", "whole number": "whole number", "date": "date", "email": "email",
}
EMAIL = re.compile(r"[^@\s,;]+@[^@\s,;]+\.[^\W\d_]{2,}")

# For the automatic checks. Only names where the limit holds almost everywhere: "amount" and
# "profit" are left out because refunds and losses are normal.
NEVER_NEGATIVE = {
    "cost", "distance", "duration", "fare", "freight", "height", "length", "population", "price", "qty",
    "quantity", "revenue", "salary", "stock", "units", "weight", "width",
}
MAY_BE_NEGATIVE = {"adjustment", "change", "delta", "diff", "difference", "growth", "net", "variance"}
IN_ORDER = [
    ({"start", "begin", "from"}, {"end", "finish", "until", "to"}),
    ({"order", "ordered"}, {"ship", "shipped", "delivery", "delivered"}),
    ({"ship", "shipped", "departure"}, {"delivery", "delivered", "arrival"}),
    ({"open", "opened"}, {"close", "closed"}),
    ({"created"}, {"updated", "completed", "resolved", "closed"}),
    ({"birth", "born"}, {"death", "hire", "hired"}),
    ({"hire", "hired"}, {"termination", "terminated"}),
    ({"issue", "issued"}, {"due", "paid"}),
]


class UnknownColumn(ValueError):
    """The rule is about a column this file doesn't have."""


class CannotCheck(ValueError):
    """The rule is fine, but the column's values can't be compared that way."""


# ---------------------------------------------------------------- reading rules


def _find_column(name, columns):
    exact = [c for c in columns if str(c) == name]
    return next(iter(exact or [c for c in columns if str(c).lower() == name.lower()]), None)


def take_column(text, columns):
    """Splits "Order ID is unique" into the column it starts with and the rest, trying the
    longest name first. A name can be put in quotes. None if no column fits."""
    quoted = re.match(r"([\"'`])(.+?)\1\s*(.*)$", text)
    if quoted and _find_column(quoted[2], columns) is not None:
        return _find_column(quoted[2], columns), quoted[3]
    for column in sorted(columns, key=lambda c: -len(str(c))):
        name, rest = str(column), text[len(str(column)):]
        if text.lower().startswith(name.lower()) and not re.match(r"\w", rest):
            return column, rest.strip()
    return None


def _split_column(text, columns):
    found = take_column(text, columns)
    if found is None:
        raise UnknownColumn(
            f"The rule '{text}' doesn't start with a column from this file. "
            f"Its columns are: {', '.join(str(c) for c in columns)}."
        )
    return found


def _operand(text, columns, sign=">="):
    text = text.strip()
    quoted = re.fullmatch(r"([\"'])(.*)\1", text)
    if quoted:
        # status = "open" is about the word, but a date can only be >= another column.
        if sign in EQUALS or _find_column(quoted[2], columns) is None:
            return "text", quoted[2]
        text = quoted[2]
    if _find_column(text, columns) is not None:
        return "column", _find_column(text, columns)
    if re.fullmatch(r"[-+]?\d+(\.\d+)?", text):
        return "number", float(text)
    if text.lower() == "today":
        return "date", pd.Timestamp.today().normalize()
    if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}.*", text) and pd.notna(pd.to_datetime(text, errors="coerce")):
        return "date", pd.to_datetime(text)
    return "text", text


def parse_rule(text, columns):
    """Turns one written rule into {"text", "column", "check", ...}. Raises UnknownColumn
    if it is about a column that isn't there, ValueError if it can't be understood."""
    text = text.strip()
    column, rest = _split_column(text, columns)
    rest = re.sub(r"^(is|are|must be|should be)\s+", "", rest, flags=re.IGNORECASE)
    rule = {"text": text, "column": column, "others": []}

    kind = KINDS.get(re.sub(r"^an?\s+", "", rest.lower()))
    if kind:
        return {**rule, "check": kind}

    if match := MATCHES.fullmatch(rest):
        try:
            return {**rule, "check": "matches", "pattern": re.compile(match[1])}
        except re.error as e:
            raise ValueError(f"The pattern in the rule '{text}' isn't valid: {e}.")

    if match := ONE_OF.fullmatch(rest):
        allowed = {v.strip().strip("\"'") for v in match[2].strip("()[]").split(",")}
        return {**rule, "check": "not in" if match[1] else "in", "values": allowed}

    if match := BETWEEN.fullmatch(rest):
        limits = [_operand(match[1], columns), _operand(match[2], columns)]
        if "text" not in (limits[0][0], limits[1][0]):
            comparisons = [(">=", *limits[0]), ("<=", *limits[1])]
            others = [value for kind, value in limits if kind == "column"]
            return {**rule, "check": "compare", "comparisons": comparisons, "others": others}

    if match := COMPARISON.fullmatch(rest):
        kind, value = _operand(match[2], columns, match[1])
        if kind == "text" and match[1] not in EQUALS:
            raise ValueError(f"In the rule '{text}', '{value}' is neither a number, a date nor a column of this file.")
        return {
            **rule, "check": "compare", "comparisons": [(match[1], kind, value)],
            "others": [value] if kind == "column" else [],
        }

    raise ValueError(f"The rule '{text}' couldn't be understood. {RULE_HELP}")


# ---------------------------------------------------------------- checking rules


def _as_text(values):
    def text(v):
        return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)

    return pd.Series([text(v) if pd.notna(v) else None for v in values], index=values.index, dtype=object)


def _as_dates(values, column):
    if day_month_order(values) == "mixed":
        raise CannotCheck(
            f"Some dates in '{column}' are written day/month/year and others month/day/year, "
            "so it isn't certain which dates they mean."
        )
    return parse_dates(values)


def _mostly_numbers(values):
    """One stray "n/a yet" turns a whole column into text, but it still is a column of numbers."""
    return pd.to_numeric(values.dropna(), errors="coerce").notna().mean() >= 0.5


def _is_whole_day(dates, days):
    return dates == days if isinstance(dates, pd.Timestamp) else (dates.dropna() == days.dropna()).all()


def _compare(df, column, sign, kind, value):
    left, kind_is_fixed = df[column], kind != "column"
    if kind == "column":
        right, right_name = df[value], value
        if _mostly_numbers(left) and _mostly_numbers(right):
            kind, right = "number", pd.to_numeric(right, errors="coerce")
        elif read_date_column(left) is not None and read_date_column(right) is not None:
            kind, right = "date", _as_dates(right, right_name)
        elif sign in EQUALS:
            kind, right = "text", _as_text(right)
        else:
            raise CannotCheck(f"'{column}' and '{value}' aren't both numbers or both dates, so they can't be ranked.")
    else:
        right = value

    if kind == "number":
        left = pd.to_numeric(left, errors="coerce")
    elif kind == "date":
        left = _as_dates(left, column)
        days_left, days_right = left.dt.normalize(), right.normalize() if kind_is_fixed else right.dt.normalize()
        # "<= 2024-01-31" means the whole day, so only compare clock times if both sides have them.
        if (left.dropna() == days_left.dropna()).all() or _is_whole_day(right, days_right):
            left, right = days_left, days_right
    else:
        left = _as_text(left)
    result = OPERATORS[sign](left, right)
    return result if sign == "!=" else result & left.notna()


def check_rule(df, rule):
    """Returns two True/False columns: which rows the rule applies to, and which of those
    break it. Blank values are never counted as breaking a rule, except by "is required"."""
    column, check = rule["column"], rule["check"]
    values = df[column]
    if check == "required":
        return pd.Series(True, index=df.index), values.isna()

    applies = df[[column, *rule["others"]]].notna().all(axis=1)
    if check == "unique":
        ok = ~values.duplicated(keep=False)
    elif check == "number":
        ok = pd.to_numeric(values, errors="coerce").notna()
    elif check == "whole number":
        ok = pd.to_numeric(values, errors="coerce") % 1 == 0
    elif check == "date":
        ok = _as_dates(values, column).notna()
    elif check == "compare":
        ok = pd.Series(True, index=df.index)
        for sign, kind, value in rule["comparisons"]:
            ok &= _compare(df, column, sign, kind, value)
    else:
        text = _as_text(values)
        if check == "in":
            ok = text.isin(rule["values"])
        elif check == "not in":
            ok = ~text.isin(rule["values"])
        else:
            pattern = EMAIL if check == "email" else rule["pattern"]
            ok = text.map(lambda v: v is not None and pattern.fullmatch(v) is not None)
    return applies, applies & ~ok.astype(bool)


def validate_dataframe(df, rules, row_numbers):
    """Checks every parsed rule. Returns (results, broken): one result per rule, and for
    every row the list of rules it breaks."""
    rows = pd.Series(row_numbers, index=df.index)
    broken = pd.Series([[] for _ in range(len(df))], index=df.index, dtype=object)
    results = []
    for rule in rules:
        try:
            applies, failed = check_rule(df, rule)
        except CannotCheck as e:
            results.append({"rule": rule["text"], "status": "not checked", "why": str(e)})
            continue
        result = {
            "rule": rule["text"],
            "status": "failed" if failed.any() else "passed",
            "rows_checked": int(applies.sum()),
            "rows_failed": int(failed.sum()),
        }
        if failed.any():
            shown = list(dict.fromkeys([rule["column"], *rule["others"]]))
            result["percent_failed"] = round(float(failed.sum() / applies.sum() * 100), 2)
            result["failed_row_numbers"] = rows[failed].head(MAX_ROW_NUMBERS).tolist()
            result["examples"] = [
                {"row": int(rows[i]), **{str(c): df.loc[i, c] for c in shown}} for i in df.index[failed][:MAX_EXAMPLES]
            ]
            for i in df.index[failed]:
                broken[i].append(rule["text"])
        results.append(result)
    return results, broken


# ---------------------------------------------------------------- automatic checks


def suggest_rules(df):
    """Rules nearly every dataset should meet, picked from the column names and types.
    Deliberately cautious: a column that doesn't clearly match gets no rule."""

    def quoted(column):
        return str(column) if re.fullmatch(r"\w+", str(column)) else f'"{column}"'

    rules = []
    row_key = pick_row_key(df)
    if row_key is not None:
        values = df[row_key].dropna()
        if len(values) - values.nunique() <= max(1, 0.1 * len(values)):
            rules += [f"{quoted(row_key)} is unique", f"{quoted(row_key)} is required"]

    dates = {}
    for column in df.columns:
        if is_id_column(column):
            continue
        words, values, name = set(name_words(column)), df[column].dropna(), quoted(column)
        if len(values) == 0:
            continue
        if pd.api.types.is_numeric_dtype(values):
            if "age" in words:
                rules.append(f"{name} between 0 and 120")
            elif words & {"percent", "percentage", "pct"} and not words & MAY_BE_NEGATIVE:
                rules.append(f"{name} between 0 and 100")
            elif words & {"lat", "latitude"}:
                rules.append(f"{name} between -90 and 90")
            elif words & {"lon", "lng", "longitude"}:
                rules.append(f"{name} between -180 and 180")
            elif words & NEVER_NEGATIVE and not words & MAY_BE_NEGATIVE:
                rules.append(f"{name} >= 0")
        elif read_date_column(values, column) is not None:
            dates[column] = words
            rules.append(f"{name} is a date")
        elif words & {"email", "mail"} and _as_text(values).str.contains("@").mean() >= 0.5:
            rules.append(f"{name} is an email")
        elif pd.to_numeric(values, errors="coerce").notna().mean() >= 0.9:
            rules.append(f"{name} is a number")

    for earlier_words, later_words in IN_ORDER:
        earlier = next((c for c, words in dates.items() if words & earlier_words), None)
        later = next((c for c, words in dates.items() if words & later_words and c != earlier), None)
        if earlier is not None and later is not None:
            rules.append(f"{quoted(later)} >= {quoted(earlier)}")
    return rules
