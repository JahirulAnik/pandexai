import json
import os

import numpy as np
import pandas as pd
from calculate import select_rows, tidy
from clean import CommandLine, open_table, resolve_input_path, results_folder, run_command, write_workbook
from comparer import cell_text
from dashboard import connect_files
from difference import _column
from gatherer import name_words
from visuals import ENTITY_WORDS, is_id_column, leading_amounts, main_date, prepare, usual_measure

# Who comes back, who the best customers are, who has become silent, and which few products and customers bring
# most of the sales. The groups follow plain rules, which the report names, instead of points that nobody can check.

CUSTOMER_WORDS = ("customer", "client", "kunde", "kunden", "member", "user", "account", "buyer", "patient", "guest", "subscriber", "email", "company")
ORDER_WORDS = ("order", "invoice", "receipt", "transaction", "purchase", "booking", "bestellung", "rechnung", "ticket")
PRODUCT_WORDS = ("product", "item", "article", "sku", "produkt", "artikel", "service", "dish", "book", "course", "category")
MOST_LISTED, MOST_COHORTS, MOST_LATER = 25, 18, 12
GROUPS = ("best", "best but silent", "regular", "regular but silent", "new", "occasional", "once")


def customers_file(path, customer=None, date=None, amount=None, product=None, only=(), model=None):
    df, _duplicate_column_names, notes = open_table(path)
    if len(df) == 0:
        return {"file": path, "warning": "This file has columns but zero data rows - there is nothing to look at yet.", **notes}
    table, dates = prepare(df)
    chosen, conditions = select_rows(only, table, dates)
    who = _column(customer, table) if customer else _named_like(table, CUSTOMER_WORDS, dates)
    if who is None:
        raise ValueError(f"There is no column with customers in this file. Name it with --customer. The columns are: {', '.join(map(str, table.columns))}.")
    if not dates:
        raise ValueError("There is no date column in this file, so nobody can tell who came back.")
    when = _column(date, table) if date else main_date(dates)
    if when not in dates:
        raise ValueError(f"'{when}' doesn't hold dates. The date columns are: {', '.join(map(str, dates))}.")
    amounts = [c for c in leading_amounts(table, dates) if c != who and usual_measure(c) == "total"]
    worth = _column(amount, table) if amount else next(iter(amounts), None)
    if worth is not None and not pd.api.types.is_numeric_dtype(table[worth]):
        raise ValueError(f"'{worth}' doesn't hold numbers.")
    order = _named_like(table, ORDER_WORDS, dates, exclude=(who, worth), ids=True)
    what = _column(product, table) if product else _named_like(table, PRODUCT_WORDS, dates, exclude=(who, worth, order))
    names = _names(path, table, dates, who, what, model)

    known = chosen & table[who].notna() & dates[when].notna()
    if not known.any():
        raise ValueError("No row has both a customer and a date.")
    rows = pd.DataFrame({"customer": table[who][known], "day": dates[when][known], "sales": table[worth][known].astype(float).fillna(0.0) if worth is not None else 1.0})
    rows["order"] = table[order][known] if order is not None and table[order][known].notna().all() else rows["day"]
    today = dates[when][chosen].max()
    people = _people(rows)
    gap = _usual_gap(rows)
    people, limit = _sorted_into_groups(people, today, gap)
    report = {
        "file": path, "row_count": len(df), "rows_used": int(known.sum()), **({"conditions": conditions} if conditions else {}), "customer_column": str(who), "date_column": str(when), **({"amount_column": str(worth)} if worth is not None else {}), **({"order_column": str(order)} if order is not None else {}),
        "until": str(today.date()), "customers": len(people), "purchases": int(people["purchases"].sum()), "sales": tidy(people["sales"].sum()),
        "came_back": {"customers": int((people["purchases"] > 1).sum()), "percent": round((people["purchases"] > 1).mean() * 100, 1), "percent_of_sales": _share(people[people["purchases"] > 1]["sales"].sum(), people["sales"].sum()), "usual_days_between": gap},
        "groups": _about_groups(people, limit), "silent_after_days": limit, "best_customers": _listed(people, names.get(who), people["group"] != "", "sales"), "silent_best": _listed(people, names.get(who), people["group"] == "best but silent", "sales"),
        "customers_80": _eighty(people["sales"]),
    }
    left = int((chosen & ~known).sum())
    if left:
        report["rows_without_customer_or_date"] = left
    unit, cohorts, sheet = _cohorts(rows, today)
    if cohorts:
        report["cohorts"] = {"unit": unit, "rows": cohorts, "later": _later(cohorts)}
    sheets = {"customers": _sheet_of(people, names.get(who), who), "groups": pd.DataFrame(report["groups"]), **({"came back": sheet} if cohorts else {})}
    if what is not None:
        sales = table[worth][chosen].astype(float).fillna(0.0) if worth is not None else pd.Series(1.0, index=table.index[chosen])
        products = sales.groupby(table[what][chosen]).sum().sort_values(ascending=False, kind="stable")
        report["product_column"], report["products_80"] = str(what), _eighty(products)
        listed = _classes(products)
        labels = names.get(what)
        listed.insert(0, str(what), [_called(v, labels) for v in products.index])
        report["products"] = [{"product": r[0], "sales": tidy(r[1]), "percent": round(r[2] * 100, 1), "percent_so_far": round(r[3] * 100, 1), "class": r[4]} for r in listed.head(MOST_LISTED).itertuples(index=False)]
        if len(listed) > MOST_LISTED:
            report["products_not_listed"] = len(listed) - MOST_LISTED
        sheets["products"] = listed
    folder = results_folder(path, "customers")
    saved = os.path.join(folder, "customers.xlsx")
    write_workbook(saved, sheets)
    return {**report, "output_folder": folder, "customers_file": saved, **notes}


def _named_like(table, words, dates, exclude=(), ids=False):
    """The column whose name says that it is about customers, orders or products."""
    found = []
    for column in table.columns:
        own = name_words(column)
        hits = [words.index(w) for w in own if w in words]
        if hits and column not in dates and column not in exclude and table[column].nunique() > 1 and (not ids or is_id_column(column) or own[-1] in (*words, "number", "no", "nr", "id")):
            found.append((not is_id_column(column) and pd.api.types.is_float_dtype(table[column]), min(hits), not is_id_column(column), column))
    return min(found, key=lambda f: f[:3])[3] if found else None


def _names(path, table, dates, who, what, model):
    """What people call a customer that the file only knows by a number, from the tables that are linked with it."""
    if not model:
        return {}
    linked, found = connect_files([path, *(t["file"] for t in model["tables"])], table, dates, model), {}
    wide = linked.wide_table(0)[0]
    for column in filter(None, (who, what)):
        for t, other in enumerate(linked.tables):
            for own in other.columns if t else ():
                name = linked.field_of[t, own]
                if name in wide and name != column and set(name_words(own)) & {"name", "title", "company", *ENTITY_WORDS} and not is_id_column(own) and wide.groupby(table[column].to_numpy())[name].nunique().max() <= 1 and wide[name].nunique() > 1:
                    found.setdefault(column, dict(zip(table[column], wide[name])))
    return found


def _called(value, names):
    text = cell_text(value) or str(value)
    name = names.get(value) if names else None
    return text if name is None or pd.isna(name) else str(name)


def _people(rows):
    by = rows.groupby("customer")
    people = pd.DataFrame({"first": by["day"].min(), "last": by["day"].max(), "purchases": rows.drop_duplicates(["customer", "order"]).groupby("customer").size(), "sales": by["sales"].sum()})
    return people.sort_values("sales", ascending=False, kind="stable")


def _usual_gap(rows):
    """How many days usually lie between two purchases of the same customer. None if nobody came back."""
    days = rows.drop_duplicates(["customer", "day"]).sort_values(["customer", "day"])
    gaps = days.groupby("customer")["day"].diff().dt.days.dropna()
    return int(round(gaps.median())) if len(gaps) >= 5 else None


def _sorted_into_groups(people, today, gap):
    people = people.assign(silent=(today - people["last"]).dt.days, average=people["sales"] / people["purchases"])
    # Whoever hasn't come for much longer than usual may be gone.
    limit = max(14, round(3 * gap)) if gap else 180
    running = people["sales"].cumsum().shift(fill_value=0.0)
    is_best = (np.arange(len(people)) < max(1, round(len(people) * 0.2))) & (people["sales"] > 0)
    silent, several = people["silent"] > limit, people["purchases"] >= 3
    group = np.select([is_best & ~silent & (people["purchases"] > 1), is_best & silent, several & ~silent, several & silent, (people["purchases"] == 1) & ((today - people["first"]).dt.days <= limit), people["purchases"] == 2], ["best", "best but silent", "regular", "regular but silent", "new", "occasional"], "once")
    total = people["sales"].sum()
    for name, values, ascending in (("recency", people["silent"], False), ("frequency", people["purchases"], True), ("value", people["sales"], True)):
        people[name] = np.ceil(values.rank(pct=True, ascending=ascending, method="average") * 5).clip(1, 5).astype(int)
    return people.assign(group=group, share=people["sales"] / total if total else 0.0, so_far=(running + people["sales"]) / total if total else 0.0), limit


def _about_groups(people, limit):
    found, all_sales = [], people["sales"].sum()
    for name in GROUPS:
        some = people[people["group"] == name]
        if len(some):
            found.append({"group": name, "customers": len(some), "percent": round(len(some) / len(people) * 100, 1), "sales": tidy(some["sales"].sum()), "percent_of_sales": _share(some["sales"].sum(), all_sales), "average_purchases": round(some["purchases"].mean(), 1), "average_days_silent": int(round(some["silent"].mean()))})
    return found


def _share(part, whole):
    return round(part / whole * 100, 1) if whole else None


def _listed(people, names, which, by):
    some = people[which].head(MOST_LISTED)
    return [{"customer": _called(k, names), **({"id": cell_text(k) or str(k)} if names and _called(k, names) != (cell_text(k) or str(k)) else {}), "sales": tidy(r["sales"]), "percent": round(r["share"] * 100, 1), "purchases": int(r["purchases"]), "last": str(r["last"].date()), "days_silent": int(r["silent"]), "group": r["group"]} for k, r in some.iterrows()]


def _classes(values):
    """A for the first 80% of the sales, B for the next 15%, and C for the rest."""
    whole = values.sum()
    so_far = values.cumsum() / whole if whole else values * 0.0
    before = so_far.shift(fill_value=0.0)
    return pd.DataFrame({"sales": values.to_numpy(), "share": (values / whole if whole else values * 0.0).to_numpy(), "share so far": so_far.to_numpy(), "class": np.where(before < 0.8, "A", np.where(before < 0.95, "B", "C"))})


def _eighty(values):
    """How few of them bring 80% of the sales."""
    classes = _classes(values.sort_values(ascending=False, kind="stable"))
    few = int((classes["class"] == "A").sum())
    return {"few": few, "all": len(classes), "percent": round(few / len(classes) * 100, 1), "classes": {k: int((classes["class"] == k).sum()) for k in "ABC"}} if values.sum() > 0 else None


def _cohorts(rows, today):
    """For everybody who bought for the first time in the same month: how many bought again one, two, three
    months later. Periods that haven't been over yet are left empty."""
    first = rows.groupby("customer")["day"].transform("min")
    months = (today.to_period("M") - first.min().to_period("M")).n + 1
    unit, freq = ("month", "M") if 2 <= months <= 24 else ("quarter", "Q") if months > 24 else ("week", "W")
    if unit == "quarter" and months > 72:
        unit, freq = "year", "Y"
    start, now = first.dt.to_period(freq), rows["day"].dt.to_period(freq)
    if start.nunique() < 2:
        return unit, [], None
    later = pd.Series([(a - b).n for a, b in zip(now, start)], index=rows.index)
    counts = rows.assign(start=start, later=later).groupby(["start", "later"])["customer"].nunique().unstack(fill_value=0)
    sizes, last = counts[0], today.to_period(freq)
    complete = last if (last.end_time.normalize() - today).days <= max(2, (last.end_time - last.start_time).days * 0.1) else last - 1
    shown, sheet = [], []
    for period in counts.index:
        line = [None if period + step > complete else round(int(counts.loc[period].get(step, 0)) / int(sizes[period]) * 100, 1) for step in range(1, counts.columns.max() + 1)]
        shown.append({"first": str(period), "customers": int(sizes[period]), "percent_later": line[:MOST_LATER]})
        sheet.append({"first purchase": str(period), "customers": int(sizes[period]), **{f"{step} {unit}{'s' if step > 1 else ''} later": v for step, v in enumerate(line, start=1)}})
    return unit, shown[-MOST_COHORTS:], pd.DataFrame(sheet)


def _later(cohorts):
    """All of them together: the share that bought again after one, two, three periods."""
    found = []
    for step in range(MOST_LATER):
        known = [(c["customers"], c["percent_later"][step]) for c in cohorts if step < len(c["percent_later"]) and c["percent_later"][step] is not None]
        if known:
            found.append(round(sum(n * p for n, p in known) / sum(n for n, _p in known), 1))
    return found


def _sheet_of(people, names, who):
    sheet = people.reset_index(names="id")
    columns = {str(who): sheet["id"], **({"name": [_called(k, names) for k in sheet["id"]]} if names else {})}
    return pd.DataFrame({**columns, "group": sheet["group"], "sales": sheet["sales"], "share of sales": sheet["share"].round(6), "purchases": sheet["purchases"], "average purchase": sheet["average"].round(2), "first purchase": sheet["first"], "last purchase": sheet["last"], "days since": sheet["silent"], "class": np.where(sheet["so_far"] - sheet["share"] < 0.8, "A", np.where(sheet["so_far"] - sheet["share"] < 0.95, "B", "C")), "recency 1-5": sheet["recency"], "frequency 1-5": sheet["frequency"], "value 1-5": sheet["value"]})


def main(argv):
    parser = CommandLine("customers.py", "<path-to-file> [--customer <column>] [--date <column>] [--amount <column>] [--product <column>] [--only <condition>]")
    for option in ("customer", "date", "amount", "product", "model"):
        parser.add_argument(f"--{option}")
    parser.add_argument("--only", action="append", default=[])
    args = parser.parse_args(argv)
    path = resolve_input_path(args.files, os.getcwd(), script_name="customers.py")
    model = None
    if args.model:
        with open(args.model, encoding="utf-8") as f:
            model = json.load(f)
    report = customers_file(path, args.customer, args.date, args.amount, args.product, args.only, model)
    if not args.files:
        report["used_last_gathered_file"] = path
    return report


if __name__ == "__main__":
    run_command(main)
