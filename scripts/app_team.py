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
from storage import read_json, write_json

# The dashboards for colleagues. This server can be reached from the whole network, so it knows
# only three things: a password, the list of shared dashboards, and their pages. It has no way to
# the files, the reports or the commands.

PORT = 8721
COOKIE = "pandexai_team"
STAY_SIGNED_IN = 30 * 24 * 3600
FREE_TRIES = 5


def _hash(password, salt):
    return hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()


class TeamHandler(Handler):
    def do_GET(self):
        team, path = self.server.team, unquote(urlsplit(self.path).path)
        if re.fullmatch(r"/(base|team)\.css|/team\.js|/icon\.svg", path) and os.path.isfile(os.path.join(WEB, path[1:])):
            return self.send_web(path[1:], PAGE_RULES)
        if not team.knows(self.cookie(COOKIE)):
            return self.sign_in_page("", path)
        if path == "/" or re.fullmatch(r"/[0-9a-f]{12}", path):
            return self.send_web("team.html", PAGE_RULES)
        page = re.fullmatch(r"/([0-9a-f]{12})/page", path)
        try:
            if path == "/list":
                return self.send(json.dumps(team.shared()))
            if page and page[1] in {d["id"] for d in team.shared()["dashboards"]}:
                team.workspace.refresh_dashboard(page[1])
                rules = [("Content-Security-Policy", DASHBOARD_RULES)]
                return self.send(team.workspace.page(page[1], shared=True), TYPES[".html"], headers=rules)
        except (Problem, OSError):
            pass
        self.send("This dashboard isn't shared any more.", "text/plain; charset=utf-8", 404)

    def do_POST(self):
        team, address = self.server.team, urlsplit(self.path)
        try:
            form = parse_qs(self.rfile.read(self.body_length(4000)).decode("utf-8", "replace"))
        except Problem as e:
            return self.sign_in_page(str(e), "/")
        if address.path != "/sign-in":
            return self.send("There is nothing here.", "text/plain; charset=utf-8", 404)
        target = form.get("to", ["/"])[0]
        target = target if re.fullmatch(r"/([0-9a-f]{12})?", target) else "/"
        problem = team.check(form.get("password", [""])[0], self.client_address[0])
        if problem:
            return self.sign_in_page(problem, target)
        cookie = f"{COOKIE}={team.ticket()}; Path=/; HttpOnly; SameSite=Lax; Max-Age={STAY_SIGNED_IN}"
        self.redirect(target, [("Set-Cookie", cookie)])

    def sign_in_page(self, problem, target):
        with open(os.path.join(WEB, "sign-in.html"), encoding="utf-8") as f:
            page = f.read()
        words = {"COMPANY": self.server.team.workspace.settings()["company"] or "PandexAI", "PROBLEM": problem, "TO": target}
        page = re.sub(r"\{\{(\w+)\}\}", lambda m: html.escape(words[m[1]]), page)
        self.send(page, TYPES[".html"], 401 if problem else 200, [("Content-Security-Policy", PAGE_RULES)])


class TeamServer:
    def __init__(self, workspace, host="0.0.0.0", port=PORT):
        self.workspace, self.host, self.port = workspace, host, port
        self.file = os.path.join(workspace.store, "team.json")
        self.server, self.problem = None, None
        self.tries = {}
        self.lock = threading.Lock()

    @property
    def running(self):
        return self.server is not None

    def _saved(self):
        return read_json(self.file, {})

    def status(self):
        saved = self._saved()
        return {"on": self.running, "has_password": "hash" in saved, "links": self._links() if self.running else [], "problem": self.problem}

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
        if message.get("password"):
            password, salt = str(message["password"]), secrets.token_hex(16)
            if not 8 <= len(password) <= 200:
                raise Problem("Use at least 8 characters for the password.")
            # A new secret signs everybody out who knew the old password.
            saved.update(salt=salt, hash=_hash(password, salt), secret=secrets.token_hex(32))
        if "on" in message:
            if message["on"] and "hash" not in saved:
                raise Problem("Choose a password first, so that only your team can open the dashboards.")
            saved["on"] = bool(message["on"])
        write_json(self.file, saved)
        if saved.get("on"):
            self.start()
        else:
            self.stop()
        return self.status()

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

    def check(self, password, address):
        """Why this password doesn't get in, or None if it does. After a few wrong ones the same
        computer has to wait, twice as long every time."""
        with self.lock:
            wrong, until = self.tries.get(address, (0, 0))
            wait = until - time.monotonic()
            if wait > 0:
                return f"Too many wrong passwords. Try again in {int(wait) + 1} seconds."
            saved = self._saved()
            if "hash" in saved and hmac.compare_digest(_hash(password[:200], saved["salt"]), saved["hash"]):
                self.tries.pop(address, None)
                return None
            wrong += 1
            pause = min(900, 15 * 2 ** (wrong - FREE_TRIES)) if wrong >= FREE_TRIES else 0
            self.tries[address] = (wrong, time.monotonic() + pause)
            if len(self.tries) > 10_000:
                self.tries.pop(next(iter(self.tries)))
            return "That isn't the password. Ask the person who shared this with you."

    def _sign(self, text):
        return hmac.new(self._saved().get("secret", "").encode(), text.encode(), hashlib.sha256).hexdigest()

    def ticket(self):
        until = str(int(time.time()) + STAY_SIGNED_IN)
        return f"{until}.{self._sign(until)}"

    def knows(self, ticket):
        until, _dot, signature = ticket.partition(".")
        if not until.isdigit() or not self._saved().get("secret"):
            return False
        return hmac.compare_digest(signature.encode(), self._sign(until).encode()) and time.time() < int(until)

    def shared(self):
        settings, found = self.workspace.settings(), []
        for info in self.workspace.dashboards():
            if info["shared"]:
                fresh = self.workspace.refresh_dashboard(info["id"])
                found.append({"id": fresh["id"], "title": fresh["title"], "built": fresh.get("built"), "problem": fresh.get("problem")})
        return {"company": settings["company"], "logo": settings["logo"], "dashboards": found}
