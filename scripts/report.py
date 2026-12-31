import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date

import pandas as pd
from clean import CommandLine, resolve_input_path, results_folder, run_command, write_workbook
from dashboard import LAYOUT_FILE, Plan, build_page, read_logo, source_name
from extras import need
from reporter import Report, write_document, write_slides
from visuals import pack

# A dashboard as a finished file: slides for PowerPoint, a document for Word, a PDF, or its numbers for Excel.

KINDS = {"pptx": "PowerPoint", "docx": "Word", "pdf": "PDF", "xlsx": "Excel"}
PATIENCE = 90
BROWSERS = {
    "nt": [r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe", r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe", r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
           r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe", r"%LocalAppData%\Google\Chrome\Application\chrome.exe", r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe"],
    "darwin": [f"/Applications/{name}.app/Contents/MacOS/{name}" for name in ("Google Chrome", "Microsoft Edge", "Chromium", "Brave Browser")],
    "other": ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "microsoft-edge-stable", "brave-browser"],
}
# A4 on its side, and as wide as the window in which the page draws its charts.
PAPER = "@page { size: A4 landscape; margin: 11mm 12mm 12mm; }"
PAPER_WIDTH = 1032


def find_browser():
    """Every Windows has Edge, and most computers have a browser that can print into a file."""
    if os.environ.get("PANDEXAI_BROWSER"):
        return os.environ["PANDEXAI_BROWSER"]
    listed = BROWSERS["nt"] if os.name == "nt" else BROWSERS["darwin"] if sys.platform == "darwin" else BROWSERS["other"]
    return next((path for path in (os.path.expandvars(p) if os.sep in p or "/" in p else shutil.which(p) for p in listed) if path and os.path.exists(path)), None)


def print_page(page, target):
    """Lets a browser without a window print a page into a PDF."""
    browser = find_browser()
    if browser is None:
        raise ValueError("A PDF is printed by Edge or Chrome, and this computer has neither. PowerPoint and Word work without them.")
    with tempfile.TemporaryDirectory(prefix="pandexai-", ignore_cleanup_errors=True) as folder:
        source, printed = os.path.join(folder, "page.html"), os.path.join(folder, "page.pdf")
        with open(source, "w", encoding="utf-8") as f:
            f.write(page.replace("</style>", f"{PAPER}\n</style>", 1))
        settings = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
        line = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--hide-scrollbars", "--force-color-profile=srgb", "--force-device-scale-factor=1", f"--user-data-dir={os.path.join(folder, 'profile')}",
                f"--window-size={PAPER_WIDTH},1400", "--no-pdf-header-footer", "--virtual-time-budget=3000", f"--print-to-pdf={printed}", "file:///" + source.replace(os.sep, "/").lstrip("/")]
        try:
            subprocess.run(line, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=PATIENCE, **settings)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ValueError("The browser didn't print the page. Try it again, or take PowerPoint or Word.") from e
        if not os.path.exists(printed) or not os.path.getsize(printed):
            raise ValueError("The browser didn't print the page. Try it again, or take PowerPoint or Word.")
        shutil.copyfile(printed, target)


def write_pdf(plan, path, target):
    data = {
        "title": plan.title, "source": source_name(path), "built": date.today().isoformat(), "rowCount": plan.table.rows_of_main() if hasattr(plan.table, "belongs") else len(plan.table),
        "color": plan.color, "logo": read_logo(plan.logo) if plan.logo else None, "locked": True, "everything": True, "pages": plan.pages, **pack(plan.table, plan.dates, plan.parsed, [], only_shown=True)}
    print_page(build_page(data).replace("<html lang=\"en\">", '<html lang="en" data-theme="light">', 1), target)


def write_numbers(report, target):
    """What each chart shows, on a sheet of its own."""
    sheets, taken = {}, set()
    cards = [p for page in report.pages for p in report.cards(page)]
    if cards:
        sheets["Key figures"] = pd.DataFrame([{"What": c["title"], "Value": c["view"]["value"], "Unit": c["view"].get("unit") or "", "In words": c["says"]} for c in cards])
        taken.add("key figures")
    for part in (p for page in report.pages for p in report.others(page)):
        table = _numbers_of(part["view"])
        if table is None:
            continue
        name = re.sub(r"[\[\]:*?/\\']", " ", part["title"]).strip()[:31] or "Chart"
        number = 2
        while name.lower() in taken:
            end = f" ({number})"
            name, number = name[:31 - len(end)] + end if not name.endswith(")") else re.sub(r" \(\d+\)$", "", name)[:31 - len(end)] + end, number + 1
        taken.add(name.lower())
        sheets[name] = table
    if not sheets:
        raise ValueError("There are no numbers in this dashboard.")
    write_workbook(target, sheets)


def _numbers_of(view):
    kind = view["kind"]
    if kind == "grid":
        heads = [h or "Group" for h in view["head"]]
        heads = [h if heads.index(h) == i else f"{h} ({i})" for i, h in enumerate(heads)]
        return pd.DataFrame([*view["rows"], *([view["total"]] if view.get("total") else [])], columns=heads)
    if kind == "scatter":
        return pd.DataFrame(view["points"], columns=[view["by"], *view["heads"]])
    if kind == "spread":
        return pd.DataFrame(view["bins"], columns=["From", "To", "Rows"])
    if kind in ("time", "groups"):
        names = {view.get("by") or view.get("period"): view["names"]}
        return pd.DataFrame({**names, **{(s["name"] if s["name"] not in names else f"{s['name']} (value)"): s["values"] for s in view["series"]}})
    return None


def file_name(title):
    return re.sub(r"\s+", " ", re.sub(r'[\x00-\x1f<>:"/\\|?*]', " ", html.unescape(title))).strip(" .")[:80] or "Report"


def report_file(path, kinds, visuals=(), filters=(), title=None, color=None, logo=None, layout_path=None, others=(), links=(), model_path=None, only=()):
    """Writes <name>_report_results/<title>.pptx and so on."""
    for kind, package in (("pptx", "pptx"), ("docx", "docx"), ("docx", "pptx")):
        if kind in kinds:
            need(package)
    plan = Plan(path, visuals, filters, title, color, logo, layout_path, others, links, model_path)
    if len(plan.df) == 0:
        return {"file": path, "warning": "This file has columns but zero data rows - there is nothing to report yet.", **plan.notes}
    plan.gather(True)
    if only and not plan.restrict(only):
        return {"file": path, "warning": "No row is left with this condition, so there is nothing to report."}
    report, folder = Report(plan, source_name(path)), results_folder(path, "report")
    made = {}
    for kind in dict.fromkeys(kinds):
        target = os.path.join(folder, f"{file_name(plan.title)}.{kind}")
        {"pptx": lambda t: write_slides(report, t), "docx": lambda t: write_document(report, t), "pdf": lambda t: write_pdf(plan, path, t), "xlsx": lambda t: write_numbers(report, t)}[kind](target)
        made[kind] = target
    parts = [p for page in report.pages for p in page["parts"]]
    return {
        "file": path, "row_count": len(plan.df), "title": plan.title, "output_folder": folder, "report_files": [{"kind": KINDS[k], "report_file": t} for k, t in made.items()], "key_figures": report.lines(),
        "shows": [{"title": p["title"], "says": p["says"]} for p in parts if p["view"]["kind"] not in ("card", "text")], **({"visuals_left_out": plan.left_out} if plan.left_out else {}), **plan.notes}


def main(argv):
    parser = CommandLine("report.py", "<path-to-file> --as <pptx|docx|pdf|xlsx> [--show <visual>] [--title <text>] [--color <#code>] [--logo <picture>] [--layout <file>] [--with <another file>] [--link <a.column = b.column>] [--only <condition>]")
    parser.add_argument("--as", action="append", default=[], dest="kinds", choices=list(KINDS))
    for option, name in (("with", "others"), ("link", "links"), ("only", "only"), ("show", "show")):
        parser.add_argument(f"--{option}", action="append", default=[], dest=name)
    for option in ("title", "color", "logo", "layout", "model"):
        parser.add_argument(f"--{option}")
    args = parser.parse_args(argv)
    path = resolve_input_path(args.files, os.getcwd(), script_name="report.py")
    layout_path = args.layout or (LAYOUT_FILE if os.path.exists(LAYOUT_FILE) else None)
    report = report_file(path, args.kinds or ["pptx"], args.show, (), args.title, args.color, args.logo, layout_path, args.others, args.links, args.model, args.only)
    if not args.files:
        report["used_last_gathered_file"] = path
    return report


if __name__ == "__main__":
    run_command(main)
