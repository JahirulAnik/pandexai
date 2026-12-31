"""The markdown files are half of the product: a command the AI has no instructions for,
or an option the instructions don't mention, doesn't exist for the user."""
import re

import pytest
from conftest import REPO_ROOT

ROUTER = (REPO_ROOT / ".claude" / "commands" / "pandex.md").read_text(encoding="utf-8")
SUBCOMMANDS = re.findall(r"^\| (\w+) \| scripts/", ROUTER, re.MULTILINE)


def test_every_entry_script_is_a_subcommand():
    scripts = {p.stem for p in (REPO_ROOT / "scripts").glob("*.py") if 'if __name__ == "__main__"' in p.read_text(encoding="utf-8")}
    assert set(SUBCOMMANDS) == scripts


@pytest.mark.parametrize("name", SUBCOMMANDS)
def test_every_subcommand_and_option_is_documented(name):
    instructions = (REPO_ROOT / "commands" / f"{name}.md").read_text(encoding="utf-8")
    assert f"scripts/{name}.py" in instructions
    script = (REPO_ROOT / "scripts" / f"{name}.py").read_text(encoding="utf-8")
    for option in re.findall(r'add_argument\("(--[\w-]+)"', script):
        assert option in instructions, option
    for file in ("SKILL.md", "README.md"):
        assert name in (REPO_ROOT / file).read_text(encoding="utf-8"), file
