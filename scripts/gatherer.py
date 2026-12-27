import os
import re
from collections import Counter
from itertools import combinations

import pandas as pd
from clean import MAX_EXCEL_ROWS
from cleaner import BLANK_LIKE_VALUES, is_id_column, pick_row_key, read_date_column, typed_view
from discovery import split_sheet

MIN_OVERLAP = 0.3
# Several columns together (date and store) match by accident more easily, so they need more.
MIN_COMBINED_OVERLAP = 0.5
MAX_COLUMNS_TO_COMBINE = 6
MOSTLY_UNIQUE = 0.9

# Different endings for "this is the identifier": customer_no can match customer_id.
IDENTIFIER_WORDS = {"id", "no", "nr", "num", "nbr", "number", "key", "code", "ref"}
# Columns with only these words number a file's own rows, whatever the file is about.
ROW_COUNTER_WORDS = IDENTIFIER_WORDS | {"index", "row", "unnamed", "line", "seq", "rank", "position"}
# Quantities. Two files can both hold 5, 10 and 20 here without having anything to do with each other.
MEASURE_WORDS = {
    "age", "amount", "balance", "cost", "count", "discount", "height", "length", "percent", "price", "profit",
    "qty", "quantity", "rating", "revenue", "salary", "sales", "score", "stock", "sum", "tax", "total", "units",
    "value", "weight", "width",
}
# What a column of whole numbers has to be called to be trusted as an identifier: 5012 in "invoice" or
# "zip" stands for something, 5012 in "visitors" is just a quantity.
NAMING_WORDS = IDENTIFIER_WORDS | {
    "account", "article", "barcode", "branch", "category", "contract", "country", "customer", "date", "day",
    "department", "ean", "employee", "gtin", "hour", "invoice", "isbn", "item", "location", "month", "order",
    "organization", "patient", "plz", "postal", "postcode", "product", "project", "quarter", "region", "shop",
    "sku", "store", "student", "supplier", "ticket", "transaction", "user", "vendor", "warehouse", "week", "year",
    "zip",
}
ABBREVIATIONS = {
    "acc": "account", "acct": "account", "cat": "category", "ctry": "country", "cust": "customer",
    "dep": "department", "dept": "department", "emp": "employee", "inv": "invoice", "loc": "location",
    "ord": "order", "org": "organization", "prod": "product", "proj": "project", "reg": "region",
    "sup": "supplier", "supp": "supplier", "trans": "transaction", "trx": "transaction",
    "txn": "transaction", "usr": "user", "vend": "vendor", "wh": "warehouse",
}


# ---------------------------------------------------------------- column names


def name_words(name):
    """customerID, "Customer Id" and customer_id all become ["customer", "id"]."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(name))
    return [w for w in re.split(r"[\W_]+", spaced.lower()) if w]


def normalize_col_name(name):
    return "".join(name_words(name)) or str(name).strip().lower()


def is_row_counter(name):
    return all(w in ROW_COUNTER_WORDS or w.isdecimal() for w in name_words(name))


def is_measure(name, series):
    words = set(name_words(name))
    if not pd.api.types.is_numeric_dtype(series) or words & IDENTIFIER_WORDS:
        return False
    return bool(words & MEASURE_WORDS) or bool((series.dropna() % 1 != 0).any())


def _full_word(word):
    """cust and customers both become customer."""
    word = ABBREVIATIONS.get(word, word)
    if word.endswith("ies"):
        return word[:-3] + "y"
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def may_identify(name, series):
    """Whether values of this column can stand for something, going by its name if they are
    numbers."""
    if is_id_column(name) or not pd.api.types.is_numeric_dtype(series):
        return True
    return is_row_counter(name) or any(_full_word(w) in NAMING_WORDS for w in name_words(name))


def _same_word(a, b):
    return _full_word(a) == _full_word(b) or (a in IDENTIFIER_WORDS and b in IDENTIFIER_WORDS)


def _name_match(name_a, file_a, name_b, file_b):
    """How two column names compare: "same", "known" (cust_id and customer_id, or a plain
    id in customers.csv and customer_id), "alike" (one starts with the other), or None."""
    if normalize_col_name(name_a) == normalize_col_name(name_b):
        return "same"

    words_a, words_b = name_words(name_a), name_words(name_b)
    for words, other, file in ((words_a, words_b, file_a), (words_b, words_a, file_b)):
        if len(words) == 1 and words[0] in IDENTIFIER_WORDS and len(other) == 2 and other[1] in IDENTIFIER_WORDS:
            return "known" if any(_same_word(w, other[0]) for w in name_words(file)) else None

    if len(words_a) != len(words_b) or not words_a:
        return None
    if all(_same_word(a, b) for a, b in zip(words_a, words_b)):
        return "known"

    def alike(a, b):
        short, long = sorted((a, b), key=len)
        return _same_word(a, b) or (len(short) >= 3 and long.startswith(short))

    return "alike" if all(alike(a, b) for a, b in zip(words_a, words_b)) else None


def find_column(df, name):
    return next((c for c in df.columns if normalize_col_name(c) == normalize_col_name(name)), None)


# ---------------------------------------------------------------- column values


def join_key(series):
    """Every value as plain lowercase text, so that 7, 7.0 and " 7 " (or ALFKI and alfki)
    are the same key. Missing values, and markers like "N/A", become null."""

    def as_key(value):
        if pd.isna(value):
            return None
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        text = re.sub(r"(?<=\d)(\.0+|[ t]00:00(:00(\.0+)?)?)$", "", str(value).strip().lower())
        return None if text in BLANK_LIKE_VALUES else text

    return pd.Series([as_key(v) for v in series], index=series.index, dtype=object)


def combined_key(df, columns):
    """join_key over one or more columns together. Missing as soon as one part is."""
    parts = [join_key(df[column]) for column in columns]
    if len(parts) == 1:
        return parts[0]
    keys = [None if any(pd.isna(v) for v in values) else "\x1f".join(values) for values in zip(*parts)]
    return pd.Series(keys, index=df.index, dtype=object)


def counts_from_one(values):
    """True for 1, 2, 3, ... with few gaps: numbers any file would have."""
    if not all(v.isdecimal() for v in values):
        return False
    numbers = {int(v) for v in values}
    return min(numbers) <= 1 and max(numbers) <= 2 * len(numbers)


def overlap_shares(value_sets):
    """For one key per file: the share of each file's values that also appear in another file."""
    scores = []
    for i, values in enumerate(value_sets):
        others = set().union(*value_sets[:i], *value_sets[i + 1:])
        scores.append(len(values & others) / len(values) if values else 0.0)
    return scores


def distinct_share(keys):
    return keys.nunique() / max(keys.notna().sum(), 1)


# ---------------------------------------------------------------- choosing the columns to join on
#
# From here on, "columns" is one list of column names per file: [["id"], ["customer_id"]],
# or [["date", "store"], ["day", "store"]] if only several together identify a row.


def _joined_row_count(keys_per_file):
    """Exactly how many rows an outer join on these keys gives, without doing it."""
    counts = pd.concat([keys.value_counts() for keys in keys_per_file], axis=1).fillna(0).clip(lower=1)
    return int(counts.prod(axis=1).sum()) + sum(int(keys.isna().sum()) for keys in keys_per_file)


def _describe_candidate(dataframes, columns, name_matches, min_overlap=MIN_OVERLAP):
    keys_per_file = [combined_key(df, names) for df, names in zip(dataframes, columns)]
    value_sets = [set(keys.dropna()) for keys in keys_per_file]
    if not all(value_sets):
        return None
    shares = overlap_shares(value_sets)
    score = sum(shares) / len(shares)
    is_unique = [distinct_share(keys) >= MOSTLY_UNIQUE for keys in keys_per_file]
    values_are_proof = not any(counts_from_one(values) for values in value_sets)
    only_counts_rows = all(is_row_counter(name) for names in columns for name in names)

    problem = why_not = None
    if score < min_overlap or ("same" not in name_matches and max(shares) < 0.5):
        problem = "overlap"
        why_not = f"Too few of its values match between the files (overlap score {score:.2f})."
    elif not values_are_proof and (only_counts_rows or "alike" in name_matches):
        problem = "counter"
        why_not = (
            "It only counts 1, 2, 3... in each file, so matching numbers don't show that the rows belong together."
        )
    elif is_unique.count(False) > 1:
        problem = "repeats"
        why_not = (
            "The same values repeat in more than one file, so joining on it would pair every match "
            f"with every other and turn the data into {_joined_row_count(keys_per_file):,} rows."
        )
    return {
        "columns": columns,
        "score": score,
        "problem": problem,
        "why_not": why_not,
        "is_unique": is_unique,
        "is_id": any(is_id_column(name) for names in columns for name in names),
        "distinct": max(len(values) for values in value_sets),
        "name_matches": name_matches,
    }


def _ranked(candidates):
    return sorted(
        candidates, key=lambda c: (c["why_not"] is not None, -round(c["score"], 3), not c["is_id"], -c["distinct"])
    )


def _single_columns(dataframes, filenames):
    strength = {"same": 0, "known": 1, "alike": 2}
    candidates = []
    for anchor in dataframes[0].columns:
        if is_measure(anchor, dataframes[0][anchor]):
            continue
        columns, name_matches = [[anchor]], []
        for df, filename in zip(dataframes[1:], filenames[1:]):
            options = [(_name_match(anchor, filenames[0], c, filename), c) for c in df.columns]
            options = [(match, c) for match, c in options if match]
            if not options:
                break
            # A plain "id" belongs to its own file, so customers.id prefers orders.customer_id to orders.id.
            own_id = is_row_counter(anchor) and any(match == "known" for match, _c in options)
            match, column = min(options, key=lambda o: (own_id and o[0] == "same", strength[o[0]]))
            columns.append([column])
            name_matches.append(match)
        candidate = _describe_candidate(dataframes, columns, name_matches) if len(columns) == len(dataframes) else None
        if candidate is None:
            continue
        if candidate["problem"] in (None, "repeats") and not may_identify(anchor, dataframes[0][anchor]):
            candidate["problem"] = "quantity"
            candidate["why_not"] = "It holds numbers, and nothing in its name says that they identify something."
        candidates.append(candidate)
    return _ranked(candidates)


def combine_columns(dataframes, singles, including=None):
    """Two (or else three) columns that only together identify a row. In sales per day and
    store, neither the date nor the store does that, but both together do."""
    parts = [
        c for c in singles
        if c["problem"] in (None, "repeats")
        # A line number that starts again for every order can be one part, a file's own id can't.
        or (c["problem"] == "counter" and not any(c["is_unique"]))
    ][:MAX_COLUMNS_TO_COMBINE]
    order = {column: i for i, column in enumerate(dataframes[0].columns)}
    parts.sort(key=lambda c: order[c["columns"][0][0]])
    for size in (2, 3):
        found = []
        for combination in combinations(parts, size):
            if including is not None and including not in combination:
                continue
            columns = [[name for part in combination for name in part["columns"][i]] for i in range(len(dataframes))]
            if any(len(set(names)) < size for names in columns):
                continue
            name_matches = [match for part in combination for match in part["name_matches"]]
            candidate = _describe_candidate(dataframes, columns, name_matches, MIN_COMBINED_OVERLAP)
            if candidate and candidate["why_not"] is None:
                found.append(candidate)
        if found:
            return _ranked(found)
    return []


def _contradicting(dataframes, best, singles):
    """A date can be unique in a file just because the file covers a single store. Rows
    that match on the date then disagree on the store, which both files have. Returns that
    column's candidate, or None if the best column is enough on its own."""
    for other in singles:
        if other is best or other["problem"] not in (None, "repeats") or set(other["name_matches"]) != {"same"}:
            continue
        tables = [
            pd.DataFrame({"key": combined_key(df, key), "other": combined_key(df, names)}).dropna()
            for df, key, names in zip(dataframes, best["columns"], other["columns"])
        ]
        pairs = pd.concat([tables[0].merge(table, on="key") for table in tables[1:]])
        if len(pairs) and (pairs["other_x"] == pairs["other_y"]).mean() < 0.75:
            return other
    return None


def rank_join_columns(dataframes, filenames):
    """Every way to connect all the files through the same column (or columns), best first.
    Each has the columns, a 0-1 value overlap score, why_not (None if it is safe to join
    on, else the reason it isn't) and is_unique for every file."""
    singles = _single_columns(dataframes, filenames)
    if not singles or singles[0]["why_not"] is not None:
        return [*combine_columns(dataframes, singles), *singles]

    best = singles[0]
    if not best["is_id"]:
        other = _contradicting(dataframes, best, singles)
        combined = combine_columns(dataframes, singles, including=best) if other else []
        if combined:
            best["why_not"] = (
                f"It isn't enough on its own: rows with the same {best['columns'][0][0]} "
                f"often have a different {other['columns'][0][0]}."
            )
            return [*combined, *_ranked(singles)]
    return singles


def pick_join_columns(dataframes, filenames=None):
    """The best columns to join on: similar names, real value overlap, and repeated values
    in at most one file. Returns (columns, score), or (None, best score seen) if nothing
    qualifies."""
    candidates = rank_join_columns(dataframes, filenames or [""] * len(dataframes))
    if candidates and candidates[0]["why_not"] is None:
        return candidates[0]["columns"], candidates[0]["score"]
    return None, max((c["score"] for c in candidates), default=0.0)


def _split_request(requested, known_columns):
    """"date,store" is two columns, "id=customer_id" one column with a different name per
    file. Returns the names per column: [["date"], ["store"]] or [["id", "customer_id"]]."""
    parts = [requested] if requested in known_columns else requested.split(",")
    return [[name.strip() for name in part.split("=")] for part in parts]


def columns_named(dataframes, filenames, requested):
    """The columns to use in each file when the user names them: customer_id for all files,
    id=customer_id if the names differ, date,store for several together."""
    columns = [[] for _ in dataframes]
    for names in _split_request(requested, dataframes[0].columns):
        if len(names) not in (1, len(dataframes)):
            raise ValueError(
                f"'{'='.join(names)}' names {len(names)} columns, but there are {len(dataframes)} files."
            )
        for i, (df, filename) in enumerate(zip(dataframes, filenames)):
            name = names[i] if len(names) > 1 else names[0]
            column = find_column(df, name)
            if column is None:
                raise ValueError(
                    f"There is no column called '{name}' in {filename}. Its columns are: "
                    f"{', '.join(str(c) for c in df.columns)}. If the name differs between files, "
                    "give one name per file, like id=customer_id."
                )
            columns[i].append(column)
    return columns


# ---------------------------------------------------------------- joining through different columns


def _requested_links(dataframes, filenames, requests):
    """For every pair of files, the columns the user said connect them. In products and
    orders, "id=product_id" fits either way round."""
    links = {}
    for requested in requests:
        found = False
        for a, b in combinations(range(len(dataframes)), 2):
            parts = _split_request(requested, dataframes[a].columns)
            for left, right in ((0, -1), (-1, 0)):
                columns = [
                    [find_column(dataframes[a], names[left]) for names in parts],
                    [find_column(dataframes[b], names[right]) for names in parts],
                ]
                if None in columns[0] + columns[1]:
                    continue
                found = True
                link = _describe_candidate([dataframes[a], dataframes[b]], columns, ["same"], min_overlap=0)
                if link:
                    links.setdefault((a, b), link)
                break
        if not found:
            listing = "; ".join(
                f"{name}: {', '.join(str(c) for c in df.columns)}" for name, df in zip(filenames, dataframes)
            )
            raise ValueError(f"No two files can be connected by '{requested}'. The columns are - {listing}.")
    return links


def plan_joins(dataframes, filenames, requests=()):
    """How to join files that are linked through different columns: orders with customers
    (by customer) and with products (by product).

    Every step looks something up in a file where the linking value is unique, so no row is
    ever multiplied. Starts from the file that reaches the most others that way. Returns
    (start, steps, links): steps are (from file, to file) numbers, links the columns for
    every pair of files that can be connected at all."""
    count = len(dataframes)
    links = _requested_links(dataframes, filenames, requests)
    for a, b in combinations(range(count), 2):
        if (a, b) not in links:
            candidates = rank_join_columns([dataframes[a], dataframes[b]], [filenames[a], filenames[b]])
            possible = [c for c in candidates if c["problem"] in (None, "repeats")]
            if possible:
                links[a, b] = possible[0]

    def can_look_up(a, b):
        link = links.get((min(a, b), max(a, b)))
        return link is not None and link["is_unique"][1 if a < b else 0]

    def walk(start):
        steps, reached = [], [start]
        for a in reached:  # grows along the way
            nearby = [b for b in range(count) if b not in reached and can_look_up(a, b)]
            for b in sorted(nearby, key=lambda b: -links[min(a, b), max(a, b)]["score"]):
                steps.append((a, b))
                reached.append(b)
        return steps

    walks = [walk(start) for start in range(count)]
    start = max(range(count), key=lambda i: len(walks[i]))
    return start, walks[start], links


def link_columns(links, a, b):
    """The linking columns of file a and of file b, whichever way round the link is stored."""
    columns = links[min(a, b), max(a, b)]["columns"]
    return columns if a < b else columns[::-1]


# ---------------------------------------------------------------- names for files


def display_names(paths):
    """Just the file name, unless two files share one (sales_cleaned_results/cleaned.xlsx
    and cost_cleaned_results/cleaned.xlsx) - then the path as given."""
    names = [os.path.basename(path) for path in paths]
    return [name if names.count(name) == 1 else path.replace("\\", "/") for name, path in zip(names, paths)]


def _unique_label(label, taken):
    """A valid sheet name (31 characters at most) that isn't taken yet, whatever its case."""
    candidate, number = label[:31] or "file", 2
    while candidate.lower() in (t.lower() for t in taken):
        candidate, number = f"{label[:31 - len(str(number)) - 1]}_{number}", number + 1
    return candidate


def short_labels(filenames):
    """One short, unique name per file, for sheets and column endings. A sheet goes by its
    own name, a cleaned.xlsx by the file it came from, and files with the same name by
    their folder."""
    labels = []
    for filename in filenames:
        file, sheet = split_sheet(filename.replace("\\", "/"))
        folder, name = os.path.split(file)
        label, folder = os.path.splitext(name)[0], os.path.basename(folder)
        if folder.endswith(f"_{label}_results"):
            label = folder.removesuffix(f"_{label}_results")
        labels.append((label, sheet) if sheet else (folder, label))
    labels = [(prefix, re.sub(r"[\[\]:*?/\\']", "_", label)) for prefix, label in labels]

    names = [label.lower() for _prefix, label in labels]
    unique = []
    for prefix, label in labels:
        is_shared = names.count(label.lower()) > 1
        unique.append(_unique_label(f"{prefix}_{label}" if prefix and is_shared else label, unique))
    return unique


# ---------------------------------------------------------------- combining


def _rename_clashes(right, right_on, taken, label):
    """Renames every column whose name is already taken: note becomes note_orders.
    Returns (right, {old name: new name})."""
    names = {}
    for column in right.columns:
        if column in right_on:
            continue
        name, number = column, 1
        while name in taken or name in names.values():
            name = f"{column}_{label}" if number == 1 else f"{column}_{label}_{number}"
            number += 1
        names[column] = name
    return right.rename(columns=names), names


def _outer_join(left, left_on, right, right_on):
    """Joins on one or more columns. Every row of both is kept, in left's order and then
    right's, and the joined columns keep left's names."""

    def with_key(df, keys, side):
        # pandas would match a missing key with every other missing key, so each gets its own placeholder.
        # Real keys are always lowercase, so these can't clash with one.
        placeholders = pd.Series([f"NO KEY {side} {i}" for i in range(len(df))], index=df.index, dtype=object)
        return df.assign(__key__=keys.where(keys.notna(), placeholders), **{f"__{side}__": range(len(df))})

    values = {column: f"__value{i}__" for i, column in enumerate(right_on)}
    left = with_key(left.astype({c: object for c in left_on}), combined_key(left, left_on), "left")
    right = with_key(right.astype({c: object for c in right_on}), combined_key(right, right_on), "right")
    merged = left.merge(right.rename(columns=values), on="__key__", how="outer")
    merged = merged.sort_values(["__left__", "__right__"], ignore_index=True)

    from_left = merged["__left__"].notna()
    for column, value in zip(left_on, values.values()):
        merged[column] = merged[column].where(from_left, merged[value]).infer_objects()
    return merged.drop(columns=["__key__", "__left__", "__right__", *values.values()])


def _join_all(dataframes, labels, columns):
    """Joins every file on the same column (or columns). Returns (result, the names those
    columns have in it)."""
    key_names = []
    for i, first in enumerate(columns[0]):
        # "customer_id" says more than "id", so prefer it as the name of the joined column.
        name = next((names[i] for names in columns if not is_row_counter(names[i])), first)
        key_names.append(name if name == first or name not in dataframes[0].columns else first)
    result = dataframes[0].rename(columns=dict(zip(columns[0], key_names)))
    for df, label, right_on in zip(dataframes[1:], labels[1:], columns[1:]):
        right, _names = _rename_clashes(df, right_on, set(result.columns), label)
        result = _outer_join(result, key_names, right, right_on)
    return result, key_names


def _join_steps(dataframes, labels, start, steps, links):
    """Joins files that are linked through different columns, one after the other. A column
    name that several files use gets the file's name attached, except in the first file."""
    result = dataframes[start].copy()
    uses = Counter(result.columns)
    for a, b in steps:
        uses.update(c for c in dataframes[b].columns if c not in link_columns(links, a, b)[1])
    names = {start: {c: c for c in result.columns}}
    for a, b in steps:
        left_on, right_on = link_columns(links, a, b)
        left_on = [names[a][c] for c in left_on]
        taken = {*result.columns, *(c for c, count in uses.items() if count > 1)}
        right, renamed = _rename_clashes(dataframes[b], right_on, taken, labels[b])
        names[b] = {**renamed, **dict(zip(right_on, left_on))}
        result = _outer_join(result, left_on, right, right_on)
    return result


def same_layout(dataframes):
    layouts = [sorted(normalize_col_name(c) for c in df.columns) for df in dataframes]
    return all(layout == layouts[0] and len(set(layout)) == len(layout) for layout in layouts)


def _belong_side_by_side(dataframes, best):
    """Files with the same columns are normally parts of one list, like January and
    February. But if both have exactly one row for the same dates (or dates and stores),
    they are two sides of the same thing, like sales and cost."""
    return best is not None and all(best["is_unique"]) and any(
        read_date_column(dataframes[0][name], name) is not None for name in best["columns"][0]
    )


def _stack(dataframes, labels):
    first = dataframes[0]
    by_name = {normalize_col_name(c): c for c in first.columns}
    parts = [df.rename(columns={c: by_name[normalize_col_name(c)] for c in df.columns})[list(first.columns)]
             for df in dataframes]
    source_column = "source_file"
    while source_column in first.columns:
        source_column += "_2"
    result = pd.concat(parts, ignore_index=True)
    result.insert(0, source_column, [label for label, df in zip(labels, dataframes) for _ in range(len(df))])
    return result, source_column


def _ids_in_several(dataframes):
    row_key = pick_row_key(dataframes[0])
    if row_key is None:
        return {}
    ids_per_file = [set(join_key(df[find_column(df, row_key)]).dropna()) for df in dataframes]
    in_several = sum(1 for value in set().union(*ids_per_file) if sum(value in ids for ids in ids_per_file) > 1)
    return {"ids_in_more_than_one_file": {"column": str(row_key), "count": in_several}} if in_several else {}


def _best(dataframes, filenames):
    candidates = rank_join_columns([typed_view(df) for df in dataframes], filenames)
    return candidates[0] if candidates and candidates[0]["why_not"] is None else None, candidates


def _stack_parts(dataframes, filenames, labels):
    """Puts files that are parts of one list under each other, so that orders_january and
    orders_february can be joined with customers as one table. Returns the remaining
    tables with their names and labels, and what was stacked."""
    groups = {}
    for i, df in enumerate(dataframes):
        groups.setdefault(tuple(sorted(normalize_col_name(c) for c in df.columns)), []).append(i)

    tables, names, new_labels, stacked = [], [], [], []
    for group in groups.values():
        parts, part_names, part_labels = ([source[i] for i in group] for source in (dataframes, filenames, labels))
        if len(group) == 1 or not same_layout(parts) or _belong_side_by_side(parts, _best(parts, part_names)[0]):
            tables += parts
            names += part_names
            new_labels += part_labels
            continue
        # sales_jan and sales_feb are "sales" together.
        shared = re.sub(r"[\W_\d]+$", "", os.path.commonprefix([label.lower() for label in part_labels]))
        tables.append(_stack(parts, part_labels)[0])
        names.append(" + ".join(part_names) if len(group) <= 3 else f"{part_names[0]} + {len(group) - 1} more")
        new_labels.append(_unique_label(shared or "stacked", [*labels, *new_labels]))
        stacked.append({"files": part_names, "row_count": len(tables[-1]), **_ids_in_several(parts)})
    return tables, names, new_labels, stacked


def _joined_names(columns):
    return " + ".join(str(c) for c in columns)


def _unmatched(filenames, keys_per_file):
    value_sets = [set(keys.dropna()) for keys in keys_per_file]
    return {
        name: int((~keys.isin(set().union(*value_sets[:i], *value_sets[i + 1:]))).sum())
        for i, (name, keys) in enumerate(zip(filenames, keys_per_file))
    }


def _repeated_values(keys):
    return int(keys.dropna()[keys.dropna().duplicated()].nunique())


def _gather_on_shared_columns(dataframes, filenames, labels, columns, report):
    keys_per_file = [combined_key(df, names) for df, names in zip(dataframes, columns)]
    row_count = _joined_row_count(keys_per_file)
    if row_count > MAX_EXCEL_ROWS:
        raise ValueError(
            f"Joining on '{_joined_names(columns[0])}' would give {row_count:,} rows, because its values repeat in "
            "more than one file. That is more than Excel can hold. Pick a column whose values are unique in at "
            "least one file."
        )
    result, key_names = _join_all(dataframes, labels, columns)
    shares = overlap_shares([set(keys.dropna()) for keys in keys_per_file])
    report["mode"] = "joined"
    report["join_column"] = _joined_names(key_names)
    if len({tuple(normalize_col_name(c) for c in names) for names in columns}) > 1:
        report["join_columns_per_file"] = {name: _joined_names(c) for name, c in zip(filenames, columns)}
    report["join_column_overlap_score"] = round(sum(shares) / len(shares), 3)
    report["rows_without_a_match_per_file"] = _unmatched(filenames, keys_per_file)
    repeated = {name: _repeated_values(keys) for name, keys in zip(filenames, keys_per_file)}
    if sum(count > 0 for count in repeated.values()) > 1:
        report["values_repeated_in_several_files"] = repeated
    report["final_row_count"] = len(result)
    return result


def _gather_step_by_step(dataframes, filenames, labels, plan, report):
    """Joins what is linked. Files that nothing connects, or that couldn't be added without
    multiplying rows, are kept on sheets of their own."""
    start, steps, links = plan
    joined = [start, *(b for _a, b in steps)]
    result = _join_steps(dataframes, labels, start, steps, links)
    report["mode"] = "joined"
    report["joined_starting_from"] = filenames[start]
    report["join_steps"] = []
    for a, b in steps:
        pair, columns = [filenames[a], filenames[b]], link_columns(links, a, b)
        keys = [combined_key(dataframes[a], columns[0]), combined_key(dataframes[b], columns[1])]
        step = {
            "file": filenames[b],
            "joined_to": filenames[a],
            "columns": {name: _joined_names(c) for name, c in zip(pair, columns)},
            "rows_without_a_match": _unmatched(pair, keys),
        }
        if _repeated_values(keys[1]):
            step["values_repeated_in_file"] = _repeated_values(keys[1])
        report["join_steps"].append(step)
    report["final_row_count"] = len(result)

    separate = [i for i in range(len(dataframes)) if i not in joined]
    if not separate:
        return result
    sheets, report["files_kept_separate"] = {"gathered": result}, []
    for i in separate:
        partner = next((j for j in joined if (min(i, j), max(i, j)) in links), None)
        why = "Nothing connects it to the other files."
        if partner is not None:
            why = (
                f"It has several rows for the same {_joined_names(link_columns(links, i, partner)[0])}, and so does "
                "the joined table. In one table, each of these rows would be paired with each of the others."
            )
        report["files_kept_separate"].append({"file": filenames[i], "why": why})
        sheets[_unique_label(labels[i], sheets)] = dataframes[i]
    return sheets


def _requested_for_all(dataframes, filenames, join_on):
    """The columns the user named, one list per file, or None if they aren't in every file
    (then they can still connect some of them)."""
    if join_on and len(dataframes) == 2:
        return columns_named(dataframes, filenames, ",".join(join_on))
    if len(join_on) == 1:
        try:
            return columns_named(dataframes, filenames, join_on[0])
        except ValueError:
            return None
    return None


def gather_dataframes(dataframes, filenames, join_on=()):
    """Combines a list of dataframes. Returns (mode, result, report):
    mode is "joined", "stacked" or "linked_sheets".
    - "joined": rows that belong together are side by side, and no row of any file is
      dropped. Either all files share a column (or several, like date and store), or they
      are linked one after the other through different columns.
    - "stacked": every file has the same columns (January, February, ...), so
      result is one dataframe with all their rows and a source_file column.
    - "linked_sheets": no reliable connection was found - each file's data is kept
      intact rather than forcing a bad join.
    result is a dataframe, or {sheet name: dataframe} if it needs more than one sheet.
    join_on holds the columns the user asked for, which skips the detection.
    """
    labels = short_labels(filenames)
    report = {
        "files_gathered": filenames,
        "row_counts_per_file": {name: len(df) for name, df in zip(filenames, dataframes)},
    }
    join_on = [join_on] if isinstance(join_on, str) else list(join_on)

    candidates = []
    columns = _requested_for_all(dataframes, filenames, join_on)
    if columns and len(dataframes) > 2:
        repeating = [distinct_share(combined_key(df, c)) < MOSTLY_UNIQUE for df, c in zip(dataframes, columns)]
        if repeating.count(True) > 1:
            columns = None  # orders of January and of February: they have to be stacked first
    if columns:
        return "joined", _gather_on_shared_columns(dataframes, filenames, labels, columns, report), report

    if same_layout(dataframes) and not join_on:
        best, _candidates = _best(dataframes, filenames)
        if not _belong_side_by_side(dataframes, best):
            result, source_column = _stack(dataframes, labels)
            report["mode"] = "stacked"
            report["reason"] = (
                "Every file has the same columns, so their rows were put together in one table. "
                f"The '{source_column}' column says which file each row came from."
            )
            report.update(_ids_in_several(dataframes))
            report["final_row_count"] = len(result)
            return "stacked", result, report
    elif len(dataframes) > 2 and not same_layout(dataframes):
        dataframes, filenames, labels, stacked = _stack_parts(dataframes, filenames, labels)
        if stacked:
            report["stacked_first"] = stacked

    columns = _requested_for_all(dataframes, filenames, join_on)
    if not join_on:
        best, candidates = _best(dataframes, filenames)
        columns = best["columns"] if best else None
    if columns:
        return "joined", _gather_on_shared_columns(dataframes, filenames, labels, columns, report), report

    if len(dataframes) > 2:
        plan = plan_joins([typed_view(df) for df in dataframes], filenames, join_on)
        if plan[1]:
            return "joined", _gather_step_by_step(dataframes, filenames, labels, plan, report), report

    report["mode"] = "linked_sheets"
    report["reason"] = "No column with strong matching values was found across all files, so they were kept as separate sheets instead of forcing an incorrect join."
    if candidates:
        report["columns_considered"] = [
            {
                "columns": {name: _joined_names(c) for name, c in zip(filenames, candidate["columns"])},
                "why_not": candidate["why_not"],
            }
            for candidate in candidates[:3]
        ]
    return "linked_sheets", dict(zip(labels, dataframes)), report
