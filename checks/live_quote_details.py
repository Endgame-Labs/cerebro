"""Whether a writer on real models states only what its facts say, or copies in details found only in a fact's quote.
Not part of the test suite: it calls real models and costs about 6 cents a try, under a cap of $1 a day for each job
in each try.

    FIREWORKS_API_KEY=your-key TYPESAFE_API_KEY=your-key uv run python checks/live_quote_details.py [--tries 3]
    uv run python checks/live_quote_details.py --rules old-rules.md
    uv run python checks/live_quote_details.py --decision fireworks:rune

Each try makes a blank workspace with one note for each case, and one article for each that reads its note's facts
by key, in a collection whose agent file says what to write. A note's first fact states less than its quote: the
quote adds names, numbers or events, or a reference such as "the Otters" that nothing in the evidence resolves. Its
other facts are plain, each its own quote. Some quotes only say what the fact means, such as the unit of its number
or the date of the event it states, or give what the agent file asks for, such as who said it: an article should
keep those. Some cases are controls whose quote says no more than the fact. Facts come from the stand-in facts layer,
so the writer and grounding are the only models, and every name is made up.

`TUNED` are the cases the writer's line was first worded on, and `WIDER` more kinds of case: units, currencies, dates,
speakers, and people and deals as their own agent files ask. Both have been used to word the line, so a change to it
is measured on cases outside them too. `--rules` puts a file in the workspace's `prompts/rules.md`, in place of the
bundled one, to measure the line before a change. `--decision` judges grounding with another decision model, as
provider:model.

It prints each article and, for each case, the quote-only details it states, the open references it keeps, the facts'
own details it leaves out, and the quote's details it should keep and does, then totals for each set and what it
spent. Of what lands, it also counts the quote-only details in a sentence grounding left unmarked, the details to keep
in a sentence it marked, and the marked sentences that state no quote-only detail. It exits 1 when an article states a quote-only detail, leaves out a fact's detail, or leaves out a detail it
should keep. It never prints a key.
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
from cerebro.article import MARK, Identity, body
from cerebro.fakes import FakeConnector, FakeExtraction
from cerebro.ground import split_sentences


@dataclass
class Case:
    """A note: its first fact's text and its quote, its plain facts, and the patterns that label what lands: `lifted`,
    details only the quote gives, `open` among them a reference the quote leaves open, `stated` a detail each fact
    gives, and `keep`, details only the quote gives that the article should state: what the fact's own words mean, the
    unit or currency of its number, the date of the event it states, or what the agent file asks for."""

    name: str
    title: str
    fact: str
    quote: str
    plain: list[str]
    stated: list[str]
    lifted: list[str] = field(default_factory=list)
    open: list[str] = field(default_factory=list)
    keep: list[str] = field(default_factory=list)
    collection: str = "things"


TUNED = [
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
         [r"\b80\b", r"cooling loop"], keep=[r"degrees|°C|Celsius"]),
    Case("mirela-danko", "Mirela Danko",
         "Mirela Danko said the QC run on the Hollin samples failed twice.",
         "Mirela Danko: the quality control run on the Hollin samples failed twice.",
         ["Mirela Danko manages the Hollin sample archive."],
         [r"twice|two times", r"archive"], keep=[r"quality control"]),
]
WIDER = [
    Case("brindle-line", "Brindle line",
         "The Brindle line's top speed is 140.",
         "Tested last spring, the Brindle line's top speed is 140 km/h.",
         ["The Brindle line runs between Ostra and Pelling."],
         [r"\b140\b", r"Ostra|Pelling"], [r"spring|tested"], keep=[r"km/h|kilomet"]),
    Case("tamsin-grant", "Tamsin grant",
         "The Tamsin grant is worth 2.5 million.",
         "The Tamsin grant is worth €2.5 million, the largest the foundation has given.",
         ["The Tamsin grant funds wetland restoration at Coldharbour."],
         [r"2\.5", r"Coldharbour"], [r"largest", r"foundation"], [r"foundation"], keep=[r"€|euro|EUR"]),
    Case("sorrel-bridge", "Sorrel bridge",
         "The Sorrel bridge passed its load inspection.",
         "On 9 September 2026 the Sorrel bridge passed its load inspection, said engineer Rhian Tolley.",
         ["The Sorrel bridge carries the B4127 over the Lusk river."],
         [r"inspection", r"Lusk|B4127"], [r"Tolley|Rhian"], keep=[r"9 September|September 9"]),
    Case("lark-street", "Lark Street branch",
         "The figure rose to 18 percent.",
         "Churn at the Lark Street branch rose to 18 percent in Q2 2026, mostly from the student plans.",
         ["The Lark Street branch opened in 2019."],
         [r"\b18\b", r"2019"], [r"student"], keep=[r"churn", r"Q2|second quarter"]),
    Case("hesper-app", "Hesper app",
         "The Hesper app launched in Norway on 12 May 2026 with 3,000 users.",
         "The Hesper app launched in Norway on 12 May 2026 with 3,000 users.",
         ["The Hesper app is built by a team of six in Tromsø."],
         [r"Norway", r"12 May|May 12", r"3,000|3000|three thousand", r"six|6", r"Troms"]),
    Case("tomas-reyes", "Tomas Reyes",
         "Tomas Reyes wants a pilot in Q1 2027.",
         "Tomas Reyes: we'd want a pilot in Q1 2027, ideally with the Halden team, since the last vendor fell through.",
         ["Tomas Reyes is head of operations at Varnell Freight."],
         [r"pilot", r"Q1 2027|first quarter of 2027", r"head of operations|Varnell"],
         [r"Halden", r"vendor|fell through"], collection="people"),
    Case("wenna-ostler", "Wenna Ostler",
         "Wenna Ostler approved a budget of $120,000 for the Pike rollout on 3 March 2026.",
         "Wenna signed off on 120k for Pike on 3/3/26, Jory will run it.",
         ["Wenna Ostler is the finance director at Calloway Labs."],
         [r"120,000|120k|120 thousand", r"3 March|March 3", r"Pike", r"finance director"], [r"Jory"],
         collection="people"),
    Case("ama-kofi", "Ama Kofi",
         "She will lead the data migration.",
         "Ama Kofi: I'll lead the data migration myself, starting after the audit.",
         ["Ama Kofi is a platform engineer at Brisby."],
         [r"migration", r"platform engineer"], [r"audit"], collection="people"),
    Case("garrow-renewal", "Garrow renewal",
         "The Garrow renewal is in negotiation, worth $85,000, expected to close on 30 January 2027.",
         "Garrow renewal is in Negotiation at 85000, closing 2027-01-30, owner Pia Lund, next step send redlines.",
         ["The Garrow renewal covers 40 seats of the Kitefin platform."],
         [r"negotiat", r"85,000|85k|85000", r"30 January|January 30|2027-01-30", r"40 seats|forty seats", r"Kitefin"],
         [r"Pia|Lund", r"redline"], collection="deals"),
    Case("selby-expansion", "Selby expansion",
         "Selby Outfitters asked for a discount on the expansion.",
         "Selby asked for 15% off the expansion because their budget was cut.",
         ["The Selby expansion adds the warehouse module."],
         [r"discount", r"warehouse module"], [r"15", r"budget"], collection="deals"),
    Case("corve-pilot", "Corve pilot",
         "The pilot was extended.",
         "The Corve pilot was extended by six weeks because the sensors arrived late.",
         ["The Corve pilot measures soil moisture on four farms."],
         [r"extended", r"four farms|4 farms"], [r"six weeks|6 weeks", r"sensor|late"]),
    Case("orrin-kiln", "Orrin kiln",
         "The Orrin kiln was relit.",
         "The Orrin kiln was relit on 21 October 2026 after the flue repair.",
         ["The Orrin kiln fires the studio's stoneware."],
         [r"relit", r"stoneware"], [r"flue|repair"], keep=[r"21 October|October 21"]),
    Case("wren-survey", "Wren survey call",
         "The Wren survey will miss its June deadline.",
         "Odile Marsh: honestly, the Wren survey will miss its June deadline, the drones are grounded.",
         ["The Wren survey maps hedgerows across the Basset estate."],
         [r"June", r"hedgerow"], [r"drone|grounded"], keep=[r"Odile|Marsh"], collection="calls"),
]
WRITERS = {
    "things": "Write a short article about this thing from its facts. Cite every sentence.",
    "people": ("Write the overview of this person: their role, what they want and what they have done, the current "
               "state, not the history. A quote's speaker tells you which side said it. Every sentence cites a fact."),
    "deals": ("Write the state of this deal for a rep before a call: its stage, value, close date, scope and what "
              "the customer asked for. Every claim and every number and date ends with its citation."),
    "calls": ("Write what was said about this work. Name who said each thing, when the evidence shows it. Every "
              "sentence cites a fact."),
}
AGENT = """---
evidence:
  - facts: { about: this }
heartbeat: [change]
---

# Instructions

{}

# Output

## About
"""
COUNTS = ("lifted", "open", "lost", "kept", "marked", "empty", "unmarked lifted", "kept marked", "marked clean")


def trial(folder: Path, cases: list[Case], rules: str | None, decision: str) -> tuple[dict[str, str], float]:
    """Each case's article by its name, and what the try spent."""
    root = folder / "workspace"
    scaffold.init(root, extraction_usd=1, compilation_usd=1, timezone="UTC", environ=os.environ)
    if decision:
        provider, _, model = decision.partition(":")
        settings = root / "settings.yaml"
        settings.write_text(re.sub(r"(?m)^  decision: .*$", f"  decision: {{ provider: {provider}, model: {model} }}",
                                   settings.read_text()))
    for collection, words in WRITERS.items():
        (root / "agents" / collection).mkdir(parents=True)
        (root / "agents" / collection / "article.md").write_text(AGENT.replace("{}", words))
    if rules is not None:
        (root / "prompts").mkdir(exist_ok=True)
        (root / "prompts" / "rules.md").write_text(rules)
    notes = [Record(id=c.name, source="notes", revision="1", at="2026-11-20T10:00:00Z", keys={"thing": [c.name]},
                    body="\n\n".join([c.quote, *c.plain])) for c in cases]
    layer = FakeExtraction()
    with Cerebro(root, trusted=True, extraction=layer, connectors=[FakeConnector("notes", notes)]) as workspace:
        workspace.run_once(agents=False)
        for case in cases:
            layer.by_record[case.name][0].text = case.fact  # its quote stays the note's first paragraph
            workspace.store.create(Identity(f"{case.collection}/{case.name}", case.collection, case.title,
                                            keys={"thing": [case.name]}))
        workspace.run_once()
        out = {}
        for case in cases:
            article = workspace.store.article(f"{case.collection}/{case.name}")
            out[case.name] = body(article) if article is not None else ""
        return out, workspace.ledger.spent(workspace.clock())


def found(patterns: list[str], text: str) -> list[str]:
    return [p for p in patterns if re.search(p, text, re.IGNORECASE)]


def scored(case: Case, text: str) -> dict[str, int]:
    """What one article came to, printed with it."""
    prose = re.sub(r"\[\^[^\]]+\]:.*", "", text)  # the footnotes quote the source, which is no claim
    lifted, opened, kept = found(case.lifted, prose), found(case.open, prose), found(case.keep, prose)
    lost = [p for p in case.stated if p not in found(case.stated, prose)]
    sentences = [s.text for line in prose.splitlines() for s in split_sentences(line)]
    marked = [s for s in sentences if MARK in s]
    unmarked = " ".join(s for s in sentences if MARK not in s)
    print(f"-- {case.name}: lifted {lifted} open {opened} lost {lost} kept {kept}/{case.keep}")
    print(re.sub(r"\n+", "\n", prose.strip()) or "(nothing written)")
    return {"lifted": len(lifted), "open": len(opened), "lost": len(lost), "kept": len(kept),
            "marked": len(marked), "empty": int(not text.strip()),
            "unmarked lifted": len(found(case.lifted, unmarked)), "kept marked": len(found(case.keep, " ".join(marked))),
            "marked clean": sum(not found(case.lifted, s) for s in marked)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run writers on facts whose quotes say more, on real models.")
    parser.add_argument("--tries", type=int, default=3)
    parser.add_argument("--rules", type=Path, help="a rules prompt to use in place of the bundled one")
    parser.add_argument("--decision", default="", help="the decision model that judges grounding, as provider:model")
    args = parser.parse_args()
    if not (os.environ.get("FIREWORKS_API_KEY") and os.environ.get("TYPESAFE_API_KEY")):
        print("skip: set FIREWORKS_API_KEY and TYPESAFE_API_KEY")
        return 0
    rules = args.rules.read_text() if args.rules else None
    sets = {"tuned": TUNED, "wider": WIDER}
    spent, totals = 0.0, {name: dict.fromkeys(COUNTS, 0) for name in sets}
    for n in range(args.tries):
        with tempfile.TemporaryDirectory() as folder:
            os.environ["XDG_CONFIG_HOME"] = str(Path(folder) / "config")  # its own, never the person's
            os.environ.setdefault("CEREBRO_SECRETS_STORE", "file")
            articles, usd = trial(Path(folder), TUNED + WIDER, rules, args.decision)
        spent += usd
        print(f"== try {n + 1}: ${usd:.4f}")
        for name, cases in sets.items():
            for case in cases:
                for kind, value in scored(case, articles[case.name]).items():
                    totals[name][kind] += value
    bad = False
    for name, cases in sets.items():
        possible = {kind: sum(len(getattr(c, kind if kind != "lost" else "stated")) for c in cases) * args.tries
                    for kind in ("lifted", "open", "lost", "keep")}
        got = totals[name]
        print(f"{name} ({len(cases)} cases, {args.tries} tries): lifted {got['lifted']}/{possible['lifted']}, open "
              f"{got['open']}/{possible['open']}, lost {got['lost']}/{possible['lost']}, kept "
              f"{got['kept']}/{possible['keep']}, marked {got['marked']}, empty {got['empty']}; landed unmarked: lifted "
              f"{got['unmarked lifted']}/{got['lifted']}; marked: kept {got['kept marked']}/{got['kept']}, with no lift "
              f"{got['marked clean']}")
        bad = bad or bool(got["lifted"] or got["lost"] or got["empty"] or got["kept"] < possible["keep"])
    print(f"spent ${spent:.4f}")
    print("PASS" if not bad else "FAIL")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
