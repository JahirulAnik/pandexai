"""Unit tests for scripts/loaders.py: whatever the file looks like, every value must
come out as it was written, and anything left out must be reported exactly."""
import json

import pandas as pd
import pytest
from loaders import load_dataframe, source_row_numbers


def load_text(tmp_path, text, name="data.csv", encoding="utf-8"):
    path = tmp_path / name
    path.write_bytes(text.encode(encoding))
    return load_dataframe(str(path))


def test_postcodes_keep_their_leading_zeros_in_every_format(tmp_path):
    table = pd.DataFrame({"city": ["Dresden", "Berlin"], "plz": ["01067", "10115"], "n": [1, 2]})
    table.to_csv(tmp_path / "a.csv", index=False)
    table.to_excel(tmp_path / "a.xlsx", index=False)
    table.to_json(tmp_path / "a.json", orient="records")
    for name in ("a.csv", "a.xlsx", "a.json"):
        df, _, _ = load_dataframe(str(tmp_path / name))
        assert df["plz"].tolist() == ["01067", "10115"], name
        assert pd.api.types.is_integer_dtype(df["n"]), name


def test_semicolon_csv_with_decimal_commas(tmp_path):
    df, _, notes = load_text(tmp_path, "name;price;big;code\nA;1,50;1.234,56;?\nB;2;20,00;3,5\n")
    assert list(df.columns) == ["name", "price", "big", "code"]
    assert df["price"].tolist() == [1.5, 2.0]
    assert df["big"].tolist() == [1234.56, 20.0]
    assert df["code"].tolist() == ["?", "3.5"]  # still text because of the "?", clean converts it later
    assert "semicolons" in notes["separator_note"]


def test_commas_inside_quotes_do_not_confuse_the_separator_or_header(tmp_path):
    df, duplicates, notes = load_text(tmp_path, '"Name, First","Name, Last",v\nA,B,1\n')
    assert list(df.columns) == ["Name, First", "Name, Last", "v"]
    assert duplicates == [] and notes == {}


def test_only_lines_that_were_left_out_are_reported(tmp_path):
    # Line 3 is short (read, with a blank), line 4 is long (left out).
    df, _, notes = load_text(tmp_path, "a,b,c\n1,2,3\n4,5\n6,7,8,9\n10,11,12\n")
    assert notes["malformed_rows_skipped"] == 1
    assert notes["malformed_row_numbers"] == [4]
    assert df["a"].tolist() == [1, 4, 10]


def test_too_long_first_row_does_not_shift_every_column(tmp_path):
    df, _, notes = load_text(tmp_path, "id,company,city\n1,Smith, Ltd,Rome\n2,Jones,Oslo\n")
    assert df.to_dict("list") == {"id": [2], "company": ["Jones"], "city": ["Oslo"]}
    assert notes["malformed_row_numbers"] == [2]


def test_separator_at_the_end_of_every_line_is_harmless(tmp_path):
    df, _, notes = load_text(tmp_path, "a,b\n1,2,\n3,4,\n")
    assert df.to_dict("list") == {"a": [1, 3], "b": [2, 4]}
    assert notes == {}


def test_header_with_too_few_names_is_refused_instead_of_losing_every_row(tmp_path):
    with pytest.raises(ValueError, match="more values than the first line"):
        load_text(tmp_path, "a,b\nx,1,2\ny,3,4\n")


def test_windows_text_after_the_first_lines_is_still_read(tmp_path):
    text = "city,price\n" + "Bonn,1\n" * 5000 + "Köln,5 €\n"
    df, _, notes = load_text(tmp_path, text, encoding="cp1252")
    assert df["city"].iloc[-1] == "Köln" and df["price"].iloc[-1] == "5 €"
    assert "encoding_note" in notes


def test_other_sheets_are_mentioned(tmp_path):
    with pd.ExcelWriter(tmp_path / "book.xlsx") as writer:
        pd.DataFrame({"m": [1, 2]}).to_excel(writer, sheet_name="Jan", index=False)
        pd.DataFrame({"m": [3]}).to_excel(writer, sheet_name="Feb", index=False)
    df, _, notes = load_dataframe(str(tmp_path / "book.xlsx"))
    assert len(df) == 2
    assert "'Jan'" in notes["sheet_note"] and "book.xlsx::Feb" in notes["sheet_note"]

    for name in ("Feb", " feb"):
        df, _, notes = load_dataframe(f"{tmp_path / 'book.xlsx'}::{name}")
        assert df["m"].tolist() == [3] and notes == {}
    with pytest.raises(ValueError, match="no sheet called 'May' in book.xlsx. Its sheets are: Jan, Feb"):
        load_dataframe(f"{tmp_path / 'book.xlsx'}::May")
    with pytest.raises(ValueError, match="isn't an Excel workbook"):
        load_dataframe("sales.csv::Feb")


def test_a_title_above_the_table_is_noticed(tmp_path):
    rows = [["Sales report 2024", None, None], [None] * 3, ["day", "store", "sold"], ["2024-01-01", "Rome", 5]]
    pd.DataFrame(rows).to_excel(tmp_path / "report.xlsx", index=False, header=False)
    assert "2 of the 3 columns have no name" in load_dataframe(str(tmp_path / "report.xlsx"))[2]["header_note"]


def test_old_xls_files_get_a_way_forward(tmp_path):
    (tmp_path / "old.xls").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 2000)
    with pytest.raises(ValueError, match="Save As"):
        load_dataframe(str(tmp_path / "old.xls"))


def test_nested_json_values_become_text(tmp_path):
    records = [{"id": 1, "tags": ["x", "y"], "address": {"city": "Köln"}}, {"id": 2, "tags": [], "address": None}]
    df, _, _ = load_text(tmp_path, json.dumps(records), "nested.json")
    assert df["tags"].tolist() == ['["x", "y"]', "[]"]
    assert df["address"].iloc[0] == '{"city": "Köln"}'


def test_json_that_is_not_a_table_is_explained(tmp_path):
    with pytest.raises(ValueError, match="list of records"):
        load_text(tmp_path, '{"name": "demo", "version": "1.0"}', "settings.json")


def test_row_numbers_match_what_excel_shows(tmp_path):
    path = tmp_path / "gaps.csv"
    path.write_text('a,b\n1,2\n\n3,4,5\n"two\nlines",6\n', encoding="utf-8")
    df, _, _ = load_dataframe(str(path))
    assert df["b"].tolist() == [2, 6]
    # Row 3 is blank and row 4 was left out, but both still take up a row in Excel.
    assert source_row_numbers(str(path), len(df)) == [2, 5]
