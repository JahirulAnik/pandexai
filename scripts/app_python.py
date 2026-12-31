import json
import os
import re
import secrets
import time

from app_sources import _file_name as file_name
from app_workspace import Problem, _install, one_line
from extras import EXTRAS, WELL_KNOWN, install_package
from storage import Drawer, read_json, write_file, write_json

# The Python pages: cells with code that a person writes and runs. What a cell does happens in a process
# of its own (pythoner.py), with the rights of the person. Nothing runs by itself, nothing here can be
# reached by the chat, and in a folder that is new the person is asked first, because its pages may be
# from somebody else.

MOST_CODE, MOST_CELLS = 200_000, 300
PATIENCE = 4  # so many seconds a cell has to end by itself after "Stop". Then its process is ended.
# What makes the cells work in Jupyter too.
FOR_JUPYTER = '''# These four are there by themselves in PandexAI.
import numpy as np
import pandas as pd


def load(name, sheet=None):
    name = str(name).split("::")[0]
    return pd.read_excel(name, sheet_name=sheet or 0) if name.lower().endswith((".xlsx", ".xls", ".ods")) else pd.read_parquet(name) if name.endswith(".parquet") else pd.read_csv(name, sep=None, engine="python")


def save(table, name="result"):
    table.to_csv(name if name.endswith(".csv") else f"{name}.csv")


show = display'''


class Notebooks:
    def __init__(self, workspace, home=None):
        self.workspace, self.trusted = workspace, Drawer("python.json", home)
        self.file = os.path.join(workspace.store, "python.json")
        self.seen = {}  # {page: {cell: what it has put out}}, until the app is closed
        self.names = {}  # {page: its variables}

    # ---------------------------------------------------------------- the pages

    def _kept(self):
        return {"pages": [], "made": {}, **read_json(self.file, {})}

    def public(self):
        return {"pages": self._kept()["pages"], "seen": self.seen, "names": {k: v for k, v in self.names.items() if self._helper(k)}, "agreed": self.is_agreed}

    @property
    def is_agreed(self):
        return os.path.normcase(self.workspace.folder) in self.trusted.read().get("folders", [])

    def agree(self):
        kept = self.trusted.read()
        self.trusted.write({**kept, "folders": sorted({*kept.get("folders", []), os.path.normcase(self.workspace.folder)})})
        return {"agreed": True}

    def keep(self, message):
        """Saves a page, or makes a new one if it has no id yet."""
        with self.workspace.lock:
            kept = self._kept()
            page = next((p for p in kept["pages"] if p["id"] == message.get("id")), None)
            if page is None:
                numbers = [int(m[1]) for p in kept["pages"] if (m := re.fullmatch(r"Page (\d+)", p["name"]))]
                page = {"id": secrets.token_hex(4), "name": f"Page {max(numbers, default=0) + 1}", "cells": []}
                kept["pages"].append(page)
            if one_line(message.get("name", "")):
                page["name"] = one_line(message["name"], 60)
            if "cells" in message:
                cells = [{"id": str(c["id"])[:40], "code": str(c["code"])} for c in message["cells"][:MOST_CELLS]]
                if sum(len(c["code"]) for c in cells) > MOST_CODE * 10:
                    raise Problem("This page is too long. Begin a new one.")
                page["cells"] = cells
            write_json(self.file, kept)
            return page

    def remove(self, page_id):
        with self.workspace.lock:
            kept = self._kept()
            removed = next((p for p in kept["pages"] if p["id"] == page_id), None)
            kept["pages"] = [p for p in kept["pages"] if p["id"] != page_id]
            write_json(self.file, kept)
        self.begin_anew(page_id)
        return {"removed": removed}

    def put_back(self, page):
        with self.workspace.lock:
            kept = self._kept()
            kept["pages"].append({k: page[k] for k in ("id", "name", "cells")})
            write_json(self.file, kept)
            return {}

    # ---------------------------------------------------------------- running a cell

    def _helper(self, page_id):
        helper = self.workspace.helpers.get(f"python {page_id}")
        return helper if helper and helper.process and helper.process.poll() is None else None

    def _paths(self, run_id):
        """Where a cell that is running tells what it prints, and where it is told to stop."""
        if not re.fullmatch(r"[\w-]{4,60}", str(run_id)):
            raise Problem("PandexAI doesn't know this action.")
        place = os.path.join(self.workspace.store, "incoming")
        os.makedirs(place, exist_ok=True)
        return {what: os.path.join(place, f"{run_id}.{what}") for what in ("live", "stop")}

    def run(self, message):
        page_id, cell, code = str(message["id"]), str(message["cell"])[:40], str(message["code"])
        if not self.is_agreed:
            raise Problem("Say first that code may run in this folder.")
        if not any(p["id"] == page_id for p in self._kept()["pages"]):
            raise Problem("This page isn't here any more.")
        if len(code) > MOST_CODE:
            raise Problem("This cell is too long. Split it into several ones.")
        paths, was_there = self._paths(message["run"]), bool(self._helper(page_id))
        for file in self.workspace.files():
            if file["id"] in code:
                self.workspace.refresh(file["id"])  # a clean version follows its original first
        try:
            answer = self.workspace.ask(f"python {page_id}", {"do": "python", "code": code, "mine": sorted(self._made()), **paths}, message["run"])
        except Problem as e:
            answer = {"parts": [], "gone": True, "stopped": str(e) == "Stopped.", "names": []}
            if not answer["stopped"]:
                answer["parts"] = [{"error": {"what": "This cell was more than Python could take, and its process has ended. Maybe there wasn't enough memory."}}]
        finally:
            for path in paths.values():
                if os.path.exists(path):
                    os.remove(path)
        self._remember(page_id, [p["saved"] for p in answer["parts"] if "saved" in p])
        answer["is_new"] = not was_there
        self.names[page_id] = answer.pop("names")
        if not was_there or answer.get("gone"):  # what is still shown is from variables that aren't there any more
            for old in self.seen.get(page_id, {}).values():
                old["is_old"] = True
        self.seen.setdefault(page_id, {})[cell] = answer
        return {**answer, "names": self.names[page_id]}

    def so_far(self, message):
        """What a cell has printed while it is still running."""
        try:
            with open(self._paths(message["run"])["live"], encoding="utf-8") as f:
                return {"text": f.read()}
        except OSError:
            return {"text": ""}

    def stop(self, message):
        """Interrupts a cell, and everything in memory stays. Only if it doesn't listen, its process is ended."""
        run_id = message["run"]
        write_file(self._paths(run_id)["stop"], "stop")
        until = time.monotonic() + PATIENCE
        while run_id in self.workspace.running and time.monotonic() < until:
            time.sleep(0.05)
        if run_id in self.workspace.running:
            self.workspace.stop(run_id)
        return {}

    def begin_anew(self, page_id):
        """Forgets all variables of a page."""
        helper = self.workspace.helpers.pop(f"python {page_id}", None)
        if helper:
            helper.close()
        self.seen.pop(page_id, None)
        self.names.pop(page_id, None)
        return {}

    def install(self, message):
        """Adds a package that a cell needs. Only well-known ones, see extras.py."""
        module = message["module"]
        if module not in WELL_KNOWN:
            raise Problem("PandexAI only installs well-known packages.")
        if module in EXTRAS:
            _install(module)
            return {}
        try:
            install_package(WELL_KNOWN[module], "This cell")
        except ValueError as e:
            raise Problem(str(e)) from e
        return {}

    # ---------------------------------------------------------------- the files that were made here

    def _made(self):
        return {f: p for f, p in self._kept()["made"].items() if os.path.exists(os.path.join(self.workspace.folder, f))}

    def _remember(self, page_id, files):
        if files:
            with self.workspace.lock:
                write_json(self.file, {**self._kept(), "made": {**self._made(), **dict.fromkeys(files, page_id)}})

    def origins(self):
        """Where such a file is from, for the line above its table."""
        names = {p["id"]: p["name"] for p in self._kept()["pages"]}
        return {f: {"kind": "python", "from": names.get(p), "page": p if p in names else None, "fetched": os.path.getmtime(os.path.join(self.workspace.folder, f))} for f, p in self._made().items()}

    def for_jupyter(self, message):
        """The page as a notebook file in the folder."""
        page = next((p for p in self._kept()["pages"] if p["id"] == message["id"]), None)
        if page is None:
            raise Problem("This page isn't here any more.")
        cells = [{"cell_type": "code", "execution_count": None, "id": f"cell-{i}", "metadata": {}, "outputs": [], "source": code.splitlines(keepends=True)} for i, code in enumerate([FOR_JUPYTER, *(c["code"] for c in page["cells"])])]
        stem, number = file_name(page["name"]), 1
        name = f"{stem}.ipynb"
        while os.path.exists(os.path.join(self.workspace.folder, name)):
            number += 1
            name = f"{stem} {number}.ipynb"
        write_file(os.path.join(self.workspace.folder, name), json.dumps({"cells": cells, "metadata": {"language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}, indent=1))
        return {"file": name}
