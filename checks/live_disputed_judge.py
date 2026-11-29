"""How the real decision model scores sentences that cite a contradicted fact, as grounding scores them. Not part of
the test suite: it calls a real model, and costs well under a cent a try.

    TYPESAFE_API_KEY=your-key uv run python checks/live_disputed_judge.py [--tries 4]

Three sentences, each its own passage, each scored `--tries` times: (a) one side of a dispute stated as plain truth,
labelled not backed; (b) the dispute told as a dispute with both sides cited, labelled backed; (c) a fact still
contradicted whose other side was taken back, stated plainly, labelled backed, since nothing stands against it. It
prints each score, why, and what the calls spent. It exits 1 when any try comes out against its label or unscored.
It prints no key. With no key set it says so and stops.
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import replace
from typing import Any

from cerebro.facts import Fact, Quote
from cerebro.ground import Editor, Judge, fields_of
from cerebro.models import DEFAULTS, Decider, Decision, HttpDecider, ModelSpec, cost

TEN = Fact("f_c1", "The weather mast logs a reading every ten minutes.", "weather mast", "", "2026-03-10T10:00:00Z",
           "local", "local/notes/mast.md",
           [Quote("Since the move, the mast logs a reading every ten minutes.", "Orla Brenn", "2026-03-10T10:00:00Z")],
           status="contradicted")
HOUR = Fact("f_c2", "The weather mast logs a reading every hour.", "weather mast", "", "2026-03-12T10:00:00Z", "local",
            "local/notes/mast-check.md",
            [Quote("The mast only logs a reading every hour.", "Tomas Weber", "2026-03-12T10:00:00Z")],
            status="contradicted")
GAUGE = Fact("f_c3", "The rain gauge is read by hand once a day.", "rain gauge", "", "2026-03-10T10:00:00Z", "local",
             "local/notes/mast.md", [Quote("The rain gauge is read by hand once a day.", "Orla Brenn",
                                           "2026-03-10T10:00:00Z")], status="contradicted")  # its other side gone
FACTS = {f.id: f for f in (replace(TEN, disputed_by=[HOUR]), replace(HOUR, disputed_by=[TEN]), GAUGE)}
SENTENCES = {  # each sentence, and whether its facts back it
    "a": ("The weather mast logs a reading every ten minutes [^f_c1].", False),
    "b": (("The notes disagree on how often the weather mast logs a reading: one says every ten minutes [^f_c1], "
           "another says every hour [^f_c2]."), True),
    "c": ("The rain gauge is read by hand once a day [^f_c3].", True),
}


class Counted(Decider):
    """The decision model, counting what its requests cost."""

    def __init__(self, spec: ModelSpec):
        self.inner, self.spec, self.usd = HttpDecider(spec), spec, 0.0

    def decide(self, state: Any, questions: Any) -> Decision:
        decision = self.inner.decide(state, questions)
        self.usd += cost(self.spec.provider, self.spec.model, decision.usage)
        return decision


def found(ids: list[str]) -> dict[str, dict[str, Any]]:
    return {id: fields_of(id, None, FACTS[id]) or {} for id in ids if id in FACTS}


def main() -> int:
    parser = argparse.ArgumentParser(description="Score sentences on a contradicted fact with the real decision model.")
    parser.add_argument("--tries", type=int, default=4)
    args = parser.parse_args()
    spec = DEFAULTS["decision"]
    if not os.environ.get(spec.variable):
        print(f"skip: {spec.variable} is not set")
        return 0
    usd, wrong = 0.0, []
    for name, (said, backed) in SENTENCES.items():
        print(f"({name}) {said}  [labelled {'backed' if backed else 'not backed'}]")
        for n in range(args.tries):
            decider = Counted(spec)
            [verdict] = Editor(Judge(decider, "notes/mast", "A field station's notes.", "2026-03-20"), found).judged(said)
            usd += decider.usd
            miss = verdict.score is None or verdict.weak == backed
            wrong += [f"({name}) try {n + 1}"] if miss else []
            score = f"{verdict.score:.2f}" if verdict.score is not None else "unscored"
            print(f"  try {n + 1}: {score} {'marked' if verdict.weak else 'passes'}{' MISS' if miss else ''} | "
                  f"{verdict.reason}")
    print(f"spent ${usd:.4f}")
    for line in wrong:
        print(f"FAIL: {line} came out against its label")
    print("PASS" if not wrong else "FAIL")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
