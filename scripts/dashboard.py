import base64
import html
import json
import os
import re
from datetime import date

from clean import CommandLine, json_safe, open_table, resolve_input_path, results_folder, run_command
from comparer import cell_text
from model import Model, identifying_columns, read_link, restrict, suggest_links
from visuals import (
    MAX_PACKED_ROWS,
    PARTS_OF,
    dimension_label,
    main_date,
    pack,
    page_date,
    parse_visual,
    prepare,
    pretty,
    read_visuals,
    suggest_chart,
    suggest_dashboard,
    tidy_facts,
    visual_facts,
)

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


def dashboard_file(path, visuals=(), filters=(), title=None, color=None, logo=None, layout_path=None, locked=False, others=(), links=(), model_path=None, only=(), choices_path=None):
    """Writes <name>_dashboard_results/dashboard.html. The visuals are the given ones, or
    those written in layout_path, or (with neither) a sensible choice for this data. others are more
    files that are linked with it. The app names them, and what they are called, in model_path. With
    only, the page holds nothing but the rows that meet these conditions."""
    df, _duplicate_column_names, notes = open_table(path)
    if len(df) == 0:
        return {
            "file": path, "warning": "This file has columns but zero data rows - there is nothing to show yet.", **notes,
        }

    table, dates = prepare(df)
    layout = read_layout(layout_path) if layout_path else {"visuals": [], "filters": [], "with": [], "links": []}
    given = _read_model(model_path) if model_path else None
    paths = [path, *([t["file"] for t in given["tables"]] if given else others or [_next_to(p, layout_path) for p in layout["with"]])]
    model = connect_files(paths, table, dates, given or {"links": links or layout["links"]})
    own_dates, reader, known_dates = dates, model or table, model.dates if model else dates
    texts, wanted_filters = list(visuals), list(filters) or layout["filters"]
    source = "command"
    if not texts and layout["visuals"]:
        texts, source = layout["visuals"], layout_path
    elif not texts:
        source = "automatic"
        texts, suggested = suggest_dashboard(*(model.wide_table(0)[:2] if model else (table, dates)))
        wanted_filters = wanted_filters or suggested

    parsed, pages, problems = read_visuals(texts, reader, known_dates)
    left_out = [{"visual": text, "why": why} for text, why in problems]
    if problems and source != layout_path:
        raise ValueError(problems[0][1])
    if not parsed:
        raise ValueError(f"None of the visuals in {layout_path} fit this file. {left_out[0]['why']}")

    columns = model.real if model else {str(c).lower(): c for c in table.columns}
    filter_columns = []
    for name in wanted_filters:
        column = columns.get(name.lower())
        if column is None and source != layout_path:
            raise ValueError(f"There is no column called '{name}'. The columns are: {', '.join(map(str, reader.columns))}.")
        if column is not None and column not in known_dates:
            filter_columns.append(column)
    if model:
        table, dates, parsed = model.gather(parsed, PARTS_OF, locked, MAX_PACKED_ROWS)
        filter_columns = [c for c in filter_columns if c in table.columns]
    if choices_path:
        _write_choices(choices_path, table, dates)
    if only:
        table, dates = restrict(table, dates, only, strict=True)
        if not len(table):
            return {"file": path, "warning": "No row is left with this condition, so there is nothing to show."}

    stem = os.path.splitext(source_name(path).replace("::", "_"))[0]
    title = title or layout.get("title") or pretty(stem)[:1].upper() + pretty(stem)[1:]
    data = {
        "title": title, "source": source_name(path), "built": date.today().isoformat(), "rowCount": table.rows_of_main() if hasattr(table, "belongs") else len(table),
        "color": read_color(color or layout["color"]) if color or layout.get("color") else None,
        "logo": read_logo(logo or layout["logo"]) if logo or layout.get("logo") else None,
        "locked": locked, "pages": pages, **({"with": [p.replace(os.sep, "/") for p in paths[1:]], "links": [link_text(model, link) for link in model.links]} if model and not given and not locked else {}), **pack(table, dates, parsed, list(dict.fromkeys(filter_columns)), only_shown=locked),
    }
    folder = results_folder(path, "dashboard")
    output_path = os.path.join(folder, "dashboard.html")
    with open(output_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(build_page(data))

    report = {
        "file": path, "row_count": len(df), "title": title, "output_folder": folder, "dashboard_file": output_path,
        "visuals_source": source, "filters": [str(c) for c in filter_columns],
        "visuals": [tidy_facts(visual_facts(v, table, dates, page_date(parsed, dates))) for v in parsed],
        "columns_in_the_page": [entry["name"] for entry in [*data["dims"], *data["amounts"]]],
    }
    report["columns_in_the_page"] = list(dict.fromkeys(report["columns_in_the_page"]))
    if pages:
        report["pages"] = pages
    if left_out:
        report["visuals_left_out"] = left_out
    if model:
        report.update(_about_tables(model, paths))
    if own_dates:
        report["date_column"] = dimension_label({"column": main_date(own_dates)})
        undated = int(own_dates[main_date(own_dates)].isna().sum())
        if undated:
            report["rows_without_a_date"] = undated
    return {**report, **notes}


def chart_page(df, text=None, color=None):
    """A page with a single chart of a table that isn't a file, such as the answer to a question. Returns
    (the page, the chart as a line). Without a line, one that suits the table is chosen."""
    if len(df) == 0:
        raise ValueError("There is nothing to draw, because the answer has no rows.")
    table, dates = prepare(df)
    line = text or suggest_chart(table, dates)
    visual = parse_visual(line, table, dates)
    data = {
        "title": "Chart", "source": "", "built": date.today().isoformat(), "rowCount": len(df), "color": read_color(color) if color else None, "logo": None,
        "locked": False, "bare": True, "pages": [], **pack(table, dates, [{**visual, "size": "full"}], [])}
    return build_page(data), line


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
        "[--layout <file>] [--with <another file>] [--link <a.column = b.column>] [--only <condition>] [--locked]",
    )
    parser.add_argument("--with", action="append", default=[], dest="others")
    parser.add_argument("--link", action="append", default=[], dest="links")
    parser.add_argument("--model")
    parser.add_argument("--only", action="append", default=[])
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
        path, args.show, args.filter, args.title, args.color, args.logo, layout_path, args.locked, args.others, args.links, args.model, args.only, args.choices
    )
    if not args.files:
        report["used_last_gathered_file"] = path
    return report


if __name__ == "__main__":
    run_command(main)
