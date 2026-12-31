"""Builds dist/pandexai-for-claude.zip, PandexAI as a plugin for the Claude apps.

The scripts and the instructions in commands/ are the same files the command line uses.
Only SKILL.md differs, because a chat has no /pandex commands and no .pandex folder.

Usage: python tools/build_claude_plugin.py [<output .zip>]
"""
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "claude"
SKILL = "skills/pandexai"
# Only the app uses these. It has its own window and server, which make no sense inside a chat.
ONLY_FOR_THE_APP = ("app", "drawn", "lockbox", "locked_page", "matplotlibrc", "messenger", "pythoner", "saving", "startup", "watch")
AS_THEY_ARE = (".png", ".gz")


def plugin_files():
    """{path inside the plugin: content}"""
    manifest = json.loads((SOURCE / "plugin.json").read_text(encoding="utf-8"))
    manifest["version"] = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
    files = {
        ".claude-plugin/plugin.json": (json.dumps(manifest, indent=2) + "\n").encode(),
        ".claude-plugin/icon.png": (SOURCE / "icon.png").read_bytes(),
        "README.md": (SOURCE / "README.md").read_bytes(),
        "LICENSE": (ROOT / "LICENSE").read_bytes(),
        f"{SKILL}/SKILL.md": (SOURCE / "SKILL.md").read_bytes(),
    }
    for folder in ("commands", "scripts", "scripts/maps"):
        for path in sorted((ROOT / folder).iterdir()):
            if path.is_file() and not path.name.startswith(ONLY_FOR_THE_APP):
                files[f"{SKILL}/{folder}/{path.name}"] = path.read_bytes()
    # Windows line endings would only make the same version look different on another computer.
    return {name: data if name.endswith(AS_THEY_ARE) else data.replace(b"\r\n", b"\n") for name, data in files.items()}


def build(output):
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in plugin_files().items():
            # A fixed date, so that the same files always give exactly the same ZIP.
            archive.writestr(zipfile.ZipInfo(f"pandexai/{name}", (2026, 1, 1, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)
    return output


if __name__ == "__main__":
    target = build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist" / "pandexai-for-claude.zip")
    print(f"{target} ({target.stat().st_size // 1024} KB)")
