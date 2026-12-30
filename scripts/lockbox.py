"""Dashboards as one locked file. Whoever stores it, sends it or finds it sees nothing but a field for the
password. The browser of the person who types it unlocks everything, without any server."""
import base64
import hashlib
import html
import json
import os
import re
import secrets
import zlib

from extras import need

ROUNDS = 600_000  # so that trying out passwords takes long
FOLDER = os.path.dirname(os.path.abspath(__file__))


def key_of(password, salt):
    """The key that a password stands for. It is kept instead of the password, to lock newer numbers later."""
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), ROUNDS)


def locked_page(content, key, salt, title):
    """content is what the unlocked page shows: {"company", "logo", "name", "dashboards": [{"title", "built", "page"}]}."""
    AESGCM = need("cryptography.hazmat.primitives.ciphers.aead").AESGCM
    packer = zlib.compressobj(9, zlib.DEFLATED, 31)  # as gzip, which browsers can unpack by themselves
    packed = packer.compress(json.dumps(content, ensure_ascii=False).encode("utf-8")) + packer.flush()
    start = secrets.token_bytes(12)
    box = {"salt": base64.b64encode(bytes.fromhex(salt)).decode(), "rounds": ROUNDS, "start": base64.b64encode(start).decode(), "content": base64.b64encode(AESGCM(key).encrypt(start, packed, None)).decode()}

    def part(*names):
        text = []
        for name in names:
            with open(os.path.join(FOLDER, name), encoding="utf-8") as f:
                text.append(f.read())
        return "\n".join(text)

    parts = {"TITLE": html.escape(title), "STYLE": part("web/base.css", "web/team.css"), "ICON": base64.b64encode(part("web/icon.svg").encode()).decode(), "BOX": json.dumps(box), "SCRIPT": part("locked_page.js")}
    return re.sub(r"\{\{(\w+)\}\}", lambda m: parts[m[1]], part("locked_page.html"))
