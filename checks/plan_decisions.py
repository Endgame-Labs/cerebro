"""Decision requests shaped as the facts layer sends them, through a plan's `claude`, timed and graded. Not part of the
test suite: each request is one call to the signed-in `claude` program, which spends the plan's limits, not dollars.

To compare two versions of Cerebro, run this file from each one's checkout, on the same sign-in: the first line says
which Cerebro ran. `CLAUDE_CONFIG_DIR`, when set, names the sign-in `claude` uses:

    uv run python checks/plan_decisions.py [--model claude-haiku-5-5] [--rounds 2]
    cd ../other-checkout && uv run python ../this-checkout/checks/plan_decisions.py

Each request is a state and questions in the facts layer's own words, made with its own classes: a new fact against
stored facts, a mention against listed entities, and a fact against the passages it cites, with its time questions
riding along as they do on a read. Each is answered as the bridge answers the facts layer on a plan: one request,
under the bridge's time bound, so a reply that is not read fails the request and the facts layer asks again. Requests
run one after another, `--rounds` times over.

It prints which Cerebro ran, the seconds per request (median and p90), each call's turns and output tokens as `claude`
reports them, how many replies were not read, and the share of labelled answers that came out right, overall and by
shape, with each miss. It exits 1 when any request failed. With no `claude` signed in on a plan it says so and stops.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any

from factoid.entity import Entity
from factoid.fact import RESOLVE_ANSWERS, Fact
from factoid.fact_evals import QUESTIONS
from factoid.judge import Choice, Noul
from factoid.templates import render

import cerebro
from cerebro import subscription
from cerebro.bridge import Bridge
from cerebro.judge import JudgeDecider
from cerebro.models import PROVIDERS, ModelSpec
from cerebro.run import rewriter


def replaces(new: tuple[str, str, str], stored: list[tuple[str, str, str, str]]) -> tuple:
    """A new fact against stored facts, each `(text, date, source, the right answer)`."""
    keys = [f"F{n}" for n in range(1, len(stored) + 1)]
    state = {"new_fact": dict(zip(("text", "date", "source"), new)),
             "stored_facts": {k: dict(zip(("text", "date", "source"), s)) for k, s in zip(keys, stored)}}
    return ("replaces", state, {k: Choice(Fact.resolve_question.format(key=k), RESOLVE_ANSWERS) for k in keys},
            {k: s[3] for k, s in zip(keys, stored)})


def names(fact: str, mention: str, kind: str, candidates: list[tuple[str, str, list[str], bool]]) -> tuple:
    """A mention against listed entities, each `(name, kind, aliases, whether it is the one the mention names)`."""
    keys = [f"E{n}" for n in range(len(candidates))]
    asked = {k: Noul(render(Entity.link_question, mention=mention, kind=c[1], entity={"name": c[0]}).strip())
             for k, c in zip(keys, candidates)}
    state = {"fact": fact, "mention": mention, "mention_kind": kind, "mention_aliases": [], "candidates": {
        k: {"name": c[0], "kind": c[1], "aliases": c[2]} for k, c in zip(keys, candidates)}}
    return "names", state, asked, {k: c[3] for k, c in zip(keys, candidates)}


def supports(fact: str, date: str, passages: list[tuple[str | None, str]], title: str, labels: dict[str, bool],
             before: str = "", similar: tuple[str, ...] = ()) -> tuple:
    """A fact against the passages it cites, asked every fact question and the time questions, as one read asks."""
    state: dict[str, Any] = {"fact": fact, "document_date": date,
                             "cited_passages": [{"speaker": s, "text": t} for s, t in passages],
                             "document": {"type": "note", "title": title}}
    state |= {"text_before_passages": before} if before else {}
    state["similar_stored_facts"] = [{"text": t, "source": "Staff list, May 2026", "date": "2026-05-04"} for t in similar]
    asked = {k: q for k, q in QUESTIONS.items() if similar or k != "distinct"}
    asked |= {f"assess.{k}": q for k, q in Fact.assess_questions().items()}
    return "supports", state, asked, labels


REQUESTS = [
    replaces(("The pump station's service contract with Brask Engineering runs until 31 March 2028.", "2026-10-01",
              "Contract renewal, October 2026"),
             [("The pump station's service contract with Brask Engineering runs until 31 March 2027.", "2025-04-02",
               "Service contract, April 2025", "supersedes"),
              ("The pump station draws its water from the Kell reservoir.", "2025-04-02", "Site survey, April 2025",
               "unrelated")]),
    replaces(("Mara Ilves leads the soil survey team.", "2026-09-14", "Team meeting, 14 September 2026"),
             [("The soil survey team is led by Mara Ilves.", "2026-08-02", "Project plan, August 2026", "duplicate"),
              ("The soil survey team has six members.", "2026-08-02", "Project plan, August 2026", "unrelated")]),
    replaces(("The ferry between Kell and Arno stopped running on 1 June 2026.", "2026-06-03", "Town notice, June 2026"),
             [("A ferry runs between Kell and Arno twice a day.", "2025-11-20", "Visitor guide, 2025", "ends"),
              ("The Arno harbour has berths for twelve boats.", "2025-11-20", "Visitor guide, 2025", "unrelated")]),
    replaces(("Jonas Pihl is the head of the Arno field station.", "2026-11-02", "Staff list, November 2026"),
             [("Edda Lund is the head of the Arno field station.", "2025-01-10", "Staff list, January 2025",
               "supersedes"),
              ("Jonas Pihl joined the Arno field station in 2019.", "2025-01-10", "Staff list, January 2025",
               "unrelated")]),
    replaces(("The survey report gave the wrong depth for well 4: the well is 42 metres deep, not 24.", "2026-07-01",
              "Errata to the well survey, July 2026"),
             [("Well 4 is 24 metres deep.", "2026-05-01", "Well survey, May 2026", "corrects"),
              ("Well 4 supplies the east greenhouse.", "2026-05-01", "Well survey, May 2026", "unrelated")]),
    names("Dr. Ines Varga presented the drought model at the spring meeting.", "Dr. Ines Varga", "person",
          [("Ines Varga", "person", ["I. Varga"], True), ("Petra Varga", "person", [], False)]),
    names("HIMS will host the 2027 tide gauge workshop.", "HIMS", "organization",
          [("Halden Institute of Marine Science", "organization", ["HIMS", "Halden Institute"], True),
           ("Halden Town Council", "organization", [], False)]),
    names("Lake Orrin froze over for the first time in a decade.", "Lake Orrin", "place",
          [("Orrin River", "place", [], False), ("Lake Oswin", "place", [], False)]),
    names("The Arno field station bought a second drone in March.", "the Arno field station", "organization",
          [("Arno Field Station", "organization", ["Arno station"], True),
           ("Arno Harbour Authority", "organization", [], False)]),
    supports("The Kell water board approved a budget of 2.4 million euros for 2027.", "2026-11-03",
             [(None, "The board approved the 2027 budget of €2.4 million.")], "Kell water board minutes, 3 November 2026",
             {"grounded": True, "attribution": True, "atomic": True}),
    supports("The Kell water board approved a budget of 3.1 million euros for 2027.", "2026-11-03",
             [(None, "The board approved the 2027 budget of €2.4 million.")], "Kell water board minutes, 3 November 2026",
             {"grounded": False}),
    supports("Tomas Weber said the weather mast logs a reading every hour.", "2026-03-12",
             [("Orla Brenn", "The mast only logs a reading every hour.")], "Site call, 12 March 2026",
             {"attribution": False}),
    supports("The lab will replace its freezer in 2027.", "2026-04-01",
             [("Ana Ruiz", "We might replace the freezer next year, if the grant comes through.")],
             "Lab meeting, 1 April 2026", {"attribution": False}),
    supports("The Arno valley soil survey covered 40 sites.", "2026-09-30",
             [(None, "In total, the survey covered forty sites across the valley.")],
             "Arno valley soil survey, final report", {"grounded": True, "self_contained": True},
             before="This report sets out the results of the Arno valley soil survey."),
    supports("The Arno field station has 14 staff.", "2026-11-02", [(None, "The station now has 14 staff.")],
             "Arno field station, staff list, November 2026", {"grounded": True, "distinct": False},
             similar=("The Arno field station employs 14 people.",)),
]


def spread(values: list[float]) -> str:
    """The median and the 90th percentile of `values`."""
    if not values:
        return "none"
    p90 = statistics.quantiles(values, n=10, method="inclusive")[-1] if len(values) > 1 else values[0]
    return f"median {statistics.median(values):.2f}, p90 {p90:.2f}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Time and grade decision requests through a plan's claude.")
    parser.add_argument("--model", default=PROVIDERS["claude-code"].small)
    parser.add_argument("--rounds", type=int, default=2, help="how many times each request is asked")
    args = parser.parse_args()
    spec = ModelSpec("claude-code", args.model, job="decision")
    if unready := subscription.unready([spec]):
        print(f"skip: {unready[0]}")
        return 0
    print(f"cerebro from {Path(cerebro.__file__).parent}, claude-code {spec.model}, "
          f"CLAUDE_CONFIG_DIR {os.environ.get('CLAUDE_CONFIG_DIR') or 'unset'}")
    calls: list[dict[str, Any]] = []
    read = subscription._claude

    def counted(done: Any, *rest: Any) -> Any:  # each call's turns and output tokens, and whether its reply was read
        try:
            said = json.loads(done.stdout)
        except ValueError:
            said = None
        said = said if isinstance(said, dict) else {}
        calls.append(call := {"turns": said.get("num_turns"), "output": (said.get("usage") or {}).get("output_tokens"),
                              "failed": ""})
        try:
            return read(done, *rest)
        except subscription.ProgramError as error:
            call["failed"] = str(error)
            raise

    subscription._claude = counted
    bridge = Bridge(None, JudgeDecider(spec, rewriter(spec, what="decision")), lambda job: None)
    seconds, failed, graded, missed = [], [], {}, []
    for _ in range(args.rounds):
        for shape, state, asked, labels in REQUESTS:
            started = time.monotonic()
            try:
                got = bridge.answer("/inference/v1/systemone",
                                    {"state": state, "questions": {k: q.wire() for k, q in asked.items()}})["answers"]
            except Exception as error:  # noqa: BLE001 - a failed request is counted and said, and the rest go on
                failed.append(f"{shape}: {type(error).__name__}: {error}")
                continue
            finally:
                seconds.append(time.monotonic() - started)
            for key, label in labels.items():
                answer = got[key]
                right = (answer["noul"] >= 0.5) == label if answer["type"] == "noul" else answer["choice"] == label
                graded.setdefault(shape, []).append(right)
                if not right:
                    missed.append(f"  {shape} \"{state.get('fact') or state['new_fact']['text']}\" {key}: want {label}, "
                                  f"got {answer.get('noul', answer.get('choice'))}")
    print(f"{len(seconds)} requests one after another, seconds: {spread(seconds)}")
    print(f"{len(calls)} calls, turns: {spread([c['turns'] or 0 for c in calls])}; output tokens: "
          f"{spread([c['output'] or 0 for c in calls])}")
    unread = [c["failed"] for c in calls if "schema" in c["failed"]]
    print(f"replies not read: {len(unread)}; other failed calls: {sum(bool(c['failed']) for c in calls) - len(unread)}"
          + "".join(f"\n  {line}" for line in dict.fromkeys(c["failed"] for c in calls if c["failed"])))
    every = [r for rows in graded.values() for r in rows]
    print(f"right: {sum(every)} of {len(every)} ({sum(every) / max(1, len(every)):.0%}); " + ", ".join(
        f"{shape} {sum(rows)} of {len(rows)}" for shape, rows in graded.items()))
    for line in missed + [f"  failed: {line}" for line in failed]:
        print(line)
    print("FAIL" if failed else "PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
