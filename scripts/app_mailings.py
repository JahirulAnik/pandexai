import calendar
import datetime
import os
import re
import secrets
import threading
import time

import messenger
from app_sources import CAN_BE_FETCHED
from app_workspace import Problem, one_line
from storage import read_json, unlock, write_json

# Dashboards as finished files: for downloading, and as mails that go out by themselves at a fixed time. If the
# computer was off or asleep then, the mail goes out as soon as PandexAI runs again, but only once.

KINDS = {"pptx": "PowerPoint", "docx": "Word", "pdf": "PDF", "xlsx": "Excel"}
EVERY = ("day", "workday", "week", "month")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MOST, MOST_BYTES = 60, 22_000_000
AGAIN = 15 * 60  # after a mail that didn't get through


class Mailings:
    def __init__(self, workspace, alerts, sources=None, clock=time.time):
        self.workspace, self.alerts, self.sources, self.clock = workspace, alerts, sources, clock
        self.file = os.path.join(workspace.store, "mailings.json")
        self.lock, self.is_working = threading.RLock(), False

    def _saved(self):
        return read_json(self.file, [])

    def public(self):
        mail = self.alerts.ways()["mail"]
        return {"mailings": [{**m, "words": in_words(m)} for m in self._saved()], "mail": {k: mail[k] for k in ("on", "host", "from", "to", "problem")}}

    def count(self):
        return sum(1 for m in self._saved() if m.get("problem"))

    # ---------------------------------------------------------------- making the files

    def make(self, message):
        """Turns a dashboard into files now. Returns their paths, and what they say."""
        kinds = [k for k in message.get("kinds", []) if k in KINDS]
        if not kinds:
            raise Problem("Choose PowerPoint, Word, PDF or Excel.")
        info = self.workspace.refresh_dashboard(message["id"])
        report = self.workspace.report_on(info["id"], kinds, message.get("run"))
        return {"title": report["title"], "files": [{"kind": f["kind"], "file": f["report_file"]} for f in report["report_files"]], "key_figures": report["key_figures"], "shows": report["shows"], "problem": info.get("problem")}

    # ---------------------------------------------------------------- the ones that go out by themselves

    def keep(self, message):
        """Saves a new one or a changed one."""
        mailing = self._read_form(message)
        with self.lock:
            saved = self._saved()
            known = next((m for m in saved if m["id"] == message.get("id")), None)
            if known is None and len(saved) >= MOST:
                raise Problem(f"{MOST} scheduled mails are the most.")
            mailing.update(id=known["id"] if known else secrets.token_hex(6), last=known.get("last") if known else None, next=next_time(mailing, self.clock()))
            write_json(self.file, [mailing if m["id"] == mailing["id"] else m for m in saved] if known else [*saved, mailing])
        return self.public()

    def _read_form(self, message):
        names = {d["id"] for d in self.workspace.dashboards()}
        dashboards = [d for d in dict.fromkeys(message.get("dashboards", [])) if d in names]
        if not dashboards:
            raise Problem("Choose at least one dashboard.")
        kinds = [k for k in KINDS if k in message.get("kinds", [])]
        to = message.get("to", [])
        to = [a for a in re.split(r"[\s,;]+", to if isinstance(to, str) else " ".join(to)) if a]
        for address in to:
            if not re.fullmatch(r"[^@\s<>\"]+@[^@\s<>\"]+", address):
                raise Problem(f"'{address}' isn't a mail address.")
        if not to:
            raise Problem("Type the address that the mail goes to.")
        clock = str(message.get("time") or "")
        if message.get("every") not in EVERY or not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", clock):
            raise Problem("Choose when the mail should go out, such as every Monday at 7:00.")
        if not self.alerts.ways()["mail"]["host"]:
            raise Problem("PandexAI can't send mails yet. Set up the mail first, on the page “Alerts”.")
        return {
            "name": one_line(message.get("name") or "", 100), "dashboards": dashboards, "kinds": kinds, "to": to[:50], "every": message["every"], "weekday": min(6, max(0, int(message.get("weekday") or 0))), "day": min(31, max(1, int(message.get("day") or 1))),
            "time": clock.zfill(5), "note": str(message.get("note") or "").strip()[:2000], "on": bool(message.get("on", True))}

    def switch(self, mailing_id, on):
        with self.lock:
            saved = self._saved()
            for m in saved:
                if m["id"] == mailing_id:
                    m.update(on=bool(on), next=next_time(m, self.clock()))
                    m.pop("problem", None)
            write_json(self.file, saved)
        return self.public()

    def remove(self, mailing_id):
        with self.lock:
            saved = self._saved()
            write_json(self.file, [m for m in saved if m["id"] != mailing_id])
        return {**self.public(), "removed": next((m for m in saved if m["id"] == mailing_id), None)}

    def put_back(self, mailing):
        with self.lock:
            saved = [m for m in self._saved() if m["id"] != mailing["id"]]
            write_json(self.file, [*saved, {**mailing, "next": next_time(mailing, self.clock())}])
        return self.public()

    def send_now(self, message):
        """One of them right away, to see what it looks like. Only to the person's own address if they want."""
        mailing = next((m for m in self._saved() if m["id"] == message.get("id")), None) if message.get("id") and "dashboards" not in message else self._read_form(message)
        if mailing is None:
            raise Problem("This mail isn't in the list any more.")
        sent = self._send(mailing, message.get("run"))
        return {**self.public(), "sent": sent}

    def check(self):
        """Called every half minute. Sends what is due, and what should have gone out while the computer slept."""
        if self.is_working:
            return 0
        self.is_working, done = True, 0
        try:
            for mailing in self._saved():
                if not mailing["on"] or (mailing.get("next") or 0) > self.clock():
                    continue
                try:
                    self._send(mailing)
                    result = {"last": self.clock(), "problem": None, "tried": 0}
                except (Problem, OSError, ValueError) as e:
                    result = {"problem": str(e), "tried": mailing.get("tried", 0) + 1}
                with self.lock:
                    saved = self._saved()
                    for m in saved:
                        if m["id"] == mailing["id"]:
                            m.update(result)
                            # A server that can't be reached is asked again a few times. Then the next turn comes.
                            m["next"] = self.clock() + AGAIN if result["problem"] and result["tried"] < 4 else next_time(m, self.clock())
                            if result["problem"] is None or result["tried"] >= 4:
                                m["tried"] = 0
                            if result["problem"] is None:
                                m.pop("problem")
                    write_json(self.file, saved)
                done += 1
        finally:
            self.is_working = False
        return done

    def look(self, message):
        """What the mail would say with the numbers of now, for the page."""
        known = {d["id"]: d for d in self.workspace.dashboards()}
        chosen = [known[d] for d in message.get("dashboards", []) if d in known]
        kinds, today = [k for k in KINDS if k in message.get("kinds", [])], datetime.datetime.fromtimestamp(self.clock())
        return {**_letter({"name": one_line(message.get("name") or "", 100), "note": str(message.get("note") or "").strip()}, [(d["title"], self.workspace.dashboard_facts(d["id"]).get("key_figures", []), None) for d in chosen], today, len(chosen) * len(kinds)), "files": [f"{_file_stem(d['title'], today)}.{k}" for d in chosen for k in kinds]}

    def _send(self, mailing, run_id=None):
        saved = self.alerts.drawer.read().get("mail") or {}
        if not saved.get("host"):
            raise Problem("PandexAI can't send mails yet. Set up the mail first, on the page “Alerts”.")
        parts, files = [], []
        today = datetime.datetime.fromtimestamp(self.clock())
        for dashboard_id in mailing["dashboards"]:
            self._get_newest(self.workspace.dashboard(dashboard_id))
            info = self.workspace.refresh_dashboard(dashboard_id)
            parts.append((info["title"], self.workspace.dashboard_facts(dashboard_id).get("key_figures", []), info.get("problem")))
            for f in self.make({"id": dashboard_id, "kinds": mailing["kinds"], "run": run_id})["files"] if mailing["kinds"] else []:
                with open(os.path.join(self.workspace.folder, f["file"]), "rb") as opened:
                    files.append((f"{_file_stem(info['title'], today)}{os.path.splitext(f['file'])[1]}", opened.read()))
        if sum(len(content) for _name, content in files) > MOST_BYTES:
            raise Problem("The files are too big for a mail. Choose fewer dashboards, or PDF instead of the others.")
        letter = _letter(mailing, parts, today, len(files))
        messenger.by_mail({**saved, "to": mailing["to"]}, unlock(saved.get("secret") or ""), letter["subject"], letter["text"], files)
        return {"to": mailing["to"], "files": [name for name, _content in files], "title": letter["subject"]}

    def _get_newest(self, info):
        """What a dashboard is made from may come from the web, a program or a database. That is fetched first. If it can't
        be reached, the mail goes out with what is there."""
        known = self.sources.public() if self.sources else {}
        for file_id in [info["file"], *(t["file"] for t in (info.get("model") or {"tables": []})["tables"])]:
            for origin in self.workspace.origins(file_id):
                if known.get(origin, {}).get("kind") in CAN_BE_FETCHED:
                    try:
                        self.sources.refresh(origin)
                    except Problem:
                        pass  # its page says what is wrong


def _file_stem(title, today):
    stem = re.sub(r"[^-_.() \w]", " ", title).strip() or "Report"
    return f"{stem} {today:%Y-%m-%d}"


def _letter(mailing, parts, today, files):
    """The subject and the words of a mail. parts are (title of the dashboard, its key figures, what went wrong)."""
    titles = [title for title, _lines, _problem in parts]
    title = mailing["name"] or " and ".join([", ".join(titles[:-1]), titles[-1]] if len(titles) > 1 else titles)
    lines = [mailing["note"], ""] if mailing["note"] else []
    for name, figures, problem in parts:
        lines += [name, *(f"- {line}" for line in figures[:12]), *([f"The numbers could not be updated. {problem}"] if problem else []), ""]
    lines += [["The file is attached.", "The files are attached."][files > 1]] if files else []
    return {"subject": f"{title}, {WEEKDAYS[today.weekday()]}, {today.day} {calendar.month_name[today.month]} {today.year}", "text": "\n".join([*lines, "This mail is from PandexAI."])}


# ---------------------------------------------------------------- when


def next_time(mailing, after):
    """The next moment at which it is due, later than "after", in the time of this computer."""
    now, (hour, minute) = datetime.datetime.fromtimestamp(after), map(int, mailing["time"].split(":"))
    for ahead in range(0, 63):
        day = now.date() + datetime.timedelta(days=ahead)
        fits = {
            "day": True, "workday": day.weekday() < 5, "week": day.weekday() == mailing["weekday"],
            # The 31st is the last day of a shorter month.
            "month": day.day == min(mailing["day"], calendar.monthrange(day.year, day.month)[1]),
        }[mailing["every"]]
        moment = datetime.datetime.combine(day, datetime.time(hour, minute))
        if fits and moment > now:
            return moment.timestamp()
    return None


def in_words(mailing):
    day = mailing["day"]
    ending = "th" if 10 <= day % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
    on = {"day": "Every day", "workday": "Monday to Friday", "week": f"Every {WEEKDAYS[mailing['weekday']]}", "month": "On the last day of every month" if day == 31 else f"On the {day}{ending} of every month"}[mailing["every"]]
    return f"{on} at {mailing['time'].lstrip('0') if not mailing['time'].startswith('00') else mailing['time'][1:]}"
