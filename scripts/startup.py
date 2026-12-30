"""Lets PandexAI start by itself when somebody signs in to this computer, and takes that back again. It is
one small file in the place that every system has for such things."""
import hashlib
import os
import subprocess
import sys
from xml.sax.saxutils import escape

SHORTCUT = """
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($env:PANDEXAI_LINK)
$link.TargetPath = $env:PANDEXAI_PROGRAM
$link.Arguments = $env:PANDEXAI_ARGUMENTS
$link.WorkingDirectory = $env:PANDEXAI_FOLDER
$link.WindowStyle = 7
$link.Save()
"""


def _place():
    """Where the system looks for programs to start."""
    if os.name == "nt":
        return os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Microsoft", "Windows", "Start Menu", "Programs", "Startup")
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/LaunchAgents")
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "autostart")


def _entry(folder):
    mark = hashlib.sha256(os.path.normcase(os.path.abspath(folder)).encode()).hexdigest()[:8]
    name = {"nt": f"PandexAI {mark}.lnk"}.get(os.name) or (f"com.pandexai.{mark}.plist" if sys.platform == "darwin" else f"pandexai-{mark}.desktop")
    return os.path.join(_place(), name)


def is_on(folder):
    return os.path.exists(_entry(folder))


def turn_on(folder):
    folder, script = os.path.abspath(folder), os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")
    program, entry = sys.executable, _entry(folder)
    os.makedirs(os.path.dirname(entry), exist_ok=True)
    if os.name == "nt":
        quiet = os.path.join(os.path.dirname(program), "pythonw.exe")  # without a black window
        said = {"LINK": entry, "PROGRAM": quiet if os.path.exists(quiet) else program, "ARGUMENTS": f'-X utf8 "{script}" "{folder}" --no-browser', "FOLDER": folder}
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", SHORTCUT], env={**os.environ, **{f"PANDEXAI_{k}": v for k, v in said.items()}},
            stdin=subprocess.DEVNULL, capture_output=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
    elif sys.platform == "darwin":
        line = "".join(f"<string>{escape(part)}</string>" for part in (program, "-X", "utf8", script, folder, "--no-browser"))
        _write(entry, '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                      f'<plist version="1.0"><dict><key>Label</key><string>{os.path.basename(entry)[:-6]}</string><key>ProgramArguments</key><array>{line}</array><key>RunAtLoad</key><true/></dict></plist>\n')
    else:
        line = " ".join('"' + part.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$").replace("%", "%%") + '"' for part in (program, "-X", "utf8", script, folder, "--no-browser"))
        _write(entry, f"[Desktop Entry]\nType=Application\nName=PandexAI\nExec={line}\nX-GNOME-Autostart-enabled=true\n")
    if not os.path.exists(entry):
        raise ValueError("This computer doesn't let programs add themselves to its start. Start PandexAI yourself after you sign in.")


def turn_off(folder):
    if is_on(folder):
        os.remove(_entry(folder))


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
