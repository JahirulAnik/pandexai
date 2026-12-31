import json
import os
import socket
import socketserver
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app_workspace import SCRIPTS, Problem

# What the app's own server and the one for colleagues have in common.

WEB = os.path.join(SCRIPTS, "web")
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".svg": "image/svg+xml", ".png": "image/png"}
PAGE_RULES = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
    "frame-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
)
# A dashboard is shown in a frame of its own. It can run and print, but it can't reach the server.
DASHBOARD_RULES = "sandbox allow-scripts allow-modals allow-downloads"


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # A window asks for thirty files at once. With the usual five places in the queue, a second window that is
    # opened at the same moment would be turned away.
    request_queue_size = 128
    # On Windows, reusing an address would let two programs answer on the same port.
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        # The usual server_bind looks up this computer's name in the network, which can take seconds.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


class Body:
    """What a page sends, and how much of it is still on its way."""

    def __init__(self, source, length):
        self.source, self.left = source, length

    def read(self, size):
        part = self.source.read(min(size, self.left))
        self.left -= len(part)
        return part

    def forget(self):
        """Takes in the rest, which nobody needs. Closing the connection on it would make the answer get lost."""
        try:
            while self.left and self.read(1 << 20):
                pass
        except OSError:
            pass  # the page is gone


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "PandexAI", ""
    timeout = 60
    unwanted = 100_000  # a refused message is taken in up to this length

    def log_message(self, *args):
        pass

    def send(self, content, kind="application/json", status=200, headers=()):
        data = content if isinstance(content, bytes) else content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def send_lines(self, values):
        """An answer that grows for a while: one JSON value per line, as soon as it is there."""
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            for value in values:
                self.wfile.write(json.dumps(value).encode("utf-8") + b"\n")
        except OSError:
            pass  # the page was closed or loaded again

    def send_web(self, name, rules, status=200, headers=()):
        with open(os.path.join(WEB, name), "rb") as f:
            self.send(f.read(), TYPES[os.path.splitext(name)[1]], status, [("Content-Security-Policy", rules), *headers])

    def redirect(self, address, headers=()):
        self.send(b"", "text/plain", 303, [("Location", address), *headers])

    def cookie(self, name):
        for part in (self.headers.get("Cookie") or "").split(";"):
            key, _equals, value = part.strip().partition("=")
            if key == name:
                return value
        return ""

    def refuse(self):
        """Says no to somebody who may not be here."""
        self.close_connection = True
        length = self.headers.get("Content-Length", "")
        if length.isdecimal() and int(length) <= self.unwanted:
            Body(self.rfile, int(length)).forget()
        self.send(json.dumps({"error": "Open PandexAI again."}), status=403)

    def body_length(self, limit):
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            length = -1
        in_pieces = self.headers.get("Transfer-Encoding")
        if not 0 <= length <= limit or in_pieces:
            self.close_connection = True  # the rest of the request can't be trusted
            if 0 <= length <= self.unwanted and not in_pieces:
                Body(self.rfile, length).forget()
            raise Problem("This is too big, or it didn't arrive completely.")
        return length
