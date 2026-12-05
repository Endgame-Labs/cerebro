"""Whether a writer asked for more rows than one reply holds plans an answer that fits, on real models. Not part of
the test suite: it calls real models and costs some cents, under a cap of $1 a day for each job.

    FIREWORKS_API_KEY=your-key TYPESAFE_API_KEY=your-key uv run python checks/live_reply_room.py [--rows 315]
        [--model glm-5p3-flash]

It makes a blank workspace with one record of `--rows` made-up trades of one stock, one paragraph each, at most 1000,
and one writer asked for every trade in date order, with a budget that loads them all. The facts come from the stand-in facts
layer, one a paragraph, so the writer and grounding are the only models, on the workspace's default models, or with
the Fireworks `--model` at effort high as its compilation model. It runs one pass and prints what each run spent and the tools it
called, any failed line, the article, how many of its lines cite a trade, how many of the trades it cites, and how
many sentences grounding marked. It exits 1 when the article was not written, else 0. It never prints a key.
"""

from __future__ import annotations

import argparse
import os
import random
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

from cerebro import Record, scaffold
from cerebro.app import Cerebro
from cerebro.article import MARK, Identity, body
from cerebro.evidence import CITE
from cerebro.fakes import FakeConnector, FakeExtraction
from cerebro.models import ModelSpec

PATH = "stocks/alder-robotics"
WRITER = """---
evidence:
  - query: { from: facts, limit: 1000 }
heartbeat: [change]
budget: { tokens_per_run: 400000 }
---

# Instructions

List every trade of the stock in date order: its date, whether the fund bought or sold, the shares and the price.
Cite each trade.

# Output

## Trades
"""


def trades(rows: int) -> list[str]:
    """`rows` made-up trades, one a paragraph, each a day or a few after the one before."""
    pick, day = random.Random(7), date(2024, 1, 2)
    said = []
    for _ in range(rows):
        day += timedelta(days=pick.randint(1, 4))
        side = pick.choice(["bought", "sold"])
        said.append(f"On {day:%B %d, %Y}, the fund {side} {pick.randint(1, 60) * 100:,} shares of Alder Robotics at "
                    f"${pick.uniform(20, 90):.2f} a share.")
    return said


def trial(folder: Path, rows: int, model: str) -> bool:
    root = folder / "workspace"
    scaffold.init(root, extraction_usd=1, compilation_usd=1, timezone="UTC", environ=os.environ)
    if model:
        scaffold.set_model(root, "compilation", ModelSpec("fireworks", model, "high", "compilation"))
    (root / "agents" / "stocks").mkdir(parents=True)
    (root / "agents" / "stocks" / "article.md").write_text(WRITER)
    record = Record(id="ledger", source="notes", revision="1", at="2026-11-10T09:00:00Z",
                    body="\n\n".join(trades(rows)))
    with Cerebro(root, trusted=True, extraction=FakeExtraction(), connectors=[FakeConnector("notes", [record])]) \
            as workspace:
        workspace.store.create(Identity(PATH, "stocks", "Alder Robotics"))
        result = workspace.run_once()
        for run in result.runs:
            calls = [entry.tool for entry in run.transcript if entry.role == "call"]
            print(f"run {run.agent}: {run.status}, {run.usage.requests} requests, {run.usage.output_tokens} output "
                  f"tokens, calls {calls}{', ' + run.note if run.note else ''}")
        for path, line in result.failed.items():
            print(f"failed {path}: {line}")
        for path, why in result.ran.items():
            print(f"ran and wrote nothing {path}: {why}")
        article = workspace.store.article(PATH)
        text = body(article) if article is not None else ""
        print(text.strip() or "(nothing written)")
        facts = {fact.id for fact in workspace.extraction.facts()}
        cited = {id for id in CITE.findall(text) if id in facts}
        lines = [line for line in text.splitlines() if any(id in facts for id in CITE.findall(line))]
        print(f"{len(lines)} lines cite a trade, {len(cited)} of {rows} trades cited, marked {text.count(MARK)}")
        print(f"spent ${workspace.ledger.spent(workspace.clock()):.4f}")
        return bool(text.strip())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=315)
    parser.add_argument("--model", default="")
    args = parser.parse_args()
    if not (os.environ.get("FIREWORKS_API_KEY") and os.environ.get("TYPESAFE_API_KEY")):
        print("skip: set FIREWORKS_API_KEY and TYPESAFE_API_KEY")
        return 0
    with tempfile.TemporaryDirectory() as folder:
        os.environ["XDG_CONFIG_HOME"] = str(Path(folder) / "config")  # its own, never the person's config folder
        os.environ.setdefault("CEREBRO_SECRETS_STORE", "file")
        return 0 if trial(Path(folder), args.rows, args.model) else 1


if __name__ == "__main__":
    sys.exit(main())
