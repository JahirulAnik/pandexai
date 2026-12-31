"""Tables in PDF files. The files are written here, letter by letter, so that everybody can see what is in them."""
import io
import json
import os
import subprocess
import sys

import pandas as pd
import pytest
from conftest import SCRIPTS_DIR
from sources import fetch, look

pdf_tables = pytest.importorskip("pdf_tables")
pytest.importorskip("pdfplumber")


def write_pdf(path, pages, picture=False):
    """pages are lists of (x, y from the top, text) and (x0, y0, x1, y1) for lines. A small PDF, by hand."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    kids = []
    for page in pages:
        drawn = []
        for item in page:
            if len(item) == 3:
                x, y, text = item
                safe = text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
                drawn.append(f"BT /F1 10 Tf {x} {800 - y} Td ({safe}) Tj ET")
            else:
                x0, y0, x1, y1 = item
                drawn.append(f"{x0} {800 - y0} m {x1} {800 - y1} l S")
        if picture:
            drawn = ["q 500 0 0 700 40 40 cm /Im1 Do Q"]
        stream = "\n".join(drawn)
        objects.append(f"<< /Length {len(stream.encode('cp1252'))} >>\nstream\n{stream}\nendstream")
        more = " /XObject << /Im1 << /Type /XObject >> >>" if picture else ""
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {len(objects)} 0 R /Resources << /Font << /F1 3 0 R >>{more} >> >>")
        kids.append(len(objects))
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>"
    out, places = b"%PDF-1.4\n", []
    for i, content in enumerate(objects, start=1):
        places.append(len(out))
        out += f"{i} 0 obj\n{content}\nendobj\n".encode("cp1252")
    start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{p:010} 00000 n \n".encode() for p in places)
    out += f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()
    path.write_bytes(out)
    return str(path)


def grid(rows, xs, top, high=20, lines=True):
    """A table at some place, with lines around its cells or without."""
    items = [(x + 4, top + r * high + 14, str(cell)) for r, row in enumerate(rows) for x, cell in zip(xs, row) if cell != ""]
    if lines:
        bottom = top + len(rows) * high
        items += [(xs[0], top + r * high, xs[-1], top + r * high) for r in range(len(rows) + 1)] + [(x, top, x, bottom) for x in xs]
    return items


HEAD = ["Date", "Product", "Amount"]
ROWS = [["2025-01-03", "Chair, red", "1,250.50"], ["2025-01-04", "Table", "899.00"], ["2025-01-09", "Lamp", "35.10"]]


def test_a_table_with_lines(tmp_path):
    path = write_pdf(tmp_path / "x.pdf", [[(60, 40, "Our orders in January"), *grid([HEAD, *ROWS], [60, 160, 320, 420], 60), (60, 200, "Thank you for reading this far, dear reader.")]])
    [table] = pdf_tables.tables_in(path)
    assert table["name"] == "Table 1, page 1" and list(table["data"].columns) == HEAD
    assert table["data"].to_numpy().tolist() == [["2025-01-03", "Chair, red", 1250.5], ["2025-01-04", "Table", 899.0], ["2025-01-09", "Lamp", 35.1]]


def test_a_table_without_lines(tmp_path):
    rows = [["Item", "Qty", "Price", "Total"], ["Espresso beans", "12", "14,90 €", "178,80 €"], ["Filter paper", "3", "2,50 €", "7,50 €"], ["Cups", "100", "1.040,00 €", "1.040,00 €"]]
    path = write_pdf(tmp_path / "x.pdf", [[(60, 40, "Invoice 2025-17"), (60, 60, "Please pay within 14 days, and mention the number of the invoice."), *grid(rows, [60, 260, 330, 430], 100, 16, lines=False), (60, 200, "With kind regards")]])
    [table] = pdf_tables.tables_in(path)
    assert list(table["data"].columns) == ["Item", "Qty", "Price (€)", "Total (€)"]
    assert table["data"]["Total (€)"].tolist() == [178.8, 7.5, 1040.0] and table["data"]["Item"].tolist()[0] == "Espresso beans"


def test_a_table_over_several_pages_becomes_one(tmp_path):
    many = [[f"2025-02-{d:02}", f"Thing {d}", f"{d}.50"] for d in range(1, 29)]
    pages = [grid([HEAD, *many[:12]], [60, 160, 320, 420], 500), grid([HEAD, *many[12:20]], [60, 160, 320, 420], 40), grid(many[20:], [60, 160, 320, 420], 40)]
    [table] = pdf_tables.tables_in(write_pdf(tmp_path / "x.pdf", pages))
    assert table["name"] == "Table 1, pages 1 to 3" and table["data"]["Amount"].tolist() == [d + 0.5 for d in range(1, 29)]
    # Something else on the next page is a table of its own.
    pages[1] = grid([["City", "People"], ["Bonn", "330000"], ["Ulm", "128000"]], [60, 260, 420], 40)
    assert [t["pages"] for t in pdf_tables.tables_in(write_pdf(tmp_path / "y.pdf", pages))] == [[1], [2], [3]]


def test_long_texts_and_heads_in_two_lines(tmp_path):
    items = [(60, 40, "Name"), (260, 40, "Sales"), (360, 40, "Sales"), (260, 52, "2024"), (360, 52, "2025")]
    for i, (name, a, b) in enumerate([("North", "100", "(20.5)"), ("South", "1200", "300"), ("West", "-", "7")]):
        items += [(60, 70 + 16 * i, name), (260, 70 + 16 * i, a), (360, 70 + 16 * i, b)]
    [table] = pdf_tables.tables_in(write_pdf(tmp_path / "x.pdf", [items]))
    data = table["data"]
    assert list(data.columns) == ["Name", "Sales 2024", "Sales 2025"] and data["Sales 2025"].tolist() == [-20.5, 300, 7] and data["Sales 2024"].isna().tolist() == [False, False, True]


def test_text_is_no_table(tmp_path):
    words = "It was the best of times and it was the worst of times for everybody who read".split()
    lines = [(x, 40 + 14 * i, " ".join(words[(i + k) % 9:(i + k) % 9 + 8])) for i in range(12) for k, x in ((0, 50), (3, 320))]
    with pytest.raises(ValueError, match="no table in this PDF"):
        pdf_tables.tables_in(write_pdf(tmp_path / "x.pdf", [lines]))


def test_a_scan_and_a_damaged_file(tmp_path, monkeypatch):
    class Page:
        chars, images, width = [], [{}], 500
        find_tables = extract_words = lambda self, **_: []

        def close(self):
            pass

    class Scan:
        pages = [Page()]
        __enter__ = lambda self: self  # noqa: E731
        __exit__ = lambda self, *_: None  # noqa: E731

    import pdfplumber
    (tmp_path / "x.pdf").write_bytes(b"%PDF-1.4\nnothing")
    with pytest.raises(ValueError, match="damaged|empty"):
        pdf_tables.tables_in(str(tmp_path / "x.pdf"))
    monkeypatch.setattr(pdfplumber, "open", lambda _path: Scan())
    with pytest.raises(ValueError, match="is a scan"):
        pdf_tables.tables_in("x.pdf")


@pytest.mark.parametrize(("texts", "name", "numbers"), [
    (["1.234,56", "12,00"], "a", [1234.56, 12]), (["1,234.56", "12"], "a", [1234.56, 12]), (["CHF 1'200.00", "CHF 3.50"], "a (CHF)", [1200, 3.5]), (["12,5 %", "3 %"], "a (%)", [12.5, 3]), (["100.00-", "5.00"], "a", [-100, 5]),
    (["1.234.567", "999"], "a", [1234567, 999]), (["$5.00", "€3.00"], "a", None), (["12", "twelve"], "a", None), (["007", "012"], "a", None), (["2 500,00 €", "–"], "a (€)", [2500, None]),
])
def test_amounts(texts, name, numbers):
    made, values = pdf_tables._amounts("a", pd.Series(texts, dtype=object))
    assert made == name
    assert values.tolist() == texts if numbers is None else [None if pd.isna(v) else v for v in values] == numbers


def test_through_the_command_and_as_a_source(tmp_path):
    path = write_pdf(tmp_path / "orders.pdf", [[*grid([HEAD, *ROWS], [60, 160, 320, 420], 60), *grid([["City", "People"], ["Bonn", "330000"], ["Ulm", "128000"]], [60, 260, 420], 300)]])
    seen = look({"kind": "file", "path": path})
    assert seen["kind"] == "pdf" and seen["name"] == "orders" and [t["row_count"] for t in seen["tables"]] == [3, 2]
    report = fetch({"kind": "file", "path": path, "table": 2}, str(tmp_path / "cities"))
    assert pd.read_csv(report["path"])["People"].tolist() == [330000, 128000] and report["columns"] == ["City", "People"]
    done = subprocess.run([sys.executable, str(SCRIPTS_DIR / "fetch.py"), "orders.pdf", "--table", "1", "--as", "january"], capture_output=True, text=True, encoding="utf-8", cwd=tmp_path)
    assert json.loads(done.stdout)["fetched_file"] == "january.csv" and len(pd.read_csv(tmp_path / "january.csv")) == 3


def test_a_pdf_that_is_dropped_into_the_app(tmp_path):
    from app_sources import Sources
    from app_workspace import Problem, Workspace

    path = write_pdf(tmp_path / "in.pdf", [[*grid([HEAD, *ROWS], [40, 160, 300, 420], 60), *grid([["Name", "Phone"], ["Ann", "5"], ["Ben", "7"]], [40, 160, 300], 300)]])
    folder = tmp_path / "data"
    workspace = Workspace(folder)
    try:
        sources = Sources(workspace, home=str(tmp_path / "home"))

        def send(file, name):
            with open(file, "rb") as f:
                return sources.take_pdf(name, f, os.path.getsize(file))["pdf"]

        token = send(path, "January: invoice.pdf")
        assert os.listdir(folder) == [".pandex"]  # nothing is added before a table is chosen
        found = sources.look({"source": {"kind": "file", "token": token}})
        assert [t["columns"] for t in found["tables"]] == [HEAD, ["Name", "Phone"]]
        added = sources.add({"source": {"kind": "file", "token": token, "table": 2}, "name": "Phones"})
        assert (folder / added["id"]).read_text(encoding="utf-8").split() == ["Name,Phone", "Ann,5", "Ben,7"]
        about = sources.public()["Phones.csv"]
        assert about["kind"] == "file" and about["from"].endswith("invoice.pdf, table 2") and str(tmp_path) not in json.dumps(about)
        with pytest.raises(Problem, match="can be asked again"):
            sources.refresh("Phones.csv")
        for wrong in ("0" * 16, "../../in", str(tmp_path / "in")):
            with pytest.raises(Problem, match="isn't here any more"):
                sources.look({"source": {"kind": "file", "token": wrong}})
        with pytest.raises(Problem, match="didn't arrive completely"):
            sources.take_pdf("half.pdf", io.BytesIO(b"%PDF"), 100)
        old = folder / ".pandex" / "app" / "incoming" / f"{token}.pdf"
        os.utime(old, (0, 0))
        send(path, "again.pdf")
        assert not old.exists()  # what was dropped and not used isn't kept for longer than a day
    finally:
        workspace.rest(everything=True)
