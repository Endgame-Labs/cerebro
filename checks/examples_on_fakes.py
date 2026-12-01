"""Whether each example's articles read facts, on the fakes: one pass of each example workspace with the fake facts
layer and no model call, over the articles a real run of it admitted, and each article's writer's evidence gathered
as a run would. Not part of the test suite: it needs the workspaces a real run kept.

    PYTHONPATH=src uv run python checks/examples_on_fakes.py --from <folder>

`<folder>` holds a kept workspace for each example, by the example's name, such as the ones `cerebro serve --once`
left. The check copies each example afresh, gives it the kept articles with their keys, runs one pass that reads the
sources into facts, and gathers each article's writer's evidence. It
fails an article whose evidence holds no fact. It skips, and names, an article whose writer reads only by search,
since the fakes search for nothing, and an example with no kept workspace. It prints PASS, or FAIL with every reason.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
import tempfile
from pathlib import Path

from cerebro.app import Cerebro
from cerebro.article import Identity
from cerebro.evidence import LastSets, gather, render
from cerebro.facts import kind_name, load_kinds
from cerebro.fakes import FakeExtraction, FakeSecrets, ScriptedRun
from cerebro.identity import in_working_set
from cerebro.store import DEFAULT_PATH, SQLiteStore

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
FACT = re.compile(r"\[\^fact_\w+\]")


def kept(root: Path) -> list[Identity]:
    """The articles in the working set of the workspace a real run kept."""
    with SQLiteStore(root / DEFAULT_PATH) as store:
        return [a.identity for c in store.collections() for a in store.query(c) if in_working_set(a.identity)]


def reads_facts(agent: object) -> bool:
    """Whether a writer's evidence has a line that reads facts, not only the search its prompt asks for."""
    return any(line.kind == "facts" or (line.kind == "query" and isinstance(line.args, dict)
                                        and line.args.get("from") == "facts")
               for line in agent.evidence)  # type: ignore[attr-defined]


def check(example: Path, from_: Path, reasons: list[str]) -> None:
    if not (from_ / example.name / DEFAULT_PATH).is_file():
        print(f"skipped   {example.name}: no kept workspace at {from_ / example.name}")
        return
    articles = kept(from_ / example.name)
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / example.name
        shutil.copytree(example, root, ignore=shutil.ignore_patterns(".cerebro", "articles"))
        kinds = [kind_name(k) for k in load_kinds(root)] if (root / "facts").is_dir() else None
        with Cerebro(root, trusted=True, extraction=FakeExtraction(kinds), secrets=FakeSecrets(),
                     agent_run=ScriptedRun(lambda prompt: {})) as w:
            for who in articles:
                w.store.create(Identity(who.id, who.collection, who.title, dict(who.keys)))
            w.run_once(agents=False)
            print(f"example   {example.name}: {len(articles)} articles, {len(w.extraction.facts())} facts")
            for who in articles:
                writer = w.writer_of(who.id)
                if writer is None:
                    continue
                if not reads_facts(writer):
                    print(f"skipped   {who.id}: its writer reads only by search")
                    continue
                found = len(FACT.findall(render(gather(writer, w.lookup, dict(w.exposed.evidence), w.handle,
                                                       this=who.id, root=root, sources=w.connectors,
                                                       last=LastSets()))))
                print(f"read      {who.id}: {found} facts")
                if not found:
                    reasons.append(f"{example.name}: {who.id} reads no fact")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--from", dest="from_", type=Path, required=True)
    args = parser.parse_args()
    reasons: list[str] = []
    for example in sorted(p for p in EXAMPLES.iterdir() if (p / "settings.yaml").is_file()):
        check(example, args.from_, reasons)
    print("PASS" if not reasons else "FAIL\n" + "\n".join(f"- {r}" for r in reasons))
    return 1 if reasons else 0


if __name__ == "__main__":
    sys.exit(main())
