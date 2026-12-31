import os
import re

import figures
from app_workspace import Problem, one_line
from discovery import split_sheet
from storage import read_json, write_file, write_json

# The key figures of the project on their page in the app: writing them, trying them out on a table, and
# taking a new name everywhere they are used. They stand in a text file, which the command line reads too.

UNIT = re.compile(r"(.*\S)\s+in\s+((?!\w{4,})\S{1,6})", re.IGNORECASE)


class Figures:
    def __init__(self, workspace):
        self.workspace, self.file = workspace, os.path.join(workspace.folder, figures.FILE)

    def _read(self):
        try:
            with open(self.file, encoding="utf-8-sig") as f:
                return figures.read(f.read())
        except (OSError, UnicodeDecodeError):
            return {}, []

    def public(self):
        found, problems = self._read()
        return {
            "figures": [{**{k: f[k] for k in ("name", "note")}, **split_unit(f["formula"]), "used": self.used(f["name"])} for f in found.values()],
            "problems": [{"line": line, "why": why} for line, why in problems]}

    def names(self):
        """For the side of the window and the forms: what can be used wherever a number is chosen."""
        return [{"name": f["name"], "unit": split_unit(f["formula"])["unit"]} for f in self._read()[0].values()]

    def told(self):
        """For the AI: what each of them means."""
        return "".join(f"\n- {f['name']} = {f['formula']}" + (f" ({f['note']})" if f["note"] else "") for f in self._read()[0].values())

    # ---------------------------------------------------------------- where they are used

    def _places(self):
        """Every line in which a number can be chosen: (kind, id, name for people, texts)."""
        for info in self.workspace.dashboards():
            try:
                yield "dashboard", info["id"], info["title"], self.workspace.layout(info["id"])["charts"]
            except (Problem, OSError):
                continue
        for alert in read_json(os.path.join(self.workspace.store, "alerts.json"), []):
            yield "alert", alert["id"], alert["name"], [alert["what"]]
        for figure in self._read()[0].values():
            yield "figure", figure["name"], figure["name"], [figure["formula"]]

    def used(self, name):
        return [{"kind": kind, "id": place, "name": title} for kind, place, title, texts in self._places() if any(_mentions(name, t) for t in texts) and not (kind == "figure" and place == name)]

    # ---------------------------------------------------------------- trying and keeping one

    def look(self, message):
        """What a key figure is for one table, with its chart over time as a page of its own."""
        name, formula = self._read_form(message)
        color = self.workspace.settings()["color"]
        job = {"do": "figure", "file": self.workspace.path(message["file"]), "name": name or "Key figure", "formula": formula, "given": self.workspace.with_links(message["file"]), "color": color}
        seen = self.workspace.ask("figures", job, message.get("run"))
        return {**{k: v for k, v in seen.items() if k != "page"}, "page": self.workspace.keep_page(seen["page"])}

    def _read_form(self, message):
        formula, unit = one_line(message.get("formula") or "", 400).lstrip("= "), re.sub(r"\s", "", str(message.get("unit") or ""))[:6]
        if not formula:
            raise Problem("Write what the key figure is, such as: total profit / total amount")
        return one_line(message.get("name") or "", 200), f"{formula} in {unit}" if unit else formula

    def keep(self, message):
        """Saves a new one or a changed one. "was" is the name it had until now."""
        name, formula = self._read_form(message)
        was, note = one_line(message.get("was") or ""), one_line(message.get("note") or "", 300)
        why = figures.what_is_wrong(name) if name else "Give it a name, such as Margin."
        if why:
            raise Problem(why)
        self.look({**message, "name": name})  # says what is wrong with it
        with self.workspace.lock:
            found = list(self._read()[0].values())
            if any(f["name"].lower() == name.lower() != was.lower() for f in found):
                raise Problem(f"There already is a key figure called {name}.")
            if len(found) >= figures.MOST and not was:
                raise Problem(f"{figures.MOST} key figures are the most.")
            new = {"name": name, "formula": formula, "note": note}
            others = [f if f["name"].lower() != was.lower() else new for f in found]
            others = others if any(f is new for f in others) else [*others, new]
            if was and was.lower() != name.lower():
                others = [f if f is new else {**f, "formula": _renamed(f["formula"], was, name)} for f in others]
            circle = _circle(others)
            if circle:
                raise Problem(f"{circle} would be explained with itself.")
            self._write(others)
            if was and was != name:
                self._rename(was, name)
        return self.public()

    def _write(self, found):
        write_file(self.file, figures.written(found))

    def _rename(self, was, name):
        """Dashboards and alerts go on with the new name."""
        for kind, place, _title, texts in list(self._places()):
            if not any(_mentions(was, t) for t in texts):
                continue
            if kind == "dashboard":
                path = os.path.join(self.workspace.store, "dashboards", place, "layout.txt")
                with open(path, encoding="utf-8") as f:
                    lines = f.read().split("\n")
                write_file(path, "\n".join(_renamed(line, was, name) if line in texts or line.strip() in texts else line for line in lines))
            elif kind == "alert":
                path = os.path.join(self.workspace.store, "alerts.json")
                write_json(path, [{**a, "what": _renamed(a["what"], was, name)} if a["id"] == place else a for a in read_json(path, [])])

    def remove(self, name):
        with self.workspace.lock:
            found = list(self._read()[0].values())
            gone = [f for f in found if f["name"].lower() == str(name).lower()]
            if not gone:
                raise Problem("This key figure isn't there any more.")
            rest = [f for f in found if f not in gone]
            if rest:
                self._write(rest)
            else:
                os.remove(self.file)
            return {**self.public(), "removed": {"name": gone[0]["name"], "note": gone[0]["note"], **split_unit(gone[0]["formula"])}}

    def put_back(self, message):
        """Undoes a removal, without calculating it again."""
        with self.workspace.lock:
            found = [f for f in self._read()[0].values() if f["name"].lower() != message["name"].lower()]
            self._write([*found, {"name": message["name"], "formula": self._read_form(message)[1], "note": message.get("note", "")}])
        return self.public()

    def files(self):
        """The tables on which a key figure can be tried: the newest versions first."""
        return [f["id"] for f in self.workspace.files() if split_sheet(f["id"])[0]]


def split_unit(formula):
    match = UNIT.fullmatch(formula)
    return {"formula": match[1], "unit": match[2]} if match else {"formula": formula, "unit": ""}


def _pattern(name):
    words = r"\s+".join(map(re.escape, name.split()))
    return re.compile(rf'(?<!\w){words}(?!\w)', re.IGNORECASE)


def _parts(text):
    """What can say anything, such as the title of a chart or a whole note, and the rest of its line."""
    if re.match(r"(?:text|page):", text, re.IGNORECASE):
        return text, ""
    match = re.match(r"([^:\"]+:\s+)(.+)", text)
    return (match[1], match[2]) if match else ("", text)


def _mentions(name, text):
    return bool(_pattern(name).search(_parts(text)[1]))


def _renamed(text, was, name):
    title, body = _parts(text)
    return title + _pattern(was).sub(lambda _m: name, body)


def _circle(found):
    """The name of a key figure that needs itself to be calculated, or None."""
    needs = {f["name"]: [o["name"] for o in found if _mentions(o["name"], f["formula"])] for f in found}

    def leads_back(start, at, seen):
        return any(n == start or n not in seen and leads_back(start, n, seen | {n}) for n in needs[at])

    return next((name for name in needs if leads_back(name, name, set())), None)
