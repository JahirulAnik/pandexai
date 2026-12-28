import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, unquote, urlsplit

from app_ai import Connection
from app_chat import Chat
from app_http import DASHBOARD_RULES, PAGE_RULES, TYPES, WEB, Body, Handler, Server
from app_prepare import Prepare
from app_sources import ENGINES, Sources, choose_folder
from app_sql import Worksheets
from app_team import TeamServer
from app_workspace import Problem, Workspace

# The app's window is a web page that this server gives to one browser on this computer. Nobody
# else can use it: it only listens on this computer, and every request needs the key that the
# start page hands to the browser. Colleagues get dashboards from a second server (app_team.py)
# that knows nothing but the shared dashboards.

MAX_MESSAGE = 4_000_000
# Without any open window and without sharing, the app closes after this many half minutes.
IDLE_TICKS = 120


class AppHandler(Handler):
    unwanted = 1 << 30  # only this computer can send something

    def allowed(self):
        app = self.server.app
        # Another web page could point its own name at this computer. Then the name is wrong.
        if self.headers.get("Host") not in (f"127.0.0.1:{app.port}", f"localhost:{app.port}"):
            return False
        if not secrets.compare_digest(self.cookie(app.cookie_name).encode(), app.key.encode()):
            return False
        if self.command in ("GET", "HEAD"):
            return True
        # A page from somewhere else can't set this header, and the browser says where it is from.
        return self.headers.get("X-Pandexai") == "app" and self.headers.get("Origin") in (None, f"http://{self.headers['Host']}")

    def do_GET(self):
        app, address = self.server.app, urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(address.query).items()}
        path = unquote(address.path)
        if path == "/" and "key" in query and secrets.compare_digest(query["key"].encode(), app.key.encode()):
            cookie = f"{app.cookie_name}={app.key}; Path=/; HttpOnly; SameSite=Strict"
            return self.redirect("/", [("Set-Cookie", cookie)])
        if re.fullmatch(r"/[\w-]+\.(css|js|svg|png)", path) and os.path.isfile(os.path.join(WEB, path[1:])):
            return self.send_web(path[1:], PAGE_RULES)
        if not self.allowed():
            return self.send_web("closed.html", PAGE_RULES, 403)
        if path == "/":
            return self.send_web("app.html", PAGE_RULES)
        dashboard = re.fullmatch(r"/dashboard/([0-9a-f]{12})", path)
        if dashboard:
            return self.answer(lambda: app.workspace.page(dashboard[1]), TYPES[".html"], [("Content-Security-Policy", DASHBOARD_RULES)])
        if path == "/api/chat":
            return self.send_lines(app.chat.follow())
        action = {"/api/state": app.state, "/api/reports": app.workspace.reports, "/api/ai": app.ai.status, "/api/sql": app.sql.all}.get(path)
        if path == "/api/preview":
            action = lambda: app.workspace.preview(query.get("file", ""))  # noqa: E731
        if path == "/api/report":
            action = lambda: app.workspace.report(query.get("id", ""))  # noqa: E731
        if action is None:
            return self.send(json.dumps({"error": "There is nothing here."}), status=404)
        self.answer(action)

    def do_PUT(self):
        """An added file. It is written straight to the disk, however big it is."""
        if not self.allowed():
            return self.refuse()
        query = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}

        def add():
            body = Body(self.rfile, self.body_length(1 << 40))
            try:
                return self.server.app.workspace.add(query.get("name", ""), body, body.left, query.get("if_exists", "ask"))
            finally:
                body.forget()
                self.close_connection = self.close_connection or body.left > 0

        self.answer(add)

    def do_POST(self):
        if not self.allowed():
            return self.refuse()
        action = self.server.app.actions.get(urlsplit(self.path).path)

        def act():
            message = json.loads(self.rfile.read(self.body_length(MAX_MESSAGE)) or b"{}")
            if action is None or not isinstance(message, dict):
                raise Problem("PandexAI doesn't know this action.")
            return action(message)

        self.answer(act)

    def answer(self, action, kind="application/json", headers=()):
        status = 200
        try:
            result = action()
        except Problem as e:
            result, status = {"error": str(e), "way_out": getattr(e, "way_out", None)}, 400
        except (KeyError, TypeError, ValueError) as e:
            result, status = {"error": f"This didn't work ({type(e).__name__}: {e})."}, 400
        except PermissionError as e:
            name = os.path.basename(e.filename or "A file")
            result, status = {"error": f"{name} is open in another program, such as Excel. Close it there and try again."}, 400
        except OSError as e:
            result, status = {"error": f"The computer refused: {e.strerror or e}."}, 400
        if isinstance(result, bytes) and status == 200:
            return self.send(result, kind, headers=headers)
        self.send(json.dumps(result), status=status)


class App:
    def __init__(self, folder, port=0, version=""):
        self.workspace = Workspace(folder)
        self.version = version
        self.key = secrets.token_urlsafe(32)
        self.server = Server(("127.0.0.1", port), AppHandler)
        self.server.app = self
        self.port = self.server.server_address[1]
        # Two folders can be open at the same time, and cookies don't know about ports.
        self.cookie_name = f"pandexai_{self.port}"
        self.team = TeamServer(self.workspace)
        self.ai = Connection()
        self.sources = Sources(self.workspace)
        self.sql, self.prepare = Worksheets(self.workspace, self.sources), Prepare(self.workspace)
        self.chat = Chat(self.workspace, self.ai, self.sources, self.sql, self.prepare)
        self.idle = 0
        workspace, team, ai, chat, sources, sql, prepare = self.workspace, self.team, self.ai, self.chat, self.sources, self.sql, self.prepare
        self.actions = {
            "/api/run": lambda m: workspace.run(m["command"], m["files"], m.get("options"), m.get("run")),
            "/api/stop": lambda m: workspace.stop(m["run"]),
            "/api/remove": lambda m: workspace.remove(m["file"]),
            "/api/undo": lambda m: workspace.undo(m["undo"]),
            "/api/example": lambda m: workspace.add_examples(),
            "/api/rules": lambda m: workspace.save_rules(m["rules"]),
            "/api/open": lambda m: self.open(m["file"], m.get("folder", False)),
            "/api/dashboard": lambda m: workspace.make_dashboard(m["file"], m["title"], m.get("run")),
            "/api/dashboard/save": lambda m: workspace.save_dashboard(m["id"], m["layout"], m.get("logo")),
            "/api/dashboard/refresh": lambda m: workspace.refresh_dashboard(m["id"], m.get("always", False)),
            "/api/dashboard/share": lambda m: workspace.share_dashboard(m["id"], m["shared"]),
            "/api/dashboard/remove": lambda m: workspace.remove_dashboard(m["id"]),
            "/api/settings": lambda m: workspace.save_settings(m),
            "/api/team": lambda m: team.change(m),
            "/api/source/look": lambda m: sources.look(m),
            "/api/source/add": lambda m: sources.add(m),
            "/api/source/refresh": lambda m: sources.refresh(m["file"], m.get("run")),
            "/api/source/every": lambda m: sources.set_every(m["file"], m["every"]),
            "/api/source/forget": lambda m: sources.forget(m["file"]),
            "/api/source/paste": lambda m: sources.paste(m),
            "/api/source/folder": lambda m: choose_folder(),
            "/api/connection": lambda m: sources.connect(m),
            "/api/connection/remove": lambda m: sources.connections.remove(m["id"]),
            "/api/sql/tables": lambda m: sql.tables(),
            "/api/sql/columns": lambda m: sql.columns(m),
            "/api/sql/run": lambda m: sql.run(m),
            "/api/sql/rows": lambda m: sql.rows(m),
            "/api/sql/column": lambda m: sql.column(m),
            "/api/sql/save": lambda m: sql.save(m),
            "/api/sql/sheet": lambda m: sql.keep(m),
            "/api/sql/sheet/remove": lambda m: sql.remove(m["id"]),
            "/api/sql/sheet/back": lambda m: sql.put_back(m),
            "/api/prepare/open": lambda m: prepare.open(m),
            "/api/prepare/look": lambda m: prepare.look(m),
            "/api/prepare/column": lambda m: prepare.column(m),
            "/api/prepare/save": lambda m: prepare.save(m),
            "/api/prepare/functions": lambda m: prepare.functions(),
            "/api/ai/look": lambda m: ai.look_for_local(),
            "/api/ai/connect": lambda m: ai.connect(m),
            "/api/ai/disconnect": lambda m: ai.disconnect(),
            "/api/ai/download": lambda m: ai.start_download(m["model"]),
            "/api/ai/download/stop": lambda m: ai.stop_download(),
            "/api/chat/open": lambda m: chat.get_ready(),
            "/api/chat/say": lambda m: chat.say(m["text"], m.get("view")),
            "/api/chat/again": lambda m: chat.again(),
            "/api/chat/stop": lambda m: chat.stop(),
            "/api/chat/new": lambda m: chat.new(),
            "/api/chat/undo": lambda m: chat.undo_new(),
            "/api/ping": lambda m: self.ping(),
            "/api/close": lambda m: self.close(),
        }

    @property
    def address(self):
        return f"http://127.0.0.1:{self.port}/?key={self.key}"

    def state(self):
        workspace = self.workspace
        return {
            "folder": workspace.folder, "version": self.version, "files": workspace.files(), "dashboards": workspace.dashboards(),
            "settings": workspace.settings(), "team": self.team.status(), "rules": workspace.rules(), "ai": self.ai.status(),
            "sources": self.sources.public(), "connections": self.sources.connections.public(), "engines": ENGINES, "stamp": self.sources.stamp,
        }

    def open(self, file_id, folder=False):
        """Opens a file in the program that belongs to it, or shows where it is."""
        path = self.workspace.folder if file_id == "" else self.workspace.result_path(file_id)
        open_on_this_computer(path, folder and file_id != "")
        return {}

    def ping(self):
        self.idle = 0
        return {"stamp": self.sources.stamp}

    def close(self):
        threading.Thread(target=self.stop, daemon=True).start()
        return {}

    def stop(self):
        time.sleep(0.2)  # the answer to "close" still has to reach the browser
        self.chat.stop()
        self.ai.stop_download()
        for run_id in list(self.workspace.running):
            self.workspace.stop(run_id)
        self.workspace.rest(everything=True)
        self.team.stop()
        self.server.shutdown()

    def _watch(self):
        """Closes the app some time after its last window was closed. Ticks are counted instead of
        looking at the clock, so that a computer that was asleep doesn't close it."""
        while self.idle < IDLE_TICKS:
            time.sleep(30)
            self.workspace.rest()
            if not self.sources.is_working:
                threading.Thread(target=self.sources.refresh_what_is_due, daemon=True).start()
            is_working = self.workspace.running or self.chat.busy or self.ai.is_downloading
            self.idle = 0 if self.team.running or is_working else self.idle + 1
        self.stop()

    def _warm_up(self):
        """Loading pandas takes a second or two, and so does what talks to Claude. Doing it now makes
        the first preview and the first answer quick."""
        import clean  # noqa: F401

        if self.ai.status()["kind"] == "claude":
            try:
                self.ai.open()
            except Problem:
                pass  # the chat will say what is wrong

    def serve(self):
        for job in (self._watch, self._warm_up, self.team.resume):
            threading.Thread(target=job, daemon=True).start()
        try:
            self.server.serve_forever()
        finally:
            self.server.server_close()


def open_on_this_computer(path, show_in_folder):
    if os.name == "nt":
        if show_in_folder:
            subprocess.Popen(["explorer", f"/select,{path}"])
        else:
            os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", *(["-R"] if show_in_folder else []), path])
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path) if show_in_folder else path])
