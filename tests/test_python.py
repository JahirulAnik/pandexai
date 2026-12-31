"""The Python page: what cells can use, what they put out, and who may run them."""
import base64
import json
import os
import threading
import time

import pandas as pd
import pytest
from app_python import Notebooks
from app_workspace import Problem, Workspace

ORDERS = "order_id,ordered,channel,amount\n1,2024-01-05,Shop,10.5\n2,2024-01-09,Web,20\n3,2024-02-11,Web,30\n4,2024-03-02,Shop,5\n"


@pytest.fixture
def room(tmp_path):
    folder = tmp_path / "data"
    folder.mkdir()
    (folder / "orders.csv").write_text(ORDERS, encoding="utf-8")
    workspace = Workspace(folder)
    pages = Notebooks(workspace, home=str(tmp_path / "home"))
    pages.agree()
    page = pages.keep({"name": "Trying out"})

    def run(code, cell="a", run_id=None):
        return pages.run({"id": page["id"], "cell": cell, "code": code, "run": run_id or f"run-{time.monotonic_ns()}"})

    run.pages, run.page, run.folder, run.workspace = pages, page, folder, workspace
    yield run
    workspace.rest(everything=True)


def test_tables_texts_and_variables(room):
    first = room('orders = load("orders")\norders[orders.amount > 9]')
    table = first["parts"][0]["table"]
    assert [c["name"] for c in table["columns"]] == ["order_id", "ordered", "channel", "amount"] and [c["kind"] for c in table["columns"]] == ["number", "other", "other", "number"]
    assert table["heads"] == [[0], [1], [2]] and table["rows"][0] == [1, "2024-01-05", "Shop", 10.5] and table["row_count"] == 3
    assert first["names"] == [{"name": "orders", "what": "4 rows", "columns": ["order_id", "ordered", "channel", "amount"]}] and first["number"] == 1 and first["is_new"]
    second = room('print("one")\nshow(orders.groupby("channel")["amount"].sum())\nprint("two")\n6 * 7')  # what the first cell made is still there
    assert [next(iter(p)) for p in second["parts"]] == ["text", "table", "text", "text"] and second["parts"][1]["table"]["index"] == ["channel"] and second["parts"][1]["table"]["heads"] == [["Shop"], ["Web"]]
    assert [p["text"] for p in second["parts"] if "text" in p] == ["one\n", "two\n", "42\n"] and not second["is_new"]
    assert room("1 + 1;")["parts"] == [] and room("x = None\nx")["parts"] == []


def test_a_cell_can_be_long_and_print_much(room):
    parts = room("for i in range(60_000):\n    print(i)")["parts"]
    assert len(parts) == 1 and 100_000 <= len(parts[0]["text"]) < 101_000 and "There is more" in parts[0]["text"]
    assert room('import sys\nfor i in range(5):\n    sys.stderr.write(f"\\r{i} of 5")\nprint()')["parts"] == [{"text": "4 of 5\n"}]
    assert "UserWarning: careful" in room('import warnings\nwarnings.warn("careful")')["parts"][0]["text"]


@pytest.mark.parametrize(("code", "what", "line", "hint"), [
    ('orders = load("orders.csv")\n\norders["amuont"]', "amuont", 3, "Did you mean “amount”?"),
    ("x = 1 +", "SyntaxError", 1, None),
    ("def half(n):\n    return n / 0\n\nhalf(3)", "ZeroDivisionError", 2, None),
    ("ordres", "NameError", 1, "Run the cell first"),
    ('load("ordrs.csv")', "Did you mean 'orders.csv'?", 1, None),
    ('input("Name?")', "input() can't ask you anything", 1, None),
    ("!pip install something", "only works in Jupyter", None, None),
    ("import surely_not_there", "surely_not_there", 1, "well-known packages"),
])
def test_mistakes_say_where_and_why(room, code, what, line, hint):
    trouble = room(code)["parts"][-1]["error"]
    assert what in trouble["what"] and trouble.get("line") == line and (hint is None or hint in trouble["hint"]) and trouble["missing"] is None
    assert "pythoner.py" not in trouble["full"].split("\n")[1]


def test_what_a_cell_saves(room):
    answer = room('orders = load("orders.csv")\nsave(orders.groupby("channel")["amount"].sum(), "by channel")\nload("by channel")')
    assert answer["parts"][0] == {"saved": "by channel.csv", "rows": 2} and answer["parts"][1]["table"]["rows"] == [["Shop", 15.5], ["Web", 50]]
    assert (room.folder / "by channel.csv").read_text(encoding="utf-8").splitlines() == ["channel,amount", "Shop,15.5", "Web,50.0"]
    assert room.pages.origins()["by channel.csv"]["from"] == "Trying out"
    assert "error" not in room('save(orders.head(1), "by channel")')["parts"][0]  # its own file may be made again
    refused = room('save(orders, "orders")')["parts"][-1]["error"]["what"]
    assert "There already is a file 'orders.csv'" in refused and (room.folder / "orders.csv").read_text(encoding="utf-8") == ORDERS
    room('save(orders, "copy.xlsx")\nsave({"a": [1, 2]}, "../out/side")')
    assert len(pd.read_excel(room.folder / "copy.xlsx")) == 4 and (room.folder / "_out_side.csv").exists() and not (room.folder.parent / "out").exists()


def test_sql_asks_files_and_memory(room):
    pytest.importorskip("duckdb")
    assert room('sql("select channel, sum(amount) total from orders group by 1 order by 1")')["parts"][0]["table"]["rows"] == [["Shop", 15.5], ["Web", 50]]
    assert room('orders = load("orders").head(1)\nsql("select count(*) n from orders")')["parts"][0]["table"]["rows"] == [[1]]
    assert room('del orders\nsql("select count(*) n from orders")')["parts"][0]["table"]["rows"] == [[4]]


def test_charts_become_pictures(room):
    pytest.importorskip("matplotlib")
    parts = room('import matplotlib.pyplot as plt\nplt.plot([1, 3, 2])\nplt.show()\nprint("between")\nload("orders").plot.bar(x="channel", y="amount")')["parts"]
    assert [next(iter(p)) for p in parts] == ["picture", "text", "picture"] and base64.b64decode(parts[0]["picture"]).startswith(b"\x89PNG")
    assert [next(iter(p)) for p in room("figure, axes = plt.subplots()\naxes.plot([1, 2])\nfigure")["parts"]] == ["picture"]  # not twice


def test_a_missing_package_can_be_installed_if_it_is_well_known(room, monkeypatch):
    import app_python

    missing = room('raise ModuleNotFoundError("No module named \'sklearn\'", name="sklearn.linear_model")')["parts"][0]["error"]["missing"]
    assert missing == {"module": "sklearn", "package": "scikit-learn"}
    assert room('raise ImportError("Missing optional dependency \'Jinja2\'. DataFrame.style requires jinja2.")')["parts"][0]["error"]["missing"]["module"] == "jinja2"
    asked = []
    monkeypatch.setattr(app_python, "install_package", lambda package, _purpose: asked.append(package))
    room.pages.install({"module": "sklearn"})
    assert asked == ["scikit-learn"]
    for name in ("surely_not_there", "sklearn; rm", "--index-url=http://elsewhere.example"):
        with pytest.raises(Problem, match="well-known"):
            room.pages.install({"module": name})


def test_stopping_keeps_the_variables(room):
    room("kept = 5")
    done = {}
    thread = threading.Thread(target=lambda: done.update(room('import time\nprint("at work")\ntime.sleep(60)', run_id="slow-one")))
    thread.start()
    until = time.monotonic() + 20
    while "at work" not in room.pages.so_far({"run": "slow-one"})["text"] and time.monotonic() < until:
        time.sleep(0.05)
    assert "at work" in room.pages.so_far({"run": "slow-one"})["text"]
    room.pages.stop({"run": "slow-one"})
    thread.join(10)
    assert done["stopped"] and not done.get("gone") and room("kept")["parts"] == [{"text": "5\n"}]
    assert os.listdir(room.folder / ".pandex" / "app" / "incoming") == []


def test_a_cell_that_does_not_listen_is_ended(room, monkeypatch):
    import app_python

    monkeypatch.setattr(app_python, "PATIENCE", 0.5)
    room("kept = 5")
    done = {}
    code = "import time\nprint('stubborn')\nwhile True:\n    try:\n        time.sleep(1)\n    except KeyboardInterrupt:\n        pass"
    thread = threading.Thread(target=lambda: done.update(room(code, run_id="stubborn")))
    thread.start()
    until = time.monotonic() + 20
    while not room.pages.so_far({"run": "stubborn"})["text"] and time.monotonic() < until:
        time.sleep(0.05)
    room.pages.stop({"run": "stubborn"})
    thread.join(10)
    assert done["stopped"] and done["gone"] and "NameError" in room("kept")["parts"][0]["error"]["what"]
    assert room.pages.public()["seen"][room.page["id"]]["a"]["is_new"]


def test_a_process_that_dies_is_no_end(room):
    gone = room("import os\nos._exit(3)")
    assert gone["gone"] and "its process has ended" in gone["parts"][0]["error"]["what"] and room("1 + 1")["parts"] == [{"text": "2\n"}]
    assert room("exit()")["parts"] == []


def test_nothing_runs_without_a_yes(tmp_path):
    workspace = Workspace(tmp_path)
    pages = Notebooks(workspace, home=str(tmp_path / "home"))
    page = pages.keep({"cells": [{"id": "a", "code": "open('made.txt', 'w').close()"}]})
    message = {"id": page["id"], "cell": "a", "code": "open('made.txt', 'w').close()", "run": "first"}
    with pytest.raises(Problem, match="may run in this folder"):
        pages.run(message)
    pages.agree()
    other = Workspace(tmp_path / "other")
    assert pages.is_agreed and not Notebooks(other, home=str(tmp_path / "home")).is_agreed  # each folder is asked about once
    assert not (tmp_path / "made.txt").exists()
    for wrong, why in (({"id": "nowhere"}, "isn't here"), ({"run": "../../outside"}, "doesn't know"), ({"code": "#" * 200_001}, "too long")):
        with pytest.raises(Problem, match=why):
            pages.run({**message, **wrong})


def test_the_folder_cannot_put_itself_before_python(room):
    (room.folder / "pandas.py").write_text("raise SystemError('planted')", encoding="utf-8")
    (room.folder / "clean.py").write_text("mine = 'yes'", encoding="utf-8")
    assert room("import pandas\npandas.__name__")["parts"] == [{"text": "'pandas'\n"}]
    assert room("import clean\nclean.mine")["parts"] == [{"text": "'yes'\n"}]  # but its own modules can be used
    assert room.workspace.ask("sql", {"do": "tables"})["tables"]  # and the other helpers don't look there at all


def test_pages_are_kept(room):
    pages, page = room.pages, room.page
    kept = pages.keep({"id": page["id"], "cells": [{"id": "a", "code": "1"}, {"id": "b", "code": 'load("orders.csv")'}]})
    assert kept["cells"][1]["code"] == 'load("orders.csv")' and pages.keep({})["name"] == "Page 1"
    file = pages.for_jupyter({"id": page["id"]})["file"]
    notebook = json.loads((room.folder / file).read_text(encoding="utf-8"))
    assert file == "Trying out.ipynb" and notebook["nbformat"] == 4 and "".join(notebook["cells"][2]["source"]) == 'load("orders.csv")'
    assert pages.for_jupyter({"id": page["id"]})["file"] == "Trying out 2.ipynb"
    room("kept = 5")
    removed = pages.remove(page["id"])["removed"]
    assert [p["name"] for p in pages.public()["pages"]] == ["Page 1"] and page["id"] not in pages.public()["names"]
    pages.put_back(removed)
    assert pages.public()["pages"][-1]["cells"] == removed["cells"]


def test_begin_anew(room):
    room("kept = 5")
    room.pages.begin_anew(room.page["id"])
    again = room("kept", cell="b")
    assert "NameError" in again["parts"][0]["error"]["what"] and again["number"] == 1 and list(room.pages.public()["seen"][room.page["id"]]) == ["b"]


def test_the_chat_has_no_way_to_run_code():
    import app_chat

    assert not any(word in json.dumps(app_chat.TOOLS).lower() for word in ("python", "notebook"))
