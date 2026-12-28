import re

import pandas as pd
from calculate import UnknownValue, find_rows
from cleaner import exact_view, normalize_blank_like, parse_dates, standardize_casing, trim_whitespace
from formula import Formula, kind_of_values
from validator import take_column
from visuals import evaluate, measure_label, read_measure

# Changes a table step by step, like Power Query in Excel and Power BI. Every step is one line in plain
# words, so a person can read it, the AI can write it, and it can be done again with new numbers.

STEP_HELP = (
    'Steps look like: rename "old name" to "new name" | remove columns a, b | keep columns a, b | keep rows where region = North | '
    "remove duplicates by email | sort by amount descending | replace \"Nort\" with \"North\" in region | fill blanks in region with the value above | "
    'change price to number | split name at " " into first, last | join first, last with " " as name | add total = [price] * [quantity] | '
    "unpivot jan, feb, mar into month, amount | pivot month with total amount by region | group by region: total amount as revenue, number of rows as orders | "
    'add columns city from "customers.csv" by customer_id | add rows from "february.csv"'
)
MAX_STEPS = 200
MAX_NEW_COLUMNS = 200
NAME = r'(?:"((?:[^"]|"")+)"|\[([^\[\]]+)\]|([^\s,:"=]+(?: [^\s,:"=]+)*?))'
QUOTED = r'"((?:[^"]|"")*)"'
KINDS = {"number": "number", "numbers": "number", "text": "text", "date": "date", "dates": "date", "yes or no": "yes or no", "whole number": "whole number"}
YES, NO = {"yes", "y", "true", "1", "ja", "j", "x"}, {"no", "n", "false", "0", "nein"}


class Missing(ValueError):
    """A step is about a column that isn't there."""


# ---------------------------------------------------------------- reading names


def _unquoted(text):
    return text.replace('""', '"')


def _take(text, table):
    """The column a text starts with, and the rest."""
    text = text.strip()
    bracket = re.match(r"\[([^\[\]]+)\]\s*(.*)$", text, re.DOTALL)
    found = take_column(f'"{bracket[1]}" {bracket[2]}' if bracket else text, table.columns)
    if found is None:
        named = re.match(QUOTED, text) or bracket
        what = f"There is no column '{_unquoted(named[1])}'." if named else f"'{text[:60]}' doesn't start with a column."
        raise Missing(f"{what} The columns are: {', '.join(map(str, table.columns))}.")
    return found


def _take_columns(text, table):
    """The columns "a, b and c" that a text starts with, and the rest."""
    column, rest = _take(text, table)
    found = [column]
    while match := re.match(r"(?:,|and\s)\s*(.+)$", rest, re.IGNORECASE | re.DOTALL):
        column, rest = _take(match[1], table)
        if column not in found:
            found.append(column)
    return found, rest


def _columns(text, table):
    found, rest = _take_columns(text, table)
    if rest:
        raise ValueError(f"'{rest[:60]}' couldn't be understood. Names that contain a comma or other signs go in quotes.")
    return found


def _new_names(text):
    """Names that don't exist yet: "first, last" or "\\"First name\\", last"."""
    names, rest = [], text.strip()
    while rest:
        match = re.match(NAME + r"\s*(?:,\s*|$)", rest)
        if match is None:
            raise ValueError(f"'{rest[:60]}' couldn't be understood. Put names with special signs in quotes.")
        names.append(_unquoted(match[1]) if match[1] else (match[2] or match[3]).strip())
        rest = rest[match.end():]
    if not names:
        raise ValueError("The name of the new column is missing.")
    return names


def _free(name, table, but=()):
    """A new column must not have the name of one that stays."""
    if any(str(c).lower() == name.lower() for c in table.columns if c not in but):
        raise ValueError(f"There already is a column '{name}'. Choose another name.")
    return name


def _value(text, column):
    """A value that was written down, as the kind of value the column holds."""
    quoted = re.fullmatch(QUOTED, text.strip())
    word = _unquoted(quoted[1]) if quoted else text.strip()
    if not quoted and word.lower() in ("blank", "nothing"):
        return None
    kind = kind_of_values(column)
    if kind == "number":
        number = pd.to_numeric(word, errors="coerce")
        if pd.isna(number):
            raise ValueError(f"'{column.name}' holds numbers, and '{word}' isn't one. Change the column to text first.")
        return float(number)
    if kind == "date":
        day = pd.to_datetime(word, errors="coerce")
        if pd.isna(day):
            raise ValueError(f"'{column.name}' holds dates, and '{word}' isn't one. Write it as 2025-03-31.")
        return day
    if kind == "yes or no":
        if word.lower() not in YES | NO:
            raise ValueError(f"'{column.name}' only knows yes and no.")
        return word.lower() in YES
    return word


# ---------------------------------------------------------------- the steps. Each returns the new table and what happened


def _counted(number, one, many=None):
    return f"{number:,} {one if number == 1 else many or one + 's'}"


def rename(table, _look, *pairs):
    names = {}
    for old, new in pairs:
        names[_columns(old, table)[0]] = _new_names(new)[0]
    rest = [str(c).lower() for c in table.columns if c not in names]
    for new in names.values():
        if new.lower() in rest or [n.lower() for n in names.values()].count(new.lower()) > 1:
            raise ValueError(f"There already is a column '{new}'. Choose another name.")
    return table.rename(columns=names), None


def _rename(table, look, text):
    pairs, rest = [], text
    while rest:
        column, after = _take(rest, table)
        match = re.match(rf"to\s+{NAME}\s*(?:,\s*|$)", after, re.IGNORECASE)
        if match is None:
            raise ValueError('Renaming is written like this: rename "old name" to "new name"')
        pairs.append((f'"{column}"', '"' + (match[1] or (match[2] or match[3]).replace('"', '""')) + '"'))
        rest = after[match.end():]
    return rename(table, look, *pairs)


def _remove_columns(table, _look, text):
    gone = _columns(text, table)
    if len(gone) == len(table.columns):
        raise ValueError("Then no column would be left.")
    return table.drop(columns=gone), None


def _keep_columns(table, _look, text):
    return table[_columns(text, table)], None


def _move(table, _look, text):
    moved, rest = _take_columns(text, table)
    others = [c for c in table.columns if c not in moved]
    if match := re.fullmatch(r"(?:to the )?(first|last|front|end|start)(?: place)?", rest, re.IGNORECASE):
        at = 0 if match[1].lower() in ("first", "front", "start") else len(others)
    elif match := re.match(r"(before|after)\s+(.+)", rest, re.IGNORECASE):
        beside = _columns(match[2], table)[0]
        if beside in moved:
            raise ValueError(f"'{beside}' can't be moved next to itself.")
        at = others.index(beside) + (match[1].lower() == "after")
    else:
        raise ValueError("Moving is written like this: move amount first | move amount after region")
    return table[others[:at] + moved + others[at:]], None


def _dates_of(table):
    return {c: table[c].dt.normalize() for c in table.columns if pd.api.types.is_datetime64_any_dtype(table[c])}


def _where(table, text, keep):
    if "[" in text:  # a formula, such as [amount] > [average amount] * 2
        met = Formula(text, table.columns).calculate(table)
        if kind_of_values(met) not in ("yes or no", "blank"):
            raise ValueError(f"'{text}' isn't a condition. Conditions look like: [amount] > 100")
        meets, unknown = met.fillna(False).astype(bool), met.isna()
    else:
        found = take_column(text, table.columns)
        seen = _one_spelling(table, [found[0]]) if found else table
        try:
            meets, unknown = find_rows(text, seen, _dates_of(table))
        except UnknownValue:
            if keep:
                raise
            return table, "no row is like this"  # next month there may be one again
    chosen = meets if keep else ~meets
    left_out = f" {_counted(int(unknown.sum()), 'row')} with a blank {'left out' if keep else 'kept'}." if unknown.any() else ""
    return table[chosen.to_numpy()].reset_index(drop=True), (left_out.strip() or None)


def _keep_where(table, _look, text):
    return _where(table, text, True)


def _remove_where(table, _look, text):
    return _where(table, text, False)


def _some_rows(table, _look, what, end, count):
    count = int(count)
    from_front = end.lower() in ("first", "top")
    if what.lower() == "keep":
        return (table.head(count) if from_front else table.tail(count)).reset_index(drop=True), None
    return (table.iloc[count:] if from_front else table.iloc[:max(len(table) - count, 0)]).reset_index(drop=True), None


def _highest(table, _look, count, end, text):
    column = _columns(text, table)[0]
    order = _key(table[column]).sort_values(ascending=end.lower() in ("lowest", "oldest"), kind="stable", na_position="last").index
    return table.loc[order].head(int(count)).reset_index(drop=True), None


def _duplicates(table, _look, text):
    subset = _columns(text, table) if text else None
    seen = table if subset is None else table[subset]
    keys = seen.apply(lambda c: c.str.lower().str.strip() if kind_of_values(c) == "text" else c)
    again = keys.duplicated(keep="first")
    if subset:
        again &= seen.notna().any(axis=1)  # two unknown customers aren't the same one
    return table[~again].reset_index(drop=True), None


def _empty_rows(table, _look):
    return table[table.notna().any(axis=1)].reset_index(drop=True), None


def _names_from_row(table, _look, number):
    at = int(number) - 1
    if not 0 <= at < len(table):
        raise ValueError(f"The table has no row {number}.")
    names, seen = [], set()
    for i, value in enumerate(table.iloc[at], start=1):
        name = str(value).removesuffix(" 00:00:00").strip() if pd.notna(value) else f"Column {i}"
        first, count = name, 2
        while name.lower() in seen:
            name, count = f"{first} {count}", count + 1
        seen.add(name.lower())
        names.append(name)
    rest = table.iloc[at + 1:].reset_index(drop=True)
    rest.columns = names
    return exact_view(rest)[0], None


def _key(column):
    """What a column is sorted by: upper and lower case don't matter."""
    return column.astype("string").str.lower() if kind_of_values(column) == "text" else column


def _sort(table, _look, text):
    by, down, rest = [], [], text
    while rest:
        column, rest = _take(rest, table)
        match = re.match(r"(descending|desc|highest first|newest first|z to a|ascending|asc|lowest first|oldest first|a to z)?\s*(?:,\s*(?:then\s+)?|then\s+(?:by\s+)?|$)", rest, re.IGNORECASE)
        if match is None:
            raise ValueError("Sorting is written like this: sort by region, amount descending")
        by.append(column)
        down.append((match[1] or "").lower() in ("descending", "desc", "highest first", "newest first", "z to a"))
        rest = rest[match.end():]
    keys = pd.DataFrame({i: _key(table[c]) for i, c in enumerate(by)}, index=table.index)
    order = keys.sort_values(list(keys.columns), ascending=[not d for d in down], kind="stable", na_position="last").index
    return table.loc[order].reset_index(drop=True), None


def _replace(table, _look, inside, old, new, text):
    changed, table = 0, table.copy()
    for column in _columns(text, table):
        values = table[column]
        if inside:
            before = values.map(lambda v: v if isinstance(v, str) else None).astype(object)
            part = re.fullmatch(QUOTED, old)
            pattern = re.compile(re.escape(_unquoted(part[1]) if part else old), re.IGNORECASE)
            replacement = _unquoted(re.fullmatch(QUOTED, new)[1]) if re.fullmatch(QUOTED, new) else "" if new.lower() in ("nothing", "blank") else new
            if kind_of_values(values) != "text":
                raise ValueError(f"'{column}' holds no text. Change it to text first.")
            table[column] = values.map(lambda v: pattern.sub(lambda _m: replacement, v) if isinstance(v, str) else v).astype(object)
            changed += int((before.notna() & (before != table[column])).sum())
            continue
        wanted, given = _value(old, values), _value(new, values)
        hits = values.isna() if wanted is None else (_key(values) == (wanted.lower() if isinstance(wanted, str) else wanted)).fillna(False).astype(bool)
        table[column] = _with(values, hits, given)
        changed += int(hits.sum())
    return table, f"{_counted(changed, 'value')} changed"


def _with(values, where, new):
    """The column with something else in some rows."""
    if new is None:
        return values.mask(where)
    if pd.api.types.is_integer_dtype(values) and not float(new).is_integer():
        values = values.astype("float64")
    return values.mask(where, int(new) if pd.api.types.is_integer_dtype(values) else new)


def _fill(table, _look, columns, how):
    table, filled = table.copy(), 0
    how = how.strip()
    for column in _columns(columns, table):
        values = table[column]
        blank = values.isna()
        if match := re.fullmatch(r"(?:the\s+)?(?:value\s+)?(above|below)|the (?:previous|next) value", how, re.IGNORECASE):
            table[column] = values.bfill() if (match[1] or "").lower() == "below" or "next" in how.lower() else values.ffill()
        elif match := re.fullmatch(r"(?:the\s+)?(average|mean|median|middle|most common)(?:\s+value)?", how, re.IGNORECASE):
            way = match[1].lower()
            if way != "most common" and kind_of_values(values) != "number":
                raise ValueError(f"'{column}' holds no numbers, so it has no {way}.")
            common = values.mode()
            new = (common.iloc[0] if len(common) else None) if way == "most common" else values.mean() if way in ("average", "mean") else values.median()
            table[column] = values if new is None or pd.isna(new) else _with(values, blank, new)
        else:
            table[column] = _with(values, blank, _value(how, values))
        filled += int((blank & table[column].notna()).sum())
    return table, f"{_counted(filled, 'blank')} filled"


def _change_kind(table, _look, columns, kind, order=""):
    table, lost = table.copy(), 0
    kind = KINDS[kind.lower()]
    for column in _columns(columns, table):
        values = table[column]
        before = values.notna()
        if kind == "text":
            table[column] = Formula(f"text([{column}])", [column]).calculate(table[[column]]) if "]" not in str(column) else values.astype(object).map(lambda v: None if pd.isna(v) else str(v))
            table[column] = table[column].astype(object)
        elif kind in ("number", "whole number"):
            if kind_of_values(values) == "date":
                raise ValueError(f"'{column}' holds dates. Add a column with year(...) or month(...) instead.")
            made = _numbers(values)
            table[column] = _whole(made.round()) if kind == "whole number" else _whole(made)
        elif kind == "date":
            if kind_of_values(values) == "number":
                table[column] = _dates_from_numbers(values)
            elif kind_of_values(values) != "date":
                table[column] = parse_dates(normalize_blank_like(values)[0], day_first="day" in order.lower())
        else:
            known = values.map(lambda v: None if pd.isna(v) else str(int(v)) if isinstance(v, float) and v.is_integer() else str(v).strip().lower())
            table[column] = known.map(lambda v: True if v in YES else False if v in NO else None).astype("boolean")
        lost += int((before & table[column].isna()).sum())
    return table, f"{_counted(lost, 'value')} couldn't be changed and {'is' if lost == 1 else 'are'} blank now" if lost else None


def _numbers(values):
    if kind_of_values(values) == "text":
        return Formula("value([v])", ["v"]).calculate(pd.DataFrame({"v": values})).astype("float64")
    return values.astype("float64")


def _whole(numbers):
    known = numbers.dropna()
    return numbers.astype("Int64") if len(known) and (known % 1 == 0).all() and known.abs().max() < 2**53 else numbers


def _dates_from_numbers(values):
    """20250131, 2025, or the number of days that Excel uses."""
    known = values.dropna().astype("float64")
    if len(known) and known.between(19000101, 21001231).all():
        return pd.to_datetime(values.astype("Int64").astype("string"), format="%Y%m%d", errors="coerce")
    if len(known) and known.between(1800, 2200).all():
        return pd.to_datetime(values.astype("Int64").astype("string"), format="%Y", errors="coerce")
    return pd.Timestamp("1899-12-30") + pd.to_timedelta(values.astype("float64"), unit="D")


def _letters(table, _look, columns, how):
    name = {"upper case": "upper", "lower case": "lower", "title case": "title", "capital letters": "upper"}[how.lower()]
    return _to_texts(table, columns, name)


def _to_texts(table, columns, name):
    table, changed = table.copy(), 0
    for column in _columns(columns, table) if columns else [c for c in table.columns if kind_of_values(table[c]) == "text"]:
        values = table[column]
        table[column] = Formula(f"{name}([v])", ["v"]).calculate(pd.DataFrame({"v": values}, index=table.index)).astype(object)
        changed += int((values.notna() & (values.astype(object) != table[column])).sum())
    return table, f"{_counted(changed, 'value')} changed"


def _trim(table, _look, columns):
    return _to_texts(table, "" if columns.lower() in ("", "all", "everything", "all columns") else columns, "trim")


def _split(table, _look, text, how, into):
    column, names = _columns(text, table)[0], _new_names(into)
    values = Formula("text([v])", ["v"]).calculate(pd.DataFrame({"v": table[column]}, index=table.index))
    count = len(names)
    if match := re.fullmatch(r"after\s+(\d+)(?:\s+(?:letters?|characters?|signs?|digits?))?", how, re.IGNORECASE):
        size = int(match[1])
        parts = values.map(lambda v: [v[:size], v[size:]] if isinstance(v, str) else [])
    else:
        match = re.fullmatch(rf"(?:at|by)(\s+the last)?\s+(?:{QUOTED}|(comma|semicolon|space|tab|dash|slash|point|line break))", how, re.IGNORECASE)
        if match is None:
            raise ValueError('Splitting is written like this: split name at " " into first, last | split code after 2 letters into country, number')
        sign = _unquoted(match[2]) if match[2] is not None else {"comma": ",", "semicolon": ";", "space": " ", "tab": "\t", "dash": "-", "slash": "/", "point": ".", "line break": "\n"}[match[3].lower()]
        if not sign:
            raise ValueError("Say at which sign the text is split.")
        sign = None if sign == " " else sign  # several spaces next to each other count as one
        # The last new column gets everything that is left, so nothing is lost.
        parts = values.map(lambda v: (v.strip().rsplit(sign, count - 1) if match[1] else v.strip().split(sign, count - 1)) if isinstance(v, str) else [])
    made = pd.DataFrame({i: [p[i].strip() or None if i < len(p) else None for p in parts] for i in range(count)}, index=table.index, dtype=object)
    rest = table.drop(columns=column) if column in names else table
    for name in names:
        _free(name, rest)
    at = list(table.columns).index(column) + (0 if column in names else 1)
    return pd.concat([rest.iloc[:, :at], made.set_axis(names, axis=1), rest.iloc[:, at:]], axis=1), None


def _join(table, _look, columns, sign, name):
    chosen, name = _columns(columns, table), _new_names(name)[0]
    texts = [Formula("text([v])", ["v"]).calculate(pd.DataFrame({"v": table[c]}, index=table.index)) for c in chosen]
    joined = [_unquoted(sign).join(v for v in row if isinstance(v, str)) or None for row in zip(*texts)]
    rest = table.drop(columns=chosen)
    _free(name, rest)
    at = min(list(table.columns).index(c) for c in chosen)
    rest.insert(min(at, len(rest.columns)), name, pd.Series(joined, index=table.index, dtype=object))
    return rest, None


def _add(table, _look, text, formula):
    name = _new_names(text)[0]
    made = Formula(formula, table.columns).calculate(table)
    old = next((c for c in table.columns if str(c).lower() == name.lower()), None)
    table = table.copy()
    table[old if old is not None else name] = made
    blank = int(made.isna().sum())
    return table, f"{_counted(blank, 'row')} blank" if blank else None


def _unpivot(table, _look, but, columns, into):
    names = _new_names(into)
    if len(names) != 2:
        raise ValueError("Two names are needed: one for the old column names, and one for their values. Such as: into month, amount")
    chosen = _columns(columns, table)
    keep, melted = (chosen, [c for c in table.columns if c not in chosen]) if but else ([c for c in table.columns if c not in chosen], chosen)
    for name in names:
        _free(name, table[keep])
    if not melted:
        raise ValueError("No column is left to be turned into rows.")
    kinds = {kind_of_values(table[c]) for c in melted} - {"blank"}
    if len(kinds) > 1:
        raise ValueError(f"These columns hold different things ({' and '.join(sorted(kinds))}), so they can't become one column.")
    # The rows of one line of the table stay together, the way people read it.
    long = table.reset_index(names="\0").melt(id_vars=["\0", *keep], value_vars=melted, var_name="\1", value_name="\2")
    place = {c: i for i, c in enumerate(melted)}
    long = long.iloc[long.assign(at=long["\1"].map(place)).sort_values(["\0", "at"], kind="stable").index]
    long = long[long["\2"].notna()].drop(columns="\0").rename(columns={"\1": names[0], "\2": names[1]}).reset_index(drop=True)
    long[names[0]] = long[names[0]].astype(str).astype(object)
    return long, None


def _measures(text, table):
    """"total amount as revenue, number of rows" as [(measure, name)]."""
    found, rest = [], text.strip()
    while rest:
        try:
            measure, rest = read_measure(rest, table)
        except ValueError as e:
            if "Visuals look like" not in str(e):
                raise
            raise ValueError(f"'{rest[:60]}' couldn't be understood. It is written like this: total amount as revenue, average price, number of rows as orders") from e
        match = re.match(rf"as\s+{NAME}\s*(?=,|$)", rest, re.IGNORECASE)
        if match:
            name, rest = _unquoted(match[1]) if match[1] else (match[2] or match[3]), rest[match.end():].strip()
        else:
            name = measure_label(measure)
        if rest and not rest.startswith(","):
            raise ValueError(f"'{rest[:60]}' couldn't be understood. It is written like this: total amount as revenue, number of rows as orders")
        rest = rest.removeprefix(",").strip()
        found.append((measure, name))
    return found


def _one_spelling(table, columns):
    """North, north and "North " are the same region, as everywhere in PandexAI."""
    table = table.copy()
    for column in columns:
        if kind_of_values(table[column]) == "text":
            table[column] = standardize_casing(trim_whitespace(table[column])[0])[0]
    return table


def _codes(table, columns):
    """A number for every value, so that blanks are a group of their own instead of disappearing."""
    return [pd.Series(pd.factorize(table[c])[0], index=table.index, name=i) for i, c in enumerate(columns)]


def _first_rows(keys):
    """Which rows are the first of their group, and the groups in this order."""
    frame = pd.concat(keys, axis=1)
    is_first = ~frame.duplicated()
    groups = frame[is_first]
    return is_first, pd.MultiIndex.from_frame(groups) if len(keys) > 1 else pd.Index(groups[0])


def _group(table, _look, columns, measures):
    by, wanted = _columns(columns, table), _measures(measures, table)
    names = [name for _measure, name in wanted]
    if len({n.lower() for n in [*names, *map(str, by)]}) < len(names) + len(by):
        raise ValueError("Two of the new columns would have the same name. Give them names with “as”.")
    table = _one_spelling(table, by)
    keys, dates = _codes(table, by), _dates_of(table)
    is_first, groups = _first_rows(keys)
    frame = table.loc[is_first, by].reset_index(drop=True)
    for measure, name in wanted:
        values = evaluate(table, dates, measure, keys).reindex(groups)
        frame[name] = _whole((values.fillna(0) if measure["kind"] in ("rows", "different") else values).reset_index(drop=True).astype("float64"))
    return frame, None


def _pivot(table, _look, column, measure, rows):
    across = _columns(column, table)[0]
    [(wanted, _name)] = _measures(measure, table)[:1]
    by = _columns(rows, table) if rows else [c for c in table.columns if c not in (across, wanted.get("column"))]
    if across in by or not by:
        raise ValueError(f"'{across}' can't be in the rows and in the columns at the same time." if across in by else "Say which columns stay on the left: pivot month with total amount by region")
    table = _one_spelling(table, [*by, across])
    heads = table[across].dropna().drop_duplicates()
    if len(heads) > MAX_NEW_COLUMNS:
        raise ValueError(f"'{across}' has {len(heads):,} different values, and each one would become a column.")
    if kind_of_values(heads) in ("date", "number"):
        heads = heads.sort_values()
    used = table[table[across].notna()].reset_index(drop=True)
    left, place = _codes(used, by), pd.Series(pd.Categorical(used[across], categories=list(heads)).codes, index=used.index, name="across")
    is_first, groups = _first_rows(left)
    values = evaluate(used, _dates_of(used), wanted, [*left, place]).unstack(level=-1).reindex(groups)
    frame, taken = used.loc[is_first, by].reset_index(drop=True), {str(c).lower() for c in by}
    for i, head in enumerate(heads):
        name = head if isinstance(head, str) else str(int(head)) if isinstance(head, float) and head.is_integer() else str(head).removesuffix(" 00:00:00")
        name = name if name.lower() not in taken else f"{name} ({across})"
        column = values[i] if i in values else pd.Series(float("nan"), index=values.index)
        column = column.fillna(0) if wanted["kind"] in ("rows", "different") else column
        frame[name] = _whole(column.reset_index(drop=True).astype("float64"))
    return frame, None


def _match_key(column):
    """What two columns are matched by: 7 and "7" are the same, and so are " Anna" and "anna"."""
    texts = Formula("text([v])", ["v"]).calculate(pd.DataFrame({"v": column}))
    return texts.map(lambda v: v.strip().lower() if isinstance(v, str) else None)


def _look_up(table, look, columns, file, by):
    other = look(_unquoted(file))
    pair = re.fullmatch(rf"{NAME}\s*=\s*{NAME}", by.strip())
    mine, theirs = [_unquoted(p[0]) if p[0] else p[1] or p[2] for p in (pair.groups()[:3], pair.groups()[3:])] if pair else (by, by)
    left, right = _columns(mine if not pair else f'"{mine}"', table)[0], _columns(theirs if not pair else f'"{theirs}"', other)[0]
    wanted = [c for c in other.columns if c != right] if columns.strip().lower() in ("all", "everything") else _columns(columns, other)
    keys = _match_key(other[right])
    again = keys.duplicated(keep="first") & keys.notna()
    known = other[~again & keys.notna()].set_index(keys[~again & keys.notna()])
    place = _match_key(table[left])
    table = table.copy()
    for column in wanted:
        name, number = str(column), 2
        while any(str(c).lower() == name.lower() for c in table.columns):
            name, number = f"{column} {number}", number + 1
        found = known[column].reindex(place.fillna("\0"))
        made = pd.Series(found.to_numpy(), index=table.index, dtype=object if kind_of_values(known[column]) == "text" else found.dtype)
        table[name] = _whole(made.astype("float64")) if kind_of_values(made) == "number" else made
    lost = int((place.notna() & ~place.isin(known.index)).sum())
    notes = [f"{_counted(lost, 'row')} without a match" if lost else None, f"{_counted(int(again.sum()), 'row')} of the other file ignored, because only the first match counts" if again.any() else None]
    return table, ", ".join(filter(None, notes)) or None


def _append(table, look, file):
    other = look(_unquoted(file))
    names = {str(c).lower(): c for c in table.columns}
    other = other.rename(columns={c: names.get(str(c).lower(), c) for c in other.columns})
    joined = pd.concat([table, other], ignore_index=True)
    for column in joined.columns:
        kinds = {kind_of_values(t[column]) for t in (table, other) if column in t} - {"blank"}
        if len(kinds) > 1:
            raise ValueError(f"'{column}' holds {' in one file and '.join(sorted(kinds))} in the other. Change it to text in one of them first.")
        if kinds == {"number"}:
            joined[column] = _whole(joined[column].astype("float64"))
    new = [str(c) for c in joined.columns if c not in table.columns]
    return joined, f"new columns: {', '.join(new)}" if new else None


def _number_rows(table, _look, name):
    name = _free(_new_names(name)[0], table)
    table = table.copy()
    table.insert(0, name, range(1, len(table) + 1))
    return table, None


# What a line has to look like for each step. The first one that fits does it.
PATTERNS = [(re.compile(pattern, re.IGNORECASE | re.DOTALL), work) for pattern, work in [
    (r"rename\s+(?:columns?\s+)?(.+)", _rename),
    (rf"add\s+columns?\s+(.+?)\s+from\s+{QUOTED}\s+(?:by|on|using)\s+(.+)", _look_up),
    (rf"(?:add|append)\s+(?:the\s+)?rows\s+(?:from|of)\s+{QUOTED}", _append),
    (r"(?:remove|delete|drop)\s+columns?\s+(.+)", _remove_columns),
    (r"keep\s+(?:only\s+)?(?:the\s+)?columns?\s+(.+)", _keep_columns),
    (r"move\s+(?:columns?\s+)?(.+)", _move),
    (r"(?:keep\s+)?(?:only\s+)?(?:the\s+)?rows\s+where\s+(.+)", _keep_where),
    (r"(?:remove|delete|drop)\s+(?:the\s+)?rows\s+where\s+(.+)", _remove_where),
    (r"(keep|remove)\s+(?:only\s+)?(?:the\s+)?(first|last|top)\s+(\d+)(?:\s+rows?)?", _some_rows),
    (r"keep\s+(?:only\s+)?(?:the\s+)?(\d+)\s+(?:rows\s+with\s+the\s+)?(highest|lowest|newest|oldest)\s+(.+)", _highest),
    (r"remove\s+(?:the\s+)?(?:duplicates|duplicate rows|copies)(?:\s+(?:by|in|of)\s+(.+))?", _duplicates),
    (r"remove\s+(?:the\s+)?(?:empty|blank)\s+rows", _empty_rows),
    (r"use\s+(?:the\s+)?row\s+(\d+)\s+(?:as|for)\s+(?:the\s+)?(?:column\s+)?names", _names_from_row),
    (r"sort\s+by\s+(.+)", _sort),
    (rf"replace\s+(text\s+)?({QUOTED}|\S+)\s+(?:with|by)\s+({QUOTED}|\S+)\s+in\s+(.+)", lambda t, look, inside, old, _a, new, _b, columns: _replace(t, look, inside, old, new, columns)),
    (r"fill\s+(?:the\s+)?(?:blanks|gaps)\s+in\s+(.+?)\s+with\s+(.+)", _fill),
    (r"change\s+(.+?)\s+to\s+(?:a\s+|an\s+)?(whole number|numbers?|text|dates?|yes or no)(?:,?\s+((?:the\s+)?(?:day|month)\s+(?:comes\s+)?first))?", _change_kind),
    (r"(?:change|make)\s+(.+?)\s+(?:to\s+)?(upper case|lower case|title case|capital letters)", _letters),
    (r"(?:trim|remove extra spaces (?:in|from))(?:\s+(.+))?", lambda t, look, columns: _trim(t, look, columns or "")),
    (r"split\s+(.+?)\s+((?:at|by)(?:\s+the\s+last)?\s+(?:\"(?:[^\"]|\"\")*\"|\w+(?:\s+break)?)|after\s+\d+(?:\s+\w+)?)\s+into\s+(.+)", _split),
    (rf"join\s+(.+?)\s+with\s+{QUOTED}\s+as\s+(.+)", _join),
    (r"unpivot\s+(everything|all)\s+(?:except|but)\s+(.+?)\s+into\s+(.+)", _unpivot),
    (r"unpivot\s+()(.+?)\s+into\s+(.+)", _unpivot),
    (r"pivot\s+(.+?)\s+with\s+(.+?)(?:\s+by\s+(.+))?", _pivot),
    (r"group\s+by\s+(.+?)\s*:\s*(.+)", _group),
    (r"number\s+the\s+rows\s+as\s+(.+)", _number_rows),
    (r"(?:add|set|calculate)\s+(\"(?:[^\"]|\"\")+\"|\[[^\[\]]+\]|[^=\"\[\]]+?)\s*=\s*(.+)", _add),
]]


def do_step(table, text, look):
    """Does one step. look("file.csv") opens another file. Returns (the new table, what is worth
    knowing about it)."""
    text = text.strip().rstrip(".") if not text.strip().endswith('."') else text.strip()
    for pattern, work in PATTERNS:
        if match := pattern.fullmatch(text):
            return work(table, look, *(part or "" for part in match.groups()))
    similar = [example for example in STEP_HELP.removeprefix("Steps look like: ").split(" | ") if example.split()[0] == text.split()[0].lower()] if text else []
    raise ValueError(f"The step '{text[:120]}' couldn't be understood. " + (f"It is written like this: {' | '.join(similar)}" if similar else STEP_HELP))


def files_in(steps):
    """The other files that steps get columns or rows from."""
    found = [re.match(rf"(?:add|append)\s.*?\s(?:from|of)\s+{QUOTED}", step.strip(), re.IGNORECASE | re.DOTALL) for step in steps]
    return list(dict.fromkeys(_unquoted(match[1]) for match in found if match))


def do_steps(table, steps, look):
    """Does all of them. Returns (table, [{"step", "rows", "columns", "note"}]). The message of a step
    that doesn't work says which one it is."""
    if len(steps) > MAX_STEPS:
        raise ValueError(f"{MAX_STEPS} steps are the most.")
    done = []
    for number, step in enumerate(steps, start=1):
        try:
            table, note = do_step(table, step, look)
        except ValueError as e:
            raise ValueError(f"Step {number} ({step}): {e}") from e
        done.append({"step": step, "row_count": len(table), "column_count": len(table.columns), **({"note": note} if note else {})})
    return table, done
