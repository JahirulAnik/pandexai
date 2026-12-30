import ftplib
import hashlib
import io
import json
import os
import platform
import re
import signal
import ssl
import subprocess
import tarfile
import threading
import time
import urllib.request
from urllib.parse import urlsplit

import lockbox
from app_http import WEB
from app_team import EVERYBODY
from app_workspace import Problem, _install, one_line
from extras import MissingExtra
from storage import HOME, Drawer, lock_up, read_json, unlock, write_json

# The dashboards for people who aren't in the same network. There are two ways. One is a locked file in a
# place of the company's own: a folder that OneDrive or Google Drive keeps in step, or its web space. It can
# be opened even when this computer is off. The other is a tunnel: an address on the internet that leads
# to this computer while it is running.

PATIENCE = 30


class Published:
    """The locked files, and where they are."""

    def __init__(self, workspace, team, home=None):
        self.workspace, self.team = workspace, team
        self.file, self.drawer = os.path.join(workspace.store, "published.json"), Drawer("webspace.json", home)
        self.lock, self.is_working = threading.RLock(), False

    def _saved(self):
        return {"place": None, "done": {}, **read_json(self.file, {})}

    def status(self):
        saved = self._saved()
        place = saved["place"]
        files = sorted(saved["done"])
        base = (place or {}).get("address", "").rstrip("/")
        return {
            "place": {k: v for k, v in place.items() if k != "secret"} if place else None, "files": [{"name": name, "address": f"{base}/{_in_address(name)}" if base else None} for name in files],
            "when": saved.get("when"), "problem": saved.get("problem"), "without": saved.get("without", [])}

    def choose(self, message):
        """Begins to put the dashboards somewhere. The place is tried out by doing it."""
        kind = message.get("kind")
        if kind is None:
            return self.stop()
        if kind == "folder":
            path = os.path.abspath(os.path.expanduser(str(message.get("path") or "").strip().strip('"')))
            if not message.get("path") or not os.path.isdir(path):
                raise Problem("Choose a folder first.")
            if os.path.realpath(path).startswith(os.path.realpath(self.workspace.folder) + os.sep) or os.path.realpath(path) == os.path.realpath(self.workspace.folder):
                raise Problem("Choose a folder that isn't inside your PandexAI folder, such as one in OneDrive.")
            place = {"kind": "folder", "path": path}
        elif kind == "ftp":
            before = self._saved()["place"] or {}
            place = {"kind": "ftp", **{k: one_line(message.get(k) or "", 300) for k in ("host", "user", "path", "address")}, "port": int(message.get("port") or 21)}
            if not place["host"] or not place["user"]:
                raise Problem("Type the server and the user of your web space.")
            if place["address"] and not re.match(r"https://", place["address"]):
                raise Problem("The address of your site has to begin with https://. Without it a browser can't unlock the file.")
            secret = str(message.get("secret") or "") or (self.drawer.read().get("secret") and unlock(self.drawer.read()["secret"]) if before.get("host") == place["host"] else "")
            if not secret:
                raise Problem("Type the password of your web space.")
            self.drawer.change(secret=lock_up(secret))
        else:
            raise Problem("Choose where the dashboards should go.")
        with self.lock:
            before = self._saved()
            write_json(self.file, {"place": place, "done": {}})
            try:
                self.publish()
            except Problem:
                write_json(self.file, before)
                raise
        return self.status()

    def stop(self):
        """Takes the files back. Copies that somebody has saved stay locked."""
        with self.lock:
            saved = self._saved()
            if saved["place"]:
                try:
                    with self._open(saved["place"]) as place:
                        for name in saved["done"]:
                            place.remove(name)
                except (Problem, OSError):
                    pass
            write_json(self.file, {"place": None, "done": {}})
        return self.status()

    # ---------------------------------------------------------------- the files

    def _audiences(self):
        """Who gets a file: [(file name, person, key, salt)], and the names of those without a password yet."""
        saved = self.team.saved()
        if saved.get("mode") != "each":
            if "file_key" not in saved:
                raise Problem("Choose a password for your team first. The files are locked with it.")
            return [("Dashboards.html", EVERYBODY, saved["file_key"], saved["file_salt"])], []
        people = saved.get("people", [])
        return [(f"{_file_name(p['name'])}.html", p, p["file_key"], p["file_salt"]) for p in people if "file_key" in p], [p["name"] for p in people if "file_key" not in p]

    def publish(self, only_if_changed=False):
        """Writes the files that aren't the newest ones, and removes those of people who have left."""
        with self.lock:
            saved = self._saved()
            if not saved["place"]:
                return False
            audiences, without = self._audiences()
            settings, wanted = self.workspace.settings(), {}
            for name, who, key, salt in audiences:
                shared = self.team.shared(who)
                mark = hashlib.sha256(repr([[(d["id"], d["title"], d["built"]) for d in shared["dashboards"]], key, settings["company"], settings["color"], bool(settings["logo"])]).encode()).hexdigest()
                wanted[name] = (mark, who, key, salt, shared)
            if only_if_changed and {name: w[0] for name, w in wanted.items()} == saved["done"]:
                return False
            done = dict(saved["done"])
            try:
                with self._open(saved["place"]) as place:
                    for name in set(done) - set(wanted):
                        place.remove(name)
                        del done[name]
                    for name, (mark, who, key, salt, shared) in wanted.items():
                        if done.get(name) != mark:
                            place.write(name, self._locked(who, key, salt, shared))
                            done[name] = mark
                saved.update(when=time.time(), problem=None)
            except (OSError, ftplib.Error, Problem) as e:
                saved.update(problem=_in_words(e))
                if not only_if_changed:
                    raise Problem(saved["problem"]) from e
            finally:
                write_json(self.file, {**saved, "done": done, "without": without})
            return True

    def _locked(self, who, key, salt, shared):
        dashboards = [{"title": d["title"], "built": d["built"], "page": self.team.page(d["id"], who).decode("utf-8")} for d in shared["dashboards"]]
        content = {"company": shared["company"], "logo": shared["logo"], "name": who["name"], "dashboards": dashboards}
        key = unlock(key)
        if key is None:
            raise Problem("The password was chosen on another computer. Choose it again.")
        title = f"{shared['company']} dashboards" if shared["company"] else "Dashboards"
        try:
            return lockbox.locked_page(content, bytes.fromhex(key), salt, title).encode("utf-8")
        except MissingExtra as e:
            _install(e.module)
            return lockbox.locked_page(content, bytes.fromhex(key), salt, title).encode("utf-8")

    def _open(self, place):
        return _Folder(place["path"]) if place["kind"] == "folder" else _WebSpace(place, unlock(self.drawer.read().get("secret") or "") or "")

    def look_after(self):
        """Called every half minute: newer numbers go to where the files are."""
        if self.is_working or not self._saved()["place"]:
            return
        self.is_working = True
        try:
            self.publish(only_if_changed=True)
        except Problem:
            pass  # the page shows it
        finally:
            self.is_working = False


def _file_name(name):
    return re.sub(r'[\x00-\x1f<>:"/\\|?*]+', " ", name).strip(" .")[:80] or "Dashboards"


def _in_address(name):
    from urllib.parse import quote

    return quote(name)


def _in_words(e):
    if isinstance(e, Problem):
        return str(e)
    if isinstance(e, ftplib.error_perm):
        return f"The web space refused it. ({' '.join(str(e).split())[:200]})"
    if isinstance(e, PermissionError):
        return "This folder can't be written to at the moment."
    return f"The place can't be reached at the moment. ({' '.join(str(e).split())[:200]})"


class _Folder:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        if not os.path.isdir(self.path):
            raise Problem(f"The folder '{self.path}' isn't there any more.")
        return self

    def __exit__(self, *given):
        pass

    def write(self, name, content):
        from storage import write_file

        write_file(os.path.join(self.path, name), content)

    def remove(self, name):
        if os.path.exists(os.path.join(self.path, name)):
            os.remove(os.path.join(self.path, name))


class _WebSpace:
    """FTP with encryption. A web space that only takes a password in the clear isn't used."""

    def __init__(self, place, secret):
        self.place, self.secret, self.line = place, secret, None

    def __enter__(self):
        context = ssl.create_default_context()
        if self.place["host"] in ("localhost", "127.0.0.1"):  # only in tests
            context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
        self.line = ftplib.FTP_TLS(timeout=PATIENCE, context=context)
        try:
            self.line.connect(self.place["host"], self.place["port"])
            self.line.login(self.place["user"], self.secret)  # this turns the encryption on first
            self.line.prot_p()
            for part in filter(None, self.place["path"].strip("/").split("/")):
                if part not in [n.rpartition("/")[2] for n in self._names()]:
                    self.line.mkd(part)
                self.line.cwd(part)
        except ftplib.error_perm as e:
            self.line.close()
            if str(e).startswith("530"):
                raise Problem("The web space doesn't accept this user and password.") from e
            if str(e)[:3] in ("500", "502", "504"):
                raise Problem("This web space offers no encryption for FTP, so your password could be read on the way. Ask your provider for FTPS.") from e
            raise
        return self

    def __exit__(self, *given):
        try:
            self.line.quit()
        except (OSError, ftplib.Error):
            self.line.close()

    def _names(self):
        try:
            return self.line.nlst()
        except ftplib.error_perm:  # an empty folder, for some servers
            return []

    def write(self, name, content):
        """Under another name first, so that nobody loads half a file."""
        self.line.storbinary(f"STOR {name}.new", io.BytesIO(content))
        try:
            self.line.rename(f"{name}.new", name)
        except ftplib.error_perm:  # some servers don't replace a file
            self.line.delete(name)
            self.line.rename(f"{name}.new", name)

    def remove(self, name):
        try:
            self.line.delete(name)
        except ftplib.error_perm:
            pass  # somebody has removed it already


# ---------------------------------------------------------------- the tunnel

TUNNEL_VERSION = "2026.12.2"
SOURCE = f"https://github.com/cloudflare/cloudflared/releases/download/{TUNNEL_VERSION}/"
# What Cloudflare has published, with its fingerprints. Anything else is not run.
PROGRAMS = {
    ("Windows", "x86_64"): ("cloudflared-windows-amd64.exe", 56_006_800, "6957105acaf646bd45a85f651057bde93738a7124dc41d6324f8abfe530a7264"),
    ("Darwin", "x86_64"): ("cloudflared-darwin-amd64.tgz", 22_082_726, "f64432dc7b116f78f70853900cc2bb2fd8bc2d9b38acd704b23dcdce2cacfa97"),
    ("Darwin", "arm64"): ("cloudflared-darwin-arm64.tgz", 20_120_113, "9a01239dc2fbdb1af4b7ea7230db612069ae2e6a2ca4466ee70e18b04b7156e3"),
    ("Linux", "x86_64"): ("cloudflared-linux-amd64", 40_733_367, "758796d8fdea3c095a6899865e50a7a80b99d12d63a6e0e881ac14dcb1da51c2"),
    ("Linux", "arm64"): ("cloudflared-linux-arm64", 38_129_246, "4dcab96c353485a9b7f3919c2762f2875560553469460c821a696b6f16e2d947"),
}
ADDRESS = re.compile(r"https://[a-z0-9]+(?:-[a-z0-9]+)+\.trycloudflare\.com")
NAMES = "https://cloudflare-dns.com/dns-query?type=A&name="
OWN_PAGE = re.compile(r"metrics server on (127\.0\.0\.1:\d+)")
BETWEEN, LOST, AGAIN = 10, 90, 180  # seconds
AGENT = {"User-Agent": "Mozilla/5.0 (compatible)"}


def leads_here(address):
    """Whether somebody on the internet would get here. Cloudflare needs up to a quarter of an hour to make a
    new address known (cloudflared issue 1835). Until then it is only asked about the name, because a computer
    that has tried the address too early remembers for a while that there is no such thing."""
    host = urlsplit(address).hostname
    try:
        if host.endswith(".trycloudflare.com"):
            with urllib.request.urlopen(urllib.request.Request(NAMES + host, headers={**AGENT, "Accept": "application/dns-json"}), timeout=PATIENCE) as answer:
                if not json.load(answer).get("Answer"):
                    return False
        with open(os.path.join(WEB, "icon.svg"), "rb") as f, urllib.request.urlopen(urllib.request.Request(f"{address}/icon.svg", headers=AGENT), timeout=PATIENCE) as answer:
            return answer.read(1 << 20) == f.read()
    except (OSError, ValueError):
        return False


def _program():
    machine = {"amd64": "x86_64", "aarch64": "arm64"}.get(platform.machine().lower(), platform.machine().lower())
    return PROGRAMS.get((platform.system(), machine)) or PROGRAMS.get((platform.system(), "x86_64") if platform.system() == "Windows" else None)


class Tunnel:
    def __init__(self, workspace, team, home=None):
        self.team, self.file = team, os.path.join(workspace.store, "tunnel.json")
        self.tools, self.drawer = os.path.join(home or HOME, "tools"), Drawer("tunnel.json", home)
        self.process, self.address, self.problem, self.done, self.lock = None, None, None, None, threading.RLock()
        self.waits_since = None  # the tunnel is open, but its address doesn't lead here yet
        self.lost_since = self.own_page = None  # it has no connection, and where Cloudflare's program says so
        self.found = threading.Event()  # start() is waiting for the first answer

    @property
    def path(self):
        return os.path.join(self.tools, f"cloudflared-{TUNNEL_VERSION}{'.exe' if os.name == 'nt' else ''}")

    def status(self):
        program, own = _program(), self.drawer.read()
        is_on = self.process is not None and self.process.poll() is None
        if self.process is not None and not is_on and self.problem is None and self.address:
            self.problem, self.address = "The tunnel has ended. It is opened again in a moment.", None
        return {
            "possible": program is not None, "size": program[1] if program else None, "is_here": os.path.exists(self.path), "done": self.done,
            "on": is_on, "address": self.address if is_on and self.waits_since is None else None, "waiting": round(time.monotonic() - self.waits_since) if is_on and self.waits_since is not None else None, "is_lost": is_on and self.lost_since is not None, "problem": self.problem, "own_address": own.get("address"), "wanted": read_json(self.file, {}).get("on", False)}

    def change(self, message):
        """Turns it on or off. With a token from Cloudflare it always has the same address."""
        if "token" in message:
            token, address = str(message["token"] or "").strip(), str(message.get("address") or "").strip().rstrip("/")
            if token and not re.fullmatch(r"https://[\w.-]+", address):
                raise Problem("Type the address that you have given the tunnel at Cloudflare, such as https://dashboards.example.com")
            self.drawer.write({"token": lock_up(token), "address": address} if token else {})
        if "on" in message:
            if message["on"] and not self.team.running:
                raise Problem("Start sharing first. The tunnel leads to the page for your team.")
            self._note(on=bool(message["on"]))
            if message["on"]:
                self.problem, self.done = None, 0  # before the thread, which can be over in no time
                threading.Thread(target=self._start_safely, daemon=True).start()
            else:
                self.stop()
        return self.status()

    def _start_safely(self):
        try:
            self.start()
            self.problem = None
        except (Problem, OSError) as e:
            self.problem = f"{e if isinstance(e, Problem) else 'The tunnel could not be opened. Check the internet connection.'} It is tried again every few minutes."
        finally:
            self.done = None

    def resume(self):
        self._end_the_old_one()
        if read_json(self.file, {}).get("on") and self.team.running:
            self.done = 0
            self._start_safely()

    def follow_team(self):
        """Without the page for the team there is nothing to lead to. When it is there again, so is the tunnel."""
        if not self.team.running:
            self.stop()
        elif self.process is None and self.done is None and read_json(self.file, {}).get("on"):
            self.done = 0
            threading.Thread(target=self._start_safely, daemon=True).start()

    def look_after(self):
        """Called every half minute. Cloudflare forgets a free address while the computer sleeps, and when the
        computer has just been started, the internet may not be there yet. Short interruptions are left to
        Cloudflare's program."""
        if self.done is not None or not self.team.running or not read_json(self.file, {}).get("on"):
            return
        is_open, now = self.process is not None and self.process.poll() is None, time.monotonic()
        if is_open and self._is_connected():
            self.lost_since = None
            return
        self.lost_since = self.lost_since or now
        if now - self.lost_since >= (LOST if is_open else AGAIN):
            self.lost_since, self.done = None, 0
            threading.Thread(target=self._start_safely, daemon=True).start()

    def _is_connected(self):
        if self.own_page is None:  # an older or newer program that doesn't say where
            return True
        try:
            with urllib.request.urlopen(f"http://{self.own_page}/ready", timeout=5) as answer:
                return json.load(answer).get("readyConnections", 1) > 0
        except (OSError, ValueError):  # it answers with an error if there is none
            return False

    def _end_the_old_one(self):
        """If PandexAI was ended by force, its tunnel may still be open. Only a process with the name of the
        program that was started is ended."""
        process_id = read_json(self.file, {}).get("process")
        if not process_id or self.process is not None:
            return
        line = ["tasklist", "/FI", f"PID eq {int(process_id)}", "/FO", "CSV", "/NH"] if os.name == "nt" else ["ps", "-p", str(int(process_id)), "-o", "args="]
        settings = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
        try:
            seen = subprocess.run(line, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=20, **settings).stdout
            if os.path.basename(self.path) in seen:
                os.kill(int(process_id), signal.SIGTERM)
        except (OSError, subprocess.TimeoutExpired):
            pass
        self._note(process=None)

    def _note(self, **changes):
        write_json(self.file, {**read_json(self.file, {}), **changes})

    def _fetch(self):
        """Downloads Cloudflare's program once, and only keeps it if it is exactly the one that is expected."""
        program = _program()
        if program is None:
            raise Problem("There is no tunnel for this kind of computer.")
        name, size, fingerprint = program
        os.makedirs(self.tools, exist_ok=True)
        content = bytearray()
        with urllib.request.urlopen(urllib.request.Request(SOURCE + name, headers=AGENT), timeout=PATIENCE) as answer:
            while part := answer.read(1 << 18):
                content += part
                self.done = min(0.99, len(content) / size)
                if len(content) > size:
                    break
        if hashlib.sha256(content).hexdigest() != fingerprint:
            raise Problem("What arrived isn't the program that was expected, so it isn't used. Try again later.")
        if name.endswith(".tgz"):
            with tarfile.open(fileobj=io.BytesIO(bytes(content))) as packed:
                content = packed.extractfile("cloudflared").read()
        temporary = f"{self.path}.new"
        with open(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o700), "wb") as f:
            f.write(content)
        os.replace(temporary, self.path)

    def start(self):
        with self.lock:
            self.stop()
            if not os.path.exists(self.path):
                self._fetch()
            own = self.drawer.read()
            token = unlock(own["token"]) if own.get("token") else None
            line = [self.path, "tunnel", "--no-autoupdate", *(["run"] if token else ["--url", f"http://127.0.0.1:{self.team.port}"])]
            settings = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
            found = self.found = threading.Event()
            # The token travels in a variable of the system, where other programs don't see it in the list of processes.
            self.process = process = subprocess.Popen(line, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", env={**os.environ, **({"TUNNEL_TOKEN": token} if token else {})}, **settings)
            self._note(process=process.pid)
            until, last = time.monotonic() + 45, ""

            def listen():
                nonlocal last
                for text in process.stderr:
                    if self.process is not process:
                        break
                    last = text.strip() or last
                    if place := OWN_PAGE.search(text):
                        self.own_page = place[1]
                    if token and "Registered tunnel connection" in text:
                        self.address = own["address"]
                        found.set()
                    elif not token and (match := ADDRESS.search(text)):
                        self.address = match[0]
                        found.set()
                found.set()

            threading.Thread(target=listen, daemon=True).start()
            found.wait(max(0, until - time.monotonic()))
            if self.process is not process:
                return  # somebody has turned it off in the meantime
            if self.address is None:
                self.stop()
                why = re.sub(r"^\S+ (ERR|INF) ", "", last)[:200]
                raise Problem(f"The tunnel couldn't be opened. {why}".strip())
            self.waits_since = time.monotonic()
            threading.Thread(target=self._wait_until_known, args=(process, self.address), daemon=True).start()

    def _wait_until_known(self, process, address):
        """Nobody gets the address before it works."""
        while self.process is process and process.poll() is None:
            if leads_here(address):
                if self.process is process:
                    self.waits_since = None
                return
            time.sleep(BETWEEN)

    def stop(self):
        process, self.process, self.address, self.waits_since = self.process, None, None, None
        self.lost_since = self.own_page = None
        self.found.set()
        if process and process.poll() is None:
            process.kill()
            process.wait()
            self._note(process=None)
