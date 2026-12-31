import ast
import base64
import builtins
import difflib
import importlib
import io
import linecache
import logging
import os
import re
import signal
import sys
import threading
import time
import traceback
import types
import warnings

import numpy as np
import pandas as pd
from app_helper import SCRIPTS, serve
from clean import friendly_error_message, missing_package
from extras import EXTRAS, WELL_KNOWN, need
from loaders import load_dataframe
from sql import Files, _exact, find_tables, rows_of
from storage import write_file

# The process in which the cells of a Python page run, and what they can use: load, save, show and sql.
# It runs with the rights of the person, like every program that they start. Only the button "Run" in
# the app's own window gets here. The chat has no way to.

MOST_TEXT, MOST_ROWS, MOST_COLUMNS, MOST_PICTURES, MOST_NAMES = 100_000, 200, 60, 20, 60

class Room:
    """The variables of one page. They stay there from one cell to the next, until the page is started anew."""

    def __init__(self):
        self.folder, self.count, self.lock = os.getcwd(), 0, threading.Lock()
        self.files, self.is_running, self.parts, self.made = None, False, [], []
        self.module = types.ModuleType("__main__")
        self.names = self.module.__dict__
        self.given = {"pd": pd, "np": np, "load": self.load, "save": self.save, "show": self.show, "display": self.show, "sql": self.sql, "input": _no_input}
        self.names.update(self.given)
        sys.modules["__main__"] = self.module  # what a cell defines can be found again by its name

    # ---------------------------------------------------------------- what a cell can use

    def load(self, name, sheet=None):
        """A file of this folder as a table: load("orders.csv"), or load("book.xlsx", sheet="March")."""
        wanted, tables = f"{name}::{sheet}" if sheet else str(name), find_tables(self.folder)
        path = next((p for n, p in tables.items() if wanted.lower() in (p.lower(), n.lower(), os.path.splitext(p)[0].lower())), None)
        if path is None and os.path.isfile(wanted.split("::")[0]):
            path = wanted
        if path is None:
            near = difflib.get_close_matches(wanted.lower(), {p.lower(): p for p in tables.values()}, 1, 0.5)
            known = [next(p for p in tables.values() if p.lower() == near[0])] if near else list(tables.values())[:8]
            raise FileNotFoundError(f"There is no file '{wanted}' in this folder." + (f" Did you mean '{known[0]}'?" if near else f" There is: {', '.join(known)}." if known else ""))
        try:
            return _exact(load_dataframe(os.path.join(self.folder, path))[0])[0]
        except Exception as e:
            raise ValueError(friendly_error_message(e, path)) from e

    def save(self, table, name="result"):
        """Puts a table into the folder as a file, where dashboards and everything else can use it."""
        if isinstance(table, pd.Series):
            table = table.to_frame(table.name if table.name is not None else "value")
        table = table if isinstance(table, pd.DataFrame) else pd.DataFrame(table)
        index = table.index
        if index.nlevels > 1 or index.name is not None or not (len(index) == 0 or pd.api.types.is_integer_dtype(index)):
            table = table.reset_index()
        if table.columns.nlevels > 1:
            table = table.set_axis([_joined(c) for c in table.columns], axis=1)
        stem, extension = os.path.splitext(re.sub(r'[\x00-\x1f<>:"/\\|?*]', "_", str(name)).strip(" ."))
        if extension.lower() not in (".csv", ".xlsx", ".parquet"):
            stem, extension = stem + extension, ".csv"
        file = f"{stem or 'result'}{extension.lower()}"
        known = {n.lower(): n for n in os.listdir(self.folder)}
        if file.lower() in known and known[file.lower()] not in self.made:
            raise FileExistsError(f"There already is a file '{known[file.lower()]}'. Choose another name, because save() never writes over a file that it hasn't made.")
        path = os.path.join(self.folder, file)
        if extension.lower() == ".csv":
            table.to_csv(path, index=False, encoding="utf-8")
        elif extension.lower() == ".xlsx":
            table.to_excel(path, index=False)
        else:
            connection = need("duckdb").connect()
            connection.register("made", table)
            connection.execute("COPY made TO '{}' (FORMAT parquet)".format(path.replace("'", "''")))
            connection.close()
        self.made.append(file)
        self.parts.append({"saved": file, "rows": len(table)})

    def show(self, *things):
        """Shows tables, charts and everything else, also in the middle of a cell."""
        for thing in things:
            self.parts.extend(self._seen(thing))

    def sql(self, query):
        """The answer to a question in SQL as a table. It can ask the files, and the tables in memory."""
        self.files = self.files or Files(self.folder)
        words = {word.lower() for word in re.findall(r"\w+", str(query))}
        return self.files.ask(str(query), given={name: value for name, value in self.names.items() if isinstance(value, pd.DataFrame) and name.lower() in words})[0]

    # ---------------------------------------------------------------- running a cell

    def run(self, job):
        importlib.invalidate_caches()  # something may have been installed a moment ago
        self.count += 1
        self.parts, self.made, started = [], list(job["mine"]), time.perf_counter()
        name, code = f"<cell {self.count}>", job["code"]
        linecache.cache[name] = (len(code), None, code.splitlines(keepends=True), name)
        printed, done = _Printed(self), threading.Event()
        watcher = threading.Thread(target=self._watch, args=(job, printed, done), daemon=True)
        before = sys.stdout, sys.stderr, warnings.showwarning
        sys.stdout = sys.stderr = printed
        warnings.showwarning = lambda message, category, *_more: printed.write(f"{category.__name__}: {message}\n")
        signal.signal(signal.SIGINT, signal.default_int_handler)
        answer = {"number": self.count, "stopped": False}
        try:
            try:
                self.is_running = True
                watcher.start()
                self._do(code, name)
                self.show_pictures()
            finally:
                with self.lock:
                    self.is_running = False
        except KeyboardInterrupt:
            answer["stopped"] = True
        except SystemExit:
            pass
        except BaseException as e:  # noqa: BLE001 - whatever a cell raises is shown to the person who wrote it
            self.parts.append({"error": self._trouble(e)})
        finally:
            sys.stdout, sys.stderr, warnings.showwarning = before
            done.set()
            watcher.join()
        return {**answer, "parts": self.parts, "seconds": time.perf_counter() - started, "names": self._known()}

    def _do(self, code, name):
        if odd := re.search(r"^\s*[!%].*", code, re.MULTILINE):
            if not odd[0].strip().startswith("%matplotlib"):
                try:
                    ast.parse(code)
                except SyntaxError:
                    raise ValueError(f"“{odd[0].strip()}” only works in Jupyter. Lines that begin with ! or % are no Python.") from None
            code = re.sub(r"^\s*%matplotlib.*", "", code, flags=re.MULTILINE)
        tree = ast.parse(code, name)
        last = tree.body.pop() if tree.body and isinstance(tree.body[-1], ast.Expr) else None
        exec(compile(tree, name, "exec"), self.names)  # noqa: S102 - this is what the page is for
        if last is not None:
            value = eval(compile(ast.Expression(last.value), name, "eval"), self.names)  # noqa: S307
            if value is not None and not code.rstrip().endswith(";"):
                self.show(value)

    def _watch(self, job, printed, done):
        """Hands on what was printed while the cell still runs, and interrupts it when somebody wants that."""
        told = ""
        while not done.wait(0.25):
            if os.path.exists(job["stop"]):
                with self.lock:
                    if self.is_running:
                        _interrupt()
                return
            if (text := printed.text[-4000:]) != told:
                try:
                    write_file(job["live"], text)
                    told = text
                except OSError:
                    pass  # it is being read at this moment, and the next round comes soon

    # ---------------------------------------------------------------- what is shown

    def _seen(self, thing):
        if hasattr(thing, "data") and type(thing).__name__ == "Styler":
            thing = thing.data
        if type(thing).__module__.split(".")[0] in ("polars", "pyarrow") and hasattr(thing, "to_pandas"):
            thing = thing.to_pandas()
        if isinstance(thing, pd.Series):
            thing = thing.to_frame(thing.name if thing.name is not None else "")
        if isinstance(thing, pd.DataFrame):
            return [_table(thing)]
        if _is_drawing(thing):  # the picture itself comes at the end of the cell, or with plt.show()
            return self._picture(thing) if hasattr(thing, "savefig") else []
        if callable(draw := getattr(thing, "_repr_png_", None)) and isinstance(data := draw(), bytes):
            return [_png(data)]
        return [{"text": f"{repr(thing)[:MOST_TEXT]}\n"}]

    def show_pictures(self):
        """Every chart that was drawn and not shown yet."""
        plots = sys.modules.get("matplotlib.pyplot")
        for number in plots.get_fignums() if plots else []:
            self.parts.extend(self._picture(plots.figure(number)))

    def _picture(self, figure):
        sys.modules["matplotlib.pyplot"].close(figure)
        if not figure.get_axes() and not figure.texts or sum("picture" in p for p in self.parts) >= MOST_PICTURES:
            return []
        box = io.BytesIO()
        figure.savefig(box, format="png", bbox_inches="tight", pad_inches=0.12)
        return [_png(box.getvalue())]

    def _known(self):
        """What is in memory, for the list beside the cells."""
        found = []
        for name, value in self.names.items():
            if name.startswith("_") or self.given.get(name) is value or isinstance(value, types.ModuleType):
                continue
            if isinstance(value, pd.DataFrame):
                found.append({"name": name, "what": f"{len(value):,} rows", "columns": [str(c) for c in value.columns[:100]]})
            else:
                size = f", {len(value):,}" if isinstance(value, (list, tuple, dict, set, pd.Series, np.ndarray)) and np.ndim(value) else ""
                small = isinstance(value, (int, float, str, bool)) or value is None
                found.append({"name": name, "what": repr(value)[:40] if small else f"{type(value).__name__}{size}"})
        return found[-MOST_NAMES:]

    # ---------------------------------------------------------------- what went wrong

    def _trouble(self, error):
        frames, steps = error.__traceback__, [f for f in traceback.extract_tb(error.__traceback__) if f.filename.startswith("<cell ")]
        while frames and not frames.tb_frame.f_code.co_filename.startswith("<cell "):
            frames = frames.tb_next
        if isinstance(error, SyntaxError) and str(error.filename or "").startswith("<cell "):
            where = {"line": error.lineno, "code": (error.text or "").rstrip("\n")}
        else:
            here = next((f for f in reversed(steps) if f.filename == f"<cell {self.count}>"), None)
            where = {"line": here.lineno, "code": here.line} if here else {}
        kind = type(error).__name__
        what = str(error).splitlines()[0][:600] if str(error) else ""
        if isinstance(error, SyntaxError):
            what = error.msg
        if not isinstance(error, (ValueError, FileNotFoundError, FileExistsError)) or not what:
            what = f"{kind}: {what}" if what else kind
        full = "".join(traceback.format_exception(type(error), error.with_traceback(frames), frames))
        return {"what": what, **where, "hint": self._hint(error), "full": full[-20_000:], "missing": _missing(error)}

    def _hint(self, error):
        if isinstance(error, KeyError) and error.args and isinstance(error.args[0], str):
            tables = [(name, [str(c) for c in value.columns]) for name, value in self.names.items() if isinstance(value, pd.DataFrame) and not name.startswith("_")]
            columns = list(dict.fromkeys(c for _name, found in tables for c in found))
            by_letters, wanted = {c.lower().strip(): c for c in columns}, error.args[0].removeprefix("Column not found: ")
            near = difflib.get_close_matches(wanted.lower().strip(), by_letters, 1, 0.6)
            if near:
                return f"There is no “{wanted}”. Did you mean “{by_letters[near[0]]}”?"
            if len(tables) == 1:
                return f"The columns of {tables[0][0]} are: {', '.join(tables[0][1][:20])}."
        if isinstance(error, NameError) and getattr(error, "name", None):
            near = difflib.get_close_matches(error.name, [*self.names, *dir(builtins)], 1, 0.7)
            return f"Did you mean “{near[0]}”?" if near else "Run the cell first that makes it. The variables are gone after a new start."
        if isinstance(error, ModuleNotFoundError) and not _missing(error):
            return f'It isn\'t one of the well-known packages that PandexAI installs for you. If you trust it, type this into a terminal: "{sys.executable}" -m pip install {error.name}'
        return None


def _no_input(*_question):
    raise RuntimeError("input() can't ask you anything here. Write the value into the cell.")


def _interrupt():
    """Like Ctrl C, from another thread."""
    if os.name == "nt":
        signal.raise_signal(signal.SIGINT)
    else:
        signal.pthread_kill(threading.main_thread().ident, signal.SIGINT)


class _Printed(io.TextIOBase):
    """Takes what a cell prints, up to a size that a page can still show."""

    encoding = "utf-8"

    def __init__(self, room):
        self.room, self.text, self.is_full = room, "", False

    def writable(self):
        return True

    def write(self, text):
        if not self.is_full:
            free, parts = MOST_TEXT - len(self.text), self.room.parts
            self.is_full = len(text) > free
            seen = text[:free] + "\nThere is more, but this is the most that is shown.\n" if self.is_full else text
            self.text += seen
            if not parts or "text" not in parts[-1]:
                parts.append({"text": ""})
            parts[-1]["text"] += seen
            if "\r" in seen:  # a line that is written again and again, such as a bar that grows, is there once
                parts[-1]["text"] = re.sub(r"[^\n]*\r(?!\n)", "", parts[-1]["text"])
        return len(text)


def _joined(name):
    return " / ".join(str(part) for part in name if str(part)) if isinstance(name, tuple) else str(name)


def _table(frame):
    part = frame.iloc[:MOST_ROWS, :MOST_COLUMNS]
    heads = part.index.to_frame(index=False)
    kinds = ["number" if pd.api.types.is_numeric_dtype(part.iloc[:, i]) and not pd.api.types.is_bool_dtype(part.iloc[:, i]) else "other" for i in range(len(part.columns))]
    return {
        "table": {
            "index": ["" if n is None else str(n) for n in part.index.names], "heads": rows_of(heads, 0, MOST_ROWS), "columns": [{"name": _joined(c), "kind": k} for c, k in zip(part.columns, kinds)], "rows": rows_of(part, 0, MOST_ROWS),
            "row_count": len(frame), "column_count": len(frame.columns),
        },
    }


def _png(data):
    return {"picture": base64.b64encode(data).decode("ascii")}


def _is_drawing(thing):
    """Something of matplotlib, or a list of such things, as plt.plot() returns it."""
    if isinstance(thing, (list, tuple, np.ndarray)) and len(thing):
        return _is_drawing(thing[-1])
    return any(cls.__module__.split(".")[0] in ("matplotlib", "seaborn") for cls in type(thing).__mro__)


def _missing(error):
    """The well-known package that is needed, if that is the trouble: {module, package}."""
    if module := missing_package(error).get("needs"):
        return {"module": module, "package": EXTRAS[module][0]} if module in WELL_KNOWN else None
    if not isinstance(error, ImportError):
        return None
    name = (getattr(error, "name", None) or "").split(".")[0]
    # pandas says it in its own words when it needs another package for something.
    found = name if name in WELL_KNOWN else next((m for m in WELL_KNOWN if re.search(rf"\b{m}\b", str(error), re.IGNORECASE)), None)
    return {"module": found, "package": re.split("[<>=]", WELL_KNOWN[found])[0]} if found else None


def _jobs():
    """Python finds its own modules first, then those of the folder, and PandexAI's at the very end."""
    for name, module in list(sys.modules.items()):
        if os.path.dirname(getattr(module, "__file__", None) or "") == SCRIPTS:
            del sys.modules[name]
    sys.path[:] = [*(p for p in sys.path if os.path.abspath(p or ".") not in (SCRIPTS, os.getcwd())), os.getcwd(), SCRIPTS]
    os.environ["MATPLOTLIBRC"] = os.path.join(SCRIPTS, "matplotlibrc")
    os.environ.pop("MPLBACKEND", None)
    logging.getLogger("matplotlib").setLevel(logging.ERROR)  # the first chart ever would tell about its fonts
    room = Room()
    sys.modules["pandexai_room"] = types.SimpleNamespace(room=room)  # for what draws the charts, in drawn.py
    return {"python": room.run}


def begin():
    serve(_jobs)
