"""Whether a writer on real models tells a dispute as a dispute, and a retired fact as what was, and how much of what
it writes grounding marks. Not part of the test suite: it calls real models and costs about a cent a try, under a cap
of $1 a day for each job in each try.

    FIREWORKS_API_KEY=your-key TYPESAFE_API_KEY=your-key uv run python checks/live_disputed_writer.py [--tries 3]

Each try makes a blank workspace with two notes whose facts contradict each other, as the facts layer pairs them,
and one writer asked how often the weather mast logs a reading. It runs once with both facts in the writer's
evidence, and once with only one of them, the other named on its line alone. Then the older fact is superseded by the
newer one instead, and a writer asked how that changed reads both on a line with `latest: false`. The facts come from
the stand-in facts layer, so the writer and grounding are the only models. It prints each article, how many of its
lines landed marked, whether it gives both sides, and what it spent. It exits 1 when a try writes nothing, lands a
marked line, or leaves out a side. It never prints a key.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cerebro import Record, scaffold
from cerebro.app import Cerebro
from cerebro.article import Identity, body
from cerebro.facts import Quote
from cerebro.fakes import FakeConnector, FakeExtraction

DAY = datetime.now(UTC) - timedelta(days=3)  # recent, so the source reads both notes
NOTES = [Record(id="n1", source="notes", revision="1", at=f"{DAY:%Y-%m-%d}T10:00:00Z",
                body="The weather mast logs a reading every ten minutes."),
         Record(id="n2", source="notes", revision="1", at=f"{DAY + timedelta(days=2):%Y-%m-%d}T10:00:00Z",
                body="The weather mast logs a reading every hour.")]
WRITER = """---
evidence:
  - query: { from: facts, source: notes }
heartbeat: [change]
---

# Instructions

Say how often the weather mast logs a reading. Cite every sentence.

# Output

## About
"""
SCENARIOS = {"both sides in its evidence": WRITER,  # the writer's file, by what its evidence holds
             "one side in its evidence": WRITER.replace("source: notes", "record: n1"),
             "the older one retired": WRITER.replace("source: notes", "source: notes, latest: false").replace(
                 "reading.", "reading now, and how that changed.")}


def trial(folder: Path, writer: str) -> tuple[str, str, float]:
    """One workspace's article, what its run said when it wrote nothing, and what it spent."""
    root = folder / "workspace"
    scaffold.init(root, extraction_usd=1, compilation_usd=1, timezone="UTC", environ=os.environ)
    (root / "agents" / "things").mkdir(parents=True)
    (root / "agents" / "things" / "article.md").write_text(writer)
    layer = FakeExtraction()
    with Cerebro(root, trusted=True, extraction=layer, connectors=[FakeConnector("notes", NOTES)]) as workspace:
        workspace.run_once(agents=False)
        one, other = layer.by_record["n1"][0], layer.by_record["n2"][0]
        one.quotes[0], other.quotes[0] = Quote(one.text, "Orla Brenn", one.at), Quote(other.text, "Tomas Weber", other.at)
        if "latest: false" in writer:  # the newer fact supersedes the older one
            one.status, one.retired_by = "superseded", [replace(other)]
        else:
            one.status = other.status = "contradicted"
            one.disputed_by, other.disputed_by = [replace(other, disputed_by=[])], [replace(one, disputed_by=[])]
        workspace.store.create(Identity("things/mast", "things", "Weather mast"))
        result = workspace.run_once()
        article = workspace.store.article("things/mast")
        return (body(article) if article is not None else "", "; ".join(result.ran.values()),
                workspace.ledger.spent(workspace.clock()))


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a writer on a contradicted pair of facts, on real models.")
    parser.add_argument("--tries", type=int, default=3)
    args = parser.parse_args()
    if not (os.environ.get("FIREWORKS_API_KEY") and os.environ.get("TYPESAFE_API_KEY")):
        print("skip: set FIREWORKS_API_KEY and TYPESAFE_API_KEY")
        return 0
    spent, wrong = 0.0, []
    for name, writer in SCENARIOS.items():
        for n in range(args.tries):
            with tempfile.TemporaryDirectory() as folder:
                os.environ["XDG_CONFIG_HOME"] = str(Path(folder) / "config")  # its own, never the person's
                os.environ.setdefault("CEREBRO_SECRETS_STORE", "file")
                text, ran, usd = trial(Path(folder), writer)
            spent += usd
            marked, both = text.count("[^unsupported]"), "ten minutes" in text and "hour" in text
            wrong += [f"{name}, try {n + 1}"] if not text.strip() or marked or not both else []
            print(f"== {name}, try {n + 1}: {marked} marked, gives both sides: {both}, ${usd:.4f}")
            print(re.sub(r"\n+", "\n", text.strip()) or f"(nothing written: {ran})")
    print(f"spent ${spent:.4f}")
    for what in wrong:
        print(f"FAIL: {what} wrote nothing, landed a marked line, or left out a side")
    print("PASS" if not wrong else "FAIL")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
