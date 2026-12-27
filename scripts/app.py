import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser

from command import CommandLine

# Opens PandexAI as an app: files, buttons, reports and dashboards in the browser, on this
# computer only. This script starts the app in the background and returns, so it works from a
# double-click as well as from an AI CLI. "--serve" is the part that keeps running.

PORT = 8720
START_SECONDS = 30


def _state_file(folder):
    return os.path.join(folder, ".pandex", "app", "running.json")


def _call(app, action, timeout=3):
    """Asks a running app to do something. None if nobody answers, or if it is another program."""
    request = urllib.request.Request(
        f"http://127.0.0.1:{app['port']}/api/{action}", data=b"{}", method="POST",
        headers={"X-Pandexai": "app", "Cookie": f"pandexai_{app['port']}={app['key']}"},
    )
    try:
        # Never through a company's proxy: the app is on this computer.
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=timeout) as answer:
            return json.load(answer)
    except (OSError, ValueError, urllib.error.URLError):
        return None


def running(folder):
    """The app that is already open for this folder, or None."""
    try:
        with open(_state_file(folder), encoding="utf-8") as f:
            app = json.load(f)
    except (OSError, ValueError):
        return None
    return app if _call(app, "ping") is not None else None


def program_version():
    """Written down when the app is set up. A copy from the repository has a changelog instead."""
    here = os.path.dirname(os.path.abspath(__file__))
    for name, pattern in (("version.txt", r"(\S+)"), (os.path.join("..", "package.json"), r'"version": "([^"]+)"')):
        try:
            with open(os.path.join(here, name), encoding="utf-8") as f:
                return re.search(pattern, f.read())[1]
        except (OSError, TypeError):
            continue
    return ""


def start(folder, port, show=True):
    app = running(folder)
    already = app is not None
    if not already:
        log = os.path.join(folder, ".pandex", "app", "log.txt")
        os.makedirs(os.path.dirname(log), exist_ok=True)
        if os.path.exists(_state_file(folder)):
            os.remove(_state_file(folder))  # left behind by an app that didn't close properly
        line = [sys.executable, "-X", "utf8", os.path.abspath(__file__), folder, f"--port={port}", "--serve"]
        # The app has to outlive this script, and the window it was started from.
        settings = {"start_new_session": True}
        if os.name == "nt":
            settings = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
        with open(log, "w", encoding="utf-8") as output:
            process = subprocess.Popen(line, cwd=folder, stdin=subprocess.DEVNULL, stdout=output, stderr=output, **settings)
        until = time.monotonic() + START_SECONDS
        while app is None:
            if process.poll() is not None or time.monotonic() > until:
                raise ValueError(f"The app didn't start. What went wrong is in {log}.")
            time.sleep(0.1)
            app = running(folder)
    address = f"http://127.0.0.1:{app['port']}/?key={app['key']}"
    if show:
        webbrowser.open(address)
    return {"address": address, "folder": folder, "already_open": already}


def serve(folder, port):
    from app_server import App

    app = None
    for wanted in [*range(port, port + 20), 0]:  # usually the same address, unless it is taken
        try:
            app = App(folder, wanted, program_version())
            break
        except OSError:
            continue
    state = _state_file(folder)
    os.makedirs(os.path.dirname(state), exist_ok=True)
    # Whoever can read the key can use the app, so the file is only for this user.
    with open(os.open(state, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump({"port": app.port, "key": app.key, "process": os.getpid()}, f)
    try:
        app.serve()
    finally:
        os.remove(state)


def main(argv):
    parser = CommandLine("app.py", "[<folder>] [--port <number>] [--no-browser] [--stop]")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--serve", action="store_true")
    args = parser.parse_args(argv)
    folder = os.path.abspath(args.files[0] if args.files else os.getcwd())
    if not os.path.isdir(folder):
        raise ValueError(f"There is no folder '{folder}'.")

    if args.stop:
        app = running(folder)
        return {"folder": folder, "closed": app is not None and _call(app, "close") is not None}
    if args.serve:
        serve(folder, args.port)
        return {"folder": folder, "closed": True}
    return start(folder, args.port, not args.no_browser)


if __name__ == "__main__":
    # Not run_command like the other scripts: that needs pandas, and the app should open at once.
    try:
        report = main(sys.argv[1:])
    except Exception as e:
        print(json.dumps({"error": str(e)}))
        if sys.stdout is None and os.name == "nt":  # started with a double-click, so nobody sees the line above
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, str(e), "PandexAI", 0x10)
        sys.exit(1)
    print(json.dumps(report, indent=2))
