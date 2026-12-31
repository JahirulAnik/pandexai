"""Tables in PDF files. A PDF knows no tables, only letters and lines at certain places. Where lines are drawn,
they say what the cells are. Everywhere else the words that stand below each other do. A table that goes on over
several pages becomes one."""
import re

import pandas as pd
from extras import need
from readers import frame_from_rows, with_numbers

MOST_PAGES = 500
FEWEST_ROWS = 3
CURRENCY = r"(?:€|\$|£|¥|₹|zł|kr|Kč|CHF|EUR|USD|GBP|SEK|NOK|DKK|PLN|CAD|AUD|R\$)"
AMOUNT = re.compile(rf"\(?[-+\u2212]?\s*(?:{CURRENCY}\s*)?[-+\u2212]?\d[\d.,'\u2019\u00a0\u202f ]*(?:\s*{CURRENCY})?\s*(?:%|[-\u2212]|CR|DR)?\)?", re.IGNORECASE)
NOTHING = re.compile(r"[-\u2013\u2014.]*")


def tables_in(path):
    """[{"name", "pages", "data"}], in the order of the document."""
    pdfplumber = need("pdfplumber")
    from pdfminer.pdfdocument import PDFPasswordIncorrect

    try:
        document = pdfplumber.open(path)
    except PDFPasswordIncorrect as e:
        raise ValueError("This PDF is locked with a password. Open it, save a copy without one, and add that.") from e
    except Exception as e:
        inside = e.args[0] if e.args else None
        if isinstance(inside, PDFPasswordIncorrect):
            raise ValueError("This PDF is locked with a password. Open it, save a copy without one, and add that.") from e
        raise ValueError("This PDF is damaged and can't be read.") from e
    with document as pdf:
        if len(pdf.pages) > MOST_PAGES:
            raise ValueError(f"This PDF has {len(pdf.pages):,} pages. {MOST_PAGES} are the most. Split it first.")
        found, letters, pictures = [], 0, 0
        for number, page in enumerate(pdf.pages, start=1):
            letters, pictures = letters + len(page.chars), pictures + len(page.images)
            for table in _on_page(page):
                before = found[-1] if found else None
                if before and before["pages"][-1] == number - 1 and _goes_on(before, table):
                    rows = table["rows"][1:] if _same_heads(before["rows"][0], table["rows"][0]) else table["rows"]
                    before["rows"] += rows
                    before["pages"].append(number)
                    before["last"] = table["is_last"]
                else:
                    found.append({**table, "pages": [number], "last": table["is_last"], "first_on_page": table["is_first"]})
            page.close()  # it would keep every letter of the document in memory
    if not letters and pictures:
        raise ValueError("This PDF is a scan, a picture of the text. PandexAI can't read pictures. Ask for the original, or open it in a program that recognizes text and save it from there.")
    result = []
    for table in found:
        data = _as_table(table["rows"])
        if data is not None:
            pages = table["pages"]
            where = f"page {pages[0]}" if len(pages) == 1 else f"pages {pages[0]} to {pages[-1]}"
            result.append({"name": f"Table {len(result) + 1}, {where}", "pages": pages, "data": data})
    if not result:
        raise ValueError("There is no table in this PDF." if letters else "This PDF is empty.")
    return result


def _on_page(page):
    """The tables of a page from the top down: those with lines around the cells, and between them those that
    are only made of words below each other."""
    found, taken = [], []
    for table in page.find_tables():
        rows = [[_tidy(cell) for cell in row] for row in table.extract()]
        rows = [row for row in rows if any(row)]
        if len(rows) >= 2 and max(map(len, rows)) >= 2 and sum(bool(c) for row in rows for c in row) >= 4:
            found.append({"rows": rows, "box": table.bbox})
            taken.append(table.bbox)
    words = [w for w in page.extract_words(x_tolerance_ratio=0.12, y_tolerance=2) if not any(x0 - 1 <= (w["x0"] + w["x1"]) / 2 <= x1 + 1 and top - 1 <= (w["top"] + w["bottom"]) / 2 <= bottom + 1 for x0, top, x1, bottom in taken)]
    found += _from_words(words)
    found.sort(key=lambda t: t["box"][1])
    for i, table in enumerate(found):
        table.update(is_first=i == 0, is_last=i == len(found) - 1, width=page.width)
    return found


def _tidy(cell):
    return re.sub(r"\s+", " ", cell).strip() if cell else None


# ---------------------------------------------------------------- tables without lines


def _lines_of(words):
    """Words that stand next to each other, as lines of cells. A gap that is wider than a space ends a cell."""
    lines = []
    for word in sorted(words, key=lambda w: ((w["top"] + w["bottom"]) / 2, w["x0"])):
        middle, high = (word["top"] + word["bottom"]) / 2, word["bottom"] - word["top"]
        if lines and abs(middle - lines[-1]["middle"]) <= 0.45 * max(high, lines[-1]["high"]):
            lines[-1]["words"].append(word)
        else:
            lines.append({"middle": middle, "high": high, "top": word["top"], "bottom": word["bottom"], "words": [word]})
    for line in lines:
        cells = []
        for word in sorted(line["words"], key=lambda w: w["x0"]):
            if cells and word["x0"] - cells[-1]["x1"] <= 0.7 * line["high"]:
                cells[-1].update(x1=max(word["x1"], cells[-1]["x1"]), text=f"{cells[-1]['text']} {word['text']}")
                cells[-1]["words"].append(word)
            else:
                cells.append({"x0": word["x0"], "x1": word["x1"], "text": word["text"], "words": [word]})
        line["cells"] = cells
    return lines


def _from_words(words):
    """Runs of lines with several cells, in which the cells stand below each other."""
    found, run = [], []
    for line in [*_lines_of(words), None]:
        if line and run and line["middle"] - run[-1]["middle"] <= 3.2 * max(line["high"], run[-1]["high"]) and (len(line["cells"]) > 1 or _is_inside(line, run)):
            run.append(line)
            continue
        while run and len(run[-1]["cells"]) < 2:
            run.pop()
        if len(run) >= FEWEST_ROWS and (table := _aligned(run)):
            found.append(table)
        run = [line] if line and len(line["cells"]) > 1 else []
    return found


def _is_inside(line, run):
    """A single cell that belongs to the table: the rest of a long text, or the name of a group of lines."""
    left, right = min(c["x0"] for l_ in run for c in l_["cells"]), max(c["x1"] for l_ in run for c in l_["cells"])
    [cell] = line["cells"]
    return len(run) > 1 and left - 3 <= cell["x0"] and cell["x1"] <= right + 3 and cell["x1"] - cell["x0"] < 0.7 * (right - left)


def _aligned(run):
    """The cells of a run in columns, or None if they are only words that happen to stand there."""
    columns = []
    for line in sorted(run, key=lambda l_: -len(l_["cells"])):
        for cell in line["cells"]:
            touched = [c for c in columns if cell["x0"] < c[1] and cell["x1"] > c[0]]
            if not touched:
                columns.append([cell["x0"], cell["x1"]])
            elif len(touched) == 1:
                touched[0][0], touched[0][1] = min(touched[0][0], cell["x0"]), max(touched[0][1], cell["x1"])
    columns.sort()
    if len(columns) < 2:
        return None
    rows, places = [], []
    for line in run:
        row = [None] * len(columns)
        for cell in line["cells"]:
            # Two heads that stand very close to each other look like one, until their columns are known.
            pieces = cell["words"] if sum(cell["x0"] < c[1] and cell["x1"] > c[0] for c in columns) > 1 else [cell]
            for piece in pieces:
                at = max(range(len(columns)), key=lambda i: (min(piece["x1"], columns[i][1]) - max(piece["x0"], columns[i][0])))
                row[at] = f"{row[at]} {piece['text']}" if row[at] else piece["text"]
        filled = [i for i, c in enumerate(row) if c]
        if rows and line["top"] < places[-1]["bottom"] - 0.15 * line["high"]:
            # A long text has two lines, and the number next to it stands in the middle of them.
            for i in filled:
                rows[-1][i] = f"{rows[-1][i]} {row[i]}" if rows[-1][i] else row[i]
            places[-1] = {**line, "top": min(line["top"], places[-1]["top"])}
        elif rows and len(filled) == 1 and filled[0] and rows[-1][filled[0]] and not _is_amount(row[filled[0]]):
            rows[-1][filled[0]] += f" {row[filled[0]]}"  # the rest of a long text
        else:
            rows.append(row)
            places.append(line)
    if not _is_table(rows):
        return None
    return {"rows": rows, "box": (columns[0][0], places[0]["middle"], columns[-1][1], places[-1]["middle"])}


def _is_table(rows):
    """Two columns of a newspaper stand next to each other too. A table has short cells, most of them filled,
    and usually numbers."""
    cells = [c for row in rows for c in row if c]
    if len(rows) < FEWEST_ROWS or sum(len(c.split()) for c in cells) / len(cells) > 7:
        return False
    filled = len(cells) / (len(rows) * len(rows[0]))
    numeric = sum(sum(_is_amount(c) for c in column if c) >= 0.6 * max(1, sum(bool(c) for c in column[1:])) and any(column[1:]) for column in ([row[i] for row in rows] for i in range(len(rows[0]))))
    return filled >= 0.5 and (numeric >= 1 or filled >= 0.8 and len(rows[0]) >= 3)


# ---------------------------------------------------------------- one table over several pages


def _goes_on(before, table):
    """Whether a table at the top of a page continues the one at the end of the page before."""
    if not before["last"] or not table["is_first"] or len(before["rows"][0]) != len(table["rows"][0]):
        return False
    (left, _t, right, _b), (left_now, _t2, right_now, _b2), close = before["box"], table["box"], 0.06 * table["width"]
    return _same_heads(before["rows"][0], table["rows"][0]) or abs(left - left_now) < close and abs(right - right_now) < close


def _same_heads(a, b):
    return [str(c or "").lower() for c in a] == [str(c or "").lower() for c in b] and any(a)


# ---------------------------------------------------------------- from cells to a table


def _is_amount(text):
    return bool(text and AMOUNT.fullmatch(text.strip()) and re.search(r"\d", text))


def _is_head(row):
    """No numbers, except for years with nothing in front of them: "Sales 2024 | Sales 2025" in two lines."""
    cells = [c for c in row if c]
    return not any(map(_is_amount, cells)) or not row[0] and all(re.fullmatch(r"(?:19|20)\d\d", c.strip()) for c in cells)


def _as_table(rows):
    """The names of the columns stand in the first lines, as far as there are no numbers in them."""
    width = max(map(len, rows))
    rows = [[*row, *[None] * (width - len(row))] for row in rows]
    keep = [i for i in range(width) if any(row[i] for row in rows)]
    rows = [[row[i] for i in keep] for row in rows]
    if len(keep) < 2 or len(rows) < 2:
        return None
    heads = 0
    while heads < min(3, len(rows) - 1) and _is_head(rows[heads]):
        heads += 1
    has_numbers = any(_is_amount(c) for row in rows[heads:] for c in row if c)
    if heads > 1 and not (has_numbers and any(sum(bool(c) for c in row) < len(keep) for row in rows[:heads])):
        heads = 1
    if heads == 0:
        names, body = [f"Column {i + 1}" for i in range(len(keep))], rows
    else:
        names, body = [" ".join(filter(None, (row[i] for row in rows[:heads]))) or None for i in range(len(keep))], rows[heads:]
    if not body:
        return None
    table = with_numbers(frame_from_rows([names, *body]))
    made = {}
    for column in table.columns:
        name, values = (column, table[column]) if pd.api.types.is_numeric_dtype(table[column]) else _amounts(column, table[column])
        made[name if name not in made else f"{name} ({len(made)})"] = values
    return pd.DataFrame(made, index=table.index)


def _amounts(name, values):
    """A column like "1.234,56 €" or "(12.50)" as numbers. The currency goes into the name, so it isn't lost.
    Stays as it is if a single value is something else."""
    texts = values.map(lambda v: str(v).strip(), na_action="ignore")
    blank = texts.isna() | texts.map(lambda t: bool(NOTHING.fullmatch(t)), na_action="ignore").fillna(False).astype(bool)
    known = texts[~blank]
    if not len(known) or not known.map(_is_amount).all() or known.str.fullmatch(r"0\d+").any():
        return name, values
    signs = known.str.extract(rf"({CURRENCY}|%)", flags=re.IGNORECASE)[0].dropna().str.upper().unique()
    if len(signs) > 1:
        return name, values
    bare = known.str.replace(rf"{CURRENCY}|%|[\s\u00a0\u202f'\u2019+]", "", regex=True, flags=re.IGNORECASE)
    minus = bare.str.contains(r"^\(.*\)$|[-\u2212]|DR$", regex=True)
    bare = bare.str.replace(r"[()\-\u2212]|CR$|DR$", "", regex=True)
    # 1.234,56 or 1,234.56: the sign that comes last, with other than three digits behind it, is the decimal one.
    comma = bare.str.contains(r",\d{1,2}$|,\d{4,}$|\.\d{3},").any() or bare.str.contains(r"\.\d{3}\.\d{3}").any()
    point = bare.str.contains(r"\.\d{1,2}$|\.\d{4,}$|,\d{3}\.").any() or bare.str.contains(r",\d{3},\d{3}").any()
    if comma and point:
        return name, values
    bare = bare.str.replace(".", "", regex=False).str.replace(",", ".", regex=False) if comma else bare.str.replace(",", "", regex=False)
    numbers = pd.to_numeric(bare, errors="coerce")
    if numbers.isna().any():
        return name, values
    numbers = numbers.where(~minus, -numbers).reindex(values.index)
    sign = {"%": "%"}.get(signs[0], signs[0]) if len(signs) else None
    return (f"{name} ({sign})" if sign and sign not in str(name).upper() else name), numbers
