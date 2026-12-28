import base64
import html
import json
import os
import re
from datetime import date

from clean import CommandLine, json_safe, open_table, resolve_input_path, results_folder, run_command
from visuals import (
    dimension_label,
    main_date,
    pack,
    page_date,
    prepare,
    pretty,
    read_visuals,
    suggest_dashboard,
    tidy_facts,
    visual_facts,
)

LAYOUT_FILE = "pandex-dashboard.txt"
PAGE_FOLDER = os.path.dirname(os.path.abspath(__file__))
SETTINGS = ("title", "color", "logo", "filter", "filters")
LOGO_TYPES = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".gif": "gif", ".webp": "webp", ".svg": "svg+xml"}
MAX_LOGO_BYTES = 500_000


def read_layout(path):
    """A dashboard written down, one visual per line, with settings such as "title: Sales".
    Blank lines and lines starting with # are ignored."""
    layout = {"visuals": [], "filters": []}
    with open(path, encoding="utf-8-sig") as f:
        lines = [line.strip() for line in f if line.strip() and not line.strip().startswith("#")]
    for line in lines:
        setting, colon, value = line.partition(":")
        setting = setting.strip().lower()
        if not colon or setting not in SETTINGS:
            layout["visuals"].append(line)
        elif setting.startswith("filter"):
            layout["filters"] += [name.strip() for name in value.split(",") if name.strip()]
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
    """What the data is called for people. "cleaned.xlsx" says nothing, the folder it is in does."""
    made = re.fullmatch(r"(.+)_(cleaned|gathered|prepared)_results", os.path.basename(os.path.dirname(path)))
    return made[1] if made else os.path.basename(path)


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


def dashboard_file(path, visuals=(), filters=(), title=None, color=None, logo=None, layout_path=None, locked=False):
    """Writes <name>_dashboard_results/dashboard.html. The visuals are the given ones, or
    those written in layout_path, or (with neither) a sensible choice for this data."""
    df, _duplicate_column_names, notes = open_table(path)
    if len(df) == 0:
        return {
            "file": path, "warning": "This file has columns but zero data rows - there is nothing to show yet.", **notes,
        }

    table, dates = prepare(df)
    layout = read_layout(layout_path) if layout_path else {"visuals": [], "filters": []}
    texts, wanted_filters = list(visuals), list(filters) or layout["filters"]
    source = "command"
    if not texts and layout["visuals"]:
        texts, source = layout["visuals"], layout_path
    elif not texts:
        source = "automatic"
        texts, suggested = suggest_dashboard(table, dates)
        wanted_filters = wanted_filters or suggested

    parsed, pages, problems = read_visuals(texts, table, dates)
    left_out = [{"visual": text, "why": why} for text, why in problems]
    if problems and source != layout_path:
        raise ValueError(problems[0][1])
    if not parsed:
        raise ValueError(f"None of the visuals in {layout_path} fit this file. {left_out[0]['why']}")

    columns = {str(c).lower(): c for c in table.columns}
    filter_columns = []
    for name in wanted_filters:
        column = columns.get(name.lower())
        if column is None and source != layout_path:
            raise ValueError(f"There is no column called '{name}'. The columns are: {', '.join(map(str, table.columns))}.")
        if column is not None and column not in dates:
            filter_columns.append(column)

    stem = os.path.splitext(source_name(path).replace("::", "_"))[0]
    title = title or layout.get("title") or pretty(stem)[:1].upper() + pretty(stem)[1:]
    data = {
        "title": title, "source": source_name(path), "built": date.today().isoformat(), "rowCount": len(df),
        "color": read_color(color or layout["color"]) if color or layout.get("color") else None,
        "logo": read_logo(logo or layout["logo"]) if logo or layout.get("logo") else None,
        "locked": locked, "pages": pages, **pack(table, dates, parsed, list(dict.fromkeys(filter_columns)), only_shown=locked),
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
    if dates:
        report["date_column"] = dimension_label({"column": main_date(dates)})
        undated = int(dates[main_date(dates)].isna().sum())
        if undated:
            report["rows_without_a_date"] = undated
    return {**report, **notes}


def main(argv):
    parser = CommandLine(
        "dashboard.py",
        "<path-to-file> [--show <visual>] [--filter <column>] [--title <text>] [--color <#code>] [--logo <picture>] "
        "[--layout <file>] [--locked]",
    )
    parser.add_argument("--show", action="append", default=[])
    parser.add_argument("--filter", action="append", default=[])
    parser.add_argument("--title")
    parser.add_argument("--color")
    parser.add_argument("--logo")
    parser.add_argument("--layout")
    parser.add_argument("--locked", action="store_true")
    args = parser.parse_args(argv)

    path = resolve_input_path(args.files, os.getcwd(), script_name="dashboard.py")
    layout_path = args.layout or (LAYOUT_FILE if os.path.exists(LAYOUT_FILE) else None)
    report = dashboard_file(
        path, args.show, args.filter, args.title, args.color, args.logo, layout_path, args.locked
    )
    if not args.files:
        report["used_last_gathered_file"] = path
    return report


if __name__ == "__main__":
    run_command(main)
