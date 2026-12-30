import os
import re
import secrets
import threading
import time

import messenger
from app_workspace import Problem, one_line
from discovery import split_sheet
from storage import Drawer, lock_up, read_json, unlock, write_json

# Numbers that are watched. Whenever the data has changed, each one is calculated again, and if it is too
# low, too high, or unlike it usually is, somebody is told: once, and not again until it was fine again or
# another week has gone by.

TESTS = ("below", "above", "change", "unusual")
PERS = (None, "day", "week", "month", "quarter", "year")
MAX_NEWS, MAX_ALERTS = 100, 200
WAYS = ("computer", "mail", "chat")


class Alerts:
    def __init__(self, workspace, home=None, address=lambda: None):
        self.workspace, self.address = workspace, address
        self.file, self.news_file = (os.path.join(workspace.store, name) for name in ("alerts.json", "news.json"))
        self.drawer = Drawer("messages.json", home)
        self.lock, self.is_working = threading.RLock(), False

    # ---------------------------------------------------------------- what is watched

    def _saved(self):
        return read_json(self.file, [])

    def public(self):
        return {"alerts": [{k: v for k, v in alert.items() if k != "marks"} for alert in self._saved()], "news": read_json(self.news_file, []), "ways": self.ways()}

    def count(self):
        """For the side of the window: how many are ringing, and how much of it nobody has seen."""
        return {"ringing": sum(a.get("seen", {}).get("rings", False) for a in self._saved()), "unread": sum(not n.get("read") for n in read_json(self.news_file, []))}

    def look(self, message):
        """The number and its past, before an alert is kept."""
        return self._ask(_read_form(message), message.get("run"))

    def _ask(self, alert, run_id=None):
        model = self.workspace.links.around(alert["file"])
        for file_id in [alert["file"], *(t["file"] for t in (model or {"tables": []})["tables"])]:
            self.workspace.refresh(file_id)
        if model:
            model = {**model, "tables": [{**t, "file": self.workspace.path(t["file"])} for t in model["tables"]]}
        job = {"do": "watch", "file": self.workspace.path(alert["file"]), "what": alert["what"], "only": alert["only"], "per": alert["per"], "given": model}
        return self.workspace.ask("alerts", job, run_id)

    def keep(self, message):
        """Saves a new alert, or a changed one. What it says now is only shown: the person who has just
        written it doesn't need to be told."""
        alert = _read_form(message)
        seen = self._judge(alert, self._ask(alert, message.get("run")))
        with self.lock:
            saved = self._saved()
            alert["id"] = message.get("id") if any(a["id"] == message.get("id") for a in saved) else secrets.token_hex(6)
            if len(saved) >= MAX_ALERTS:
                raise Problem(f"{MAX_ALERTS} alerts are the most.")
            alert.update(seen=seen, marks=self._marks(alert), told=_when(seen) if seen["rings"] else None)
            write_json(self.file, [alert if a["id"] == alert["id"] else a for a in saved] if any(a["id"] == alert["id"] for a in saved) else [*saved, alert])
        if "computer" in alert["tell"] and self.drawer.read().get("computer", True):
            try:  # somebody who relies on it should know now that nothing would appear
                self._try("computer", messenger.look_at_this_computer)
            except Problem:
                pass  # the page shows it
        return self.public()

    def remove(self, alert_id):
        with self.lock:
            write_json(self.file, [a for a in self._saved() if a["id"] != alert_id])
        return self.public()

    def read(self):
        """Somebody has looked at the news."""
        with self.lock:
            write_json(self.news_file, [{**n, "read": True} for n in read_json(self.news_file, [])])
        return self.public()

    # ---------------------------------------------------------------- looking after them

    def _marks(self, alert):
        """Changes when the numbers behind an alert do."""
        model = self.workspace.links.around(alert["file"])
        files = [alert["file"], *(t["file"] for t in (model or {"tables": []})["tables"])]
        return {file: self.workspace.mark(file) for file in files} | ({"links": model["links"]} if model else {})

    def check(self):
        """Called every half minute. Only what rests on a changed file is calculated again."""
        if self.is_working:
            return 0
        self.is_working, told = True, 0
        try:
            for alert in self._saved():
                try:
                    outdated = self.workspace._outdated(alert["file"])
                    if not outdated and self._marks(alert) == alert.get("marks"):
                        continue
                    seen = self._judge(alert, self._ask(alert))
                except (Problem, OSError) as e:
                    missing = isinstance(e, FileNotFoundError)
                    seen = {"rings": False, "problem": f"'{split_sheet(alert['file'])[0]}' isn't in the folder any more." if missing else str(e), "checked": time.time()}
                    if alert.get("seen", {}).get("problem") == seen["problem"]:
                        continue
                told += self._note(alert, seen)
        finally:
            self.is_working = False
        return told

    def _note(self, alert, seen):
        """Writes down what was seen, and tells it if it rings and wasn't told yet."""
        rings = seen["rings"] and alert.get("told") != _when(seen)
        with self.lock:
            saved = self._saved()
            current = next((a for a in saved if a["id"] == alert["id"]), None)
            if current is None:
                return 0  # removed in the meantime
            try:
                marks = self._marks(alert)
            except (Problem, OSError):
                marks = None
            current.update(seen=seen, marks=marks, told=_when(seen) if seen["rings"] else None if "problem" not in seen else current.get("told"))
            write_json(self.file, saved)
            if not rings:
                return 0
            news = [{"id": secrets.token_hex(4), "alert": alert["id"], "title": alert["name"], "text": seen["text"], "when": time.time()}, *read_json(self.news_file, [])]
            write_json(self.news_file, news[:MAX_NEWS])
        self._tell(alert, seen["text"])
        return 1

    def _judge(self, alert, found):
        return {**judge(alert, found), "value": found["value"], "period": found.get("period"), "what": found["what"], "past": [p["value"] for p in found["periods"] if p["complete"]][-24:], "usual": found.get("usual"), "checked": time.time()}

    # ---------------------------------------------------------------- telling somebody

    def ways(self):
        """How people are told, without the secrets."""
        saved = self.drawer.read()
        mail, chat = saved.get("mail") or {}, saved.get("chat") or {}
        return {
            "computer": {"on": saved.get("computer", True), "problem": saved.get("problems", {}).get("computer")},
            "mail": {"on": bool(mail.get("on")), **{k: mail.get(k, "") for k in ("host", "port", "user", "from")}, "to": mail.get("to", []), "has_secret": bool(mail.get("secret")), "problem": saved.get("problems", {}).get("mail")},
            "chat": {"on": bool(chat.get("on")), "host": chat.get("host", ""), "has_address": bool(chat.get("address")), "problem": saved.get("problems", {}).get("chat")},
        }

    def save_ways(self, message):
        """Changes one way. Mail and chat are tried out first, with a message that says so."""
        way, saved = message.get("way"), self.drawer.read()
        if way == "computer":
            self.drawer.change(computer=bool(message.get("on")))
        elif way == "mail":
            old = saved.get("mail") or {}
            if message.get("on") is False:
                self.drawer.change(mail={**old, "on": False})
                return self.ways()
            mail = {"on": True, **{k: one_line(message.get(k, old.get(k, "")) or "") for k in ("host", "port", "user", "from")}}
            to = message.get("to", old.get("to", []))
            mail["to"] = [a for a in re.split(r"[\s,;]+", to if isinstance(to, str) else " ".join(to)) if a]
            mail["from"] = mail["from"] or mail["user"]
            secret = str(message.get("secret") or "") or unlock(old.get("secret") or "")
            _check_mail(mail)
            self._try("mail", lambda: messenger.by_mail(mail, secret, "PandexAI can write to you", "This is a test. From now on, alerts arrive here."))
            self.drawer.change(mail={**mail, "secret": lock_up(secret) if secret else None})
        elif way == "chat":
            old = saved.get("chat") or {}
            if message.get("on") is False:
                self.drawer.change(chat={**old, "on": False})
                return self.ways()
            address = str(message.get("address") or "").strip() or unlock(old.get("address") or "")
            if not address:
                raise Problem("Paste the address first.")
            self._try("chat", lambda: messenger.to_a_chat(address, "PandexAI can write here", "This is a test. From now on, alerts arrive here."))
            self.drawer.change(chat={"on": True, "address": lock_up(address), "host": re.sub(r"^https?://([^/:]+).*$", r"\1", address)})
        else:
            raise Problem("PandexAI doesn't know this way.")
        return self.ways()

    def try_computer(self):
        self._try("computer", lambda: messenger.on_this_computer("PandexAI", "This is what an alert looks like.", self.address()))
        return self.ways()

    def _try(self, way, send):
        problems = dict(self.drawer.read().get("problems", {}))
        try:
            send()
            problems.pop(way, None)
        except ValueError as e:
            if way == "computer":  # it stays turned on, and the page says what is in the way
                problems[way] = str(e)
            raise Problem(str(e)) from e
        finally:
            self.drawer.change(problems=problems)

    def _tell(self, alert, text):
        """A way that doesn't work must not keep the others from working. What went wrong is shown on the page."""
        saved = self.drawer.read()
        mail, chat, problems = saved.get("mail") or {}, saved.get("chat") or {}, {}
        ways = {
            "computer": (saved.get("computer", True), lambda: messenger.on_this_computer(alert["name"], text, self.address())),
            "mail": (mail.get("on"), lambda: messenger.by_mail(mail, unlock(mail.get("secret") or ""), f"{alert['name']}: {text}", f"{text}\n\nThis alert is from PandexAI.")),
            "chat": (chat.get("on"), lambda: messenger.to_a_chat(unlock(chat.get("address") or "") or "", alert["name"], text)),
        }
        for way, (is_on, send) in ways.items():
            if is_on and way in alert["tell"]:
                try:
                    send()
                except ValueError as e:
                    problems[way] = str(e)
        self.drawer.change(problems=problems)


def _check_mail(mail):
    if not mail["host"]:
        raise Problem("Type the server that sends your mail, such as smtp.gmail.com.")
    if mail["port"] and not re.fullmatch(r"\d{2,5}", mail["port"]):
        raise Problem("The port is a number. Usually it is 587.")
    for address in [mail["from"], *mail["to"]]:
        if not re.fullmatch(r"[^@\s<>\"]+@[^@\s<>\"]+", address):
            raise Problem(f"'{address}' isn't a mail address." if address else "Type the address that the mails come from.")
    if not mail["to"]:
        raise Problem("Type the address that the alerts go to.")


def _read_form(message):
    """An alert as the page sends it, with nothing else in it."""
    test, per, limit = message.get("test", "below"), message.get("per") or None, message.get("limit")
    what = one_line(message.get("what", ""), 300)
    if not what:
        raise Problem("Choose a number first.")
    if test not in TESTS or per not in PERS:
        raise Problem("Choose when you want to be told.")
    if test in ("change", "unusual") and per is None:
        raise Problem("To compare something with earlier, it has to be a number per day, week, month, quarter or year.")
    if test != "unusual":
        if not isinstance(limit, (int, float)) or isinstance(limit, bool) or limit != limit:
            raise Problem("Type the number that should not be passed.")
        if test == "change" and limit <= 0:
            raise Problem("Type by how many percent it may change.")
    return {
        "name": one_line(message.get("name") or "", 80) or what[:1].upper() + what[1:], "file": str(message["file"]), "what": what, "per": per, "test": test, "limit": None if test == "unusual" else limit,
        "only": [one_line(c, 300) for c in message.get("only", []) if str(c).strip()], "unit": one_line(message.get("unit") or "", 6), "tell": [w for w in message.get("tell", WAYS) if w in WAYS]}


def _when(seen):
    """What an alert was told about: a week that was too low is told once, and the next one again."""
    return seen.get("about") or "now"


# ---------------------------------------------------------------- whether it rings, and in which words


def judge(alert, found):
    """{"rings", "text", "about"} for what watch.py has found."""
    test, limit, per, unit = alert["test"], alert["limit"], alert["per"], alert["unit"]
    value, period = found["value"], found.get("period")
    if per and test == "above" and found["adds_up"] and found["periods"] and not found["periods"][-1]["complete"] and (found["periods"][-1]["value"] or 0) > limit:
        value, period = found["periods"][-1]["value"], found["periods"][-1]["period"]  # it can only get more
    if value is None:
        return {"rings": False, "text": "There is no value yet.", "about": None}
    where = f" in {in_words(period, per)}" if period else ""
    said = f"{written(value, unit)}{where}"
    if test == "below":
        return {"rings": value < limit, "text": f"{said}, {'below' if value < limit else 'not below'} {written(limit, unit)}.", "about": period}
    if test == "above":
        return {"rings": value > limit, "text": f"{said}, {'above' if value > limit else 'not above'} {written(limit, unit)}.", "about": period}
    finished = [p for p in found["periods"] if p["complete"] and p["value"] is not None]
    if test == "change":
        if len(finished) < 2 or not finished[-2]["value"]:
            return {"rings": False, "text": f"{said}. There is nothing before it to compare with.", "about": period}
        percent = (value - finished[-2]["value"]) / abs(finished[-2]["value"]) * 100
        return {"rings": abs(percent) > limit, "text": f"{said}, {abs(percent):,.0f}% {'more' if percent > 0 else 'less'} than the {per} before ({written(finished[-2]['value'], unit)}).", "about": period}
    if not found.get("usual"):
        return {"rings": False, "text": f"{said}. It takes a few more {per}s to know what is usual.", "about": period}
    low, high = found["usual"]
    rings = not low <= value <= high
    return {"rings": rings, "text": f"{said}, {'unlike' if rings else 'like'} usual. Mostly it is between {written(max(low, 0) if min(p['value'] for p in finished) >= 0 else low, unit)} and {written(high, unit)}.", "about": period}


def written(number, unit=""):
    if unit == "%":
        return f"{number * 100:,.1f}".rstrip("0").rstrip(".") + "%"
    size = abs(number)
    text = f"{number:,.0f}" if size >= 1000 or float(number).is_integer() else f"{number:,.2f}"
    return f"{text} {unit}".strip()


MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


def in_words(period, per):
    """2025-03 is March 2025."""
    if per == "week":
        return f"the week of {in_words(period.split('/')[0], 'day')}"
    if per == "quarter":
        return f"{period[4:]} {period[:4]}"
    parts = period.split("-")
    if per == "month":
        return f"{MONTHS[int(parts[1]) - 1]} {parts[0]}"
    return f"{int(parts[2])} {MONTHS[int(parts[1]) - 1]} {parts[0]}" if per == "day" else period
