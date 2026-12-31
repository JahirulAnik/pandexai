"""The key figures of a project, defined once and used by their name wherever a number is asked for: in
charts, calculations, alerts, pivot tables and reports. They stand in a text file next to the data."""
import os
import re

FILE = "pandex-figures.txt"
HEAD = "# Key figures for PandexAI, one per line: Name = what it is. Use the name in any chart: Margin by month\n"
NAME = re.compile(r"[^\W\d_](?:[\w .&%/'-]*[\w%.])?")
# With these a line would mean something else.
TAKEN = re.compile(r"(?:(?:table|scatter|map|pivot|spread|distribution|histogram|number|count) of|text|page|title|color|logo|filters?|with|link)\b", re.IGNORECASE)
LONGEST, MOST = 60, 200
READ = {}


def known(folder=None):
    """{name in lower case: {"name", "formula", "note"}}, the way the file says it now."""
    path = os.path.join(folder or os.getcwd(), FILE)
    try:
        stat = os.stat(path)
    except OSError:
        return {}
    mark = (stat.st_mtime_ns, stat.st_size)
    if READ.get(path, (None,))[0] != mark:
        with open(path, encoding="utf-8-sig") as f:
            READ[path] = (mark, read(f.read())[0])
    return READ[path][1]


def read(text):
    """Returns ({name in lower case: figure}, [(line, what is wrong with it)]). A comment right above a figure
    is its note."""
    found, problems, note = {}, [], []
    for line in map(str.strip, text.splitlines()):
        if line.startswith("#"):
            note.append(line.lstrip("# ").strip())
            continue
        name, sign, formula = (part.strip() for part in line.partition("="))
        if line:
            why = "It is written like this: Margin = total profit / total amount in %" if not sign or not formula else what_is_wrong(name)
            if why is None and name.lower() in found:
                why = f"'{name}' is there twice."
            if why:
                problems.append((line, why))
            else:
                name = " ".join(name.split())
                found[name.lower()] = {"name": name, "formula": formula, "note": " ".join(note), "pattern": _pattern(name)}
        note = []
    return found, problems


def what_is_wrong(name):
    """Why something can't be the name of a key figure, or None."""
    if len(name) > LONGEST:
        return f"The name can have {LONGEST} letters at the most."
    if not NAME.fullmatch(name):
        return f"'{name}' can't be a name. It begins with a letter, and has only letters, numbers, spaces and . & % / ' - in it."
    if TAKEN.match(name):
        return f"'{name}' begins like something else that is written in charts. Choose another name."
    return None


def _pattern(name):
    words = r"\s+".join(map(re.escape, name.split()))
    return re.compile(rf'(?:"{words}"|{words}(?!\w))\s*(.*)', re.IGNORECASE | re.DOTALL)


def take(text):
    """Takes the name of a key figure off the front. Returns (figure, rest), or None if there is none."""
    for figure in sorted(known().values(), key=lambda f: -len(f["name"])):
        if match := figure["pattern"].fullmatch(text):
            return figure, match[1]
    return None


def written(figures):
    """The file with these figures."""
    lines = [HEAD]
    for figure in figures:
        lines += [f"# {figure['note']}" if figure.get("note") else None, f"{figure['name']} = {figure['formula']}", ""]
    return "\n".join(line for line in lines if line is not None)
