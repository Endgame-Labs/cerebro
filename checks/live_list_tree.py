"""The labelled set of 300 made-up proposals for a research lab, arranged by the built call on real models: projects,
people, papers and datasets, ten pairs that are one thing under two names, ten near namesakes that are not, and the
people, papers and datasets that belong under a project. Then a design studio's short list, arranged by a second
call: its own website and design system beside client projects, and a colleague beside client people, each marked
of the workspace's own side by its keys as the list's screen marks it. Not part of the test suite: it calls a real
model and costs some cents.

    FIREWORKS_API_KEY=your-key TYPESAFE_API_KEY=your-key uv run python checks/live_list_tree.py

It prints how long the first call took and what both cost, how many of the ten same-thing pairs it put together, how
many of the ten near namesakes it kept apart, and how many children sit under the right project; then, of the
studio's list, how many of the items to tick it ticked, whether it left the colleague unticked, and each item it left
unticked with its reason. Then PASS, or FAIL with every reason: a reply or a group the checks refused, a same-thing
pair apart, near namesakes together, a studio item ticked or left unticked against its label, or an item left
unticked with no reason. It never prints a key.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

from cerebro import scaffold
from cerebro.app import Cerebro
from cerebro.connector import NOBODY, Ours
from cerebro.held import own_side
from cerebro.tree import Row, arrange, tree

CASES = Path(__file__).resolve().parent / "tree_cases.json"


def rows(found: list[dict], ours: Ours = NOBODY) -> list[Row]:
    return [Row(r["id"], r["by"], r["target"].partition("/")[0], r["payload"]["name"], r["reason"],
                keys=r["payload"].get("keys") or {}, path=r["target"],
                linked=(r["payload"].get("fields") or {}).get("linked") or [],
                own=own_side(r["payload"].get("keys") or {}, ours))
            for r in found]


def main() -> int:
    if not os.environ.get("FIREWORKS_API_KEY"):
        print("skip: set FIREWORKS_API_KEY")
        return 0
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    truth, studio = cases["truth"], cases["own"]
    with tempfile.TemporaryDirectory() as folder:
        os.environ["XDG_CONFIG_HOME"] = str(Path(folder) / "config")
        os.environ.setdefault("CEREBRO_SECRETS_STORE", "file")
        root = Path(folder) / "workspace"
        scaffold.init(root, template="gtm", extraction_usd=3, compilation_usd=3, domains=["lab.example"], environ=os.environ)
        with Cerebro(root, trusted=True) as workspace:
            began = time.monotonic()
            groups, note = arrange(workspace, rows(cases["rows"]))
            seconds = time.monotonic() - began
            mixed, mixed_note = arrange(workspace, rows(studio["rows"], Ours(domains=(studio["domain"],))))
            usd = workspace.ledger.spent(workspace.clock())
    tops = tree(groups, {}, {})
    group_of = {row.id: n for n, g in enumerate(groups) for row in g.rows}
    top_of = {row.id: top for top in tops for g in (top, *top.under) for row in g.rows}
    ids_of: dict[str, list[str]] = {}
    for id, thing in truth["thing"].items():
        ids_of.setdefault(thing, []).append(id)
    name_thing = {r["payload"]["name"]: truth["thing"][r["id"]] for r in cases["rows"]}
    same = sum(len({group_of[i] for i in ids_of[t]}) == 1 for t, *_ in truth["same"])
    near = sum(group_of[ids_of[t][0]] != group_of[ids_of[name_thing[other]][0]] for t, _, other in truth["near"])
    lead_thing = {id: truth["thing"][top.lead.id] for id, top in top_of.items() if top.lead is not None}
    placed = sum(lead_thing.get(id) == project for id, project in truth["project"].items())
    print(f"arranged  {len(groups)} groups of {len(cases['rows'])} proposals in {seconds:.0f}s for ${usd:.4f}")
    print(f"same      {same} of {len(truth['same'])} same-thing pairs together")
    print(f"near      {near} of {len(truth['near'])} near namesakes kept apart")
    print(f"placed    {placed} of {len(truth['project'])} under the right project")
    print(f"ticked    {sum(g.tick for g in groups)}; top {[t.name for t in tops[:5]]}")
    ticked = {row.id for g in mixed if g.tick for row in g.rows}
    wrong = [r["payload"]["name"] for r in studio["rows"] if (r["id"] in ticked) != studio["tick"][r["id"]]]
    print(f"studio    {len(studio['rows']) - len(wrong)} of {len(studio['rows'])} ticked or left as labelled")
    for g in mixed:
        if not g.tick:
            print(f"unticked  {g.name}: {g.why or '(no reason)'}")
    reasons = [line for line in (note, mixed_note) if line]
    if wrong:
        reasons.append(f"studio items ticked or left against their label: {', '.join(wrong)}")
    if silent := [g.name for g in mixed if not g.tick and not g.why]:
        reasons.append(f"left unticked with no reason: {', '.join(silent)}")
    if same < len(truth["same"]):
        reasons.append(f"{len(truth['same']) - same} same-thing pairs were left apart")
    if near < len(truth["near"]):
        reasons.append(f"{len(truth['near']) - near} near namesakes were put together")
    print("\n".join(["FAIL", *(f"- {r}" for r in reasons)]) if reasons else "PASS")
    return 1 if reasons else 0


if __name__ == "__main__":
    sys.exit(main())
