import hashlib
import hmac
import html
import json
import os
import re
import secrets
import socket
import threading
import time
from urllib.parse import parse_qs, unquote, urlsplit

from app_http import DASHBOARD_RULES, PAGE_RULES, TYPES, WEB, Handler, Server
from app_workspace import Problem
from lockbox import key_of
from storage import lock_up, read_json, write_json

# The dashboards for colleagues. This server can be reached from the whole network, so it knows
# only three things: who may come in, the list of shared dashboards, and their pages. It has no way to
# the files, the reports or the commands. Either everybody has the same password and sees the same, or
# each person signs in by themselves, and gets pages that hold only the rows they may see.

PORT = 8721
COOKIE = "pandexai_team"
STAY_SIGNED_IN = 30 * 24 * 3600
FREE_TRIES = 5
INVITED_FOR = 14 * 24 * 3600
MAX_PEOPLE = 500
EVERYBODY = {"id": "", "name": "", "sees": None, "hides": []}
MAX_COMMENT = 12_000


def _hash(password, salt):
    return hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()


def _new_lock(password):
    """What is kept of a password: how to recognize it, and the key that locks files for it (app_online.py)."""
    salt, file_salt = secrets.token_hex(16), secrets.token_hex(16)
    return {"salt": salt, "hash": _hash(password, salt), "file_salt": file_salt, "file_key": lock_up(key_of(password, file_salt).hex())}


class TeamHandler(Handler):
    def do_GET(self):
        team, path = self.server.team, unquote(urlsplit(self.path).path)
        if re.fullmatch(r"/(base|team|talk)\.css|/(team|talk)\.js|/icon\.svg", path) and os.path.isfile(os.path.join(WEB, path[1:])):
            return self.send_web(path[1:], PAGE_RULES)
        if invitation := re.fullmatch(r"/join/([\w-]{20,80})", path):
            return self.join_page("", invitation[1])
        who = team.who(self.cookie(COOKIE))
        if who is None:
            return self.sign_in_page("", path)
        if path == "/" or re.fullmatch(r"/[0-9a-f]{12}", path):
            return self.send_web("team.html", PAGE_RULES)
        page = re.fullmatch(r"/([0-9a-f]{12})/page", path)
        try:
            if path == "/list":
                return self.send(json.dumps(team.shared(who)))
            if (said := re.fullmatch(r"/([0-9a-f]{12})/comments", path)) and team.may_open(said[1], who):
                return self.send(json.dumps({"comments": team.comments.all(said[1], self.author(who))}))
            if page and page[1] in {d["id"] for d in team.workspace.dashboards() if d["shared"]}:
                team.workspace.refresh_dashboard(page[1])
                rules = [("Content-Security-Policy", DASHBOARD_RULES)]
                return self.send(team.page(page[1], who), TYPES[".html"], headers=rules)
        except (Problem, OSError):
            pass
        self.send("This dashboard isn't shared any more.", "text/plain; charset=utf-8", 404)

    def author(self, who):
        """What tells somebody's own comments apart: who they are, or with one password for all, their browser."""
        return who["id"] or "guest-" + hashlib.sha256(self.cookie(COOKIE).encode()).hexdigest()[:16]

    def comment(self, dashboard_id):
        """Somebody says something about a dashboard. A page from somewhere else can't set this header."""
        team, who = self.server.team, self.server.team.who(self.cookie(COOKIE))
        try:
            message = json.loads(self.rfile.read(self.body_length(MAX_COMMENT)) or b"{}")
            if who is None or self.headers.get("X-Pandexai") != "team" or not isinstance(message, dict):
                return self.send(json.dumps({"error": "Sign in again."}), status=403)
            if not team.may_open(dashboard_id, who):
                raise Problem("This dashboard isn't shared any more.")
            author = self.author(who)
            if message.get("do") == "remove":
                found = team.comments.change(dashboard_id, str(message.get("id")), author)
            elif message.get("do") == "done":
                found = team.comments.change(dashboard_id, str(message.get("id")), author, bool(message.get("done")))
            else:
                found = team.comments.add(dashboard_id, message, who["name"] or str(message.get("name") or ""), author, self.came_from())
            self.send(json.dumps({"comments": found}))
        except (Problem, ValueError, OSError) as e:
            self.send(json.dumps({"error": str(e) if isinstance(e, Problem) else "This didn't arrive."}), status=400)

    def do_POST(self):
        team, address = self.server.team, urlsplit(self.path)
        if said := re.fullmatch(r"/([0-9a-f]{12})/comments", address.path):
            return self.comment(said[1])
        try:
            form = parse_qs(self.rfile.read(self.body_length(4000)).decode("utf-8", "replace"))
        except Problem as e:
            return self.sign_in_page(str(e), "/")
        password = form.get("password", [""])[0]
        if invitation := re.fullmatch(r"/join/([\w-]{20,80})", address.path):
            try:
                return self.let_in(team.join(invitation[1], password), "/")
            except Problem as e:
                return self.join_page(str(e), invitation[1])
        if address.path != "/sign-in":
            return self.send("There is nothing here.", "text/plain; charset=utf-8", 404)
        target = form.get("to", ["/"])[0]
        target = target if re.fullmatch(r"/([0-9a-f]{12})?", target) else "/"
        who, problem = team.check(password, self.came_from(), form.get("name", [""])[0])
        if problem:
            return self.sign_in_page(problem, target)
        self.let_in(who, target)

    def came_from(self):
        """The computer that asks. Through a tunnel everybody seems to be this one, but the tunnel says who it was."""
        direct = self.client_address[0]
        if direct not in ("127.0.0.1", "::1"):
            return direct
        return (self.headers.get("Cf-Connecting-Ip") or self.headers.get("X-Forwarded-For", "").split(",")[-1].strip() or direct)[:60]

    def let_in(self, who, target):
        secure = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
        cookie = f"{COOKIE}={self.server.team.ticket(who)}; Path=/; HttpOnly; SameSite=Lax; Max-Age={STAY_SIGNED_IN}{secure}"
        self.redirect(target, [("Set-Cookie", cookie)])

    def sign_in_page(self, problem, target):
        self.small_page("sign-in-each.html" if self.server.team.is_each else "sign-in.html", problem, TO=target)

    def join_page(self, problem, token):
        """Where an invitation leads. The person chooses a password, and nobody else ever knows it."""
        person = self.server.team.invited(token)
        if person is None:
            return self.sign_in_page("This invitation isn't valid any more. Ask for a new one.", "/")
        self.small_page("join.html", problem, NAME=person["name"], TOKEN=token)

    def small_page(self, name, problem, **words):
        with open(os.path.join(WEB, name), encoding="utf-8") as f:
            page = f.read()
        words = {"COMPANY": self.server.team.workspace.settings()["company"] or "PandexAI", "PROBLEM": problem, **words}
        page = re.sub(r"\{\{(\w+)\}\}", lambda m: html.escape(words[m[1]]), page)
        self.send(page, TYPES[".html"], 401 if problem else 200, [("Content-Security-Policy", PAGE_RULES)])


class TeamServer:
    def __init__(self, workspace, host="0.0.0.0", port=PORT):
        self.workspace, self.host, self.port = workspace, host, port
        self.file = os.path.join(workspace.store, "team.json")
        self.server, self.problem, self.comments = None, None, None
        self.tries = {}
        self.lock = threading.Lock()

    @property
    def running(self):
        return self.server is not None

    def _saved(self):
        return read_json(self.file, {})

    saved = _saved

    @property
    def is_each(self):
        return self._saved().get("mode") == "each"

    def status(self):
        saved = self._saved()
        people = [{
            "id": p["id"], "name": p["name"], "sees": p["sees"], "hides": p.get("hides", []), "has_password": "hash" in p, "is_invited": p.get("invite", {}).get("until", 0) > time.time(),
        } for p in saved.get("people", [])]
        return {"on": self.running, "mode": saved.get("mode", "together"), "people": people, "has_password": "hash" in saved, "links": self._links() if self.running else [], "problem": self.problem}

    def _links(self):
        """The computer's name is easier to remember, the number works where names don't."""
        links = [f"http://{socket.gethostname().lower()}:{self.port}"]
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            try:
                s.connect(("10.255.255.255", 1))  # sends nothing, it only picks the right network card
                links.append(f"http://{s.getsockname()[0]}:{self.port}")
            except OSError:
                pass
        return links

    def change(self, message):
        saved = self._saved()
        if message.get("mode") in ("together", "each"):
            saved["mode"] = message["mode"]
            if saved["mode"] == "together" and "hash" not in saved:
                saved["on"] = False  # nobody has chosen the password yet
        saved.setdefault("secret", secrets.token_hex(32))
        if message.get("password"):
            password = str(message["password"])
            if not 8 <= len(password) <= 200:
                raise Problem("Use at least 8 characters for the password.")
            # A new secret signs everybody out who knew the old password.
            saved.update(_new_lock(password), secret=secrets.token_hex(32))
        if "on" in message:
            if message["on"] and "hash" not in saved and saved.get("mode") != "each":
                raise Problem("Choose a password first, so that only your team can open the dashboards.")
            saved["on"] = bool(message["on"])
        write_json(self.file, saved)
        if saved.get("on"):
            self.start()
        else:
            self.stop()
        return self.status()

    # ---------------------------------------------------------------- people

    def keep_person(self, message):
        """Adds a colleague, or changes what they see. "sees" is {"column", "values"}, or None for all rows, and
        "hides" are the columns that they don't get."""
        name, sees = " ".join(str(message.get("name") or "").split())[:80], message.get("sees")
        if not name:
            raise Problem("Type a name first.")
        if sees is not None:
            sees = {"column": str(sees.get("column") or ""), "values": [str(v) for v in sees.get("values", [])][:300]}
            if not sees["column"] or not sees["values"]:
                raise Problem(f"Choose at least one value that {name} may see.")
        hides = list(dict.fromkeys(str(c)[:200] for c in message.get("hides") or []))[:200]
        with self.lock:
            saved = self._saved()
            people = saved.setdefault("people", [])
            person = next((p for p in people if p["id"] == message.get("id")), None)
            if any(p["name"].lower() == name.lower() and p is not person for p in people):
                raise Problem(f"There already is somebody called {name}. Add the last name, for example.")
            if person is None:
                if len(people) >= MAX_PEOPLE:
                    raise Problem(f"{MAX_PEOPLE} people are the most.")
                person = {"id": secrets.token_hex(6)}
                people.append(person)
            person.update(name=name, sees=sees, hides=hides)
            saved.setdefault("secret", secrets.token_hex(32))
            write_json(self.file, saved)
        if sees or hides:  # their pages take a moment, so they are made before somebody waits for them
            threading.Thread(target=self.shared, args=(person,), daemon=True).start()
        return {**self.status(), "id": person["id"]}

    def remove_person(self, person_id):
        with self.lock:
            saved = self._saved()
            saved["people"] = [p for p in saved.get("people", []) if p["id"] != person_id]
            write_json(self.file, saved)
        return self.status()

    def invite(self, person_id):
        """A link that works once. Only its fingerprint is kept, so it can't be read from the file later."""
        token = secrets.token_urlsafe(24)
        with self.lock:
            saved = self._saved()
            person = next((p for p in saved.get("people", []) if p["id"] == person_id), None)
            if person is None:
                raise Problem("This person isn't in the list any more.")
            person["invite"] = {"hash": hashlib.sha256(token.encode()).hexdigest(), "until": time.time() + INVITED_FOR}
            write_json(self.file, saved)
        return {**self.status(), "paths": [f"{link}/join/{token}" for link in self._links()], "path": f"/join/{token}"}

    def invited(self, token):
        mark = hashlib.sha256(token.encode()).hexdigest()
        return next((p for p in self._saved().get("people", []) if self.is_each and hmac.compare_digest(p.get("invite", {}).get("hash", ""), mark) and p["invite"]["until"] > time.time()), None)

    def join(self, token, password):
        """Somebody uses their invitation. It is worth nothing afterwards."""
        if not 8 <= len(password) <= 200:
            raise Problem("Use at least 8 characters.")
        with self.lock:
            person = self.invited(token)
            if person is None:
                raise Problem("This invitation isn't valid any more. Ask for a new one.")
            saved = self._saved()
            person = next(p for p in saved["people"] if p["id"] == person["id"])
            person.pop("invite")
            person.update(_new_lock(password))
            write_json(self.file, saved)
            return person

    def person(self, person_id):
        return next((p for p in self._saved().get("people", []) if p["id"] == person_id), None)

    def resume(self):
        """Sharing stays on when the app is closed and opened again."""
        if self._saved().get("on"):
            try:
                self.start()
            except Problem as e:
                self.problem = str(e)

    def start(self):
        with self.lock:
            if self.running:
                return
            try:
                server = Server((self.host, self.port), TeamHandler)
            except OSError as e:
                raise Problem(f"Another program already uses the address for sharing (port {self.port}). Close it and try again.") from e
            server.team, self.server, self.problem = self, server, None
            self.port = server.server_address[1]
            threading.Thread(target=server.serve_forever, daemon=True).start()

    def stop(self):
        with self.lock:
            if self.running:
                self.server.shutdown()
                self.server.server_close()
                self.server = None

    # ---------------------------------------------------------------- signing in

    def check(self, password, address, name=""):
        """Returns (who it is, why they don't get in). After a few wrong passwords the same computer has to
        wait, twice as long every time."""
        with self.lock:
            wrong, until = self.tries.get(address, (0, 0))
            wait = until - time.monotonic()
            if wait > 0:
                return None, f"Too many wrong passwords. Try again in {int(wait) + 1} seconds."
            saved = self._saved()
            who, lock = EVERYBODY, saved
            if saved.get("mode") == "each":
                who = lock = next((p for p in saved.get("people", []) if p["name"].lower() == " ".join(name.split()).lower()), {})
            # An unknown name takes as long as a wrong password, so nobody can find out who is in the list.
            given = _hash(password[:200], lock.get("salt", "00" * 16))
            if hmac.compare_digest(given, lock.get("hash", "")):
                self.tries.pop(address, None)
                if "file_key" not in lock:  # the password was chosen before files could be locked with it
                    lock.update({k: v for k, v in _new_lock(password).items() if k.startswith("file")})
                    write_json(self.file, saved)
                return who, None
            wrong += 1
            pause = min(900, 15 * 2 ** (wrong - FREE_TRIES)) if wrong >= FREE_TRIES else 0
            self.tries[address] = (wrong, time.monotonic() + pause)
            if len(self.tries) > 10_000:
                self.tries.pop(next(iter(self.tries)))
            return None, "This name and password don't fit together. If you have forgotten it, ask for a new invitation." if saved.get("mode") == "each" else "That isn't the password. Ask the person who shared this with you."

    def _sign(self, text):
        return hmac.new(self._saved().get("secret", "").encode(), text.encode(), hashlib.sha256).hexdigest()

    def ticket(self, who):
        """A person's ticket ends when their password changes."""
        text = f"{int(time.time()) + STAY_SIGNED_IN}.{who['id']}"
        return f"{text}.{self._sign(text + who.get('hash', ''))}"

    def who(self, ticket):
        """The person a ticket belongs to, or None. With one password for everybody it is EVERYBODY."""
        text, _dot, signature = ticket.rpartition(".")
        until, _dot, person_id = text.partition(".")
        if not until.isdigit() or time.time() >= int(until) or not self._saved().get("secret"):
            return None
        who = self.person(person_id) if self.is_each else EVERYBODY if person_id == "" else None
        return who if who and hmac.compare_digest(signature.encode(), self._sign(text + who.get("hash", "")).encode()) else None

    def page(self, dashboard_id, who):
        """A dashboard as this person sees it. If they may only see some rows or columns, there are no others in it."""
        hides = who.get("hides") or []
        return self.workspace.private_page(dashboard_id, who["sees"], hides) if who["sees"] or hides else self.workspace.page(dashboard_id, shared=True)

    def may_open(self, dashboard_id, who):
        """Whether somebody gets this dashboard at all."""
        if self.comments is None or dashboard_id not in {d["id"] for d in self.workspace.dashboards() if d["shared"]}:
            return False
        try:
            return bool(self.page(dashboard_id, who))
        except (Problem, OSError):
            return False

    def shared(self, who=EVERYBODY):
        settings, found = self.workspace.settings(), []
        for info in self.workspace.dashboards():
            if info["shared"]:
                fresh = self.workspace.refresh_dashboard(info["id"])
                if who["sees"] or who.get("hides"):
                    try:
                        self.page(info["id"], who)
                    except (Problem, OSError):
                        continue  # without the column nobody can tell which rows are theirs
                found.append({"id": fresh["id"], "title": fresh["title"], "built": fresh.get("built"), "problem": fresh.get("problem"), "comments": sum(not c["done"] for c in self.comments.all(info["id"])) if self.comments else 0})
        return {"company": settings["company"], "logo": settings["logo"], "name": who["name"], "dashboards": found}
