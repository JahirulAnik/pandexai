import json
import os
import subprocess
import sys
import threading
import time

# A process of its own that works for the app and stays there between two jobs. So a file that was
# read, or a database somebody signed in to, doesn't have to be opened again for every click. One job
# per line comes in, and one answer per line goes out.

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
IDLE_SECONDS = 15 * 60
# The variables of a Python page took somebody time to make, so they stay for longer.
IDLE_SECONDS_WITH_VARIABLES = 4 * 3600
# "python -c" would look for every module in the folder with the data first. A folder from somebody else
# could have a pandas.py in it, so PandexAI's own folder takes that place.
BEGIN = "import sys; sys.path[0] = sys.argv[1]; import {0}; {0}.{1}()"


class Helper:
    """The app's side of it."""

    def __init__(self, folder, holds_variables=False):
        self.folder, self.lock, self.holds_variables = folder, threading.Lock(), holds_variables
        self.process, self.used = None, time.monotonic()

    def ask(self, job, started=lambda process: None):
        """Returns the answer, or None if the process ended before there was one."""
        with self.lock:
            if self.process is None or self.process.poll() is not None:
                settings = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
                begin = BEGIN.format("pythoner", "begin") if self.holds_variables else BEGIN.format("app_helper", "serve")
                line = [sys.executable, "-X", "utf8", "-c", begin, SCRIPTS]
                self.process = subprocess.Popen(line, cwd=self.folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **settings)
            started(self.process)
            try:
                self.process.stdin.write(json.dumps(job).encode("ascii") + b"\n")
                self.process.stdin.flush()
                answer = self.process.stdout.readline()
            except OSError:
                answer = b""
            self.used = time.monotonic()
            if not answer:
                self.process.kill()
                self.process.wait()
                self.process = None
                return None
            return json.loads(answer)

    def rest(self):
        """Ends the process if nobody has needed it for a while."""
        if self.process and time.monotonic() - self.used > (IDLE_SECONDS_WITH_VARIABLES if self.holds_variables else IDLE_SECONDS) and self.lock.acquire(blocking=False):
            try:
                self.close()
            finally:
                self.lock.release()

    def close(self):
        process, self.process = self.process, None
        if process and process.poll() is None:
            process.kill()
            process.wait()


# ---------------------------------------------------------------- in the process itself


def _look(job):
    from sources import look

    return look(job["source"], job.get("connection"), job.get("secret"))


def _fetch(job):
    from sources import fetch

    return fetch(job["source"], job["to"], job.get("connection"), job.get("secret"))


# The files of this folder as tables, and the last answer of every worksheet. Sorting it, or looking at
# one of its columns, doesn't ask again.
FILES = {}
ANSWERS = {}
MOST_FROM_A_DATABASE = 10_000


def _files():
    from sql import Files

    if "here" not in FILES:
        FILES["here"] = Files(os.getcwd())
    return FILES["here"]


def _tables(job):
    from sql import find_tables

    return {"tables": [{"name": name, "file": path} for name, path in find_tables(os.getcwd()).items()]}


def _query(job):
    from sql import frame_of, rows_of

    started = time.perf_counter()
    if job.get("connection"):
        from sources import run_query

        limit, notes = MOST_FROM_A_DATABASE, []
        frame, columns, is_cut = run_query({"query": job["query"]}, job["connection"], job["secret"], limit, lambda cursor: frame_of(cursor, limit))
    else:
        frame, columns, is_cut, _used, notes = _files().ask(job["query"])
        limit = len(frame)
    ANSWERS.pop(job.get("sheet"), None)
    ANSWERS[job.get("sheet")] = (frame, columns)
    while len(ANSWERS) > 8:
        ANSWERS.pop(next(iter(ANSWERS)))
    return {"columns": columns, "rows": rows_of(frame, 0, 200), "row_count": len(frame), "seconds": time.perf_counter() - started, "notes": notes, **({"limited_to": limit} if is_cut else {})}


def _answer(job):
    if job.get("sheet") not in ANSWERS:
        raise ValueError("This answer isn't here any more. Run the query again.")
    return ANSWERS[job["sheet"]]


def _rows(job):
    from sql import rows_of

    frame, columns = _answer(job)
    if job.get("sort"):
        values = frame[job["sort"]]
        key = None if next(c for c in columns if c["name"] == job["sort"])["kind"] != "text" else lambda v: v.astype("string").str.lower()
        frame = frame.loc[values.sort_values(ascending=not job.get("descending"), kind="stable", na_position="last", key=key).index]
        ANSWERS[job["sheet"]] = (frame, columns)
    return {"rows": rows_of(frame, int(job.get("first") or 0), 200)}


def _chart(job):
    """The answer as a chart. The page can change it, because it holds the whole answer."""
    from dashboard import chart_page

    frame, _columns = _answer(job)
    page, line = chart_page(frame, job.get("chart"), job.get("color"))
    return {"page": page, "chart": line}


def _qualified(job):
    """The line of a chart as another dashboard understands it, in which the answer is one of several tables."""
    from visuals import parse_visual, prepare, visual_line

    frame, _columns = _answer(job)
    table, name = prepare(frame), job["name"]
    return {"line": visual_line(parse_visual(job["chart"], *table), lambda column: f"{name}.{column}", f'number of rows in "{name}"')}


def _column(job):
    from sql import column_facts

    frame, columns = _answer(job)
    kind = next((c["kind"] for c in columns if c["name"] == job["column"]), None)
    if kind is None:
        raise ValueError(f"The answer has no column '{job['column']}'.")
    return column_facts(frame[job["column"]], kind)


# The file that is being prepared: what it is, and the table after every step.
PREPARING = {"file": None, "chain": []}


def _open_other(known):
    from prepare import open_exactly

    def look(name):
        if name not in known:
            raise ValueError(f"There is no file '{name}' in this folder.")
        if name not in PREPARING["others"]:
            PREPARING["others"][name] = open_exactly(name.replace("/", os.sep))
        return PREPARING["others"][name]

    return look


def _prepare(job):
    """Does the steps, but only those that weren't done a moment ago."""
    from prepare import open_exactly
    from preparer import do_step
    from sql import rows_of

    if PREPARING["file"] != (job["file"], job["marks"], job["others"]):
        PREPARING.update(file=(job["file"], job["marks"], job["others"]), others={}, chain=[(None, open_exactly(job["file"].replace("/", os.sep)), None)])
    chain, steps, failed = PREPARING["chain"], job["steps"], None
    same = 0
    while same < len(steps) and same + 1 < len(chain) and chain[same + 1][0] == steps[same]:
        same += 1
    del chain[same + 1:]
    for number in range(same, len(steps)):
        try:
            table, note = do_step(chain[-1][1], steps[number], _open_other(job["others"]))
        except ValueError as e:
            failed = {"step": number, "why": str(e)}
            break
        chain.append((steps[number], table, note))
    table = _table_after(job.get("until"))
    return {
        "columns": [{"name": str(c), "kind": _kind(table[c]), "blank": int(table[c].isna().sum())} for c in table.columns[:200]], "column_count": len(table.columns),
        "rows": rows_of(table[table.columns[:200]], 0, 100), "row_count": len(table), "failed": failed,
        "steps": [{"row_count": len(t), "column_count": len(t.columns), "note": note} for _step, t, note in chain],
    }


def _table_after(until):
    chain = PREPARING["chain"]
    return chain[len(chain) - 1 if until is None else min(int(until), len(chain) - 1)][1]


def _kind(column):
    from formula import kind_of_values

    kind = kind_of_values(column)
    return "text" if kind == "blank" else kind


def _prepared_column(job):
    from sql import column_facts

    table = _table_after(job.get("until"))
    if job["column"] not in table:
        raise ValueError(f"There is no column '{job['column']}' any more.")
    return column_facts(table[job["column"]], _kind(table[job["column"]]))


def _linked(job):
    from app_links import linked

    return linked(job)


def _store(job):
    from clean import open_table
    from saving import save_table

    return save_table(job["connection"], job["secret"], job["schema"], job["table"], open_table(job["file"])[0], job["how"])


def _watch(job):
    from watch import watched

    return watched(job["file"], job["what"], job["only"], job["per"], job["given"])


def _figure(job):
    from dashboard import figure_page

    return figure_page(job["file"], job["name"], job["formula"], job["given"], job["color"] or None)


def _pivot(job):
    from pivot import open_pivot

    return open_pivot(job["file"], job["line"], job["filters"], job["given"], job["color"] or None)


def _behind(job):
    from pivot import rows_behind

    return rows_behind(job["file"], job["measure"], job["conditions"], job["given"], job.get("save"))


JOBS = {
    "pivot": _pivot, "behind": _behind,
    "linked": _linked, "watch": _watch, "store": _store, "figure": _figure,
    "prepare": _prepare, "prepared column": _prepared_column,
    "look": _look, "fetch": _fetch, "tables": _tables, "columns": lambda job: _files().columns(job["table"]), "query": _query, "rows": _rows, "column": _column, "chart": _chart, "qualified": _qualified,
}


def serve(jobs=lambda: JOBS):
    # Whatever a driver prints must not get between the answers, and nobody else may read the jobs.
    answers = os.fdopen(os.dup(1), "w", encoding="ascii", newline="\n")
    wanted = os.fdopen(os.dup(0), encoding="ascii")
    os.dup2(2, 1)
    with open(os.devnull) as nothing:
        os.dup2(nothing.fileno(), 0)
    import sources
    from clean import friendly_error_message, json_safe, missing_package

    sources.KEPT, known = {}, jobs()
    for line in wanted:
        job = json.loads(line)
        try:
            answer = known[job["do"]](job)
        except Exception as e:  # noqa: BLE001 - the app tells the person, and the next job may work
            answer = {"error": friendly_error_message(e, "this file"), **missing_package(e)}
        answers.write(json.dumps(json_safe(answer)) + "\n")
        answers.flush()
