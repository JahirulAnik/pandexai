"""The markdown files are half of the product: a command the AI has no instructions for,
or an option the instructions don't mention, doesn't exist for the user."""
import importlib.util
import json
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


def test_the_changelog_can_become_the_text_of_a_release():
    spec = importlib.util.spec_from_file_location("release_notes", REPO_ROOT / "tools" / "release_notes.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    text = tool.notes(json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))["version"])
    points = text.split("\n### ", 1)[1]
    assert "npx pandexai@latest app" in text and "## [" not in text
    assert all(re.match(r"\s*([-*] |#|\w[\w ]*$|$)", line) for line in points.splitlines()), "a point goes on in a second line"
    with pytest.raises(SystemExit, match="nothing about 0.0.99"):
        tool.notes("0.0.99")


def slug(heading):
    """How GitHub names a heading, so that a link can lead to it."""
    return re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")


@pytest.mark.parametrize("name", ["README.md", "CONTRIBUTING.md", "docs/app.md", "docs/commands.md", "docs/trust.md", "examples/README.md", "real_data/README.md"])
def test_every_link_and_picture_leads_somewhere(name):
    page = REPO_ROOT / name
    text = re.sub(r"```.*?```", "", page.read_text(encoding="utf-8"), flags=re.DOTALL)
    for link in re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'(?:src|href)="([^"]+)"', text):
        # The README also stands on npm, where only whole addresses work. They lead to files of this project.
        own = re.match(r"https://(?:raw\.githubusercontent\.com/JahirulAnik/pandexai/main|github\.com/JahirulAnik/pandexai/blob/main)/(.+)", link)
        if re.match(r"https?:|mailto:", link) and not own:
            continue
        path, _hash, heading = (own[1] if own else link).partition("#")
        target = (REPO_ROOT / path if own else page.parent / path) if path else page
        assert target.exists(), link
        if heading:
            headings = re.findall(r"^#+ (.+)$", re.sub(r"```.*?```", "", target.read_text(encoding="utf-8"), flags=re.DOTALL), re.MULTILINE)
            assert heading in {slug(h) for h in headings}, link


def test_the_pictures_of_the_readme_work_on_npm_too():
    text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert all(src.startswith("https://") for src in re.findall(r'src="([^"]+)"', text)) and "](docs/" not in text and "[!" not in text.replace("[![", "")
