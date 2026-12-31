import os
import re

import pandas as pd
from calculate import select_rows, tidy
from chance import (
    averages,
    by_rank,
    corrected,
    expected,
    rows_needed,
    several_averages,
    share_range,
    shares,
    t_reach,
    table_chance,
    verdict,
)
from clean import CommandLine, open_table, resolve_input_path, results_folder, run_command, write_workbook
from comparer import cell_text
from validator import take_column
from visuals import BLANK, prepare, sort_columns

# Whether groups really differ, or only by chance. A North that sold 3% more than the South says nothing if
# single orders are anywhere between 5 and 500.

MOST_GROUPS, FEWEST_ROWS = 12, 3


def difference_file(path, what=None, between=None, only=(), value=None):
    df, _duplicate_column_names, notes = open_table(path)
    if len(df) == 0:
        return {"file": path, "warning": "This file has columns but zero data rows - there is nothing to compare yet.", **notes}
    table, dates = prepare(df)
    chosen, conditions = select_rows(only, table, dates)
    table, kinds = table[chosen], sort_columns(table, dates)
    group = _column(between, table) if between else next((c for c in [*kinds["categories"], *kinds["names"]] if table[c].nunique() > 1), None)
    if group is None:
        raise ValueError("There is no column with groups to compare, such as a region. Name one with --between.")
    if group in dates:
        raise ValueError(f"'{group}' holds dates. To compare two times, use the command compare.")
    column = _column(what, table) if what else next((c for c in kinds["amounts"] if c != group), None)
    if column is None:
        raise ValueError("There is no column with numbers to compare. Name one with --what.")
    if column == group:
        raise ValueError(f"'{group}' can't be compared between its own groups.")
    report = {"file": path, "row_count": len(df), "rows_used": len(table), **({"conditions": conditions} if conditions else {}), "what": str(column), "between": str(group)}
    labels = table[group].map(lambda v: cell_text(v) or str(v), na_action="ignore").astype(object).where(table[group].notna(), BLANK)
    is_number = pd.api.types.is_numeric_dtype(table[column]) and not pd.api.types.is_bool_dtype(table[column])
    if is_number and value is None and set(table[column].dropna().unique()) - {0, 1}:
        found = _averages(table[column], labels)
    else:
        found = _shares(table[column], labels, value, column)
    folder = results_folder(path, "difference")
    saved = os.path.join(folder, "difference.xlsx")
    write_workbook(saved, {"groups": pd.DataFrame(found["groups"]), **({"pairs": pd.DataFrame(found["pairs"])} if found["pairs"] else {})})
    return {**report, **found, "output_folder": folder, "difference_file": saved, **notes}


def _column(text, table):
    found = take_column(text.strip(), table.columns)
    if found is None or found[1]:
        average = re.match(r"(?:average|mean|share)\s+(?:of\s+)?(.+)", text, re.IGNORECASE)
        found = take_column(average[1].strip(), table.columns) if average else found
    if found is None or found[1]:
        raise ValueError(f"There is no column called '{text}'. The columns are: {', '.join(map(str, table.columns))}.")
    return found[0]


def _groups(labels, known):
    """The biggest groups, and what has to be left out because it is too small to say anything."""
    counts = labels[known].value_counts()
    big = [name for name, n in counts.items() if n >= FEWEST_ROWS and name != BLANK][:MOST_GROUPS]
    left = {"groups_too_small": [str(n) for n, c in counts.items() if c < FEWEST_ROWS and n != BLANK][:20]} if (counts[counts.index != BLANK] < FEWEST_ROWS).any() else {}
    more = int((counts[counts.index != BLANK] >= FEWEST_ROWS).sum()) - len(big)
    blank = int((labels == BLANK).sum())
    if len(big) < 2:
        raise ValueError(f"It takes at least two groups with {FEWEST_ROWS} rows each. There {'is only one' if big else 'is none'}.")
    return sorted(big), {**left, **({"groups_not_compared": more} if more > 0 else {}), **({"rows_without_a_group": blank} if blank else {})}


def _averages(values, labels):
    known = values.notna()
    names, notes = _groups(labels, known)
    parts = {n: values[known & (labels == n)].astype(float).to_numpy() for n in names}
    groups = []
    for name, part in parts.items():
        reach = t_reach(len(part) - 1) * part.std(ddof=1) / len(part) ** 0.5
        groups.append({"group": name, "rows": len(part), "average": tidy(part.mean()), "low": tidy(part.mean() - reach), "high": tidy(part.mean() + reach), "middle": tidy(float(pd.Series(part).median()))})
    pairs = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            first, second = (a, b) if parts[a].mean() >= parts[b].mean() else (b, a)
            test = averages(parts[first], parts[second])
            pairs.append({"higher": first, "lower": second, "difference": tidy(test["difference"]), "low": tidy(test["low"]), "high": tidy(test["high"]), "percent": round(test["difference"] / abs(parts[second].mean()) * 100, 1) if parts[second].mean() else None, "chance": test["chance"], "by_rank": by_rank(parts[first], parts[second]), "spread": float(((parts[first].var(ddof=1) + parts[second].var(ddof=1)) / 2) ** 0.5)})
    overall = several_averages(list(parts.values())) if len(names) > 2 else pairs[0]["chance"]
    return _finish("averages", groups, pairs, overall, notes)


def _shares(values, labels, value, column):
    """For yes and no, or for one value of a column: how big its share is in each group."""
    texts = values.map(lambda v: cell_text(v) or str(v), na_action="ignore")
    known, choices = texts.notna(), texts.value_counts()
    if value is not None:
        wanted = next((c for c in choices.index if c.lower() == str(value).strip().lower()), None)
        if wanted is None:
            raise ValueError(f"There is no '{value}' in '{column}'. It has: {', '.join(map(str, choices.index[:12]))}.")
    elif len(choices) == 2:
        yes = next((c for c in choices.index if str(c).lower() in ("yes", "true", "1", "ja", "won", "returned", "paid", "open")), None)
        wanted = yes if yes is not None else choices.index[-1]  # the rarer one is what most questions are about
    elif 2 < len(choices) <= 12:
        return _tables(texts, labels, known)
    else:
        raise ValueError(f"'{column}' has {len(choices)} different values. Say which one the share is about, such as --value {choices.index[0] if len(choices) else 'yes'}.")
    names, notes = _groups(labels, known)
    counts = {n: (int((texts[known & (labels == n)] == wanted).sum()), int((known & (labels == n)).sum())) for n in names}
    groups = []
    for name, (yes, n) in counts.items():
        low, high = share_range(yes, n)
        groups.append({"group": name, "rows": n, "with_it": yes, "share": round(yes / n, 6), "low": round(low, 6), "high": round(high, 6)})
    pairs = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            first, second = (a, b) if counts[a][0] / counts[a][1] >= counts[b][0] / counts[b][1] else (b, a)
            test = shares(*counts[first], *counts[second])
            p = sum(counts[n][0] for n in (a, b)) / sum(counts[n][1] for n in (a, b))
            pairs.append({"higher": first, "lower": second, "difference": round(test["difference"], 6), "low": round(test["low"], 6), "high": round(test["high"], 6), "percent": None, "chance": test["chance"], "spread": (p * (1 - p)) ** 0.5})
    table = [[yes, n - yes] for yes, n in counts.values()]
    overall = table_chance(table) if len(names) > 2 else pairs[0]["chance"]
    return {**_finish("shares", groups, pairs, overall, notes), "value": str(wanted)}


def _tables(texts, labels, known):
    """A column with a few values, such as a status: whether they are spread differently in the groups."""
    names, notes = _groups(labels, known)
    rows = known & labels.isin(names)
    counts = pd.crosstab(labels[rows], texts[rows])
    chance = table_chance(counts.to_numpy())
    parts = counts.div(counts.sum(axis=1), axis=0)
    groups = [{"group": n, "rows": int(counts.loc[n].sum()), **{str(c): round(float(parts.loc[n, c]), 6) for c in counts.columns}} for n in names]
    if (expected(counts.to_numpy()) < 5).mean() > 0.2:
        notes["too_few_rows"] = True
    return {"compares": "mix", "values": [str(c) for c in counts.columns], "groups": groups, "pairs": [], "overall": {"chance": _short(chance), "says": verdict(chance)}, **notes}


def _finish(kind, groups, pairs, overall, notes):
    fair = corrected([p["chance"] for p in pairs])
    for pair, chance in zip(pairs, fair):
        spread = pair.pop("spread")
        pair.update(chance=_short(chance), says=verdict(chance))
        needed = rows_needed(pair["difference"], spread)
        if pair["says"] in ("open", "chance") and needed and needed < 1_000_000:
            pair["rows_needed_in_each"] = needed
        rank = pair.pop("by_rank", None)
        if rank is not None and (verdict(rank) in ("real", "probably")) != (pair["says"] in ("real", "probably")):
            pair["by_rank_says"] = verdict(rank)
    pairs.sort(key=lambda p: (p["chance"], -abs(p["difference"])))
    return {"compares": kind, "groups": sorted(groups, key=lambda g: -g.get("average", g.get("share", 0))), "pairs": pairs, "overall": {"chance": _short(overall), "says": verdict(overall)}, **notes}


def _short(chance):
    return float(f"{chance:.2g}")


def main(argv):
    parser = CommandLine("difference.py", "<path-to-file> [--what <column>] [--between <column>] [--value <one of its values>] [--only <condition>]")
    parser.add_argument("--what")
    parser.add_argument("--between")
    parser.add_argument("--value")
    parser.add_argument("--only", action="append", default=[])
    args = parser.parse_args(argv)
    path = resolve_input_path(args.files, os.getcwd(), script_name="difference.py")
    report = difference_file(path, args.what, args.between, args.only, args.value)
    if not args.files:
        report["used_last_gathered_file"] = path
    return report


if __name__ == "__main__":
    run_command(main)
