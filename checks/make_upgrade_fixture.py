"""Make the test workspaces `tests/test_upgrade_fixtures.py` upgrades: a small gtm workspace made by an older
release's own CLI and code, on a scripted model and fakes: a model call or any HTTP request fails it. Not part of the test suite: it fetches each
release from GitHub.

    uv run python checks/make_upgrade_fixture.py v0.1.5 v0.1.9 0.1.10=release-0.1.10

Each argument is a tag, or `<release>=<ref>` for a release with no tag yet. For each, it runs that release's
`cerebro init --template gtm`, puts three notes in `local/`, adds `collections:` to settings.yaml, has a pass read the
notes into records and facts, tells the workspace something, admits an article, and edits `agents/calls/curator.md`,
with a `latest:` on a facts line.
It keeps the result under `tests/data/upgrade/<release>/`: the store and Factoid's files as SQL text, and each
workspace file that is not the release's template text, which `templates/history.json` holds.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "tests" / "data" / "upgrade"
URL = "git+https://github.com/Endgame-Labs/cerebro@{ref}"
NOTES = {
    "apollo-kickoff.md": "# Apollo kickoff\n\nVega leads the Apollo review. The review ends in March.\n",
    "apollo-budget.md": "# Apollo budget\n\nOrion holds the Apollo budget. The budget is under review.\n",
    "zeta-intro.md": "# Zeta intro\n\nLyra met the Zeta team. Zeta asked for a trial.\n",
}
EDITED = "agents/calls/curator.md"
DUMPS = {"cerebro.sql": ".cerebro/cerebro.sqlite", "factoid-store.sql": ".cerebro/factoid/store.db",
         "factoid-index.sql": ".cerebro/factoid/index.db"}


def inside(root: Path) -> None:
    """Run by the older release's own Python: a pass reads the notes, a tell, and an admit, on a scripted model."""
    import re
    from typing import Any

    import httpx
    from factoid.judge import Choice, Judgments, Noul, ScoreAnswer
    from factoid.models import Meter

    from cerebro.app import Cerebro
    from cerebro.caller import Caller
    from cerebro.facts import FactoidExtraction
    from cerebro.fakes import FakeDecider, FakeSecrets
    from cerebro.held import pass_first_run
    from cerebro.models import ModelSpec
    from cerebro.run import block_model_requests
    from cerebro.store import DEFAULT_PATH, SQLiteStore

    class Scripted:
        """Factoid's model client: one fact of each passage, the capitalised names in it as mentions."""

        def __init__(self) -> None:
            self.models = {"choose": "scripted", "generate": "scripted", "embed": "scripted"}
            self.meter = Meter()

        def generate(self, prompt: str, **_: Any) -> str:
            passages = re.findall(r"^\[(\d+)\] (.+)$", prompt.split("Passages:")[-1], re.MULTILINE)
            facts = [{"text": text, "passages": [int(n)],
                      "mentions": [{"name": name, "kind": "thing", "role": "subject" if i == 0 else "about"}
                                   for i, name in enumerate(w for w in re.findall(r"\b[A-Z][a-z]+\b", text)
                                                            if w not in ("The", "A"))]}
                     for n, text in passages]
            answer = json.dumps({"facts": facts})
            self.meter.add("generate", hit=False, input_tokens=len(prompt) // 4, output_tokens=len(answer) // 4,
                           seconds=0.0, cost=None)
            return answer

        def ask(self, state: Any, questions: dict[str, Any]) -> Any:
            out: dict[str, Any] = {}
            for name, question in questions.items():
                if isinstance(question, Noul):
                    out[name] = 0.9
                elif isinstance(question, Choice):
                    options = [key for key, _ in question.options]
                    pick = {"expires": "estimated", "lifetime": "a few years"}.get(name) or (
                        "unrelated" if re.fullmatch(r"F\d+", name) else options[0])
                    out[name] = {key: float(key == pick) for key in options}
                else:
                    out[name] = ScoreAnswer(1.0, {0: 0.0, 1: 1.0})
            self.meter.add("choose", hit=False, input_tokens=10 * len(questions), output_tokens=len(questions),
                           seconds=0.0, cost=None)
            return Judgments(out)

        def embed(self, texts: list[str]) -> list[None]:
            return [None] * len(texts)

        def rerank(self, query: str, documents: list[str]) -> None:
            return None

    def refused(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("the fixture reached the network, which only a real model would: nothing was kept")

    httpx.Client.send = refused  # type: ignore[method-assign]  # every model call and HTTP request fails the script
    httpx.AsyncClient.send = refused  # type: ignore[method-assign]
    block_model_requests()
    you = Caller("you", "person")
    store = SQLiteStore(root / DEFAULT_PATH)
    handler = FactoidExtraction(root, ModelSpec("fireworks", "glm-5p3-flash", "low"), store=store, client=Scripted())
    pass_first_run(store, "2026-01-01T00:00:00Z")  # so a pass reads each source as it would after a person's first run
    with Cerebro(root, store=store, extraction=handler, secrets=FakeSecrets(), decider=FakeDecider()) as workspace:
        workspace.run_once(agents=False)
        workspace.tell(you, "Remember that Vega now leads the Zeta trial too.")
        workspace.act(you, "admit", {"article": "accounts/apollo", "reason": "we sell to Apollo",
                                     "frontmatter": {"title": "Apollo"}})
        print(f"made      {len(handler.facts())} facts")


def _run(ref: str, *args: str, env: dict[str, str]) -> None:
    subprocess.run(["uvx", "--quiet", "--from", URL.format(ref=ref), *args], check=True, env=env)


def make(release: str, ref: str) -> None:
    with tempfile.TemporaryDirectory() as folder:
        home = Path(folder) / "home"
        env = {**os.environ, "HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config"),
               "XDG_DATA_HOME": str(home / ".local" / "share"), "CEREBRO_SECRETS_STORE": "file",
               "FIREWORKS_API_KEY": "fw_unused", "TYPESAFE_API_KEY": "ts_unused"}  # a pass reads only with a key
        root = Path(folder) / "ws"
        _run(ref, "cerebro", "init", str(root), "--template", "gtm", "--no-cap", "--timezone", "UTC", env=env)
        for name, text in NOTES.items():  # dated today, so each falls in its source's window
            (root / "local" / name).write_text("\n".join(["---", f"date: {date.today()}", "---", text]),
                                               encoding="utf-8")
        with (root / "settings.yaml").open("a", encoding="utf-8") as settings:
            settings.write("collections:\n  calls: { description: The calls we took }\n")
        _run(ref, "python", "-I", __file__, "--inside", str(root), env=env)
        edited = root / EDITED  # a line of the person's own, and a facts line with a key 0.1.10 retired
        head, line, rest = edited.read_text(encoding="utf-8").partition("\nevidence:")
        rest = rest.replace("\n", "\n  - facts: { source: [local], latest: false }   # my notes too\n", 1)
        text = head + line + rest
        edited.write_text(text + "\nAlways name who was on the call.\n", encoding="utf-8")
        _keep(release, root)


def _dumped(path: Path) -> str:
    """A SQLite file as SQL that makes it again: its header's numbers, and each full-text table made by its own
    statement, which fills its shadow tables, where Python's dump writes the schema by hand and cannot be run back."""
    with sqlite3.connect(path) as db:
        virtual = {name: sql for name, sql in db.execute("select name, sql from sqlite_master where sql like "
                                                         "'CREATE VIRTUAL TABLE%'")}
        head = [f"PRAGMA application_id={db.execute('pragma application_id').fetchone()[0]};",
                f"PRAGMA user_version={db.execute('pragma user_version').fetchone()[0]};"]
        out = []
        for statement in db.iterdump():
            if statement.startswith("PRAGMA writable_schema"):
                continue
            if statement.startswith("INSERT INTO sqlite_master"):
                name = statement.split("VALUES('table','", 1)[1].split("'", 1)[0]
                statement = virtual[name] + ";"
            elif any(f"'{name}_" in statement.split("(", 1)[0] or f'"{name}_' in statement.split("(", 1)[0]
                     or statement.startswith((f"CREATE TABLE '{name}_", f'INSERT INTO "{name}_'))
                     for name in virtual):
                continue  # a shadow table, which its full-text table fills
            out.append(statement)
    return "\n".join(head + out) + "\n"


def _keep(release: str, root: Path) -> None:
    """Keep the workspace's store and Factoid's files as SQL text, and each file the template history cannot give."""
    history = json.loads((REPO / "src" / "cerebro" / "templates" / "history.json").read_text(encoding="utf-8"))
    template = {path: sha for files in history["releases"][release].values() for path, sha in files.items()}
    out = OUT / release
    shutil.rmtree(out, ignore_errors=True)
    (out / "dump").mkdir(parents=True)
    for name, path in DUMPS.items():
        (out / "dump" / name).write_text(_dumped(root / path), encoding="utf-8")
    for path in sorted(p for p in root.rglob("*") if p.is_file() and ".cerebro" not in p.parts):
        rel = path.relative_to(root).as_posix()
        if template.get(rel) != hashlib.sha256(path.read_bytes()).hexdigest():
            (out / "files" / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, out / "files" / rel)
    print(f"kept      {out.relative_to(REPO)}")


if __name__ == "__main__":
    if sys.argv[1] == "--inside":
        inside(Path(sys.argv[2]))
    else:
        for argument in sys.argv[1:]:
            name, _, ref = argument.partition("=")
            make(name.removeprefix("v"), ref or name)
