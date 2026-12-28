import difflib
import re

import numpy as np
import pandas as pd
from comparer import cell_text

# Formulas for a new column, written the way people know them from Excel and Power BI:
#   [amount] * [quantity]        if([amount] > 100, "big", "small")        year([order date])
#   [amount] / total([amount])   rank([amount] per [region])               running([amount] per [customer])
# A formula is taken apart here and calculated step by step with pandas. Nothing in it is ever run as
# a program. A blank stays a blank: nobody knows whether an unknown amount is above 100.

MAX_LENGTH = 2000
TOKEN = re.compile(
    r"""\s*(?:(?P<number>\d+(?:\.\d+)?|\.\d+)(?P<percent>\s*%)?|"(?P<text>(?:[^"]|"")*)"|\[(?P<column>[^\[\]]+)\]|(?P<word>[^\W\d]\w*)|(?P<sign><=|>=|<>|!=|==|&&|\|\||[-+*/^&=<>(),;]))""")
SIGNS = {"==": "=", "!=": "<>", "&&": "and", "||": "or", ";": ","}
FORMULA_HELP = 'Formulas look like: [price] * [quantity] | if([amount] > 100, "big", "small") | year([order_date]) | [amount] / total([amount])'


class Formula:
    """One formula, read once and calculated for any table that has its columns."""

    def __init__(self, text, columns):
        if len(text) > MAX_LENGTH:
            raise ValueError("This formula is too long.")
        self.text, self.columns, self.used = text.strip().removeprefix("=").strip(), list(columns), []
        self.tokens, self.at = self._split(self.text), 0
        if not self.tokens:
            raise ValueError(f"The formula is empty. {FORMULA_HELP}")
        self.tree = self._any_of()
        if self.at < len(self.tokens):
            raise ValueError(f"'{self._rest()}' in the formula couldn't be understood. {FORMULA_HELP}")

    # ---------------------------------------------------------------- reading

    @staticmethod
    def _split(text):
        found, at = [], 0
        while text[at:].strip():
            match = TOKEN.match(text, at)
            if match is None:
                rest = text[at:].strip()
                why = " A quotation mark at the end is missing." if rest.startswith('"') else " A bracket at the end is missing." if rest.startswith("[") else ""
                raise ValueError(f"'{rest[:40]}' in the formula couldn't be understood.{why}")
            kind = match.lastgroup if match.lastgroup != "percent" else "number"
            value = match[kind]
            if kind == "number":
                value = float(value) / (100 if match["percent"] else 1)
            elif kind == "text":
                value = value.replace('""', '"')
            elif kind == "sign":
                value = SIGNS.get(value, value)
            elif kind == "word" and value.lower() in ("and", "or", "not", "per"):
                # and(a, b) is a function, but in "a and (b or c)" it stands between two values.
                is_between = bool(found) and (found[-1][0] != "sign" or found[-1][1] == ")")
                if is_between or value.lower() in ("not", "per"):
                    kind, value = "sign", value.lower()
            found.append((kind, value, match.end()))
            at = match.end()
        return found

    def _next(self, *signs):
        """Takes the next token if it is one of these signs."""
        if self.at < len(self.tokens) and self.tokens[self.at][0] == "sign" and self.tokens[self.at][1] in signs:
            self.at += 1
            return self.tokens[self.at - 1][1]
        return None

    def _rest(self):
        start = self.tokens[self.at - 1][2] if self.at else 0
        return self.text[start:].strip()[:40]

    def _chain(self, part, *signs):
        """a + b - c, from the left to the right."""
        tree = part()
        while sign := self._next(*signs):
            tree = (sign, tree, part())
        return tree

    def _any_of(self):
        return self._chain(self._all_of, "or")

    def _all_of(self):
        return self._chain(self._opposite, "and")

    def _opposite(self):
        return ("not", self._opposite()) if self._next("not") else self._compared()

    def _compared(self):
        tree = self._joined()
        sign = self._next("=", "<>", "<", "<=", ">", ">=")
        return (sign, tree, self._joined()) if sign else tree

    def _joined(self):
        return self._chain(self._sum, "&")

    def _sum(self):
        return self._chain(self._product, "+", "-")

    def _product(self):
        return self._chain(self._negative, "*", "/")

    def _negative(self):
        if self._next("-"):
            return ("negative", self._negative())
        self._next("+")
        base = self._single()
        return ("^", base, self._negative()) if self._next("^") else base

    def _single(self):
        if self.at >= len(self.tokens):
            raise ValueError(f"The formula ends too early. {FORMULA_HELP}")
        kind, value, _end = self.tokens[self.at]
        self.at += 1
        if kind in ("number", "text"):
            return ("value", int(value) if kind == "number" and value.is_integer() else value)
        if kind == "column":
            return ("column", self._column(value))
        if kind == "sign" and value == "(":
            tree = self._any_of()
            self._close("(")
            return tree
        if kind != "word":
            self.at -= 1
            raise ValueError(f"Something is missing before '{self._rest()}' in the formula. {FORMULA_HELP}")
        if self._next("("):
            return self._function(value)
        if value.lower() in ("true", "false", "yes", "no"):
            return ("value", value.lower() in ("true", "yes"))
        if value.lower() in ("blank", "null", "empty"):
            return ("value", None)
        return ("column", self._column(value, is_bare=True))

    def _close(self, what):
        if not self._next(")"):
            raise ValueError(f"The bracket after '{what}' isn't closed." if self.at >= len(self.tokens) else f"'{self._rest()}' in the formula couldn't be understood. A sign such as + or a comma may be missing before it.")

    def _column(self, name, is_bare=False):
        name = name.strip()
        found = next((c for c in self.columns if str(c) == name), None) or next((c for c in self.columns if str(c).lower() == name.lower()), None)
        if found is None:
            hint = f' If \'{name}\' is a text, put it in quotes: "{name}".' if is_bare else ""
            raise ValueError(f"There is no column '{name}'.{hint} The columns are: {', '.join(map(str, self.columns))}.")
        if found not in self.used:
            self.used.append(found)
        return found

    def _function(self, name):
        function = FUNCTIONS.get(ALIASES.get(name.lower(), name.lower()))
        if function is None:
            close = difflib.get_close_matches(name.lower(), [*FUNCTIONS, *ALIASES], 1, 0.6)
            raise ValueError(f"There is no function '{name}'." + (f" Is it '{close[0]}'?" if close else f" There are: {', '.join(sorted(FUNCTIONS))}."))
        given, groups = [], []
        if not self._next(")"):
            if not self._next("per"):
                given.append(self._any_of())
                while self._next(","):
                    given.append(self._any_of())
                has_groups = self._next("per")
            else:
                has_groups = True
            if has_groups:
                groups.append(self._any_of())
                while self._next(","):
                    groups.append(self._any_of())
            self._close(f"{name}(")
        work, fewest, most, example = function
        if not fewest <= len(given) <= most:
            raise ValueError(f"'{name}' is written like this: {example}")
        if groups and work not in OVER_ROWS:
            raise ValueError(f"'per' doesn't work with '{name}'. It is for total, average, rank, running, previous and others that look at several rows.")
        return ("call", work, given, groups)

    # ---------------------------------------------------------------- calculating

    def calculate(self, table):
        """The new column."""
        return _as_column(self._value(self.tree, table), table.index)

    def _value(self, tree, table):
        kind = tree[0]
        if kind == "value":
            return tree[1]
        if kind == "column":
            return table[tree[1]]
        if kind == "call":
            given = [self._value(t, table) for t in tree[2]]
            if tree[1] in OVER_ROWS:
                groups = [_group_key(_as_column(self._value(t, table), table.index)) for t in tree[3]]
                return tree[1](table.index, groups, *given)
            return tree[1](*given)
        values = [self._value(t, table) for t in tree[1:]]
        if kind == "negative":
            return -_number(values[0], "-")
        if kind == "not":
            return _invert(_truth(values[0]))
        if kind in ("and", "or"):
            a, b = map(_truth, values)
            return _both(a, b) if kind == "and" else _either(a, b)
        if kind == "&":
            return _concat(*values)
        if kind in ("+", "-", "*", "/", "^"):
            return _arithmetic(kind, *values)
        return _compare(kind, *values)


# ---------------------------------------------------------------- kinds of values


def _is_column(value):
    return isinstance(value, pd.Series)


def kind_of_values(value):
    if _is_column(value):
        if pd.api.types.is_bool_dtype(value):
            return "yes or no"
        if pd.api.types.is_numeric_dtype(value):
            return "number"
        if pd.api.types.is_datetime64_any_dtype(value):
            return "date"
        return "text" if value.notna().any() else "blank"
    if value is None or value is pd.NA or isinstance(value, float) and np.isnan(value) or value is pd.NaT:
        return "blank"
    return "yes or no" if isinstance(value, (bool, np.bool_)) else "number" if isinstance(value, (int, float, np.number)) else "date" if isinstance(value, pd.Timestamp) else "text"


def _name(value):
    return f"'{value.name}'" if _is_column(value) and value.name is not None else "This" if _is_column(value) else f"'{value}'"


def _number(value, what):
    kind = kind_of_values(value)
    if kind == "number":
        return value.astype("float64") if _is_column(value) and value.dtype != "float64" else value
    if kind == "blank":
        return value.astype("float64") if _is_column(value) else np.nan
    if kind == "yes or no":
        return value.astype("float64") if _is_column(value) else float(value)
    raise ValueError(f"{_name(value)} holds {'dates' if kind == 'date' else 'text'}, and '{what}' needs numbers." + (" value(...) turns text into numbers." if kind == "text" else ""))


def _date(value, what):
    kind = kind_of_values(value)
    if kind == "date":
        return value
    if kind == "blank":
        return pd.Series(pd.NaT, index=value.index) if _is_column(value) else pd.NaT
    if kind == "text" and not _is_column(value) and pd.notna(day := pd.to_datetime(value, errors="coerce", format="ISO8601")):
        return day
    raise ValueError(f"{_name(value)} holds no dates, and '{what}' needs a date. Write one as \"2025-03-31\".")


def _one_text(value):
    if isinstance(value, (bool, np.bool_)):
        return "yes" if value else "no"
    if isinstance(value, float) and not value.is_integer():
        return f"{value:.14g}"
    if isinstance(value, pd.Timestamp):
        return str(value).removesuffix(" 00:00:00")
    return cell_text(value) or str(value)


def _texts(value):
    """The value as text, with None for a blank."""
    if _is_column(value):
        return pd.Series([None if pd.isna(v) else v if isinstance(v, str) else _one_text(v) for v in value], index=value.index, dtype=object)
    return None if kind_of_values(value) == "blank" else value if isinstance(value, str) else _one_text(value)


def _truth(value):
    kind = kind_of_values(value)
    if kind == "yes or no":
        return value.astype("boolean") if _is_column(value) else bool(value)
    if kind == "blank":
        return value.isna().map({True: pd.NA}).astype("boolean") if _is_column(value) else pd.NA
    raise ValueError(f"{_name(value)} isn't a condition. Conditions look like: [amount] > 100")


def _as_column(value, index):
    if not _is_column(value):
        blank = kind_of_values(value) == "blank"
        value = pd.Series([None if blank else value] * len(index), index=index, dtype=object if blank or isinstance(value, str) else None)
    if isinstance(value.dtype, pd.BooleanDtype) and value.notna().all():
        value = value.astype(bool)
    if pd.api.types.is_float_dtype(value):
        value = value.replace([np.inf, -np.inf], np.nan)
        known = value.dropna()
        if len(known) and (known % 1 == 0).all() and known.abs().max() < 2**53:
            value = value.astype("Int64") if len(known) < len(value) else value.astype("int64")
    return value.rename(None)


def _group_key(column):
    return column.astype(object).where(column.notna(), "")


# ---------------------------------------------------------------- signs


def _both(a, b):
    return a and b if isinstance(a, bool) and isinstance(b, bool) else _nullable(a, b) & (b if not _is_column(a) else b)


def _either(a, b):
    return a or b if isinstance(a, bool) and isinstance(b, bool) else _nullable(a, b) | (b if not _is_column(a) else b)


def _nullable(a, b):
    """pandas knows what "true or unknown" is if the column is on the left side."""
    return a if _is_column(a) or not _is_column(b) else pd.Series(a, index=b.index, dtype="boolean")


def _invert(a):
    return ~a if _is_column(a) else pd.NA if a is pd.NA else not a


def _arithmetic(sign, a, b):
    kinds = kind_of_values(a), kind_of_values(b)
    if "date" in kinds and sign in "+-":
        if kinds == ("date", "date") and sign == "-":
            return _days(a - b)
        if kinds[0] == "date":
            days = _number(b, sign)
            return a + pd.to_timedelta(days if sign == "+" else -days, unit="D")
        if sign == "+":
            return b + pd.to_timedelta(_number(a, sign), unit="D")
    a, b = _number(a, sign), _number(b, sign)
    if sign == "/":
        if _is_column(b):
            return a / b.where(b != 0)
        return np.nan if b == 0 and not _is_column(a) else a / b if b != 0 else a * np.nan
    return a + b if sign == "+" else a - b if sign == "-" else a * b if sign == "*" else a**b


def _days(difference):
    if _is_column(difference):
        return difference.dt.total_seconds() / 86400
    return np.nan if pd.isna(difference) else difference.total_seconds() / 86400


def _concat(*values):
    texts = [_texts(v) for v in values]
    index = next((t.index for t in texts if _is_column(t)), None)
    if index is None:
        return "".join(t or "" for t in texts)
    parts = [t.fillna("").astype(object) if _is_column(t) else pd.Series(t or "", index=index, dtype=object) for t in texts]
    joined = parts[0]
    for part in parts[1:]:
        joined = joined + part
    # Nothing is known where every column is blank. A comma or a space alone would look like something.
    nothing = pd.concat([t.isna() for t in texts if _is_column(t)], axis=1).all(axis=1)
    return joined.where(~nothing, None)


def _compare(sign, a, b):
    kinds = kind_of_values(a), kind_of_values(b)
    if "blank" in kinds and sign in ("=", "<>"):
        known = a if kinds[1] == "blank" else b
        empty = known.isna().astype("boolean") if _is_column(known) else kind_of_values(known) == "blank"
        return empty if sign == "=" else _invert(empty)
    if "date" in kinds:
        a, b = _date(a, sign), _date(b, sign)
        # A day is meant as the whole day, unless both sides have a time.
        if any(_has_no_time(v) for v in (a, b)):
            a, b = (v.dt.normalize() if _is_column(v) else v.normalize() for v in (a, b))
    elif "number" in kinds and "text" in kinds:
        raise ValueError(f"{_name(a)} and {_name(b)} can't be compared, because one is a number and the other a text.")
    elif "text" in kinds:
        a, b = (v.str.lower() if _is_column(v) else v.lower() if isinstance(v, str) else v for v in map(_texts, (a, b)))
    else:
        a, b = _number(a, sign), _number(b, sign)
    unknown = [v.isna() if _is_column(v) else kind_of_values(v) == "blank" for v in (a, b)]
    if not any(map(_is_column, (a, b))):
        return pd.NA if any(unknown) else _tested(sign, a, b)
    # Text and nothing can't be put in order, so blanks are filled first and taken out again.
    fill = {"date": pd.Timestamp(0), "text": ""}.get("date" if "date" in kinds else "text" if "text" in kinds else "", 0.0)
    a, b = (v.fillna(fill) if _is_column(v) else fill if missing is True else v for v, missing in zip((a, b), unknown))
    result = _tested(sign, a, b).astype("boolean")
    return result.mask(unknown[0] | unknown[1], pd.NA) if not (unknown[0] is True or unknown[1] is True) else result.mask(result.notna(), pd.NA)


def _tested(sign, a, b):
    if sign == "=":
        return a == b
    if sign == "<>":
        return a != b
    return a < b if sign == "<" else a <= b if sign == "<=" else a > b if sign == ">" else a >= b


def _has_no_time(value):
    known = value.dropna() if _is_column(value) else value
    return bool((known == known.dt.normalize()).all()) if _is_column(value) else value == value.normalize()


# ---------------------------------------------------------------- functions


def _if(condition, yes, no=None):
    condition = _truth(condition)
    if not _is_column(condition):
        return None if condition is pd.NA else yes if condition else no
    kinds = {kind_of_values(v) for v in (yes, no)} - {"blank"}
    if len(kinds) > 1:
        yes, no = _texts(yes), _texts(no)
    yes, no = (_as_column(v, condition.index) for v in (yes, no))
    if kinds == {"number"}:
        yes, no = (v.astype("float64") for v in (yes, no))
    elif kinds == {"date"}:
        yes, no = (pd.to_datetime(v) for v in (yes, no))
    elif kinds == {"yes or no"}:
        yes, no = (v.astype("boolean") for v in (yes, no))
    else:
        yes, no = (v.astype(object) for v in (yes, no))
    chosen = condition.fillna(False).astype(bool)
    return yes.where(chosen, no).where(condition.notna().astype(bool))


def _switch(value, *cases):
    default = cases[-1] if len(cases) % 2 else None
    pairs = list(zip(cases[::2], cases[1::2]))
    result = default
    for wanted, answer in reversed(pairs):
        result = _if(_known(_compare("=", value, wanted)), answer, result)
    return result


def _known(condition):
    """A blank isn't equal to anything here, so the next case gets its turn."""
    return condition.fillna(False) if _is_column(condition) else condition is not pd.NA and condition


def _coalesce(first, *others):
    for other in others:
        first = _if(_is_blank(first), other, first)
    return first


def _is_blank(value):
    if _is_column(value):
        return (value.isna() | (value.astype(object) == "")).astype("boolean")
    return kind_of_values(value) == "blank" or value == ""


def _each_number(name, work):
    return lambda value, *more: work(_number(value, name), *more)


def _round(value, digits=0):
    """5.5 is rounded up, as people expect it and Excel does it. Python would go to the even number."""
    return _to_step(value, digits, lambda v: np.floor(v + 0.5))


def _to_step(value, digits, how):
    """1.005 is stored as 1.00499999999999989, so the size is rounded a little before it is decided."""
    scale = 10.0 ** int(digits)
    return np.sign(value) * how(np.round(np.abs(value) * scale, 8)) / scale


def _by_text(name, work):
    """Does something with every text. A blank stays a blank."""
    def run(value, *more):
        more = [int(m) if isinstance(m, (int, float)) and not isinstance(m, bool) and not pd.isna(m) else m for m in more]
        if any(map(_is_column, more)):
            raise ValueError(f"'{name}' works with one column. The other values have to be written out.")
        text = _texts(value)
        if not _is_column(text):
            return None if text is None else work(text, *more)
        return text.map(lambda t: None if t is None or t != t else work(t, *more)).astype(object)
    return run


def _tests_text(name, work):
    def run(value, part):
        part, text = str(_texts(part) or "").lower(), _texts(value)
        if not _is_column(text):
            return pd.NA if text is None else work(text.lower(), part)
        return text.map(lambda t: pd.NA if t is None or t != t else work(t.lower(), part)).astype("boolean")
    return run


def _to_number(value):
    if kind_of_values(value) != "text":
        return _number(value, "value")
    if not _is_column(value):
        return pd.to_numeric(_bare(value), errors="coerce")
    return pd.to_numeric(value.map(lambda v: _bare(v) if isinstance(v, str) else v), errors="coerce").astype("float64")


def _bare(text):
    """1,234.50 € and 12 % without what isn't part of the number."""
    text = re.sub(r"[^\d.,\-]", "", text.replace("\u2212", "-"))
    if re.fullmatch(r"-?\d{1,3}(?:\.\d{3})+,\d+|-?\d+,\d{1,2}", text):
        text = text.replace(".", "").replace(",", ".")
    return text.replace(",", "") or None


def _to_date(value):
    if kind_of_values(value) == "date":
        return value
    if not _is_column(value):
        return _date(value, "datevalue")
    from cleaner import parse_dates

    return parse_dates(value.astype(object))


def _date_part(name, work):
    def run(value):
        days = _date(value, name)
        if _is_column(days):
            found = work(days.dt)
            if pd.api.types.is_datetime64_any_dtype(found):
                return found
            return found.astype("float64") if pd.api.types.is_numeric_dtype(found) else found.astype(object).where(days.notna(), None)
        return None if pd.isna(days) else work(pd.Series([days]).dt).iloc[0]
    return run


def _moved(name, unit):
    def run(value, count):
        days, count = _date(value, name), _number(count, name)
        if unit == "days":
            return days + pd.to_timedelta(count, unit="D")
        if _is_column(count):
            raise ValueError(f"'{name}' needs one number, not a column.")
        return days + pd.DateOffset(months=int(count))
    return run


def _between(start, end, unit="day"):
    start, end = _date(start, "datediff"), _date(end, "datediff")
    unit = str(unit).lower().rstrip("s")
    if unit in ("day", "week"):
        return _days(end - start) / (7 if unit == "week" else 1)
    parts = [(v.dt.year * 12 + v.dt.month if _is_column(v) else v.year * 12 + v.month) for v in (start, end)]
    if unit not in ("month", "quarter", "year"):
        raise ValueError('The last value of datediff is "day", "week", "month", "quarter" or "year".')
    size = {"month": 1, "quarter": 3, "year": 12}[unit]
    return (parts[1] - 1) // size - (parts[0] - 1) // size


def _make_date(year, month, day):
    parts = {"year": year, "month": month, "day": day}
    if any(map(_is_column, parts.values())):
        index = next(v.index for v in parts.values() if _is_column(v))
        return pd.to_datetime(pd.DataFrame({k: _as_column(v, index) for k, v in parts.items()}), errors="coerce")
    return pd.Timestamp(year=int(year), month=int(month), day=int(day))


def _start_of(unit):
    return lambda value: _date_part(f"startof{unit}", lambda d: d.to_period({"month": "M", "quarter": "Q", "year": "Y", "week": "W"}[unit]).dt.start_time)(value)


def _over(name, how, per_row=None):
    """total([amount]) is one number for the whole column, or with "per" one for each group. With several
    values, as in max([a], [b]), it goes across the row."""
    def run(index, groups, *values):
        if len(values) > 1:
            if per_row is None or groups:
                raise ValueError(f"'{name}' takes one column.")
            columns = pd.DataFrame({i: _as_column(_number(v, name), index).astype("float64") for i, v in enumerate(values)})
            return per_row(columns)
        value = values[0]
        if how in ("min", "max") and kind_of_values(value) == "date":
            pass
        elif how != "nunique":
            value = _number(value, name)
        value = _as_column(value, index)
        if not groups:
            return getattr(value, how)()
        return value.groupby(groups).transform(how)
    return run


def _count_rows(index, groups):
    ones = pd.Series(1, index=index)
    return ones.groupby(groups).transform("size") if groups else len(index)


def _row_number(index, groups):
    ones = pd.Series(1, index=index)
    return (ones.groupby(groups).cumcount() if groups else pd.Series(range(len(index)), index=index)) + 1


def _rank(index, groups, value):
    value = _as_column(_number(value, "rank"), index)
    return (value.groupby(groups) if groups else value).rank(method="min", ascending=False)


def _running(index, groups, value):
    value = _as_column(_number(value, "running"), index).astype("float64")
    return (value.groupby(groups) if groups else value).cumsum()


def _shifted(name, by):
    def run(index, groups, value, count=1):
        value = _as_column(value, index)
        return (value.groupby(groups) if groups else value).shift(by * int(count))
    return run


def _cut(text, start, length):
    return text[max(start - 1, 0):max(start - 1, 0) + max(length, 0)]


def _piece(text, separator, number):
    pieces = text.split(separator)
    return pieces[number - 1].strip() if 0 < number <= len(pieces) else None


_total, _average = _over("total", "sum", lambda c: c.fillna(0).sum(axis=1)), _over("average", "mean", lambda c: c.mean(axis=1))
_lowest, _highest = _over("lowest", "min", lambda c: c.min(axis=1)), _over("highest", "max", lambda c: c.max(axis=1))
_middle, _different = _over("median", "median"), _over("different", "nunique")
_previous, _following = _shifted("previous", 1), _shifted("next", -1)
# These look at more than one row, so they can be told which rows belong together.
OVER_ROWS = {_total, _average, _lowest, _highest, _middle, _different, _count_rows, _row_number, _rank, _running, _previous, _following}
MANY = 40
# name: (what does it, fewest values, most values, how it is written)
FUNCTIONS = {
    "if": (_if, 2, 3, 'if([amount] > 100, "big", "small")'),
    "switch": (_switch, 3, MANY, 'switch([size], "S", 1, "M", 2, 0)'),
    "ifblank": (_coalesce, 2, MANY, "ifblank([phone], [mobile])"),
    "isblank": (_is_blank, 1, 1, "isblank([email])"),
    "and": (lambda *v: _fold(_both, v), 2, MANY, "and([a] > 1, [b] > 1)"),
    "or": (lambda *v: _fold(_either, v), 2, MANY, "or([a] > 1, [b] > 1)"),
    "round": (_each_number("round", _round), 1, 2, "round([price], 2)"),
    "roundup": (_each_number("roundup", lambda v, n=0: _to_step(v, n, np.ceil)), 1, 2, "roundup([price], 0)"),
    "rounddown": (_each_number("rounddown", lambda v, n=0: _to_step(v, n, np.floor)), 1, 2, "rounddown([price], 0)"),
    "abs": (_each_number("abs", np.abs), 1, 1, "abs([change])"),
    "sqrt": (_each_number("sqrt", lambda v: np.sqrt(v.where(v >= 0) if _is_column(v) else v)), 1, 1, "sqrt([area])"),
    "mod": (lambda a, b: _number(a, "mod") % _number(b, "mod"), 2, 2, "mod([number], 2)"),
    "upper": (_by_text("upper", str.upper), 1, 1, "upper([code])"),
    "lower": (_by_text("lower", str.lower), 1, 1, "lower([email])"),
    "title": (_by_text("title", lambda t: re.sub(r"[^\W\d_]+('[^\W\d_]+)?", lambda m: m[0][:1].upper() + m[0][1:].lower(), t)), 1, 1, "title([name])"),
    "trim": (_by_text("trim", lambda t: re.sub(r"\s+", " ", t).strip()), 1, 1, "trim([name])"),
    "length": (lambda v: _to_number(_by_text("length", len)(v)) if not _is_column(v) else _by_text("length", len)(v).astype("float64"), 1, 1, "length([name])"),
    "left": (_by_text("left", lambda t, n=1: t[:max(n, 0)]), 1, 2, "left([zip], 2)"),
    "right": (_by_text("right", lambda t, n=1: t[-n:] if n > 0 else ""), 1, 2, "right([number], 4)"),
    "mid": (_by_text("mid", _cut), 3, 3, "mid([code], 3, 2)"),
    "part": (_by_text("part", _piece), 3, 3, 'part([full name], " ", 1)'),
    "replace": (_by_text("replace", lambda t, old, new: t.replace(str(old), str(new)) if old != "" else t), 3, 3, 'replace([price], "EUR", "")'),
    "contains": (_tests_text("contains", lambda t, p: p in t), 2, 2, 'contains([product], "bike")'),
    "startswith": (_tests_text("startswith", str.startswith), 2, 2, 'startswith([code], "A")'),
    "endswith": (_tests_text("endswith", str.endswith), 2, 2, 'endswith([file], ".pdf")'),
    "text": (_texts, 1, 1, "text([year])"),
    "value": (_to_number, 1, 1, "value([price])"),
    "datevalue": (_to_date, 1, 1, "datevalue([day])"),
    "concat": (_concat, 2, MANY, 'concat([first name], " ", [last name])'),
    "year": (_date_part("year", lambda d: d.year), 1, 1, "year([order date])"),
    "quarter": (_date_part("quarter", lambda d: d.quarter), 1, 1, "quarter([order date])"),
    "month": (_date_part("month", lambda d: d.month), 1, 1, "month([order date])"),
    "monthname": (_date_part("monthname", lambda d: d.month_name()), 1, 1, "monthname([order date])"),
    "week": (_date_part("week", lambda d: d.isocalendar().week.astype("float64")), 1, 1, "week([order date])"),
    "weekday": (_date_part("weekday", lambda d: d.day_name()), 1, 1, "weekday([order date])"),
    "day": (_date_part("day", lambda d: d.day), 1, 1, "day([order date])"),
    "hour": (_date_part("hour", lambda d: d.hour), 1, 1, "hour([time])"),
    "startofmonth": (_start_of("month"), 1, 1, "startofmonth([order date])"),
    "startofquarter": (_start_of("quarter"), 1, 1, "startofquarter([order date])"),
    "startofyear": (_start_of("year"), 1, 1, "startofyear([order date])"),
    "startofweek": (_start_of("week"), 1, 1, "startofweek([order date])"),
    "adddays": (_moved("adddays", "days"), 2, 2, "adddays([order date], 14)"),
    "addmonths": (_moved("addmonths", "months"), 2, 2, "addmonths([order date], 1)"),
    "datediff": (_between, 2, 3, 'datediff([ordered], [shipped], "day")'),
    "date": (_make_date, 3, 3, "date([year], [month], 1)"),
    "today": (lambda: pd.Timestamp.today().normalize(), 0, 0, "today()"),
    "total": (_total, 1, MANY, "total([amount] per [region])"),
    "average": (_average, 1, MANY, "average([amount] per [region])"),
    "lowest": (_lowest, 1, MANY, "lowest([amount] per [region])"),
    "highest": (_highest, 1, MANY, "highest([amount] per [region])"),
    "median": (_middle, 1, 1, "median([amount] per [region])"),
    "different": (_different, 1, 1, "different([customer] per [region])"),
    "countrows": (_count_rows, 0, 0, "countrows(per [customer])"),
    "rownumber": (_row_number, 0, 0, "rownumber(per [customer])"),
    "rank": (_rank, 1, 1, "rank([amount] per [region])"),
    "running": (_running, 1, 1, "running([amount] per [customer])"),
    "previous": (_previous, 1, 2, "previous([amount] per [customer])"),
    "next": (_following, 1, 2, "next([amount] per [customer])"),
}
# Other names for the same, from Excel, Power BI and SQL.
ALIASES = {
    "iif": "if", "iff": "if", "coalesce": "ifblank", "nvl": "ifblank", "isempty": "isblank", "len": "length", "proper": "title", "substitute": "replace", "concatenate": "concat", "substring": "mid",
    "sum": "total", "avg": "average", "mean": "average", "min": "lowest", "max": "highest", "distinctcount": "different", "count": "countrows", "index": "rownumber", "rankx": "rank", "runningtotal": "running",
    "lag": "previous", "lead": "next", "weeknum": "week", "isoweeknum": "week", "edate": "addmonths", "ceiling": "roundup", "floor": "rounddown", "int": "rounddown", "splitpart": "part",
}


def _fold(work, values):
    result = _truth(values[0])
    for value in values[1:]:
        result = work(result, _truth(value))
    return result
