import itertools
import math
import os

import numpy as np
import pandas as pd
from calculate import select_rows, tidy
from chance import f_chance, verdict
from clean import CommandLine, open_table, resolve_input_path, results_folder, run_command, write_workbook
from comparer import cell_text
from difference import _column
from visuals import BLANK, is_id_column, prepare, pretty, sort_columns

# What makes a number go up or down. Each column gets the part of the differences that it explains, together with
# all the others, and what is left says honestly how much nobody knows.

MOST_FACTORS, MOST_VALUES, FEWEST, MOST_ROWS = 8, 12, 30, 200_000
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


class Factor:
    """A column that may have an influence, as numbers to calculate with: one column of 0 and 1 for each value
    of a category, or the number itself, bent once so that a middle can be the best."""

    def __init__(self, name, column, kind, values, parts):
        self.name, self.column, self.kind, self.values, self.parts = name, column, kind, values, parts


def influences_file(path, what=None, only=(), value=None, left_out=()):
    df, _duplicate_column_names, notes = open_table(path)
    if len(df) == 0:
        return {"file": path, "warning": "This file has columns but zero data rows - there is nothing to look at yet.", **notes}
    table, dates = prepare(df)
    chosen, conditions = select_rows(only, table, dates)
    table, dates = table[chosen], {c: d[chosen] for c, d in dates.items()}
    kinds = sort_columns(table, dates)
    column = _column(what, table) if what else next(iter(kinds["amounts"]), None)
    if column is None:
        raise ValueError("There is no column with numbers in this file. Name what you want to understand with --what.")
    target, words = _target(table[column], value, column)
    known = target.notna()
    if known.sum() < FEWEST:
        raise ValueError(f"It takes at least {FEWEST} rows with a value in '{column}' to see what has an influence. There are {int(known.sum())}.")
    table, dates, target = table[known], {c: d[known] for c, d in dates.items()}, target[known].astype(float)
    if len(table) > MOST_ROWS:  # every so-manyth row says the same and is quicker
        step = math.ceil(len(table) / MOST_ROWS)
        table, dates, target = table.iloc[::step], {c: d.iloc[::step] for c, d in dates.items()}, target.iloc[::step]
        notes["looked_at_every_nth_row"] = step
    if target.nunique() < 2:
        raise ValueError(f"'{column}' is the same in every row, so nothing has an influence on it.")
    without = {_column(name, table) for name in left_out}
    factors, skipped = _factors(table, dates, column, kinds, without)
    y, factors, twins = target.to_numpy(), *_without_twins(factors, target.to_numpy(), column)
    skipped += twins
    if not factors:
        raise ValueError(f"There is no other column that could have an influence on '{column}'.")

    alone = {f.name: _explained([f], y) for f in factors}
    factors = sorted(factors, key=lambda f: -alone[f.name])
    skipped += [{"column": f.name, "why": "it says less than the others"} for f in factors[MOST_FACTORS:]]
    factors = factors[:MOST_FACTORS]
    whole, parts = _explained(factors, y), _fair_parts(factors, y)
    listed = []
    for f in factors:
        rest = [o for o in factors if o is not f]
        more = _explained(factors, y) - (_explained(rest, y) if rest else 0.0)
        width, freedom = f.parts.shape[1], len(y) - 1 - sum(o.parts.shape[1] for o in factors)
        chance = f_chance(max(more, 0) / width / ((1 - whole) / freedom), width, freedom) if freedom > 0 and whole < 1 else 1.0
        listed.append({"column": f.name, "kind": f.kind, "percent": round(parts[f.name] * 100, 1), "alone_percent": round(alone[f.name] * 100, 1), "chance": float(f"{chance:.2g}"), "says": verdict(chance), **_effects(f, factors, table, y)})
    listed.sort(key=lambda entry: -entry["percent"])
    report = {
        "file": path, "row_count": len(df), "rows_used": len(y), **({"conditions": conditions} if conditions else {}), "what": str(column), **words, "average": tidy(y.mean()), "explained_percent": round(whole * 100, 1), "tried_out_percent": round(max(0.0, _tried_out(factors, y)) * 100, 1),
        "influences": listed, **({"columns_left_out": skipped} if skipped else {}), "segments": _segments(factors, y),
    }
    folder = results_folder(path, "influences")
    saved = os.path.join(folder, "influences.xlsx")
    write_workbook(saved, {
        "influences": pd.DataFrame([{k: e[k] for k in ("column", "percent", "alone_percent", "chance")} for e in listed]),
        "values": pd.DataFrame([{"column": e["column"], **v} for e in listed for v in e.get("values", [])] or [{"column": "", "value": ""}])})
    return {**report, "output_folder": folder, "influences_file": saved, **notes}


def _target(values, value, column):
    """The number to understand. A yes or no becomes the share of yes."""
    if pd.api.types.is_numeric_dtype(values) and not pd.api.types.is_bool_dtype(values) and value is None:
        return values, {"is": "share", "value": "1"} if set(values.dropna().unique()) <= {0, 1} else {"is": "average"}
    texts = values.map(lambda v: cell_text(v) or str(v), na_action="ignore")
    choices = texts.value_counts()
    wanted = next((c for c in choices.index if value is not None and c.lower() == str(value).strip().lower()), None)
    if value is not None and wanted is None:
        raise ValueError(f"There is no '{value}' in '{column}'. It has: {', '.join(map(str, choices.index[:12]))}.")
    if wanted is None and len(choices) != 2:
        raise ValueError(f"'{column}' doesn't hold numbers. Say which of its values you want to understand, such as --value {choices.index[0] if len(choices) else 'yes'}.")
    wanted = wanted or next((c for c in choices.index if str(c).lower() in ("yes", "true", "1", "ja", "won", "returned", "paid", "open")), choices.index[-1])
    return (texts == wanted).astype(float).where(texts.notna()), {"is": "share", "value": str(wanted)}


def _factors(table, dates, target, kinds, without):
    found, skipped = [], []
    for column in table.columns:
        name = str(column)
        if column == target or column in without:
            continue
        values = table[column]
        if column in dates:
            days = dates[column]
            if days.notna().mean() < 0.5 or days.nunique() < 3:
                continue
            if days.dt.month.nunique() > 1 and (days.max() - days.min()).days > 300:
                found.append(_category(f"{pretty(name)}: month", column, days.dt.month.map(lambda m: MONTHS[int(m) - 1], na_action="ignore"), MONTHS))
            if days.dt.day_of_week.nunique() > 2:
                found.append(_category(f"{pretty(name)}: weekday", column, days.dt.day_of_week.map(lambda d: WEEKDAYS[int(d)], na_action="ignore"), WEEKDAYS))
            if (days.max() - days.min()).days > 60:
                found.append(_number(f"{pretty(name)}: over time", column, (days - days.min()).dt.days / 30.4375, "per month"))
        elif column in kinds["amounts"]:
            found.append(_number(name, column, values, None))
        elif is_id_column(column) and values.nunique() > MOST_VALUES or values.nunique() > max(50, len(values) / 5):
            skipped.append({"column": name, "why": "almost every row has its own value"})
        elif values.nunique() > 1:
            texts = values.map(lambda v: cell_text(v) or str(v), na_action="ignore")
            found.append(_category(name, column, texts, None))
    return [f for f in found if f is not None and f.parts.shape[1]], skipped


def _category(name, column, texts, order):
    texts = texts.astype(object).where(texts.notna(), BLANK)
    counts = texts.value_counts()
    keep = [v for v in (counts.index if order is None else [o for o in [*order, BLANK] if o in counts.index]) if counts[v] >= max(5, len(texts) * 0.005)][:MOST_VALUES if order is None else 40]
    if len(keep) < 1 or len(counts) < 2:
        return None
    texts = texts.where(texts.isin(keep), "Other")
    values = [*keep, *(["Other"] if (texts == "Other").any() else [])]
    if len(values) < 2:
        return None
    parts = np.column_stack([(texts == v).to_numpy(float) for v in values[1:]])
    return Factor(name, column, "category", (values, texts.to_numpy()), parts - parts.mean(axis=0))


def _number(name, column, values, per):
    values = values.astype(float)
    if values.nunique() < 3:
        return None
    filled = values.fillna(values.median())
    spread = filled.std(ddof=0)
    if not spread:
        return None
    plain = ((filled - filled.mean()) / spread).to_numpy()
    bent = plain**2
    return Factor(name, column, "number", (filled.to_numpy(), per), np.column_stack([plain, bent - bent.mean()]))


def _fit(factors, y):
    x = np.column_stack([np.ones(len(y)), *(f.parts for f in factors)])
    return x, np.linalg.lstsq(x, y, rcond=None)[0]


def _explained(factors, y):
    """The part of all differences that goes with these columns, less what any column explains by chance."""
    x, weights = _fit(factors, y)
    left, all_ = ((y - x @ weights) ** 2).sum(), ((y - y.mean()) ** 2).sum()
    freedom = len(y) - x.shape[1]
    return max(0.0, 1 - left / all_ * (len(y) - 1) / freedom) if freedom > 0 else 0.0


def _fair_parts(factors, y):
    """Two columns that say the same share what they explain. Each gets what it adds on average, over all orders
    in which the columns could be looked at (Shapley)."""
    names, known = [f.name for f in factors], {(): 0.0}
    for size in range(1, len(factors) + 1):
        for some in itertools.combinations(range(len(factors)), size):
            known[some] = _explained([factors[i] for i in some], y)
    n, parts = len(factors), {}
    for i, name in enumerate(names):
        total = 0.0
        for some in known:
            if i not in some:
                weight = math.factorial(len(some)) * math.factorial(n - len(some) - 1) / math.factorial(n)
                total += weight * (known[tuple(sorted((*some, i)))] - known[some])
        parts[name] = max(0.0, total)
    return parts


def _tried_out(factors, y, folds=5):
    """How much of the differences it explains in rows that it hasn't seen."""
    x, at, guessed = np.column_stack([np.ones(len(y)), *(f.parts for f in factors)]), np.arange(len(y)) % folds, np.empty(len(y))
    for fold in range(folds):
        seen = at != fold
        guessed[~seen] = x[~seen] @ np.linalg.lstsq(x[seen], y[seen], rcond=None)[0]
    return 1 - ((y - guessed) ** 2).sum() / ((y - y.mean()) ** 2).sum()


def _without_twins(factors, y, target):
    """A cost that is always 60% of the amount explains it perfectly and says nothing."""
    good, twins = [], []
    for f in factors:
        if f.kind == "number" and _explained([f], y) > 0.98:
            twins.append({"column": f.name, "why": f"it is nearly the same as {target}"})
        else:
            good.append(f)
    return good, twins


def _effects(factor, factors, table, y):
    """What each value does to the number, on its own and with everything else equal."""
    x, weights = _fit(factors, y)
    start = 1 + sum(f.parts.shape[1] for f in itertools.takewhile(lambda f: f is not factor, factors))
    own = weights[start:start + factor.parts.shape[1]]
    if factor.kind == "category":
        values, texts = factor.values
        steps = dict(zip(values, [0.0, *own]))
        middle = sum(steps[v] * (texts == v).mean() for v in values)
        listed = [{"value": v, "rows": int((texts == v).sum()), "average": tidy(y[texts == v].mean()), "effect": tidy(steps[v] - middle)} for v in values]
        return {"values": sorted(listed, key=lambda e: -e["effect"])}
    numbers, per = factor.values
    mean, spread = numbers.mean(), numbers.std()

    def at(v):
        z = (v - mean) / spread
        return float(own[0] * z + own[1] * z * z)

    low, middle, high = (float(np.quantile(numbers, q)) for q in (0.1, 0.5, 0.9))
    best = -own[0] / (2 * own[1]) * spread + mean if own[1] else None
    bends = best is not None and low < best < high and min(abs(at(best) - at(low)), abs(at(best) - at(high))) > 0.15 * abs(at(high) - at(low) or 1)
    return {"from": tidy(low), "to": tidy(high), "effect": tidy(at(high) - at(low)), **({"per": per} if per else {}), "direction": ("best in the middle" if own[1] < 0 else "worst in the middle") if bends else "up" if at(high) > at(low) else "down", **({"turns_at": tidy(best)} if bends else {})}


def _segments(factors, y, deepest=3):
    """Groups of rows in which the number is especially high or low, such as chairs in the North."""
    smallest, found = max(20, round(len(y) * 0.03)), []

    def splits(rows):
        best = None
        for f in factors:
            if f.kind == "category":
                values, texts = f.values
                tests = [({"column": f.name, "is": v}, texts == v) for v in values if v != "Other"]
            else:
                numbers, _per = f.values
                tests = [({"column": f.name, "above": tidy(cut)}, numbers > cut) for cut in dict.fromkeys(np.quantile(numbers[rows], q) for q in (0.2, 0.4, 0.6, 0.8))]
            for words, test in tests:
                yes, no = rows & test, rows & ~test
                a, b = int(yes.sum()), int(no.sum())
                if a >= smallest and b >= smallest:
                    gain = a * b / (a + b) * (y[yes].mean() - y[no].mean()) ** 2
                    if best is None or gain > best[0] * (1 + 1e-12):
                        best = (gain, words, yes, no)
        return best

    whole = ((y - y.mean()) ** 2).sum()

    def grow(rows, path):
        best = splits(rows) if len(path) < deepest else None
        if best is None or best[0] < whole * 0.01:
            if path:
                found.append({"conditions": path, "rows": int(rows.sum()), "average": tidy(y[rows].mean())})
            return
        _gain, words, yes, no = best
        other = {**words, "not": True}
        factor = next(f for f in factors if f.name == words["column"])
        if factor.kind == "category" and len(factor.values[0]) == 2:  # "not male" is female
            other = {"column": words["column"], "is": next(v for v in factor.values[0] if v != words["is"])}
        grow(yes, [*path, words])
        grow(no, [*path, other])

    grow(np.ones(len(y), bool), [])
    return sorted(found, key=lambda s: -s["average"])


def main(argv):
    parser = CommandLine("influences.py", "<path-to-file> [--what <column>] [--value <one of its values>] [--without <column>] [--only <condition>]")
    parser.add_argument("--what")
    parser.add_argument("--value")
    parser.add_argument("--without", action="append", default=[])
    parser.add_argument("--only", action="append", default=[])
    args = parser.parse_args(argv)
    path = resolve_input_path(args.files, os.getcwd(), script_name="influences.py")
    report = influences_file(path, args.what, args.only, args.value, args.without)
    if not args.files:
        report["used_last_gathered_file"] = path
    return report


if __name__ == "__main__":
    run_command(main)
