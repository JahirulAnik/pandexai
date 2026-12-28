"""The less common kinds of files. Where pandas or SQLite can write a kind, the file in the test is a
real one; OpenDocument files are put together by hand, the way LibreOffice writes them."""
import json
import sqlite3
import zipfile

import extras
import pandas as pd
import pytest
from discovery import discover_data_files, is_data_file
from loaders import load_dataframe, sheets_with_data, source_row_numbers
from readers import html_tables


@pytest.fixture
def shop(tmp_path):
    path = tmp_path / "shop.db"
    with sqlite3.connect(path) as connection:
        connection.executescript("""
            create table orders (id integer, code text, "Order Date" text, amount real, photo blob);
            insert into orders values (1, '007', '2025-01-01', 12.5, x'0102'), (2, '010', '2025-01-02', null, null);
            create table "odd ""name" (a integer); create view big as select * from orders where amount > 10; create table bare (x integer);""")
    connection.close()
    return str(path)


def test_a_database_is_read_like_a_workbook(shop):
    assert sheets_with_data(shop) == ["bare", 'odd "name', "orders", "big"]
    df, _, notes = load_dataframe(f"{shop}::ORDERS")
    assert df["code"].tolist() == ["007", "010"] and df["photo"].tolist()[0] == "(2 bytes)" and notes == {}
    assert load_dataframe(f"{shop}::big")[0]["id"].tolist() == [1] and list(load_dataframe(f'{shop}::odd "name')[0].columns) == ["a"]
    assert "has 4 tables. Only the first one, 'bare'" in load_dataframe(shop)[2]["sheet_note"]
    assert source_row_numbers(shop, 2) == [1, 2]
    with pytest.raises(ValueError, match="no table called 'customers' in shop.db"):
        load_dataframe(f"{shop}::customers")


def test_the_tables_of_a_database_can_be_combined(shop, tmp_path):
    from gather import expand_sheets

    assert expand_sheets(["shop.db"], str(tmp_path)) == ["shop.db::bare", 'shop.db::odd "name', "shop.db::orders", "shop.db::big"]


def test_a_package_is_installed_only_once(monkeypatch):
    done = []
    monkeypatch.setattr(extras, "_install", done.append)
    extras.install("anthropic" if extras._is_there("anthropic") else "duckdb")
    monkeypatch.setattr(extras, "_is_there", lambda module: False)
    extras.install("snowflake.connector")
    assert done == ["snowflake.connector"]
    monkeypatch.undo()
    assert extras._is_there("nothing.like.this") is False and extras._is_there("json") is True


def test_something_else_with_the_name_of_a_database(tmp_path):
    (tmp_path / "a.db").write_text("this is no database, only its name says so " * 50)
    with pytest.raises(ValueError, match="isn't a SQLite database"):
        load_dataframe(str(tmp_path / "a.db"))
    sqlite3.connect(tmp_path / "empty.sqlite").executescript("create table a (b); drop table a")
    with pytest.raises(ValueError, match="There are no tables"):
        load_dataframe(str(tmp_path / "empty.sqlite"))


def write_ods(path, sheets):
    names = 'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"'
    tables = "".join(f'<table:table table:name="{name}">{rows}</table:table>' for name, rows in sheets.items())
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        archive.writestr("content.xml", f"<office:document-content {names}><office:body><office:spreadsheet>{tables}</office:spreadsheet></office:body></office:document-content>")


def test_an_opendocument_table(tmp_path):
    def text(value):
        return f'<table:table-cell office:value-type="string"><text:p>{value}</text:p></table:table-cell>'

    end = '<table:table-cell table:number-columns-repeated="16380"/>'
    write_ods(tmp_path / "a.ods", {"Prices": (
        f"<table:table-row>{text('name')}{text('plz')}{text('price')}{text('day')}{text('sold')}{end}</table:table-row>"
        f'<table:table-row>{text("Tea &amp; <text:span>Mug</text:span>")}{text("01067")}<table:table-cell office:value-type="currency" office:value="3.5"/>'
        f'<table:table-cell office:value-type="date" office:date-value="2025-03-01"/><table:table-cell office:value-type="boolean" office:boolean-value="true"/>{end}</table:table-row>'
        f'<table:table-row table:number-rows-repeated="2">{text("Pan")}<table:table-cell table:number-columns-repeated="1"/><table:table-cell office:value-type="float" office:value="4"/>{end}</table:table-row>'
        '<table:table-row table:number-rows-repeated="1048000"><table:table-cell table:number-columns-repeated="16384"/></table:table-row>'), "Empty": ""})
    df, _, notes = load_dataframe(str(tmp_path / "a.ods"))
    assert df["name"].tolist() == ["Tea & Mug", "Pan", "Pan"] and df["plz"].tolist()[0] == "01067" and df["price"].tolist() == [3.5, 4, 4]
    assert df["day"][0] == pd.Timestamp("2025-03-01") and df["sold"][0] is True and pd.isna(df["plz"][1])
    assert "has 2 sheets" in notes["sheet_note"] and sheets_with_data(str(tmp_path / "a.ods")) == ["Prices"]
    assert source_row_numbers(str(tmp_path / "a.ods"), 3) == [2, 3, 4]
    (tmp_path / "b.ods").write_bytes(b"no zip")
    with pytest.raises(ValueError, match="valid OpenDocument"):
        load_dataframe(str(tmp_path / "b.ods"))


def test_xml_records(tmp_path):
    (tmp_path / "a.xml").write_text("""<?xml version="1.0"?><shop xmlns="http://shop.example"><made>today</made><orders>
        <order id="1"><customer vip="yes"><name>Ann</name></customer><amount>12.50</amount><plz>01067</plz><tag>a</tag><tag>b</tag></order>
        <order id="2"><customer><name>Ben</name></customer><amount>7</amount><plz>10115</plz></order></orders></shop>""")
    df, _, _ = load_dataframe(str(tmp_path / "a.xml"))
    assert df["id"].tolist() == [1, 2] and df["customer.name"].tolist() == ["Ann", "Ben"] and df["amount"].sum() == 19.5
    assert df["plz"].tolist() == ["01067", "10115"] and df["tag"][0] == "a, b" and df["customer.vip"][0] == "yes"
    for text, words in (("<a><b/></a>", "No list of records"), ("<a><b></a>", "isn't valid XML")):
        (tmp_path / "b.xml").write_text(text)
        with pytest.raises(ValueError, match=words):
            load_dataframe(str(tmp_path / "b.xml"))


def test_records_inside_a_bigger_json_document(tmp_path):
    document = {"status": "ok", "page": {"number": 1, "tags": [{"x": 1}]}, "result": {"items": [{"id": "007", "who": {"name": "Ann", "langs": ["en"]}}, {"id": "010", "who": {"name": "Ben"}}]}}
    (tmp_path / "a.json").write_text(json.dumps(document))
    df, _, notes = load_dataframe(str(tmp_path / "a.json"))
    assert df["id"].tolist() == ["007", "010"] and df["who.name"].tolist() == ["Ann", "Ben"] and df["who.langs"][0] == '["en"]'
    assert "'result.items'" in notes["records_note"]
    (tmp_path / "columns.json").write_text('{"a": [1, 2], "b": ["x", "y"]}')
    assert load_dataframe(str(tmp_path / "columns.json"))[0].to_dict("list") == {"a": [1, 2], "b": ["x", "y"]}
    (tmp_path / "a.jsonl").write_text('{"a": 1, "b": {"c": 2}}\n\n{"a": 3}\n')
    assert load_dataframe(str(tmp_path / "a.jsonl"))[0]["b.c"].tolist()[0] == 2


def test_other_programs(tmp_path):
    table = pd.DataFrame({"city": ["Dresden", "Berlin"], "plz": ["01067", "10115"], "n": [1, 2]})
    table.to_csv(tmp_path / "a.tsv", sep="\t", index=False)
    table.to_csv(tmp_path / "a.txt", sep="|", index=False)
    table.to_stata(tmp_path / "a.dta", write_index=False)
    table.to_excel(tmp_path / "a.xlsm", index=False)
    for name in ("a.tsv", "a.txt", "a.dta", "a.xlsm"):
        assert load_dataframe(str(tmp_path / name))[0].to_dict("list") == table.to_dict("list"), name
    with pytest.raises(ValueError, match="Unsupported file type '.docx'"):
        load_dataframe("a.docx")


def test_parquet(tmp_path):
    duckdb = pytest.importorskip("duckdb")
    with duckdb.connect() as connection:
        connection.execute(f"copy (select 1 as n, '007' as code, date '2025-03-01' as day) to '{(tmp_path / 'a.parquet').as_posix()}'")
    df, _, _ = load_dataframe(str(tmp_path / "a.parquet"))
    assert df["code"].tolist() == ["007"] and str(df["day"][0]).startswith("2025-03-01")
    (tmp_path / "b.parquet").write_bytes(b"no parquet")
    with pytest.raises(ValueError, match="valid Parquet file"):
        load_dataframe(str(tmp_path / "b.parquet"))


def test_a_package_that_is_missing_says_how_to_get_it(tmp_path, monkeypatch):
    monkeypatch.setitem(__import__("sys").modules, "python_calamine", None)
    (tmp_path / "old.xls").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 2000)
    with pytest.raises(ValueError, match='Reading old Excel files .* pip install "python-calamine'):
        load_dataframe(str(tmp_path / "old.xls"))


def test_tables_in_a_web_page():
    page = """<html><style>td { color: red }</style><table><tr><td>a menu</td></tr></table>
        <table><caption>Cities</caption><tr><th>City</th><th colspan=2>People</th><th></th></tr>
        <tr><td rowspan="2">Rome<br>Italy</td><td>2,8</td><td>007</td><td>1</td></tr><tr><td>3</td><td>010</td><td>2
        <tr><td>Oslo &amp; more[b]</td><td><table><tr><th>x</th><th>y</th></tr><tr><td>1</td><td>2</td></tr></table>0.7</td><td>5</td><td>3</td></tr></table>"""
    small, big = html_tables(page)
    assert list(big.columns) == ["City", "People", "People.1", "Unnamed: 3"] and big["City"].tolist() == ["Rome Italy", "Rome Italy", "Oslo & more"]
    assert big["People.1"].tolist() == ["007", "010", "5"] and big["Unnamed: 3"].tolist() == [1, 2, 3]
    assert small.to_dict("list") == {"x": [1], "y": [2]}
    assert html_tables("<p>nothing</p>") == []
    [page] = html_tables("<table><tr><th>n<th>share<th>code<th>mixed<tr><td>1,425,423<td>+0.8 %<td>1,2<td>1<tr><td>\u2212900<td>-12%<td>007<td>x</table>")
    assert page.to_dict("list") == {"n": [1425423, -900], "share (%)": [0.8, -12], "code": ["1,2", "007"], "mixed": ["1", "x"]}


def test_what_counts_as_data_in_a_folder(tmp_path):
    for name in ("a.csv", "b.ods", "c.parquet", "db.sqlite3", "pom.xml", "notes.txt", ".hidden.db", "package.json"):
        (tmp_path / name).write_text("x")
    assert discover_data_files(tmp_path) == ["a.csv", "b.ods", "c.parquet"]
    assert is_data_file("pom.xml") and not is_data_file("notes.txt")


def test_an_old_excel_file(fixtures):
    pytest.importorskip("python_calamine")
    df, _, notes = load_dataframe(str(fixtures / "old_excel.xls"))
    assert df.to_dict("list") == {"name": ["Tea", "Mug"], "plz": ["01067", "10115"], "price": [3.5, 4]} and "'Prices'" in notes["sheet_note"]
    assert sheets_with_data(str(fixtures / "old_excel.xls")) == ["Prices", "More"]
    (fixtures / "bad.xls").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 2000)
    with pytest.raises(ValueError, match="valid Excel file"):
        load_dataframe(str(fixtures / "bad.xls"))
