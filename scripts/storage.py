import base64
import ctypes
import json
import os
import secrets
import threading
import time

# PandexAI's own small files: settings, reports, and what has to stay secret.

# Keys and passwords belong to a person and not to a folder with files, which may be shared or
# synchronized. The tests use another place than the person's home.
HOME = os.environ.get("PANDEXAI_HOME") or os.path.join(os.path.expanduser("~"), ".pandexai")


def patiently(action, *given):
    """Windows refuses to read a file while it is being replaced, and to replace it while it is being
    read. That only takes a moment, so it is worth another try."""
    for _attempt in range(40):
        try:
            return action(*given)
        except PermissionError:
            time.sleep(0.025)
    return action(*given)


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def read_json(path, default):
    try:
        return patiently(_load, path)
    except (OSError, ValueError):
        return default


def write_file(path, content, for_everyone=True):
    """Written next to the old version first, so that a crash can't leave half a file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = f"{path}.{secrets.token_hex(4)}"
    access = 0o666 if for_everyone else 0o600
    with open(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), access), "wb") as f:
        f.write(content if isinstance(content, bytes) else content.encode("utf-8"))
    patiently(os.replace, temporary, path)


def write_json(path, value, for_everyone=True):
    write_file(path, json.dumps(value, ensure_ascii=False, indent=1), for_everyone)


# ---------------------------------------------------------------- keys and passwords


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_char))]


def _windows_vault(function, data):
    """Lets Windows lock or unlock something for the person who is signed in. Without their Windows
    account the file is worth nothing."""
    source = ctypes.create_string_buffer(data, len(data))
    given, made = _Blob(len(data), ctypes.cast(source, ctypes.POINTER(ctypes.c_char))), _Blob()
    without_window = 1
    if not getattr(ctypes.windll.crypt32, function)(ctypes.byref(given), None, None, None, None, without_window, ctypes.byref(made)):
        raise OSError("Windows refused")
    try:
        return ctypes.string_at(made.data, made.size)
    finally:
        ctypes.windll.kernel32.LocalFree(made.data)


def lock_up(text):
    data = text.encode("utf-8")
    return base64.b64encode(_windows_vault("CryptProtectData", data) if os.name == "nt" else data).decode("ascii")


def unlock(text):
    """The secret again, or None if it was locked by somebody else or on another computer."""
    try:
        data = base64.b64decode(text, validate=True)
        return (_windows_vault("CryptUnprotectData", data) if os.name == "nt" else data).decode("utf-8")
    except (OSError, ValueError, TypeError):
        return None


class Drawer:
    """One small file in the person's own folder, which nobody else can read. The app can be open for
    several folders at the same time, so it is read again each time."""

    def __init__(self, name, home=None):
        self.file, self.lock = os.path.join(home or HOME, name), threading.RLock()

    def read(self):
        with self.lock:
            return read_json(self.file, {})

    def write(self, value):
        with self.lock:
            write_json(self.file, value, for_everyone=False)

    def change(self, **changes):
        with self.lock:
            value = {**self.read(), **changes}
            self.write(value)
            return value

    def remove(self):
        with self.lock:
            if os.path.exists(self.file):
                patiently(os.remove, self.file)
