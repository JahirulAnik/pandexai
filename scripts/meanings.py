"""What the columns mean, written down once for everybody who works with the data: people in the app and on a
dashboard, and the AI that has to choose between "amount" and "amount_2". It stands in a text file next to the data."""
import os
import re

FILE = "pandex-columns.txt"
HEAD = "# What the columns mean, one per line: name: what it is. If it is only so in one file: orders.csv / name: what it is\n"
LONGEST = 400
READ = {}


def known(folder=None):
    """{(file in lower case or None, column in lower case): meaning}, the way the file says it now."""
    path = os.path.join(folder or os.getcwd(), FILE)
    try:
        stat = os.stat(path)
    except OSError:
        return {}
    mark = (stat.st_mtime_ns, stat.st_size)
    if READ.get(path, (None,))[0] != mark:
        with open(path, encoding="utf-8-sig") as f:
            READ[path] = (mark, {(e["file"].lower() if e["file"] else None, e["column"].lower()): e["meaning"] for e in read(f.read())})
    return READ[path][1]


def read(text):
    """[{"file", "column", "meaning"}] from the lines. The name can stand in quotes, if there is a colon in it."""
    found = []
    for line in map(str.strip, text.splitlines()):
        match = None if line.startswith("#") else re.fullmatch(r'(?:([^:"]+?)\s+/\s+)?(?:"([^"]+)"|([^":][^:]*?))\s*:\s*(.+)', line)
        if match:
            found.append({"file": match[1], "column": match[2] or match[3], "meaning": match[4][:LONGEST]})
    return found


def written(entries):
    def line(e):
        name = f'"{e["column"]}"' if re.search(r'[:/#]|^\s|\s$', e["column"]) else e["column"]
        return f"{e['file']} / {name}: {e['meaning']}" if e["file"] else f"{name}: {e['meaning']}"
    return "\n".join([HEAD, *(line(e) for e in sorted(entries, key=lambda e: (e["file"] or "", e["column"].lower()))), ""])


def meaning_of(column, file=None, folder=None):
    """What a column means in a file, or None if nobody has written it down. "customers.region" is the region."""
    listed = known(folder)
    if not listed:
        return None
    name = str(column).lower()
    names, files = [name, *([name.rpartition(".")[2]] if "." in name else [])], _names_of(file) if file else []
    return next((listed[f, n] for n in names for f in [*files, None] if (f, n) in listed), None)


def _names_of(file):
    """orders_cleaned_results/cleaned.xlsx is still orders.csv or orders.xlsx."""
    path = str(file).replace("\\", "/").partition("::")[0].lower()
    first = path.split("/")[0]
    stem = re.sub(r"(_(cleaned|gathered|prepared))?_results$", "", first) if "/" in path else None
    return [path.rpartition("/")[2] if stem is None else path, *([f for f, _c in known() if f and os.path.splitext(f)[0] == stem] if stem else [])]
