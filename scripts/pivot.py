import json
import os
import re

import pandas as pd
from calculate import tidy
from clean import CommandLine, open_table, resolve_input_path, results_folder, run_command
from comparer import cell_text
from dashboard import connect_files, small_page
from loaders import source_row_numbers
from model import restrict
from pivoter import Pivot, pivot_facts
from visuals import (
    MAX_PACKED_ROWS,
    PARTS_OF,
    _tables_of,
    is_id_column,
    measure_label,
    measure_text,
    own_figures,
    parse_visual,
    prepare,
    pretty,
    sort_columns,
    suggest_pivot,
    tidy_facts,
)

# Pivot tables, as in Excel: what stands below each other, what next to each other, and which numbers.

MOST_LINES = 1_000_000
SHOWN_BEHIND = 200


def read_tables(path, others=(), links=(), given=None):
    """A file and the ones that are linked with it: (its rows as they are, table, dates, model or None, notes)."""
    df, _duplicate_column_names, notes = open_table(path)
    if len(df) == 0:
        raise ValueError("This file has columns but no rows yet.")
    table, dates = prepare(df)
    paths = [path, *([t["file"] for t in given["tables"]] if given else others)]
    return df, table, dates, connect_files(paths, table, dates, given or {"links": list(links)}), notes


def gathered(table, dates, model, visual, only=(), only_used=True):
    """The rows a pivot table needs, without the ones that a condition leaves out."""
    if model:
        table, dates, [visual] = model.gather([visual], PARTS_OF, only_used, MAX_PACKED_ROWS)
    for some in ([c for c in only if isinstance(c, str)], [c for c in only if not isinstance(c, str)]):
        if some and isinstance(some[0], str):
            table, dates = restrict(table, dates, some)
        elif some:
            keep = pd.concat([meets(table, dates, c) for c in some], axis=1).all(axis=1)
            table, dates = (table.kept(keep) if hasattr(table, "belongs") else _kept(table, keep)), {c: d[keep] for c, d in dates.items()}
    return table, dates, visual


def _kept(table, keep):
    attrs, table = table.attrs, table[keep]
    table.attrs.update(attrs)
    return table


def meets(table, dates, condition):
    """Whether each row belongs to a group of a pivot table: {"column", "values"}, {"column", "from", "to"} in
    days since 1970, or {"column", "part", "is"} for something like every January."""
    column = next((c for c in table.columns if str(c) == condition["column"]), None)
    if column is None:
        raise ValueError(f"There is no column '{condition['column']}' here.")
    if "values" in condition and column not in dates:
        labels = table[column].map(lambda v: cell_text(v) or str(v), na_action="ignore")
        return labels.isin([v for v in condition["values"] if v is not None]) | (labels.isna() & (None in condition["values"]))
    days = dates[column]
    if "values" in condition:
        return days.isna()
    if "from" in condition:
        first, last = (pd.Timestamp("1970-01-01") + pd.Timedelta(days=condition[k]) for k in ("from", "to"))
        return days.between(first, last)
    part = {"weekday": days.dt.day_of_week, "month": days.dt.month - 1, "quarter": days.dt.quarter - 1, "day": days.dt.day}[condition["part"]]
    return part == condition["is"]


# ---------------------------------------------------------------- for the page in the app


def open_pivot(path, line=None, filters=(), given=None, color=None):
    """The page that adds up while columns are dragged around, what it shows as a wish that can be changed, and
    the columns there are."""
    _df, table, dates, model, _notes = read_tables(path, given=given)
    reader, known = model or table, model.dates if model else dates
    text = line or suggest_pivot(*(model.wide_table(0)[:2] if model else (table, dates)))
    visual = parse_visual(text, reader, known)
    fields = _fields(model.wide_table(0)[0] if model else table, reader, known, model)
    names = {f["name"] for f in fields}
    table, dates, visual = gathered(table, dates, model, visual, only_used=False)
    wanted = [c for c in table.columns if str(c) in set(filters)]
    page = small_page(table, dates, [{**visual, "size": "full"}], color, wanted, pivot=True)
    return {"page": page, "line": text, "wish": {**wish_of(visual, model, table), "filters": [str(c) for c in wanted if str(c) in names]}, "fields": fields, "figures": [{"name": m["figure"], "unit": m.get("unit")} for m in own_figures(table)]}


def _fields(table, reader, dates, model):
    kinds = {}
    for t, own in enumerate(model.tables if model else [table]):
        sorts = sort_columns(own, model.table_dates[t] if model else dates)
        for column in own.columns:
            name = model.field_of[t, column] if model else column
            kind = "date" if name in dates else "ID" if is_id_column(column) else "number" if column in sorts["amounts"] else "text"
            is_number = pd.api.types.is_numeric_dtype(own[column]) and not pd.api.types.is_bool_dtype(own[column]) and name not in dates and not is_id_column(column)
            if name not in kinds:
                of = model.names[model.owner[name][0]] if model else None
                kinds[name] = {"name": str(name), "label": _label(name, model), "kind": kind, "is_number": bool(is_number), "values": int(own[column].nunique()), **({"of": of} if of else {})}
    return list(kinds.values())


def _label(name, model):
    text = pretty(model.owner[name][1] if model else name)
    return text[:1].upper() + text[1:]


def wish_of(visual, model=None, table=None):
    """What a pivot table shows, with the names of the columns, the way the page in the app changes it."""
    split = len(visual["by"]) - visual["across"]

    def value(measure, number):
        if measure.get("figure"):
            return {"figure": measure["figure"]}
        if measure["kind"] in PARTS_OF or measure["kind"] == "number":
            return {"formula": measure_text(measure, rows=lambda t: f'number of rows in "{model.names[t]}"' if model else "number of rows"), "own": number}
        if measure["kind"] == "rows":
            return {"kind": "rows", **({"table": model.names[measure.get("table", 0)]} if model else {})}
        return {"kind": measure["kind"], "name": str(measure["column"])}

    def dimension(d):
        return {"name": str(d["column"]), **({"unit": d["unit"]} if "unit" in d else {})}

    return {"rows": [dimension(d) for d in visual["by"][:split]], "columns": [dimension(d) for d in visual["by"][split:]], "values": [value(m, i) for i, m in enumerate(visual["measures"])], "part": visual["part"], "order": visual["order"], "top": visual["top"]}


def rows_behind(path, measure, conditions, given=None, save=None):
    """The rows that a number of a pivot table was calculated from, as they stand in their file."""
    df, table, dates, model, _notes = read_tables(path, given=given)
    source = path
    if model:
        visual = parse_visual(measure, model, model.dates)
        t = (_tables_of(visual["measures"][0]) or [0])[0]
        stack_date = gathered(table, dates, model, visual)[0]
        table, dates = model.wide_table(t)[:2]
        merged = getattr(stack_date, "date", None)
        if merged is not None and str(merged) not in map(str, table.columns):  # the date of all tables together
            own = model.main_date_of(t)
            if own is not None:
                table, dates = table.assign(**{str(merged): dates[own]}), {**dates, str(merged): dates[own]}
        if t:
            source = given["tables"][t - 1]["file"]
            df = open_table(source)[0]
    keep = pd.Series(True, index=table.index)
    for condition in conditions:
        if any(str(c) == condition["column"] for c in table.columns):
            keep &= meets(table, dates, condition)
    found = df[keep.to_numpy()]
    numbers = [n for n, kept in zip(source_row_numbers(source, len(df)), keep) if kept]
    result = {"file": source, "row_count": len(found), "columns": [str(c) for c in found.columns][:60]}
    if save:
        from calculate import _save

        saved = found.copy()
        saved.insert(0, "row", numbers) if "row" not in saved.columns else None
        return {**result, **_save(path, save, saved)}
    shown = found[found.columns[:60]].head(SHOWN_BEHIND)
    return {**result, "rows": [[tidy(v) if isinstance(v, float) else v for v in row] for row in shown.astype(object).to_numpy().tolist()], "row_numbers": numbers[:SHOWN_BEHIND]}


# ---------------------------------------------------------------- as an Excel file


def write_pivot(path, pivot, title):
    """The table the way it looks in the app: groups can be folded, shares are shares, and the totals are bold."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    if len(pivot.rows) > MOST_LINES:
        raise ValueError(f"This pivot table has {len(pivot.rows):,} lines, more than an Excel sheet can hold. Choose something with fewer values.")
    book = Workbook()
    sheet, across = book.active, pivot.visual["across"]
    sheet.title = "pivot"
    names = [measure_label(m) for m in pivot.measures]
    names = [n[:1].upper() + n[1:] for n in names]
    columns = [*pivot.columns, {"level": 0, "path": ()}] if across else [{"level": 0, "path": ()}]
    several, bold, line = len(names) > 1 or not across, Font(bold=True), Side(style="thin", color="B9C9C5")
    heads = across + several

    def put(row, column, value, **look):
        cell = sheet.cell(row, column, value)
        if isinstance(value, str) and value.startswith("="):
            cell.data_type = "s"
        for name, setting in look.items():
            setattr(cell, name, setting)
        return cell

    for level in range(1, across + 1):
        start, before = None, None
        for i, column in enumerate(columns):
            at = 2 + i * len(names)
            inside = column["path"][:level] if column["level"] >= level else None
            if inside is not None and inside == before:
                continue
            _merge(sheet, level, start, at - 1)
            start, before = (at, inside) if inside is not None else (None, None)
            if inside is not None:
                put(level, at, pivot.label(pivot.split + level - 1, inside[-1]), font=bold)
            elif column["level"] == level - 1:
                put(level, at, "Total" if column["level"] else "All", font=bold)
        _merge(sheet, level, start, 1 + len(columns) * len(names))
    if several:
        for i in range(len(columns)):
            for m, name in enumerate(names):
                put(heads, 2 + i * len(names) + m, name, font=bold, alignment=Alignment(horizontal="right", wrap_text=True, vertical="bottom"))
    corner = ", ".join(pivot.heads()[:pivot.split])
    put(heads, 1, corner[:1].upper() + corner[1:], font=bold)
    formats = [_format(pivot, m) for m in range(len(names))]
    lines = [*pivot.rows, {"level": 0, "path": (), "is_group": True}]
    for r, row in enumerate(lines, start=heads + 1):
        label = pivot.label(row["level"] - 1, row["path"][-1]) if row["path"] else "All"
        strong = Font(bold=True) if row["is_group"] else None
        put(r, 1, label, alignment=Alignment(indent=max(row["level"] - 1, 0) * 2), **({"font": strong} if strong else {}))
        if row["level"] > 1:
            sheet.row_dimensions[r].outlineLevel = min(row["level"] - 1, 7)
        for i, column in enumerate(columns):
            for m in range(len(names)):
                value = pivot.value(row["path"], column["path"], m)
                if value is not None:
                    cell = put(r, 2 + i * len(names) + m, tidy(value) if not pivot.is_share(m) else value)
                    cell.number_format = formats[m]
                    if strong or column["level"] < across:
                        cell.font = bold
    last = heads + len(lines)
    for c in range(1, 2 + len(columns) * len(names)):
        sheet.cell(heads, c).border, sheet.cell(last, c).border = Border(bottom=line), Border(top=line)
        for r in range(1, heads + 1):
            sheet.cell(r, c).fill = PatternFill("solid", fgColor="E3F4EA")
        sheet.column_dimensions[get_column_letter(c)].width = 14 if c > 1 else min(46, 4 + max([len(corner), *(2 * r["level"] + len(pivot.label(r["level"] - 1, r["path"][-1])) for r in pivot.rows[:2000])], default=20))
    sheet.sheet_properties.outlinePr.summaryBelow = False
    sheet.freeze_panes = sheet.cell(heads + 1, 2)
    _write_data(book.create_sheet("data"), pivot, names, bold)
    book.properties.title = title
    book.save(path)


def _merge(sheet, row, first, last):
    if first and last > first:
        sheet.merge_cells(start_row=row, start_column=first, end_row=row, end_column=last)


def _format(pivot, m):
    if pivot.unit(m) == "%":
        return "0.0%"
    values = [v for (_r, _c, number), v in pivot.cells.items() if number == m]
    unit, plain = pivot.unit(m), "#,##0" if all(float(v).is_integer() for v in values) else "#,##0.00"
    return f'{plain} "{unit}"' if unit else plain


def _write_data(sheet, pivot, names, bold):
    """The same as a plain list, one line for each group, for formulas and other programs."""
    heads = pivot.heads()
    for i, head in enumerate(dict.fromkeys([*heads, *names]) if len({*heads, *names}) == len([*heads, *names]) else [*heads, *names], start=1):
        sheet.cell(1, i, head).font = bold
    ends = [r["path"] for r in pivot.rows if not r["is_group"]] or [()], [c["path"] for c in pivot.columns if not c["is_group"]] or [()]
    at = 2
    for row in ends[0]:
        for column in ends[1]:
            values = [pivot.plain(row, column, m) for m in range(len(names))]
            if any(v is not None for v in values) and at <= MOST_LINES:
                for i, code in enumerate([*row, *column]):
                    cell = sheet.cell(at, i + 1, pivot.label(i, code))
                    cell.data_type = "s"
                for i, value in enumerate(values, start=len(heads) + 1):
                    sheet.cell(at, i, tidy(value))
                at += 1
    sheet.freeze_panes = "A2"


def pivot_file(path, line=None, others=(), links=(), only=(), given=None):
    df, table, dates, model, notes = read_tables(path, others, links, given)
    reader, known = model or table, model.dates if model else dates
    text = line or suggest_pivot(*(model.wide_table(0)[:2] if model else (table, dates)))
    visual = parse_visual(text if text.lower().startswith("pivot of") or ": pivot of" in text.lower() else f"pivot of {text}", reader, known)
    table, dates, visual = gathered(table, dates, model, visual, only)
    if not len(table):
        raise ValueError("No row is left with this condition, so there is nothing to add up.")
    pivot, folder = Pivot(table, dates, visual), results_folder(path, "pivot")
    saved = os.path.join(folder, "pivot.xlsx")
    write_pivot(saved, pivot, visual["title"] or text)
    return {"file": path, "row_count": len(df), "rows_used": len(table), "shows": text, **tidy_facts(pivot_facts(table, dates, visual)), "output_folder": folder, "pivot_file": saved, **notes}


def main(argv):
    parser = CommandLine("pivot.py", "<path-to-file> [--rows <column>] [--columns <column>] [--values <measure>] [--share all|row|column] [--order highest|lowest] [--top <n>] [--only <condition>] [--with <another file>] [--link <a.column = b.column>]")
    for option in ("rows", "columns", "values", "only"):
        parser.add_argument(f"--{option}", action="append", default=[])
    parser.add_argument("--with", action="append", default=[], dest="others")
    parser.add_argument("--link", action="append", default=[], dest="links")
    parser.add_argument("--share", choices=["all", "row", "column"])
    parser.add_argument("--order", choices=["highest", "lowest"])
    parser.add_argument("--top", type=int)
    parser.add_argument("--show")
    parser.add_argument("--model")
    parser.add_argument("--picks")
    args = parser.parse_args(argv)
    given = None

    def line_of(values):
        if not (args.rows or args.columns or values):
            return args.show
        line = f"pivot of {', '.join(values) or 'number of rows'}" + (f" by {', '.join(args.rows)}" if args.rows else "") + (f" across {', '.join(args.columns)}" if args.columns else "")
        return line + (f" as share of {args.share}" if args.share else "") + (f" {args.order} first" if args.order else "") + (f" top {args.top}" if args.top else "")
    if args.model:
        with open(args.model, encoding="utf-8") as f:
            given = json.load(f)
    if args.picks:
        with open(args.picks, encoding="utf-8") as f:
            args.only += json.load(f)
    path = resolve_input_path(args.files, os.getcwd(), script_name="pivot.py")
    try:
        report = pivot_file(path, line_of(args.values), args.others, args.links, args.only, given)
    except ValueError:
        # "amount" alone is meant as "total amount", as long as it isn't a key figure of this name.
        totals = [f"total {v}" if re.fullmatch(r'"[^"]+"|[\w.]+', v.strip()) else v for v in args.values]
        try:
            report = pivot_file(path, line_of(totals), args.others, args.links, args.only, given)
        except ValueError:
            report = None
        if report is None or totals == args.values:
            raise
    if not args.files:
        report["used_last_gathered_file"] = path
    return report


if __name__ == "__main__":
    run_command(main)
