import base64
import html
import json
import os
import re
from datetime import date

from clean import CommandLine, json_safe, open_table, resolve_input_path, results_folder, run_command
from comparer import cell_text
from model import Model, identifying_columns, read_link, restrict, suggest_links
from validator import take_column
from views import title_of, view_of
from visuals import (
    AGGREGATE,
    MAX_PACKED_ROWS,
    PARTS_OF,
    _columns_of,
    _measures_of,
    dimension_label,
    evaluate,
    main_date,
    pack,
    page_date,
    parse_visual,
    prepare,
    pretty,
    read_measure,
    read_visuals,
    sort_columns,
    suggest_chart,
    suggest_dashboard,
    tidy_facts,
    visual_facts,
)
from wording import card_line

LAYOUT_FILE = "pandex-dashboard.txt"
PAGE_FOLDER = os.path.dirname(os.path.abspath(__file__))
SETTINGS = ("title", "color", "logo", "filter", "filters", "with", "link")
LOGO_TYPES = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".gif": "gif", ".webp": "webp", ".svg": "svg+xml"}
MAX_LOGO_BYTES = 500_000


def read_layout(path):
    """A dashboard written down, one visual per line, with settings such as "title: Sales".
    Blank lines and lines starting with # are ignored."""
    layout = {"visuals": [], "filters": [], "with": [], "links": []}
    with open(path, encoding="utf-8-sig") as f:
        lines = [line.strip() for line in f if line.strip() and not line.strip().startswith("#")]
    for line in lines:
        setting, colon, value = line.partition(":")
        setting = setting.strip().lower()
        if not colon or setting not in SETTINGS:
            layout["visuals"].append(line)
        elif setting.startswith("filter"):
            layout["filters"] += [name.strip() for name in value.split(",") if name.strip()]
        elif setting == "with":
            layout["with"] += [name.strip() for name in value.split(",") if name.strip()]
        elif setting == "link":
            layout["links"].append(value.strip())
        else:
            layout[setting] = value.strip()
    if "logo" in layout and not os.path.isabs(layout["logo"]):
        layout["logo"] = os.path.join(os.path.dirname(path), layout["logo"])
    return layout


def read_color(color):
    match = re.fullmatch(r"#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})", color.strip())
    if not match:
        raise ValueError(f"'{color}' isn't a color code. Write it like #0a7d5a.")
    code = match[1].lower()
    return "#" + (code if len(code) == 6 else "".join(c * 2 for c in code))


def read_logo(path):
    """The picture as text, so that the page stays a single file."""
    extension = os.path.splitext(path)[1].lower()
    if extension not in LOGO_TYPES:
        raise ValueError(f"'{os.path.basename(path)}' can't be used as a logo. Use a .png, .jpg, .svg, .gif or .webp file.")
    if os.path.getsize(path) > MAX_LOGO_BYTES:
        raise ValueError(f"'{os.path.basename(path)}' is too big for a logo. Use a picture under {MAX_LOGO_BYTES // 1000} KB.")
    with open(path, "rb") as f:
        return f"data:image/{LOGO_TYPES[extension]};base64,{base64.b64encode(f.read()).decode('ascii')}"


def source_name(path):
    """What the data is called for people. "cleaned.xlsx" says nothing, the folder it is in does, or the one
    above it if something was made from a result."""
    folder, name = os.path.split(path)
    while made := re.fullmatch(r"(.+)_(cleaned|gathered|prepared)_results", os.path.basename(folder)):
        folder, name = os.path.dirname(folder), made[1]
    return name


def table_names(paths):
    """What the tables of a dashboard are called: orders for orders.csv, customers for its sheet in a workbook."""
    names = []
    for path in paths:
        stem = path.rpartition("::")[2] if "::" in path else os.path.splitext(source_name(path))[0]
        name, number = stem, 2
        while name.lower() in (n.lower() for n in names):
            name, number = f"{stem}_{number}", number + 1
        names.append(name)
    return names


def connect_tables(main, tables, links, guess=True):
    """The tables of a dashboard and how they are linked. main and each of tables is (name, table, dates),
    links are texts such as "orders.customer_id = customers.id". Without one, a link that suggests itself is used."""
    everything = [main, *tables]
    names = [(name, list(table.columns)) for name, table, _dates in everything]
    found = [link for link in (read_link(given, names) if isinstance(given, str) else _link_of(given, names) for given in links) if link]
    if guess:
        known = {frozenset((a, b)) for a, _ca, b, _cb in found}
        for link in suggest_links([(name, identifying_columns(table, dates)) for name, table, dates in everything]):
            if frozenset((link["table"], link["to"])) not in known:
                found.append((link["table"], link["column"], link["to"], link["to_column"]))
    return Model(everything, found)


def connect_files(paths, table, dates, given):
    """The model for a file that is open already and the ones that go with it, or None if it is alone.
    given is what the app says about them: {"name", "tables": [{"name", "file"}], "links"}."""
    if len(paths) < 2:
        return None
    names = [given["name"], *(t["name"] for t in given["tables"])] if "name" in given else table_names(paths)
    return connect_tables((names[0], table, dates), _open_others(paths[1:], names[1:]), given["links"], guess="name" not in given)


def _link_of(given, names):
    """A link from the app, [table, column, table, column]. None if this version of a table has no such column."""
    places = [i for i, (name, _columns) in enumerate(names) if name in (given[0], given[2])]
    if len(places) != 2:
        return None
    a, b = places if names[places[0]][0] == given[0] else places[::-1]
    columns = [next((c for c in names[t][1] if str(c) == column), None) for t, column in ((a, given[1]), (b, given[3]))]
    return None if None in columns else (a, columns[0], b, columns[1])


def _open_others(paths, names):
    opened = []
    for path, name in zip(paths, names):
        df = open_table(path)[0]
        if len(df) == 0:
            raise ValueError(f"'{path}' has columns but no rows, so it can't be used together with the others.")
        opened.append((name, *prepare(df)))
    return opened


def _about_tables(model, paths):
    """For the report: what is linked, and what finds nothing on the other side."""
    missing = model.wide_table(0)[2]
    return {
        "tables": [{"name": name, "file": path, "rows": len(table), **({"rows_without_a_match": missing[t]} if missing.get(t) else {}),
                    **({} if t in missing or not t else {"not_looked_up": True})} for t, (name, path, table) in enumerate(zip(model.names, paths, model.tables))],
        "links": [link_text(model, link) for link in model.links],
    }


def link_text(model, link):
    def side(i):
        name, column = model.names[link["tables"][i]], str(link["columns"][i])
        return f"{name}.{column}"
    return f"{side(0)} = {side(1)}"


def build_page(data):
    """Puts the data, the style and the script into one file that works without internet."""
    def part(name):
        with open(os.path.join(PAGE_FOLDER, name), encoding="utf-8") as f:
            return f.read()

    # "<" can't appear in the data as such, or a value like "</script>" would end it.
    packed = json.dumps(json_safe(data), ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    parts = {
        "TITLE": html.escape(data["title"]), "STYLE": part("dashboard_page.css"), "DATA": packed,
        "SCRIPT": part("dashboard_page.js"),
    }
    return re.sub(r"\{\{(\w+)\}\}", lambda m: parts[m[1]], part("dashboard_page.html"))


class Plan:
    """What a dashboard shows, before it is drawn: the rows it is about, the charts that were read, and how it
    should look. The visuals are the given ones, or those written in layout_path, or (with neither) a sensible
    choice for this data. A report for PowerPoint or Word begins with the same."""

    def __init__(self, path, visuals=(), filters=(), title=None, color=None, logo=None, layout_path=None, others=(), links=(), model_path=None):
        self.path = path
        self.df, _duplicate_column_names, self.notes = open_table(path)
        if len(self.df) == 0:
            return
        table, dates = prepare(self.df)
        layout = read_layout(layout_path) if layout_path else {"visuals": [], "filters": [], "with": [], "links": []}
        self.given = _read_model(model_path) if model_path else None
        self.paths = [path, *([t["file"] for t in self.given["tables"]] if self.given else others or [_next_to(p, layout_path) for p in layout["with"]])]
        self.model = model = connect_files(self.paths, table, dates, self.given or {"links": links or layout["links"]})
        self.table, self.dates, self.own_dates, self.reader, self.known_dates = table, dates, dates, model or table, model.dates if model else dates
        texts, wanted_filters = list(visuals), list(filters) or layout["filters"]
        self.source = "command"
        if not texts and layout["visuals"]:
            texts, self.source = layout["visuals"], layout_path
        elif not texts:
            self.source = "automatic"
            texts, suggested = suggest_dashboard(*(model.wide_table(0)[:2] if model else (table, dates)))
            wanted_filters = wanted_filters or suggested

        self.parsed, self.pages, problems = read_visuals(texts, self.reader, self.known_dates)
        self.left_out = [{"visual": text, "why": why} for text, why in problems]
        if problems and self.source != layout_path:
            raise ValueError(problems[0][1])
        if not self.parsed:
            raise ValueError(f"None of the visuals in {layout_path} fit this file. {self.left_out[0]['why']}")
        columns = model.real if model else {str(c).lower(): c for c in table.columns}
        self.filter_columns = []
        for name in wanted_filters:
            column = columns.get(name.lower())
            if column is None and self.source != layout_path:
                raise ValueError(f"There is no column called '{name}'. The columns are: {', '.join(map(str, self.reader.columns))}.")
            if column is not None and column not in self.known_dates:
                self.filter_columns.append(column)
        stem = os.path.splitext(source_name(path).replace("::", "_"))[0]
        self.title = title or layout.get("title") or pretty(stem)[:1].upper() + pretty(stem)[1:]
        self.color = read_color(color or layout["color"]) if color or layout.get("color") else None
        self.logo = logo or layout.get("logo")

    def gather(self, only_used):
        """Brings the rows of all tables together that the charts count something in."""
        if self.model:
            self.table, self.dates, self.parsed = self.model.gather(self.parsed, PARTS_OF, only_used, MAX_PACKED_ROWS)
            self.filter_columns = [c for c in self.filter_columns if c in self.table.columns]

    def hide(self, names):
        """Leaves out every chart and filter that uses one of these columns, so nothing of them gets into the
        page. A column of the same name in a linked table is meant too. False if no chart is left."""
        hidden = {str(name).lower().rpartition(".")[2] for name in names}

        def is_hidden(column):
            return str(column).lower().rpartition(".")[2] in hidden

        def uses(visual):
            return any(is_hidden(c) for m in _measures_of(visual) for _kind, c in _columns_of(m)) or any(is_hidden(d["column"]) for d in visual["by"])

        self.parsed = [v for v in self.parsed if not uses(v)]
        self.filter_columns = [c for c in self.filter_columns if not is_hidden(c)]
        if self.pages:  # a page on which nothing is left is no page any more
            used = sorted({v["page"] for v in self.parsed})
            self.pages = [self.pages[p] for p in used]
            self.parsed = [{**v, "page": used.index(v["page"])} for v in self.parsed]
        return any(v["type"] != "text" for v in self.parsed)

    def restrict(self, only):
        """Leaves out the rows that don't meet the conditions. False if none is left."""
        self.table, self.dates = restrict(self.table, self.dates, only, strict=True)
        return bool(len(self.table))


def dashboard_file(path, visuals=(), filters=(), title=None, color=None, logo=None, layout_path=None, locked=False, others=(), links=(), model_path=None, only=(), choices_path=None, hide=()):
    """Writes <name>_dashboard_results/dashboard.html. others are more files that are linked with it. The app
    names them, and what they are called, in model_path. With only, the page holds nothing but the rows that
    meet these conditions, and with hide, no chart that uses one of these columns."""
    plan = Plan(path, visuals, filters, title, color, logo, layout_path, others, links, model_path)
    df, notes = plan.df, plan.notes
    if len(df) == 0:
        return {
            "file": path, "warning": "This file has columns but zero data rows - there is nothing to show yet.", **notes,
        }
    if hide and not plan.hide(hide):
        return {"file": path, "warning": "Every chart uses a column that is hidden, so there is nothing to show."}
    plan.gather(locked)
    if choices_path:
        _write_choices(choices_path, plan.table, plan.dates)
    if only and not plan.restrict(only):
        return {"file": path, "warning": "No row is left with this condition, so there is nothing to show."}
    table, dates, parsed, model, pages, title = plan.table, plan.dates, plan.parsed, plan.model, plan.pages, plan.title

    data = {
        "title": title, "source": source_name(path), "built": date.today().isoformat(), "rowCount": table.rows_of_main() if hasattr(table, "belongs") else len(table),
        "color": plan.color, "logo": read_logo(plan.logo) if plan.logo else None,
        "locked": locked, "pages": pages, **({"with": [p.replace(os.sep, "/") for p in plan.paths[1:]], "links": [link_text(model, link) for link in model.links]} if model and not plan.given and not locked else {}), **pack(table, dates, parsed, list(dict.fromkeys(plan.filter_columns)), only_shown=locked),
    }
    folder = results_folder(path, "dashboard")
    output_path = os.path.join(folder, "dashboard.html")
    with open(output_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(build_page(data))

    report = {
        "file": path, "row_count": len(df), "title": title, "output_folder": folder, "dashboard_file": output_path,
        "visuals_source": plan.source, "filters": [str(c) for c in plan.filter_columns],
        "visuals": [tidy_facts(visual_facts(v, table, dates, page_date(parsed, dates))) for v in parsed],
        "key_figures": [card_line(title_of(v), view_of(v, table, dates)) for v in parsed if v["type"] == "card"],
        "columns_in_the_page": [entry["name"] for entry in [*data["dims"], *data["amounts"]]],
    }
    report["columns_in_the_page"] = list(dict.fromkeys(report["columns_in_the_page"]))
    if pages:
        report["pages"] = pages
    if plan.left_out:
        report["visuals_left_out"] = plan.left_out
    if model:
        report.update(_about_tables(model, plan.paths))
    own_dates = plan.own_dates
    if own_dates:
        report["date_column"] = dimension_label({"column": main_date(own_dates)})
        undated = int(own_dates[main_date(own_dates)].isna().sum())
        if undated:
            report["rows_without_a_date"] = undated
    return {**report, **notes}


def plain_page(table, dates, visuals, filters, title, source, **more):
    """A finished page with a few charts, as a result of another command. Whoever opens it can filter it, but
    not change it."""
    return build_page({
        "title": title, "source": source_name(source), "built": date.today().isoformat(), "rowCount": len(table), "color": None, "logo": None, "locked": True, "pages": [],
        **pack(table, dates, visuals, list(filters), only_shown=True), **more})


def small_page(table, dates, visuals, color=None, filters=(), **more):
    """A page with nothing but its charts, for inside of the app."""
    return build_page({
        "title": "Chart", "source": "", "built": date.today().isoformat(), "rowCount": len(table), "color": read_color(color) if color else None, "logo": None,
        "locked": False, "bare": True, "pages": [], **pack(table, dates, visuals, list(filters)), **more})


def figure_page(path, name, formula, given=None, color=None):
    """A key figure that is being written: its number now, and how it went on. given are the linked tables."""
    df = open_table(path)[0]
    if len(df) == 0:
        raise ValueError("This file has no rows yet.")
    table, dates = prepare(df)
    model = connect_files([path, *(t["file"] for t in given["tables"])] if given else [path], table, dates, given)
    reader, known = model or table, model.dates if model else dates
    if (aggregate := AGGREGATE.fullmatch(name)) and take_column(aggregate[2], [str(c) for c in reader.columns]) == (aggregate[2], ""):
        raise ValueError(f"There is a column called {aggregate[2]}, so '{name}' already means something else. Choose another name.")
    measure, rest = read_measure(formula, reader)
    if rest and not re.fullmatch(r"in\s+\S+", rest, re.IGNORECASE):
        raise ValueError(f"'{rest}' at the end couldn't be understood. A key figure is a single number, such as: total profit / total amount")
    core, kinds = formula[:len(formula) - len(rest)].strip(), sort_columns(table, dates)
    group = next((c for c in [*kinds["categories"], *kinds["names"]] if table[c].nunique() > 1), None)
    lines = [f"{name}: {formula}"] if name else [formula]
    if known:
        lines.append(f"{f'{name} over time: ' if name else ''}{core} by date {rest} full")
    elif group is not None:
        lines.append(f'{core} by "{group}" top 12 {rest} full')
    visuals = [parse_visual(line, reader, known) for line in lines]
    if model:
        table, dates, visuals = model.gather(visuals, PARTS_OF, True, MAX_PACKED_ROWS)
    whole = evaluate(table, dates, visuals[0]["measures"][0], [])
    return {"value": tidy_facts(float(whole.iloc[0])) if len(whole) else None, "unit": visuals[0]["unit"] or measure.get("unit"), "page": small_page(table, dates, visuals, color, locked=True)}


def chart_page(df, text=None, color=None):
    """A page with a single chart of a table that isn't a file, such as the answer to a question. Returns
    (the page, the chart as a line). Without a line, one that suits the table is chosen."""
    if len(df) == 0:
        raise ValueError("There is nothing to draw, because the answer has no rows.")
    table, dates = prepare(df)
    line = text or suggest_chart(table, dates)
    return small_page(table, dates, [{**parse_visual(line, table, dates), "size": "full"}], color), line


def _write_choices(path, table, dates):
    """For the app: the columns by which somebody could be shown only a part of the rows, with their values."""
    found = []
    for column in table.columns:
        values = table[column].dropna()
        if column not in dates and 1 < values.nunique() <= 300:
            found.append({"column": str(column), "values": sorted({cell_text(v) or str(v) for v in values.unique()}, key=lambda v: (v.lower(), v))})
    with open(path, "w", encoding="utf-8") as f:
        json.dump(found, f, ensure_ascii=False)


def _read_model(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _next_to(path, layout_path):
    """A file that a layout names is looked for here, and next to the layout."""
    beside = os.path.join(os.path.dirname(layout_path), path)
    return path if os.path.exists(path.partition("::")[0]) or not os.path.exists(beside.partition("::")[0]) else beside


def main(argv):
    parser = CommandLine(
        "dashboard.py",
        "<path-to-file> [--show <visual>] [--filter <column>] [--title <text>] [--color <#code>] [--logo <picture>] "
        "[--layout <file>] [--with <another file>] [--link <a.column = b.column>] [--only <condition>] [--hide <column>] [--locked]",
    )
    parser.add_argument("--with", action="append", default=[], dest="others")
    parser.add_argument("--link", action="append", default=[], dest="links")
    parser.add_argument("--model")
    parser.add_argument("--only", action="append", default=[])
    parser.add_argument("--hide", action="append", default=[])
    parser.add_argument("--rows")
    parser.add_argument("--choices")
    parser.add_argument("--show", action="append", default=[])
    parser.add_argument("--filter", action="append", default=[])
    parser.add_argument("--title")
    parser.add_argument("--color")
    parser.add_argument("--logo")
    parser.add_argument("--layout")
    parser.add_argument("--locked", action="store_true")
    args = parser.parse_args(argv)

    path = resolve_input_path(args.files, os.getcwd(), script_name="dashboard.py")
    if args.rows:
        args.only = _read_model(args.rows)
    layout_path = args.layout or (LAYOUT_FILE if os.path.exists(LAYOUT_FILE) else None)
    report = dashboard_file(
        path, args.show, args.filter, args.title, args.color, args.logo, layout_path, args.locked, args.others, args.links, args.model, args.only, args.choices, args.hide
    )
    if not args.files:
        report["used_last_gathered_file"] = path
    return report


if __name__ == "__main__":
    run_command(main)
