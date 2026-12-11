"""Write the history of the template files each release laid down, which `cerebro upgrade` reads to tell which
release each of a workspace's files came from, and so which ones this release has newer definitions of. Not part of
the test suite.

    uv run python checks/template_history.py v0.1.5 v0.1.6 v0.1.7 v0.1.8 v0.1.9 v0.1.10 v0.1.11 v0.1.12 0.1.13=origin/release-0.1.13

Each argument is a tag, read as the release it names, or `<release>=<ref>` for a release that has no tag yet. It
writes `src/cerebro/templates/history.json`: each text once by its SHA-256 fingerprint, and for each release, each
template's files by the path they take in a workspace. Run it again with every release when one ships.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "src" / "cerebro" / "templates" / "history.json"
FOLDERS = {"base": "src/cerebro/base/", "gtm": "src/cerebro/templates/gtm/"}  # each template, as the package has it


def git(*args: str) -> bytes:
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, check=True).stdout


def main(given: list[str]) -> None:
    texts: dict[str, str] = {}
    releases: dict[str, dict[str, dict[str, str]]] = {}
    for argument in given:
        name, _, ref = argument.partition("=")
        ref = ref or name
        release = releases.setdefault(name.removeprefix("v"), {})
        for template, folder in FOLDERS.items():
            for path in git("ls-tree", "-r", "--name-only", ref, folder).decode().splitlines():
                if path.endswith("__init__.py"):
                    continue
                text = git("show", f"{ref}:{path}").decode("utf-8")
                fingerprint = hashlib.sha256(text.encode("utf-8")).hexdigest()
                texts[fingerprint] = text
                release.setdefault(template, {})[path.removeprefix(folder)] = fingerprint
    OUT.write_text(json.dumps({"releases": releases, "texts": texts}, indent=1, sort_keys=True) + "\n",
                   encoding="utf-8")
    print(f"wrote     {OUT.relative_to(REPO)}: {len(releases)} releases, {len(texts)} texts")


if __name__ == "__main__":
    main(sys.argv[1:])
