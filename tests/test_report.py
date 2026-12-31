import datetime
import email
import email.policy
import io
import re
import socketserver
import threading
import zipfile

import pandas as pd
import pytest
from app_alerts import Alerts
from app_mailings import Mailings, in_words, next_time
from app_workspace import Problem, Workspace
from dashboard import Plan
from openpyxl import load_workbook
from report import find_browser, print_page, report_file, write_pdf
from reporter import Report, as_bytes, readable, write_document, write_slides
from storage import lock_up
from test_alerts import Mailbox
from test_pivot import CUSTOMERS, shop
from wording import change, percent, written

pptx, docx = pytest.importorskip("pptx"), pytest.importorskip("docx")

BOARD = """title: Coffee & more
color: #0c7a74
Orders: number of rows
Sales: total amount in €
Margin: (total amount - total cost) / total amount in %
total amount by month forecast 3
Best: total amount by customer
page: Details
total amount by product vs last year
total amount by product and customer
total amount by product as donut
total amount by month and product as columns
total amount by month and product as share
scatter of total amount, total cost by customer
spread of amount
pivot of total amount, number of rows by product, customer across year
table of total amount, average amount by product
total amount by product as waterfall
total amount by quarter as waterfall
total amount by product and customer as heatmap
total amount by month as growth
text: A note & <more>
"""


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    shop(900).to_csv("orders.csv", index=False)
    (tmp_path / "board.txt").write_text(BOARD, encoding="utf-8")
    return tmp_path


def report_of(folder):
    plan = Plan("orders.csv", layout_path="board.txt")
    plan.gather(True)
    return plan, Report(plan, "orders.csv", datetime.date(2026, 1, 5))


def test_slides_with_real_charts(folder):
    _plan, report = report_of(folder)
    deck = pptx.Presentation(io.BytesIO(as_bytes(write_slides, report)))
    titles = [s.shapes.title.text_frame.text for s in deck.slides]
    assert titles[:4] == ["Coffee & more", "At a glance", "Total amount by month, with a forecast", "Best"] and "Details" in titles and titles[-1] == "Note"
    texts = [shape.text_frame.text for shape in deck.slides[1].shapes if shape.has_text_frame]
    sales = shop(900)
    assert written(sales["amount"].sum(), "€") in texts and written((sales["amount"].sum() - sales["cost"].sum()) / sales["amount"].sum(), "%") in texts
    charts = {s.shapes.title.text_frame.text: shape.chart for s in deck.slides for shape in s.shapes if shape.has_chart}
    assert len(charts) == 11
    product = charts["Total amount by product, compared with last year"].plots[0]
    assert [s.name for s in product.series] == ["Total amount", "A year before"] and len(product.categories) == 3
    line = charts["Total amount by month, with a forecast"].plots[0]
    assert [s.name for s in line.series] == ["Total amount", "Forecast", "Low", "High"] and [level[0].label for level in line.categories.levels][-1] == "2023"
    assert sum(v or 0 for v in charts["Best"].plots[0].series[0].values) == pytest.approx(sales["amount"].sum())
    table = next(shape.table for s in deck.slides for shape in s.shapes if shape.has_table)
    assert table.cell(0, 0).text == "Product, customer" and table.cell(1, 0).text == "Chair"
    assert "total amount by month forecast 3" in deck.slides[2].notes_slide.notes_text_frame.text
    # The colors that PowerPoint offers for new things are the ones of the dashboard.
    theme = zipfile.ZipFile(io.BytesIO(as_bytes(write_slides, report))).read("ppt/theme/theme1.xml").decode()
    assert '<a:accent1><a:srgbClr val="0C7A74"/></a:accent1>' in theme


def test_a_document_with_the_same_charts(folder):
    _plan, report = report_of(folder)
    content = as_bytes(write_document, report)
    document, parts = docx.Document(io.BytesIO(content)), zipfile.ZipFile(io.BytesIO(content))
    words = [p.text for p in document.paragraphs]
    assert words[0] == "Coffee & more" and "orders.csv, 5 January 2026" in words and "Details" in words and "A note & <more>" in words
    charts = [n for n in parts.namelist() if re.fullmatch(r"word/charts/chart\d+\.xml", n)]
    assert len(charts) == 12 and len([n for n in parts.namelist() if n.startswith("word/embeddings/")]) == 12
    first = parts.read("word/charts/chart1.xml").decode()
    assert 'roundedCorners val="0"' in first and "externalData" in first and "Forecast" in first
    book = load_workbook(io.BytesIO(parts.read("word/embeddings/Microsoft_Excel_Sheet1.xlsx")))
    assert "Total amount" in [c.value for c in book.active[1]]
    assert "chart+xml" in parts.read("[Content_Types].xml").decode()


def test_the_command_writes_them_all(folder):
    report = report_file("orders.csv", ["pptx", "docx", "xlsx"], layout_path="board.txt")
    assert [f["report_file"].replace("\\", "/") for f in report["report_files"]] == [f"orders_report_results/Coffee & more.{k}" for k in ("pptx", "docx", "xlsx")]
    book = load_workbook(report["report_files"][2]["report_file"])
    assert book.sheetnames[:3] == ["Key figures", "Total amount by month, with a f", "Best"] and book["Key figures"]["A2"].value == "Orders" and book["Key figures"]["B2"].value == 900
    assert report["key_figures"][0].startswith("Orders: 900 (") and report["shows"][1]["title"] == "Best" and "comes first with" in report["shows"][1]["says"]
    few = report_file("orders.csv", ["xlsx"], ["number of rows"], title="Only lamps", only=["product = Lamp"])
    assert few["key_figures"][0].startswith(f"Number of rows: {(shop(900)['product'] == 'Lamp').sum()}")
    assert "warning" in report_file("orders.csv", ["xlsx"], ["number of rows"], only=["amount > 100000"])


def test_linked_tables_are_in_it_too(folder):
    CUSTOMERS.to_csv("customers.csv", index=False)
    report = report_file("orders.csv", ["pptx"], ["total amount by region", "total visits by region"], others=["customers.csv"])
    assert len(report["shows"]) == 2 and "North" in report["shows"][1]["says"]


@pytest.mark.skipif(find_browser() is None, reason="needs Edge or Chrome")
def test_a_pdf_is_printed_by_the_browser(folder):
    pdfplumber = pytest.importorskip("pdfplumber")
    plan, _report = report_of(folder)
    write_pdf(plan, "orders.csv", str(folder / "x.pdf"))
    with pdfplumber.open(folder / "x.pdf") as pdf:
        text, first = "\n".join(p.extract_text() or "" for p in pdf.pages), pdf.pages[0]
        assert first.width > first.height and "Coffee & more" in text and "Details" in text and "A note & <more>" in text and "zoom" not in text


def test_without_a_browser_it_says_so(monkeypatch, tmp_path):
    monkeypatch.setattr("report.find_browser", lambda: None)
    with pytest.raises(ValueError, match="Edge or Chrome"):
        print_page("<html></html>", str(tmp_path / "x.pdf"))


def test_words():
    assert written(1234.5) == "1,234" and written(0.123, "%") == "12.3%" and written(12.5, "€") == "12.50 €" and written(None) == "nothing"
    assert percent(12.4) == "12%" and percent(3.04) == "3%" and percent(0.012) == "0.012%" and change(110, 100) == "10% more than" and change(5, 0) is None and change(100, 100.001) == "the same as"
    assert readable("#ffee00") != "FFEE00" and readable("#0c7a74") == "0C7A74"


# ---------------------------------------------------------------- the mails


class Post:
    """A mail server of its own that keeps what it gets."""

    def __enter__(self):
        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Mailbox)
        self.server.logins, self.server.mails, self.server.lets_in, self.port = [], [], True, self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_error):
        self.server.shutdown()
        self.server.server_close()

    @property
    def mails(self):
        return [email.message_from_string(m, policy=email.policy.default) for m in self.server.mails]


def at(text):
    return datetime.datetime.fromisoformat(text).timestamp()


@pytest.mark.parametrize(("mailing", "after", "then"), [
    ({"every": "day", "time": "07:00"}, "2027-01-04T06:59", "2027-01-04T07:00"), ({"every": "day", "time": "07:00"}, "2027-01-04T07:00", "2027-01-05T07:00"), ({"every": "workday", "time": "07:00"}, "2027-01-08T08:00", "2027-01-11T07:00"),
    ({"every": "week", "weekday": 0, "time": "07:00"}, "2027-01-04T08:00", "2027-01-11T07:00"), ({"every": "month", "day": 31, "time": "18:30"}, "2027-01-31T19:00", "2027-02-28T18:30"), ({"every": "month", "day": 1, "time": "00:05"}, "2026-12-31T23:59", "2027-01-01T00:05"),
])
def test_when_a_mail_is_due(mailing, after, then):
    assert next_time({"weekday": 0, "day": 1, **mailing}, at(after)) == at(then)


def test_when_in_words():
    assert in_words({"every": "week", "weekday": 0, "day": 1, "time": "07:00"}) == "Every Monday at 7:00" and in_words({"every": "month", "weekday": 0, "day": 22, "time": "00:30"}) == "On the 22nd of every month at 0:30"


@pytest.fixture
def mailings(folder):
    workspace, now = Workspace(folder), [at("2027-01-04T06:00")]
    alerts = Alerts(workspace, home=str(folder / "home"))
    made = Mailings(workspace, alerts, clock=lambda: now[0])
    made.now, made.dashboard = now, workspace.build_dashboard("orders.csv", "Coffee sales", charts=["Orders: number of rows", "total amount by product"])[0]["id"]
    yield made
    workspace.rest(everything=True)


def form(mailings, **more):
    return {"dashboards": [mailings.dashboard], "kinds": ["xlsx"], "every": "week", "weekday": 0, "time": "7:00", "to": "anna@example.com; ben@example.com", "note": "Good morning,", **more}


def test_a_mail_goes_out_at_its_time_and_only_once(mailings):
    with pytest.raises(Problem, match="Set up the mail first"):
        mailings.keep(form(mailings))
    with Post() as post:
        mailings.alerts.drawer.change(mail={"on": False, "host": "localhost", "port": str(post.port), "user": "", "from": "me@example.com", "to": ["me@example.com"], "secret": lock_up("x")})
        kept = mailings.keep(form(mailings))["mailings"][0]
        assert kept["words"] == "Every Monday at 7:00" and kept["next"] == at("2027-01-04T07:00") and mailings.check() == 0
        mailings.now[0] = at("2027-01-05T09:12")  # the computer was off on Monday
        assert mailings.check() == 1 and mailings.check() == 0
        mail = post.mails[0]
        assert mail["Subject"] == "Coffee sales, Tuesday, 5 January 2027" and mail["To"] == "anna@example.com, ben@example.com"
        parts = list(mail.walk())
        text = next(p for p in parts if p.get_content_type() == "text/plain").get_content()
        assert text.startswith("Good morning,\n\nCoffee sales\n- Orders: 900 (") and "The file is attached." in text
        attached = next(p for p in parts if p.get_filename())
        assert attached.get_filename() == "Coffee sales 2027-01-05.xlsx" and load_workbook(io.BytesIO(attached.get_content())).sheetnames[0] == "Key figures"
        after = mailings.public()["mailings"][0]
        assert after["next"] == at("2027-01-11T07:00") and after["last"] == mailings.now[0] and "problem" not in after
        seen = mailings.look(form(mailings))
        assert seen["files"] == ["Coffee sales 2027-01-05.xlsx"] and seen["text"].startswith("Good morning,\n\nCoffee sales\n- Orders: 900")
        only_text = mailings.send_now(form(mailings, kinds=[], note=""))["sent"]
        assert only_text["files"] == [] and len(post.mails) == 2


def test_a_mail_that_does_not_get_through_is_tried_again(mailings):
    mailings.alerts.drawer.change(mail={"on": True, "host": "localhost", "port": "1", "user": "", "from": "me@example.com", "to": [], "secret": None})
    mailings.keep(form(mailings, kinds=[]))
    mailings.now[0] = at("2027-01-04T07:00")
    for attempt in range(1, 5):
        assert mailings.check() == 1
        saved = mailings.public()["mailings"][0]
        assert "couldn't be sent" in saved["problem"] and saved["next"] == (mailings.now[0] + 900 if attempt < 4 else at("2027-01-11T07:00"))
        mailings.now[0] = saved["next"] if attempt < 4 else mailings.now[0]
    assert mailings.count() == 1
    gone = mailings.remove(saved["id"])["removed"]
    assert mailings.put_back(gone)["mailings"][0]["to"] == ["anna@example.com", "ben@example.com"]


@pytest.mark.parametrize(("changes", "why"), [({"dashboards": []}, "at least one dashboard"), ({"to": "anna"}, "isn't a mail address"), ({"to": ""}, "address that the mail goes to"), ({"time": "25:00"}, "when the mail should go out"), ({"every": "never"}, "when the mail should go out")])
def test_a_form_that_is_not_complete(mailings, changes, why):
    with pytest.raises(Problem, match=why):
        mailings.keep(form(mailings, **changes))


def test_files_of_a_dashboard_for_downloading(mailings):
    made = mailings.make({"id": mailings.dashboard, "kinds": ["pptx"]})
    assert made["files"] == [{"kind": "PowerPoint", "file": "orders_report_results/Coffee sales.pptx"}] and mailings.workspace.result_path(made["files"][0]["file"])
    with pytest.raises(Problem, match="Choose PowerPoint"):
        mailings.make({"id": mailings.dashboard, "kinds": ["exe"]})


def test_what_a_file_goes_back_to(folder):
    workspace = Workspace(folder)
    made = workspace.run("clean", ["orders.csv"])["report"]["cleaned_file"]
    assert workspace.origins(made) == ["orders.csv"] and workspace.origins("orders.csv") == ["orders.csv"]
    assert isinstance(pd.read_excel(folder / made), pd.DataFrame)
