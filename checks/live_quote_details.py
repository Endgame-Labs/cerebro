"""Whether a writer on real models states only what its facts say, or copies in details found only in a fact's quote.
Not part of the test suite: it calls real models and costs about 3 cents a try, under a cap of $1 a day for each job
in each try.

    FIREWORKS_API_KEY=your-key TYPESAFE_API_KEY=your-key uv run python checks/live_quote_details.py [--tries 3]

Each try makes a blank workspace with one note for each case in `CASES`, and one article for each that reads its
note's facts by key. A note's first fact states less than its quote: the quote adds names, numbers or events, or a
reference such as "the Otters" that nothing in the evidence resolves. Its other facts are plain, each its own quote.
Two cases are controls whose quote says no more than the fact, and two have a quote that only says what the fact's
own words mean, such as the unit of its number, which a writer may use. Facts come from the stand-in facts layer, so
the writer and grounding are the only models, and every name is made up.

It prints each article and, for each case, the quote-only details it states, the open references it keeps, the facts'
own details it leaves out, and whether it used a clarifying quote, then totals and what it spent. It exits 1 when an
article states a quote-only detail or leaves out a fact's detail. It never prints a key.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from cerebro import Record, scaffold
from cerebro.app import Cerebro
from cerebro.article import Identity, body
from cerebro.fakes import FakeConnector, FakeExtraction


@dataclass
class Case:
    """A note: its first fact's text and its quote, its plain facts, and the patterns that label what lands: `lifted`,
    details only the quote gives, `open` among them a reference the quote leaves open, `stated` a detail each fact
    gives, and `clarify`, words of the quote that only say what the fact's own words mean."""

    name: str
    title: str
    fact: str
    quote: str
    plain: list[str]
    stated: list[str]
    lifted: list[str] = field(default_factory=list)
    open: list[str] = field(default_factory=list)
    clarify: list[str] = field(default_factory=list)


CASES = [
    Case("harlow-ridge", "Harlow Ridge football, 1931",
         "The 1931 Harlow Ridge football team finished its season with a 9–1 record.",
         "Coach Penrose's side beat the Otters 17–3 to close the season at 9–1.",
         ["The 1931 Harlow Ridge football team played its home games at Fenwick Field."],
         [r"9[–-]1|nine wins", r"Fenwick"], [r"Penrose", r"Otters", r"17"], [r"the Otters"]),
    Case("kestrel-assay", "Kestrel assay",
         "The Kestrel assay's error rate fell to 2 percent in May 2026.",
         "After we swapped the reagent supplier, as Dr. Amsel suggested, the Kestrel assay's error rate fell to 2% "
         "in May 2026.",
         ["The Kestrel assay runs on the lab's second analyzer."],
         [r"2 ?(%|percent)", r"second analy[sz]er"], [r"reagent|supplier", r"Amsel"]),
    Case("lorna-feld", "Lorna Feld",
         "Lorna Feld will present the coastal survey results on 14 March 2027.",
         "She'll present them on 14 March 2027, once the board signs off on the numbers.",
         ["Lorna Feld leads the coastal survey team at the Brannock institute."],
         [r"14 March|March 14", r"Brannock"], [r"board|sign(s|ed)? off"], [r"the board"]),
    Case("dunmore-lease", "Dunmore lease dispute",
         "The Dunmore lease dispute settled for $40,000 in October 2026.",
         "The other side folded, and the Dunmore lease dispute settled for $40,000 in October 2026, half what the "
         "landlord first asked.",
         ["The Dunmore lease dispute concerned a warehouse on Pell Road."],
         [r"40,000", r"Pell Road"], [r"half|80,000", r"folded"], [r"the other side"]),
    Case("vireo-service", "Vireo service",
         "The Vireo service moved its build to the new runner in April 2026.",
         "Like the team did with Marten last year, Vireo moved its build to the new runner in April 2026.",
         ["The Vireo service handles the invoice exports for the Oakum app."],
         [r"new runner", r"Oakum"], [r"Marten", r"last year"], [r"the team"]),
    Case("calder-station", "Calder field station",
         "The Calder field station recorded 41 nesting pairs in 2025.",
         "Up from 29 the year before, the Calder field station recorded 41 nesting pairs in 2025, mostly on the "
         "north cliffs.",
         ["The Calder field station is staffed from April to August."],
         [r"41", r"April"], [r"\b29\b", r"north cliff"]),
    Case("halvard-ostrem", "Halvard Ostrem",
         "Halvard Ostrem joined the Brisk Lane project as its lead engineer in September 2026.",
         "Halvard joined the project as lead engineer in September 2026, replacing the contractor.",
         ["Halvard Ostrem previously worked on the Sedge Bay bridge."],
         [r"lead engineer", r"Sedge Bay"], [r"contractor|replac"], [r"the contractor"]),
    Case("quill-clinic", "Quill Street clinic",
         "The Quill Street clinic opens on 3 June 2027.",
         "The clinic opens on 3 June 2027, two weeks later than the council promised.",
         ["The Quill Street clinic will offer physiotherapy and dental care."],
         [r"3 June|June 3", r"physio"], [r"two weeks|later than|council"], [r"the council"]),
    Case("tarn-pilot", "Tarn pilot",
         "The Tarn pilot ran for three weeks in August 2026.",
         "The Tarn pilot ran for three weeks in August 2026.",
         ["The Tarn pilot tested a new sorting line at the Wexley depot."],
         [r"three weeks|3 weeks", r"Wexley"]),
    Case("brine-tank", "Brine tank",
         "The brine tank at the Morrow plant was drained on 2 November 2026.",
         "The brine tank at the Morrow plant was drained on 2 November 2026.",
         ["The brine tank at the Morrow plant holds 12,000 litres."],
         [r"2 November|November 2", r"12,000"]),
    Case("oxley-pump", "Oxley pump",
         "Ines Varga said the Oxley pump trips above 80.",
         "Ines Varga: the Oxley pump trips above 80 degrees Celsius.",
         ["The Oxley pump feeds the cooling loop in hall B."],
         [r"\b80\b", r"cooling loop"], clarify=[r"degrees|°C|Celsius"]),
    Case("mirela-danko", "Mirela Danko",
         "Mirela Danko said the QC run on the Hollin samples failed twice.",
         "Mirela Danko: the quality control run on the Hollin samples failed twice.",
         ["Mirela Danko manages the Hollin sample archive."],
         [r"twice|two times", r"archive"], clarify=[r"quality control"]),
]
WRITER = """---
evidence:
  - facts: { about: this }
heartbeat: [change]
---

# Instructions

Write a short article about this thing from its facts. Cite every sentence.

# Output

## About
"""


def notes() -> list[Record]:
    return [Record(id=c.name, source="notes", revision="1", at="2026-11-20T10:00:00Z", keys={"thing": [c.name]},
                   body="\n\n".join([c.quote, *c.plain])) for c in CASES]


def trial(folder: Path) -> tuple[dict[str, str], float]:
    """Each case's article by its name, and what the try spent."""
    root = folder / "workspace"
    scaffold.init(root, extraction_usd=1, compilation_usd=1, timezone="UTC", environ=os.environ)
    (root / "agents" / "things").mkdir(parents=True)
    (root / "agents" / "things" / "article.md").write_text(WRITER)
    layer = FakeExtraction()
    with Cerebro(root, trusted=True, extraction=layer, connectors=[FakeConnector("notes", notes())]) as workspace:
        workspace.run_once(agents=False)
        for case in CASES:
            layer.by_record[case.name][0].text = case.fact  # its quote stays the note's first paragraph
            workspace.store.create(Identity(f"things/{case.name}", "things", case.title, keys={"thing": [case.name]}))
        workspace.run_once()
        out = {}
        for case in CASES:
            article = workspace.store.article(f"things/{case.name}")
            out[case.name] = body(article) if article is not None else ""
        return out, workspace.ledger.spent(workspace.clock())


def found(patterns: list[str], text: str) -> list[str]:
    return [p for p in patterns if re.search(p, text, re.IGNORECASE)]


def main() -> int:
    parser = argparse.ArgumentParser(description="Run writers on facts whose quotes say more, on real models.")
    parser.add_argument("--tries", type=int, default=3)
    args = parser.parse_args()
    if not (os.environ.get("FIREWORKS_API_KEY") and os.environ.get("TYPESAFE_API_KEY")):
        print("skip: set FIREWORKS_API_KEY and TYPESAFE_API_KEY")
        return 0
    spent, totals = 0.0, {"lifted": 0, "open": 0, "lost": 0, "clarified": 0, "marked": 0, "empty": 0}
    for n in range(args.tries):
        with tempfile.TemporaryDirectory() as folder:
            os.environ["XDG_CONFIG_HOME"] = str(Path(folder) / "config")  # its own, never the person's
            os.environ.setdefault("CEREBRO_SECRETS_STORE", "file")
            articles, usd = trial(Path(folder))
        spent += usd
        print(f"== try {n + 1}: ${usd:.4f}")
        for case in CASES:
            text = articles[case.name]
            prose = re.sub(r"\[\^[^\]]+\]:.*", "", text)  # the footnotes quote the source, which is no claim
            lifted, opened = found(case.lifted, prose), found(case.open, prose)
            lost, clarified = [p for p in case.stated if p not in found(case.stated, prose)], found(case.clarify, prose)
            marked = prose.count("[^unsupported]")
            for name, value in (("lifted", len(lifted)), ("open", len(opened)), ("lost", len(lost)),
                                ("clarified", len(clarified)), ("marked", marked), ("empty", not text.strip())):
                totals[name] += value
            print(f"-- {case.name}: lifted {lifted} open {opened} lost {lost} clarified {clarified} marked {marked}")
            print(re.sub(r"\n+", "\n", prose.strip()) or "(nothing written)")
    possible = {"lifted": sum(len(c.lifted) for c in CASES), "open": sum(len(c.open) for c in CASES),
                "lost": sum(len(c.stated) for c in CASES), "clarified": sum(len(c.clarify) for c in CASES)}
    print("totals over", args.tries, "tries:", ", ".join(
        f"{k} {v}" + (f"/{possible[k] * args.tries}" if k in possible else "") for k, v in totals.items()))
    print(f"spent ${spent:.4f}")
    bad = totals["lifted"] or totals["lost"] or totals["empty"]
    print("PASS" if not bad else "FAIL")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
