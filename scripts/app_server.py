import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from urllib.parse import parse_qs, unquote, urlsplit

import startup
from app_ai import Connection
from app_alerts import Alerts
from app_chat import Chat
from app_columns import Columns
from app_comments import Comments
from app_figures import Figures
from app_http import DASHBOARD_RULES, PAGE_RULES, TYPES, WEB, Body, Handler, Server
from app_mailings import Mailings
from app_online import Published, Tunnel
from app_pivots import Pivots
from app_prepare import Prepare
from app_python import Notebooks
from app_sources import ENGINES, Sources, choose_folder
from app_sql import Worksheets
from app_stores import Stores
from app_team import TeamServer
from app_versions import Versions
from app_workspace import Problem, Workspace
from storage import read_json, write_json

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
        return self.is_own_page() and secrets.compare_digest(self.cookie(app.cookie_name).encode(), app.key.encode())

    def is_own_page(self):
        # Another web page could point its own name at this computer. Then the name is wrong.
        if self.headers.get("Host") not in (f"127.0.0.1:{self.server.app.port}", f"localhost:{self.server.app.port}"):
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
        if seen := re.fullmatch(r"/dashboard/([0-9a-f]{12})/as/([0-9a-f]{12})", path):
            return self.answer(lambda: app.seen_by(seen[1], seen[2]), TYPES[".html"], [("Content-Security-Policy", DASHBOARD_RULES)])
        if chart := re.fullmatch(r"/chart/([0-9a-f]{16})", path):
            return self.answer(lambda: app.workspace.kept_page(chart[1]), TYPES[".html"], [("Content-Security-Policy", DASHBOARD_RULES)])
        if path == "/made":
            return self.answer(lambda: app.workspace.result_page(query.get("file", "")), TYPES[".html"], [("Content-Security-Policy", DASHBOARD_RULES)])
        if path == "/api/chat":
            return self.send_lines(app.chat.follow())
        action = {"/api/state": app.state, "/api/reports": app.workspace.reports, "/api/ai": app.ai.status, "/api/sql": app.sql.all}.get(path)
        if path == "/api/preview":
            action = lambda: app.preview(query.get("file", ""))  # noqa: E731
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
                if query.get("name", "").lower().endswith(".pdf"):
                    return self.server.app.sources.take_pdf(query["name"], body, body.left)
                return self.server.app.workspace.add(query.get("name", ""), body, body.left, query.get("if_exists", "ask"))
            finally:
                body.forget()
                self.close_connection = self.close_connection or body.left > 0

        self.answer(add)

    def do_POST(self):
        # The page without a key can't get in, but it can ask for a window that has one. The key goes to
        # the browser of this computer, and never to whoever asked.
        if urlsplit(self.path).path == "/open" and self.is_own_page():
            return self.answer(lambda: self.server.app.show(self.rfile.read(self.body_length(100))))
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
        self.published, self.tunnel = Published(self.workspace, self.team), Tunnel(self.workspace, self.team)
        self.ai = Connection()
        self.sources = Sources(self.workspace)
        self.alerts = Alerts(self.workspace, address=lambda: f"http://127.0.0.1:{self.port}/#alerts")
        self.versions, self.columns, self.comments = Versions(self.workspace), Columns(self.workspace), Comments(self.workspace)
        self.team.comments = self.comments
        self.stores, self.figures = Stores(self.workspace, self.sources), Figures(self.workspace)
        self.pivots, self.mailings = Pivots(self.workspace), Mailings(self.workspace, self.alerts, self.sources)
        self.sql, self.prepare, self.python = Worksheets(self.workspace, self.sources), Prepare(self.workspace), Notebooks(self.workspace)
        self.chat = Chat(self.workspace, self.ai, self.sources, self.sql, self.prepare, self.alerts, self.figures, self.columns)
        self.idle, self.shown = 0, float("-inf")
        self.running_file = os.path.join(self.workspace.store, "keep_running.json")
        workspace, team, ai, chat, sources, sql, prepare, alerts = self.workspace, self.team, self.ai, self.chat, self.sources, self.sql, self.prepare, self.alerts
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
            "/api/dashboard/figures": lambda m: workspace.figures(m["id"]),
            "/api/dashboard/remove": lambda m: workspace.remove_dashboard(m["id"]),
            "/api/settings": lambda m: workspace.save_settings(m),
            "/api/team": lambda m: self.change_team(m),
            "/api/running": lambda m: self.keep_running(m["on"]),
            "/api/online": lambda m: self.online(),
            "/api/online/files": lambda m: {"files": self.published.choose(m)},
            "/api/online/tunnel": lambda m: {"tunnel": self.tunnel.change(m)},
            "/api/team/choices": lambda m: {"choices": workspace.choices(), "columns": workspace.shared_columns()},
            "/api/team/person": lambda m: team.keep_person(m),
            "/api/team/person/remove": lambda m: team.remove_person(m["id"]),
            "/api/team/person/invite": lambda m: team.invite(m["id"]),
            "/api/source/look": lambda m: sources.look(m),
            "/api/source/add": lambda m: sources.add(m),
            "/api/source/refresh": lambda m: sources.refresh(m["file"], m.get("run")),
            "/api/source/every": lambda m: sources.set_every(m["file"], m["every"]),
            "/api/source/forget": lambda m: sources.forget(m["file"]),
            "/api/source/paste": lambda m: sources.paste(m),
            "/api/source/folder": lambda m: choose_folder(),
            "/api/connection": lambda m: sources.connect(m),
            "/api/connection/remove": lambda m: sources.connections.remove(m["id"]),
            "/api/links": lambda m: workspace.links.look(m.get("run")),
            "/api/links/add": lambda m: workspace.links.add(m),
            "/api/links/remove": lambda m: workspace.links.remove(m),
            "/api/links/use": lambda m: workspace.links.use(m),
            "/api/alerts": lambda m: alerts.public(),
            "/api/alerts/look": lambda m: alerts.look(m),
            "/api/alerts/keep": lambda m: alerts.keep(m),
            "/api/alerts/remove": lambda m: alerts.remove(m["id"]),
            "/api/alerts/read": lambda m: alerts.read(),
            "/api/alerts/way": lambda m: alerts.save_ways(m),
            "/api/alerts/try": lambda m: alerts.try_computer(),
            "/api/figures": lambda m: self.figures.public(),
            "/api/figures/look": lambda m: self.figures.look(m),
            "/api/figures/keep": lambda m: self.figures.keep(m),
            "/api/figures/remove": lambda m: self.figures.remove(m["name"]),
            "/api/figures/back": lambda m: self.figures.put_back(m),
            "/api/dashboard/files": lambda m: self.mailings.make(m),
            "/api/mailings": lambda m: self.mailings.public(),
            "/api/mailings/look": lambda m: self.mailings.look(m),
            "/api/mailings/keep": lambda m: self.mailings.keep(m),
            "/api/mailings/switch": lambda m: self.mailings.switch(m["id"], m["on"]),
            "/api/mailings/remove": lambda m: self.mailings.remove(m["id"]),
            "/api/mailings/back": lambda m: self.mailings.put_back(m["mailing"]),
            "/api/mailings/send": lambda m: self.mailings.send_now(m),
            "/api/versions": lambda m: self.versions.public(m["file"]),
            "/api/versions/look": lambda m: self.versions.look(m),
            "/api/versions/compare": lambda m: self.versions.compare(m),
            "/api/versions/back": lambda m: self.versions.bring_back(m),
            "/api/versions/save": lambda m: self.versions.save_as(m),
            "/api/versions/lost": lambda m: {"lost": self.versions.lost()},
            "/api/columns": lambda m: self.columns.look(m),
            "/api/columns/keep": lambda m: self.columns.keep(m),
            "/api/comments": lambda m: {"comments": self.comments.read(m["dashboard"])},
            "/api/comments/add": lambda m: {"comments": self.comments.add(m["dashboard"], m, m.get("name") or workspace.settings()["company"] or "Me")},
            "/api/comments/done": lambda m: {"comments": self.comments.change(m["dashboard"], m["id"], done=m["done"])},
            "/api/comments/remove": lambda m: {"comments": self.comments.change(m["dashboard"], m["id"])},
            "/api/pivots": lambda m: self.pivots.public(),
            "/api/pivot/open": lambda m: self.pivots.open(m),
            "/api/pivot/keep": lambda m: self.pivots.keep(m),
            "/api/pivot/remove": lambda m: self.pivots.remove(m["id"]),
            "/api/pivot/back": lambda m: self.pivots.put_back(m),
            "/api/pivot/save": lambda m: self.pivots.save(m),
            "/api/pivot/behind": lambda m: self.pivots.behind(m),
            "/api/pivot/dashboard": lambda m: self.pivots.put_on_dashboard(m),
            "/api/store": lambda m: self.stores.save(m),
            "/api/store/change": lambda m: self.stores.change(m),
            "/api/sql/tables": lambda m: sql.tables(),
            "/api/sql/columns": lambda m: sql.columns(m),
            "/api/sql/run": lambda m: sql.run(m),
            "/api/sql/rows": lambda m: sql.rows(m),
            "/api/sql/column": lambda m: sql.column(m),
            "/api/sql/save": lambda m: sql.save(m),
            "/api/sql/chart": lambda m: sql.chart(m),
            "/api/sql/dashboard": lambda m: sql.put_on_dashboard(m),
            "/api/sql/sheet": lambda m: sql.keep(m),
            "/api/sql/sheet/remove": lambda m: sql.remove(m["id"]),
            "/api/sql/sheet/back": lambda m: sql.put_back(m),
            "/api/python": lambda m: self.python.public(),
            "/api/python/agree": lambda m: self.python.agree(),
            "/api/python/keep": lambda m: self.python.keep(m),
            "/api/python/remove": lambda m: self.python.remove(m["id"]),
            "/api/python/back": lambda m: self.python.put_back(m),
            "/api/python/run": lambda m: self.python.run(m),
            "/api/python/so_far": lambda m: self.python.so_far(m),
            "/api/python/stop": lambda m: self.python.stop(m),
            "/api/python/anew": lambda m: self.python.begin_anew(m["id"]),
            "/api/python/install": lambda m: self.python.install(m),
            "/api/python/jupyter": lambda m: self.python.for_jupyter(m),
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
            "settings": workspace.settings(), "team": self.team.status(), "rules": workspace.rules(), "ai": self.ai.status(), "linked": workspace.links.groups(), "alerts": self.alerts.count(), "keeps_running": self.keeps_running, "stored": self.stores.public(), "figures": self.figures.names(), "comments": self.comments.counts(),
            "sources": {**self.python.origins(), **self.sources.public()}, "connections": self.sources.connections.public(), "engines": ENGINES, "stamp": self.sources.stamp,
        }

    def preview(self, file_id):
        """The first rows of a file, with what somebody has written down about its columns."""
        shown = self.workspace.preview(file_id)
        meanings = self.columns.of(file_id, [c["name"] for c in shown["columns"]])
        return {**shown, "columns": [{**c, "meaning": meanings.get(c["name"])} for c in shown["columns"]]}

    @property
    def keeps_running(self):
        return bool(read_json(self.running_file, {}).get("on"))

    def keep_running(self, on):
        """Goes on fetching, watching and sharing when no window is open, and is there again after the
        computer was started."""
        try:
            (startup.turn_on if on else startup.turn_off)(self.workspace.folder)
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            raise Problem(str(e) if isinstance(e, ValueError) else "This computer didn't allow it.") from e
        write_json(self.running_file, {"on": bool(on)})
        return {"on": bool(on)}

    def change_team(self, message):
        status = self.team.change(message)
        self.tunnel.follow_team()
        return status

    def online(self):
        return {"files": self.published.status(), "tunnel": self.tunnel.status()}

    def seen_by(self, dashboard_id, person_id):
        """A dashboard the way a colleague gets it, so that the owner can make sure."""
        person = self.team.person(person_id)
        if person is None:
            raise Problem("This person isn't in the list any more.")
        return self.team.page(dashboard_id, person)

    def show(self, _message=None):
        """Opens the app in the browser again. Asking for it many times doesn't open many windows."""
        if time.monotonic() - self.shown > 3:
            self.shown = time.monotonic()
            webbrowser.open(self.address)
        return {}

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
        self.tunnel.stop()
        self.team.stop()
        self.server.shutdown()

    def _watch(self):
        """Closes the app some time after its last window was closed. Ticks are counted instead of
        looking at the clock, so that a computer that was asleep doesn't close it."""
        while self.idle < IDLE_TICKS:
            time.sleep(30)
            self.workspace.rest()
            if not self.sources.is_working:
                threading.Thread(target=self._look_after, daemon=True).start()
            is_working = self.workspace.running or self.chat.busy or self.ai.is_downloading
            self.idle = 0 if self.team.running or is_working or self.keeps_running else self.idle + 1
        self.stop()

    def _look_after(self):
        """Keeps what has changed, fetches what is due, and then looks at the numbers that somebody wants to be
        told about."""
        self.versions.look_after()
        self.sources.refresh_what_is_due()
        if self.alerts.check():
            self.sources.stamp += 1  # the window asks for it, and shows the news
        self.tunnel.look_after()
        self.published.look_after()
        self.stores.look_after()
        self.mailings.check()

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
        def resume():
            self.team.resume()
            self.tunnel.resume()

        for job in (self._watch, self._warm_up, resume):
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
