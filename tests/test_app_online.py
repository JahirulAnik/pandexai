"""Dashboards outside of the network: files that are locked with a password, on a web space or in a shared
folder, and a tunnel, here with a stand-in for Cloudflare's program."""
import base64
import datetime
import hashlib
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

import app_online
import lockbox
import pytest
from app_online import Published, Tunnel
from app_team import TeamServer
from app_workspace import Problem, Workspace
from test_model import shop

pytest.importorskip("cryptography")
# What a browser does with the password: the same steps as in locked_page.js.
UNLOCK = """
const box = JSON.parse(/<script type="application\\/json" id="box">(.*?)<\\/script>/s.exec(require("fs").readFileSync(process.argv[1], "utf8"))[1]), bytes = t => Uint8Array.from(atob(t), c => c.charCodeAt(0));
(async () => {
  const secret = await crypto.subtle.importKey("raw", new TextEncoder().encode(process.argv[2]), "PBKDF2", false, ["deriveKey"]);
  const key = await crypto.subtle.deriveKey({ name: "PBKDF2", hash: "SHA-256", salt: bytes(box.salt), iterations: box.rounds }, secret, { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
  const packed = await crypto.subtle.decrypt({ name: "AES-GCM", iv: bytes(box.start) }, key, bytes(box.content));
  process.stdout.write(await new Response(new Blob([packed]).stream().pipeThrough(new DecompressionStream("gzip"))).text());
})().catch(e => { process.stdout.write(JSON.stringify({ refused: e.name })); });
"""


def unlocked(path, password):
    if shutil.which("node") is None:
        pytest.skip("needs Node.js")
    done = subprocess.run(["node", "-e", UNLOCK, str(path), password], capture_output=True, text=True, encoding="utf-8")
    return json.loads(done.stdout)


def test_a_file_opens_only_with_its_password(tmp_path):
    salt = "ab" * 16
    content = {"company": "Rosa", "logo": None, "name": "", "dashboards": [{"title": "Sales </script>", "built": 1.5, "page": "<h1>Umsätze 😀</h1>"}]}
    page = lockbox.locked_page(content, lockbox.key_of("open sesame", salt), salt, "Rosa <b>dashboards</b>")
    (tmp_path / "x.html").write_text(page, encoding="utf-8")
    assert "Sales" not in page and "Umsätze" not in page and "<title>Rosa &lt;b&gt;dashboards&lt;/b&gt;</title>" in page and "noindex" in page
    assert unlocked(tmp_path / "x.html", "open sesame") == content
    assert unlocked(tmp_path / "x.html", "open sesam") == {"refused": "OperationError"}
    # Nothing is loaded from anywhere, and the same content never looks the same twice.
    assert not re.search(r"(?:src|href)=\"https?:", page) and lockbox.locked_page(content, lockbox.key_of("open sesame", salt), salt, "x") != page
    assert len(base64.b64decode(json.loads(re.search(r'id="box">(.*?)</script>', page, re.DOTALL)[1])["start"])) == 12


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    folder = tmp_path_factory.mktemp("shop")
    for name, table in shop(150).items():
        table.to_csv(folder / f"{name}.csv", index=False)
    space = Workspace(folder)
    space.links.add({"links": space.links.look()["suggestions"]})
    sales = space.build_dashboard("orders.csv", "Sales", charts=["total amount", "total amount by region"])[0]["id"]
    space.share_dashboard(sales, True)
    yield space, sales
    space.rest(everything=True)


@pytest.fixture
def online(built, tmp_path):
    space, sales = built
    for name in ("team.json", "published.json", "tunnel.json"):
        if os.path.exists(os.path.join(space.store, name)):
            os.remove(os.path.join(space.store, name))
    team = TeamServer(space, "127.0.0.1", 0)
    (tmp_path / "cloud").mkdir()
    yield Published(space, team, tmp_path / "home"), team, tmp_path / "cloud", sales
    team.stop()


def test_locked_files_in_a_shared_folder(online):
    published, team, cloud, sales = online
    with pytest.raises(Problem, match="Choose a password for your team first"):
        published.choose({"kind": "folder", "path": str(cloud)})
    assert published.status()["place"] is None
    team.change({"password": "correct horse"})
    status = published.choose({"kind": "folder", "path": str(cloud)})
    assert [f.name for f in cloud.iterdir()] == ["Dashboards.html"] and status["files"] == [{"name": "Dashboards.html", "address": None}] and status["problem"] is None
    content = unlocked(cloud / "Dashboards.html", "correct horse")
    assert [d["title"] for d in content["dashboards"]] == ["Sales"] and '"locked":true' in content["dashboards"][0]["page"]
    # Without a change nothing is written again.
    before = (cloud / "Dashboards.html").stat().st_mtime_ns
    published.look_after()
    assert (cloud / "Dashboards.html").stat().st_mtime_ns == before
    # Newer numbers go there by themselves, and so does a new password.
    orders = os.path.join(published.workspace.folder, "orders.csv")
    with open(orders, encoding="utf-8") as f:
        text = f.read()
    with open(orders, "a", encoding="utf-8") as f:
        f.write("99999,2025-11-20,C001,P1,1,5000\n")
    try:
        published.look_after()
        assert (cloud / "Dashboards.html").stat().st_mtime_ns != before
    finally:
        with open(orders, "w", encoding="utf-8") as f:
            f.write(text)
    team.change({"password": "another horse"})
    published.look_after()
    assert unlocked(cloud / "Dashboards.html", "correct horse") == {"refused": "OperationError"} and unlocked(cloud / "Dashboards.html", "another horse")["dashboards"]
    assert published.choose({"kind": None})["place"] is None and list(cloud.iterdir()) == []


def test_everybody_gets_a_file_of_their_own(online):
    published, team, cloud, _sales = online
    team.change({"mode": "each", "on": True})
    anna, ben = (team.keep_person({"name": name, "sees": sees})["id"] for name, sees in (("Anna", {"column": "region", "values": ["North"]}), ("Ben", None)))
    team.join(team.invite(anna)["path"].split("/")[-1], "password of Anna")
    status = published.choose({"kind": "folder", "path": str(cloud)})
    assert [f.name for f in cloud.iterdir()] == ["Anna.html"] and status["without"] == ["Ben"]
    page = unlocked(cloud / "Anna.html", "password of Anna")["dashboards"][0]["page"]
    assert "North" in page and "South" not in page
    team.join(team.invite(ben)["path"].split("/")[-1], "password of Ben")
    published.look_after()
    assert "South" in unlocked(cloud / "Ben.html", "password of Ben")["dashboards"][0]["page"] and unlocked(cloud / "Ben.html", "password of Anna") == {"refused": "OperationError"}
    team.remove_person(anna)
    published.look_after()
    assert [f.name for f in cloud.iterdir()] == ["Ben.html"]


def test_a_folder_that_is_gone_is_mentioned(online):
    published, team, cloud, _sales = online
    team.change({"password": "correct horse"})
    published.choose({"kind": "folder", "path": str(cloud)})
    os.remove(cloud / "Dashboards.html")
    cloud.rmdir()
    team.change({"password": "another horse"})
    published.look_after()
    assert "isn't there any more" in published.status()["problem"]


@pytest.mark.parametrize("message, words", [
    ({"kind": "folder", "path": ""}, "Choose a folder"), ({"kind": "folder", "path": "."}, "isn't inside your PandexAI folder"), ({"kind": "ftp", "host": "", "user": "x"}, "Type the server"), ({"kind": "ftp", "host": "h", "user": "x"}, "Type the password"),
    ({"kind": "ftp", "host": "h", "user": "x", "secret": "s", "address": "http://x.example"}, "https://"), ({"kind": "pigeon"}, "Choose where"),
])
def test_places_that_do_not_work(online, monkeypatch, message, words):
    published, team, _cloud, _sales = online
    monkeypatch.chdir(published.workspace.folder)
    team.change({"password": "correct horse"})
    with pytest.raises(Problem, match=words):
        published.choose(message)


# ---------------------------------------------------------------- a web space


@pytest.fixture
def web_space(tmp_path):
    """A server for FTP with a certificate of its own."""
    pytest.importorskip("pyftpdlib")
    pytest.importorskip("OpenSSL")
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    from pyftpdlib.authorizers import DummyAuthorizer
    from pyftpdlib.handlers import TLS_FTPHandler
    from pyftpdlib.servers import ThreadedFTPServer

    key, name, now = rsa.generate_private_key(public_exponent=65537, key_size=2048), x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")]), datetime.datetime.now(datetime.timezone.utc)
    paper = x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1).not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=1)).sign(key, hashes.SHA256())
    (tmp_path / "paper.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()) + paper.public_bytes(serialization.Encoding.PEM))
    root = tmp_path / "webspace"
    (root / "public").mkdir(parents=True)
    people = DummyAuthorizer()
    people.add_user("me", "open sesame", str(root), perm="elradfmw")

    class Door(TLS_FTPHandler):
        certfile, authorizer, tls_control_required, tls_data_required = str(tmp_path / "paper.pem"), people, True, True

    server = ThreadedFTPServer(("127.0.0.1", 0), Door)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.socket.getsockname()[1], root
    server.close_all()


def test_locked_files_on_a_web_space(online, web_space):
    published, team, _cloud, _sales = online
    port, root = web_space
    team.change({"password": "correct horse"})
    message = {"kind": "ftp", "host": "127.0.0.1", "port": port, "user": "me", "path": "/public/numbers", "address": "https://shop.example/numbers/"}
    with pytest.raises(Problem, match="doesn't accept this user and password"):
        published.choose({**message, "secret": "wrong"})
    status = published.choose({**message, "secret": "open sesame"})
    assert status["files"] == [{"name": "Dashboards.html", "address": "https://shop.example/numbers/Dashboards.html"}] and "sesame" not in json.dumps(status)
    assert unlocked(root / "public" / "numbers" / "Dashboards.html", "correct horse")["dashboards"]
    team.change({"password": "another horse"})
    published.look_after()
    assert unlocked(root / "public" / "numbers" / "Dashboards.html", "another horse")["dashboards"] and [f.name for f in (root / "public" / "numbers").iterdir()] == ["Dashboards.html"]
    published.choose({"kind": None})
    assert list((root / "public" / "numbers").iterdir()) == []


# ---------------------------------------------------------------- the tunnel

STAND_IN = """
import os, sys, time
say = lambda text: print(text, file=sys.stderr, flush=True)
if "run" in sys.argv:
    say("2026-01-01T00:00:00Z INF Registered tunnel connection connIndex=0" if os.environ.get("TUNNEL_TOKEN") == "right" else "2026-01-01T00:00:00Z ERR Provided Tunnel token is not valid.")
    if os.environ.get("TUNNEL_TOKEN") != "right": sys.exit(1)
else:
    say("2026-01-01T00:00:00Z INF Requesting new quick Tunnel on trycloudflare.com...")
    say("2026-01-01T00:00:00Z INF |  https://quiet-river-shop.trycloudflare.com  |  " + sys.argv[-1])
time.sleep(60)
"""


@pytest.fixture
def tunnel(built, online, tmp_path, monkeypatch):
    space, _sales = built
    _published, team, _cloud, _s = online
    (tmp_path / "stand_in.py").write_text(STAND_IN)
    real = subprocess.Popen
    monkeypatch.setattr(app_online.subprocess, "Popen", lambda line, **more: real([sys.executable, str(tmp_path / "stand_in.py"), *line[1:]], **more))
    monkeypatch.setattr(app_online, "leads_here", lambda address: True)
    monkeypatch.setattr(app_online, "BETWEEN", 0.05)
    made = Tunnel(space, team, tmp_path / "home")
    os.makedirs(made.tools)
    open(made.path, "wb").close()
    yield made
    made.stop()


def wait_for(condition, seconds=20):
    until = time.monotonic() + seconds
    while not condition() and time.monotonic() < until:
        time.sleep(0.05)
    assert condition()


def test_a_tunnel_leads_to_the_team_page(tunnel):
    with pytest.raises(Problem, match="Start sharing first"):
        tunnel.change({"on": True})
    assert tunnel.status()["wanted"] is False
    tunnel.team.change({"password": "correct horse", "on": True})
    tunnel.change({"on": True})
    wait_for(lambda: tunnel.status()["address"])
    status = tunnel.status()
    assert status["on"] and status["address"] == "https://quiet-river-shop.trycloudflare.com" and status["wanted"]
    tunnel.process.kill()
    wait_for(lambda: not tunnel.status()["on"])
    assert "has ended" in tunnel.status()["problem"]
    assert tunnel.change({"on": False})["wanted"] is False


def test_nobody_gets_an_address_that_does_not_work_yet(tunnel, monkeypatch):
    """Cloudflare needs some minutes to make a new address known."""
    asked = []
    monkeypatch.setattr(app_online, "leads_here", lambda address: asked.append(address) or len(asked) > 40)
    tunnel.team.change({"password": "correct horse", "on": True})
    tunnel.change({"on": True})
    wait_for(lambda: tunnel.status()["waiting"] is not None)
    status = tunnel.status()
    assert status["on"] and status["address"] is None and status["waiting"] == 0
    wait_for(lambda: tunnel.status()["address"] == "https://quiet-river-shop.trycloudflare.com")
    assert tunnel.status()["waiting"] is None and set(asked) == {"https://quiet-river-shop.trycloudflare.com"}
    asked.clear()
    tunnel.change({"on": True})
    wait_for(lambda: asked)
    tunnel.change({"on": False})
    time.sleep(0.2)
    seen = len(asked)
    time.sleep(0.3)
    assert len(asked) == seen and tunnel.status()["waiting"] is None  # it stops asking


def test_turning_it_off_while_it_opens_is_no_problem(tunnel, monkeypatch):
    monkeypatch.setattr(app_online, "ADDRESS", app_online.re.compile("never"))
    tunnel.team.change({"password": "correct horse", "on": True})
    assert tunnel.change({"on": True})["done"] == 0
    wait_for(lambda: tunnel.process is not None)
    tunnel.change({"on": False})
    wait_for(lambda: tunnel.status()["done"] is None)
    status = tunnel.status()
    assert status["problem"] is None and not status["on"] and status["address"] is None and status["waiting"] is None


def test_whether_an_address_leads_here(online, monkeypatch):
    _published, team, _cloud, _sales = online
    team.change({"password": "correct horse", "on": True})
    here, asked, answer = f"http://127.0.0.1:{team.port}", [], {"Status": 3}

    class Names(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(answer).encode())

        def log_message(self, *given):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Names)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        assert app_online.leads_here(here) and not asked
        assert not app_online.leads_here(f"http://127.0.0.1:{server.server_address[1]}")  # somebody else answers there
        asked.clear()
        monkeypatch.setattr(app_online, "NAMES", f"http://127.0.0.1:{server.server_address[1]}/?name=")
        assert not app_online.leads_here("https://quiet-river-shop.trycloudflare.com") and asked == ["/?name=quiet-river-shop.trycloudflare.com"]
    finally:
        server.shutdown()
        server.server_close()
    assert not app_online.leads_here("https://quiet-river-shop.trycloudflare.com")  # nobody answers


def test_the_tunnel_follows_the_switch_for_sharing(tunnel):
    tunnel.team.change({"password": "correct horse", "on": True})
    tunnel.change({"on": True})
    wait_for(lambda: tunnel.status()["address"])
    tunnel.team.change({"on": False})
    tunnel.follow_team()
    assert not tunnel.status()["on"] and tunnel.status()["address"] is None and tunnel.status()["problem"] is None
    tunnel.team.change({"on": True})
    tunnel.follow_team()
    wait_for(lambda: tunnel.status()["address"])
    tunnel.change({"on": False})
    tunnel.follow_team()
    assert not tunnel.status()["on"] and tunnel.status()["done"] is None


def test_it_is_opened_again_after_the_computer_has_slept(tunnel, monkeypatch):
    """Cloudflare forgets a free address when nobody is connected for a while."""
    connected = [False]
    monkeypatch.setattr(tunnel, "_is_connected", lambda: connected[0])
    tunnel.team.change({"password": "correct horse", "on": True})
    tunnel.look_after()
    assert tunnel.done is None  # nobody has turned it on
    tunnel.change({"on": True})
    wait_for(lambda: tunnel.status()["address"])
    first = tunnel.process
    tunnel.look_after()
    assert tunnel.status()["is_lost"] and tunnel.process is first  # Cloudflare's program tries by itself for a while
    connected[0] = True
    tunnel.look_after()
    assert not tunnel.status()["is_lost"] and tunnel.process is first
    connected[0] = False
    monkeypatch.setattr(app_online, "LOST", 0)
    tunnel.look_after()
    wait_for(lambda: tunnel.process not in (None, first) and tunnel.status()["address"])
    assert first.poll() is not None and not tunnel.status()["is_lost"]


def test_it_is_tried_again_when_there_was_no_internet(tunnel, monkeypatch):
    start, tries = tunnel.start, []

    def fails_first():
        tries.append(1)
        if len(tries) == 1:
            raise OSError("no internet")
        start()

    monkeypatch.setattr(tunnel, "start", fails_first)
    monkeypatch.setattr(app_online, "AGAIN", 0)
    tunnel.team.change({"password": "correct horse", "on": True})
    tunnel.change({"on": True})
    wait_for(lambda: tunnel.status()["problem"])
    assert "Check the internet connection" in tunnel.status()["problem"] and not tunnel.status()["on"] and tunnel.status()["wanted"]
    tunnel.look_after()
    wait_for(lambda: tunnel.status()["address"])
    assert tunnel.status()["problem"] is None and len(tries) == 2


def test_whether_the_program_is_connected(tunnel):
    """Cloudflare's program says it on a page of its own, whose address is in its first lines."""
    assert app_online.OWN_PAGE.search("2026-12-30T23:09:58Z INF Starting metrics server on 127.0.0.1:20242/metrics")[1] == "127.0.0.1:20242"
    answers = {"status": 503, "readyConnections": 0}

    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            assert self.path == "/ready"
            self.send_response(answers["status"])
            self.end_headers()
            self.wfile.write(json.dumps(answers).encode())

        def log_message(self, *given):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        assert tunnel._is_connected()  # nothing is known about it
        tunnel.own_page = f"127.0.0.1:{server.server_address[1]}"
        assert not tunnel._is_connected()
        answers.update(status=200, readyConnections=1)
        assert tunnel._is_connected()
    finally:
        server.shutdown()
        server.server_close()


def test_a_tunnel_that_was_forgotten_is_closed(tunnel, monkeypatch):
    """After a crash the program of Cloudflare would go on, and nobody would know."""
    tunnel.team.change({"password": "correct horse", "on": True})
    tunnel.change({"on": True})
    wait_for(lambda: tunnel.status()["address"])
    forgotten, again, ended = tunnel.process, Tunnel(tunnel.team.workspace, tunnel.team, os.path.dirname(tunnel.tools)), []
    monkeypatch.setattr(app_online.subprocess, "run", lambda line, **settings: subprocess.CompletedProcess(line, 0, stdout=f'"{os.path.basename(again.path)}","{forgotten.pid}","Console"'))
    again._end_the_old_one()
    wait_for(lambda: forgotten.poll() is not None)
    # Another program can have got the same number since then.
    monkeypatch.setattr(app_online.subprocess, "run", lambda line, **settings: subprocess.CompletedProcess(line, 0, stdout='"notepad.exe","4711","Console"'))
    monkeypatch.setattr(app_online.os, "kill", lambda *given: ended.append(given))
    again._note(process=4711)
    again._end_the_old_one()
    assert ended == [] and again.status()["wanted"] is True


def test_an_address_of_their_own(tunnel):
    tunnel.team.change({"password": "correct horse", "on": True})
    with pytest.raises(Problem, match="Type the address"):
        tunnel.change({"token": "right"})
    tunnel.change({"token": "wrong", "address": "https://numbers.shop.example", "on": True})
    wait_for(lambda: tunnel.status()["problem"])
    assert tunnel.status()["problem"] == "The tunnel couldn't be opened. Provided Tunnel token is not valid. It is tried again every few minutes."
    status = tunnel.change({"token": "right", "address": "https://numbers.shop.example/", "on": True})
    wait_for(lambda: tunnel.status()["address"] == "https://numbers.shop.example")
    assert "right" not in json.dumps(status) and tunnel.status()["own_address"] == "https://numbers.shop.example"


def test_only_the_expected_program_is_used(tunnel, monkeypatch):
    program = b"this is a program" * 1000

    class Shelf(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", str(len(program)))
            self.end_headers()
            self.wfile.write(program)

        def log_message(self, *given):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Shelf)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        os.remove(tunnel.path)
        monkeypatch.setattr(app_online, "SOURCE", f"http://127.0.0.1:{server.server_address[1]}/")
        monkeypatch.setattr(app_online, "_program", lambda: ("cloudflared-x", len(program), "0" * 64))
        with pytest.raises(Problem, match="isn't the program that was expected"):
            tunnel._fetch()
        assert os.listdir(tunnel.tools) == []
        monkeypatch.setattr(app_online, "_program", lambda: ("cloudflared-x", len(program), hashlib.sha256(program).hexdigest()))
        tunnel._fetch()
        with open(tunnel.path, "rb") as f:
            assert f.read() == program
    finally:
        server.shutdown()
        server.server_close()
