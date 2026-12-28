"""The plugin for the Claude apps holds the same scripts as the command line, but it has to work
in a chat: another SKILL.md, no virtual environment, and a folder the scripts can't write to."""
import importlib.util
import json
import re
import struct
import subprocess
import zipfile
from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import REAL_DATA_DIR, REPO_ROOT
from test_docs import SUBCOMMANDS

COMMANDS = [name for name in SUBCOMMANDS if name != "app"]


@pytest.fixture(scope="module")
def plugin(tmp_path_factory):
    spec = importlib.util.spec_from_file_location("builder", REPO_ROOT / "tools" / "build_claude_plugin.py")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    folder = tmp_path_factory.mktemp("claude")
    archive = builder.build(folder / "plugin.zip")
    assert archive.read_bytes() == builder.build(folder / "again.zip").read_bytes()
    with zipfile.ZipFile(archive) as z:
        z.extractall(folder)
    return folder / "pandexai"


def test_it_follows_the_rules_for_plugins_and_skills(plugin):
    manifest = json.loads((plugin / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["name"] == "pandexai"
    assert manifest["version"] == json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))["version"]
    assert (plugin / "LICENSE").exists()
    assert len((plugin / "README.md").read_text(encoding="utf-8").split()) >= 40
    icon = (plugin / manifest["icon"]).read_bytes()
    width, height = struct.unpack(">II", icon[16:24])
    assert width == height and 512 <= width <= 2048 and len(icon) < 2_000_000

    skill = (plugin / "skills" / "pandexai" / "SKILL.md").read_text(encoding="utf-8")
    header = dict(re.findall(r"^(\w+): (.+)$", skill.split("---")[1], re.MULTILINE))
    assert header["name"] == "pandexai"
    assert 0 < len(header["description"]) <= 1024 and not re.search(r"[<>]", header["description"])
    assert len(skill.split()) < 3000


def test_every_command_is_in_it_and_the_app_is_not(plugin):
    skill = plugin / "skills" / "pandexai"
    table = re.findall(r"^\| (\w+) \|", (skill / "SKILL.md").read_text(encoding="utf-8"), re.MULTILINE)
    assert [name for name in table if name != "Name"] == COMMANDS
    for name in COMMANDS:
        assert (skill / "commands" / f"{name}.md").exists() and (skill / "scripts" / f"{name}.py").exists()
    assert not list(skill.rglob("app*")) and not list(skill.rglob("__pycache__"))
    for path in (skill / "commands").glob("*.md"):
        assert ".pandex/venv" not in path.read_text(encoding="utf-8"), path.name


def test_the_scripts_run_from_an_unpacked_plugin(plugin, python_exe, tmp_path):
    """Without a file name every script gets as far as asking for one, which proves that
    everything it imports is in the plugin."""
    scripts = plugin / "skills" / "pandexai" / "scripts"

    def run(name, *files):
        proc = subprocess.run([python_exe, "-B", str(scripts / f"{name}.py"), *files], cwd=tmp_path, capture_output=True, text=True)
        return json.loads(proc.stdout)

    with ThreadPoolExecutor(4) as pool:
        for name, report in zip(COMMANDS, pool.map(run, COMMANDS)):
            assert "ilename" in report["error"] or f"Usage: python {name}.py" in report["error"], (name, report)

    (tmp_path / "titanic.csv").write_bytes((REAL_DATA_DIR / "titanic.csv").read_bytes())
    report = run("dashboard", "titanic.csv")
    assert "<title>Titanic</title>" in (tmp_path / report["dashboard_file"]).read_text(encoding="utf-8")
