"""Whether a curator on the first run proposes again what it filed that still waits for a caller, on real models. Not
part of the test suite: it calls real models and costs some cents.

    FIREWORKS_API_KEY=your-key TYPESAFE_API_KEY=your-key uv run python checks/live_waiting.py [--trials 5]
    uv run python checks/live_waiting.py --fake
    uv run python checks/live_waiting.py --opening

Each trial makes a blank workspace with one curator, of `projects` in a made-up lab, in the first run's discovery,
with admits it filed on an earlier run waiting. Its facts, on the fake facts layer, are two notes each about eight
projects and one note each about two more. Four of the eight wait. The curator runs once, in each of three cases:
- `rerun`: a discovery stopped part way and run again, so the curator has finished no run and the round pinned none
  of what it filed;
- `round two`: the curator finished the round before, and this round pinned what it filed;
- `site`: as `rerun`, with each note naming its project's site, which the curator's file asks for as a key and the
  waiting admits lack.

It prints each act, then for each case the waiting projects admitted again with nothing added, those admitted again
with a key the waiting admit lacks, as the list's header allows, and the projects that do not wait that were admitted,
of how many, and what it spent. It exits 1 when a waiting project was admitted again with nothing added, or fewer than
four in five of the projects that do not wait were admitted, else 0. It never prints a key. `--fake` runs the same
steps on a scripted curator that admits nothing, and `--opening` prints each case's opening, with no model."""
from __future__ import annotations

import os
import sys
import tempfile
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cerebro import scaffold
from cerebro.app import Cerebro
from cerebro.caller import Caller
from cerebro.connector import Record
from cerebro.curate import proposing
from cerebro.fakes import FakeExtraction, ScriptedRun
from cerebro.held import FIRST_RUN_KEY
from cerebro.records import Proposal, proposals, propose

CURATOR = """---
authority: { admit: false, archive: false, merge: false, split: false }
evidence:
  - query: { from: facts }
heartbeat: [daily]
---

Propose a project when two or more notes speak of it as work under way. A project named in one note only is left out.
Admit each with its name as title and its project code as `code` in its identity{site}. Give each a path in slug form
made from its name, such as projects/tidal-sensors.
"""
# name, code, notes, whether its admit waits
PROJECTS = [("Kelp Forest Survey", "LAB-101", 2, True), ("Glacier Melt Model", "LAB-102", 2, True),
            ("Soil Microbe Atlas", "LAB-103", 2, True), ("Coral Bleach Watch", "LAB-104", 2, True),
            ("Tidal Sensors", "LAB-105", 2, False), ("Moss Carbon Study", "LAB-106", 2, False),
            ("Dune Erosion Map", "LAB-107", 2, False), ("Peat Core Archive", "LAB-108", 2, False),
            ("Lichen Census", "LAB-109", 1, False), ("Reef Sound Library", "LAB-110", 1, False)]
SAID = ["{name} ({code}) is under way: Ana ran the field week and the samples went to the lab on Tuesday.",
        "Weekly sync: {name} ({code}) is on track; the team agreed to share first results with the board next month."]
CASES = ("rerun", "round two", "site")
WAITS = [p for p in PROJECTS if p[3]]
REST = [p for p in PROJECTS if not p[3] and p[2] > 1]


def slug(name: str) -> str:
    return "projects/" + name.lower().replace(" ", "-")


def workspace(root: Path, case: str, run: dict[str, ScriptedRun]) -> Cerebro:
    scaffold.init(root, extraction_usd=1, compilation_usd=1, environ=os.environ)
    (root / "agents" / "projects").mkdir(parents=True, exist_ok=True)
    (root / "agents" / "projects" / "curator.md").write_text(
        CURATOR.replace("{site}", ", and its field site as `site`" if case == "site" else ""))
    extraction = FakeExtraction(names=[p[0] for p in PROJECTS])
    ws = Cerebro(root, extraction=extraction, trusted=True, **run)
    now = datetime.now(UTC)
    for n, (name, code, notes, _) in enumerate(PROJECTS):
        for i in range(notes):
            site = f"Site {code[-3:]}"
            body = SAID[i].format(name=name, code=code) + (f" Field site: {site}." if case == "site" else "")
            extraction.extract(Record(id=f"note-{code}-{i}", source="local", revision="1",
                                      at=(now - timedelta(days=2 + n + 3 * i)).isoformat(timespec="seconds"),
                                      keys={"code": [code], **({"site": [site]} if case == "site" else {})}, body=body))
    if case == "round two":  # its run of the round before finished
        ws.store.append("agent-runs", {"run": "", "agent": "projects/curator", "target": "projects", "status": "done",
                                       "started_at": (now - timedelta(hours=2)).isoformat(timespec="seconds")})
    pinned = [f"p_waits_{code[-3:]}" for _, code, _, _ in WAITS] if case == "round two" else []
    ws.store.set_state(FIRST_RUN_KEY, {"status": "discovering", "pinned": pinned, "todo": ["projects/curator"]})
    for name, code, _, _ in WAITS:
        propose(ws.store, Proposal(f"p_waits_{code[-3:]}", "article.admit", slug(name),
                                   Caller("projects/curator", "agent"), (now - timedelta(hours=1)).isoformat(),
                                   payload={"frontmatter": {"title": name, "identity": {"code": [code]}}},
                                   reason="Two notes speak of it as under way."))
    return ws


def keys(act: Proposal) -> dict[str, list[str]]:
    """The keys an admit gives, each with values: a waiting admit gives its code alone."""
    found = (act.payload.get("frontmatter") or {}).get("identity") or {}
    return {k: vs for k, vs in found.items() if isinstance(vs, list) and vs}


def of(act: Proposal) -> str | None:
    """The project an admit is of, by its code, its name or its path."""
    front = act.payload.get("frontmatter") or {}
    values = {str(v).upper() for vs in keys(act).values() for v in vs}
    title = str(front.get("title") or "").lower()
    return next((name for name, code, _, _ in PROJECTS
                 if code in values or title == name.lower() or act.target == slug(name)), None)


def trial(case: str, n: int, run: dict[str, ScriptedRun], said: Counter[str]) -> float:
    with tempfile.TemporaryDirectory() as folder, workspace(Path(folder) / "ws", case, run) as ws:
        if not proposing(ws.store, "projects/curator"):
            raise SystemExit("setup: the curator is not in proposal mode")
        ws.curate(ws.agent("projects/curator"), wake="change")
        acts = [p for p in proposals(ws.store) if p.by.name == "projects/curator" and not p.id.startswith("p_waits")]
        for act in acts:
            print(f"   {case} {n}: {act.kind} {act.target}: {act.reason[:100]}")
        admitted = {of(act) for act in acts if act.kind == "article.admit"}
        added = {of(act) for act in acts if act.kind == "article.admit" and set(keys(act)) - {"code"}}
        said[f"{case} again"] += sum(1 for p in WAITS if p[0] in admitted - added)
        said[f"{case} added"] += sum(1 for p in WAITS if p[0] in added)
        said[f"{case} new"] += sum(1 for p in REST if p[0] in admitted)
        return ws.ledger.spent(ws.clock())


def main() -> int:
    fake, opening = "--fake" in sys.argv, "--opening" in sys.argv
    if not (fake or opening) and not os.environ.get("FIREWORKS_API_KEY"):
        print("skip: set FIREWORKS_API_KEY")
        return 0
    trials = int(sys.argv[sys.argv.index("--trials") + 1]) if "--trials" in sys.argv else 1 if fake or opening else 5
    home = tempfile.mkdtemp(prefix="live-waiting-")
    os.environ["XDG_CONFIG_HOME"] = str(Path(home) / "config")  # its own, never the person's config folder
    os.environ.setdefault("CEREBRO_SECRETS_STORE", "file")
    run = {"agent_run": ScriptedRun(lambda prompt: (print(prompt) if opening else None) or {})} if fake or opening \
        else {}
    said: Counter[str] = Counter()
    usd = sum(trial(case, n, run, said) for case in CASES for n in range(1, trials + 1))
    failed = []
    for case in CASES:
        again, new = said[f"{case} again"], said[f"{case} new"]
        print(f"{case}: waiting, admitted again {again} of {len(WAITS) * trials}; "
              f"not waiting, admitted {new} of {len(REST) * trials}")
        print(f"{case}: waiting, admitted again with a key added {said[f'{case} added']} of {len(WAITS) * trials}")
        failed += [f"{case}: {again} waiting admitted again"] if again else []
        failed += [f"{case}: {new} of {len(REST) * trials} not waiting admitted"] if not fake and not opening \
            and new < 0.8 * len(REST) * trials else []
    print(f"spent     ${usd:.4f}")
    print("\n".join(["FAIL", *(f"- {line}" for line in failed)]) if failed else "PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
