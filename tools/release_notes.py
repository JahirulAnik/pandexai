"""What the changelog says about a version, as the text of its GitHub Release.

Usage: python tools/release_notes.py <version>
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOW_TO_GET_IT = """Run this in the folder with your files:

```bash
npx pandexai@latest app
```

For the Claude app, download `pandexai-for-claude.zip` below and add it as a plugin. What you need, and what has been tried so far, is in the [README](https://github.com/jahirulanik/pandexai#readme).

"""


def notes(version):
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    found = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.+?)(?=^## \[|\Z)", changelog, re.DOTALL | re.MULTILINE)
    if found is None:
        raise SystemExit(f"The changelog says nothing about {version}.")
    # A release shows every line break, so a point that is written on several lines becomes one line.
    return HOW_TO_GET_IT + re.sub(r"\n {2,}(?=\S)(?![-*] )", " ", found[1].strip()) + "\n"


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    sys.stdout.write(notes(sys.argv[1]))
