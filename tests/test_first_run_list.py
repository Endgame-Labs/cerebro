"""How the first run's list caps a round and names what it left out.
Neutral collections only: `things` and `parts`. Fakes only."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from test_first_run import Script, carried, every_curator_weighs, review_rest  # noqa: F401  (a fixture)
from test_first_run_structure import RECORDS, by_record, lay_out_workspace, open_it

from cerebro.first_run import Choices, LocalApproval, run


def listed(workspace: Any, collection: str) -> Any:
    return next((one for one in LocalApproval(workspace).pile().lists if one.collection == collection), None)


def test_the_admit_a_declined_list_names_runs_as_printed(tmp_path: Path, monkeypatch: Any) -> None:
    from click.testing import CliRunner

    from cerebro import cli
    from cerebro.caller import Caller
    from cerebro.cli import main
    from cerebro.records import proposals

    root = lay_out_workspace(tmp_path)
    script = Script({"things/curator": [by_record("T1")], "parts/curator": []})
    with open_it(root, script) as workspace:
        run(workspace, choose=None, say=lambda line: None)
        workspace.call(Caller("you", "person"), "decide",
                   {"reject": [{"id": p.id, "reason": "no"} for p in proposals(workspace.store, "waiting")]})
    monkeypatch.setattr(cli, "open_workspace", lambda root: open_it(root, script))
    done = CliRunner().invoke(main, ["serve", "--once", "--workspace", str(root)])
    told = next(line for line in done.output.splitlines() if line.startswith("next")).split(None, 1)[1]
    program, *args = told.replace("<name>", "Elm Yard").split(" ", 2)
    assert program == "cerebro"
    followed = CliRunner().invoke(main, [*args[:1], args[1] if len(args) > 1 else "", "--workspace", str(root)]
                                  if len(args) > 1 else [*args, "--workspace", str(root)])
    assert followed.exit_code == 0, followed.output
    with open_it(root, script) as workspace:
        assert "things/elm-yard" in carried(workspace)


# -- only an admit a curator proposed approves the list

def test_a_hand_admit_made_while_the_list_waits_does_not_approve_it(tmp_path: Path) -> None:
    from cerebro.caller import Caller
    from cerebro.first_run import KEY
    from cerebro.records import proposals

    you = Caller("you", "person")
    script = Script({"things/curator": [by_record("T1")], "parts/curator": []})
    with open_it(lay_out_workspace(tmp_path), script) as workspace:
        run(workspace, choose=None, say=lambda line: None)  # off a terminal: the list waits
        workspace.call(you, "tell", {"text": "Add Elm Yard.", "target": "things/elm-yard", "as": "proposal",
                                 "kind": "admit"})
        assert [p.status for p in proposals(workspace.store) if p.target == "things/elm-yard"] == ["accepted"]
        curators = [p for p in proposals(workspace.store, "waiting") if p.by.kind == "agent"]
        workspace.call(you, "decide", {"reject": [{"id": p.id, "reason": "not these"} for p in curators]})
        out = run(workspace, choose=None, say=lambda line: None)
        assert (workspace.store.state(KEY) or {}).get("status") == "declined" and out is not None and out.result is None


# -- a round's cap and its stops

def _four(root: Path, settings: str) -> Path:
    from test_first_run_rules import EIGHT, MEMBERS

    for name in EIGHT[:4]:
        (root / "agents" / name).mkdir(parents=True)
        (root / "agents" / name / "curator.md").write_text(MEMBERS)
    (root / "settings.yaml").write_text(settings)
    return root


@pytest.mark.usefixtures("every_curator_weighs")  # no source holds a record
def test_an_interrupt_adds_every_asked_curators_spend_to_the_first_runs_cap(tmp_path: Path) -> None:
    import time

    import pytest
    from test_first_run_rules import Turns

    from cerebro import Cerebro
    from cerebro.budget import spent_by_runs
    from cerebro.fakes import FakeConnector, FakeExtraction
    from cerebro.first_run import KEY, _spent, discover

    root = _four(tmp_path, "budget:\n  first_run_usd: 100\ncompile:\n  concurrency: 4\n")
    started: list[str] = []

    def say(line: str) -> None:
        if line.startswith("stage     discover: reviewing sources for "):
            started.append(line)
            if len(started) == 4:  # a person's Ctrl-C while the four run side by side, a few turns in
                time.sleep(0.03)
                raise KeyboardInterrupt

    with Cerebro(root, agent_run=Turns(10, 100_000, 0.01), extraction=FakeExtraction(),
                 connectors=[FakeConnector("src", [])]) as workspace:
        with pytest.raises(KeyboardInterrupt):
            discover(workspace, say=say)
        session = workspace.store.state(KEY)
        in_ledger = spent_by_runs(workspace.store, [row.data["run"] for row in workspace.store.rows("agent-runs")])
        assert in_ledger > 0 and _spent(workspace, session) == pytest.approx(in_ledger)


@pytest.mark.usefixtures("every_curator_weighs")  # no source holds a record
def test_the_cap_in_a_later_round_names_the_cut_curators_and_keeps_them_to_ask(tmp_path: Path) -> None:
    from test_first_run_rules import Turns

    from cerebro import Cerebro
    from cerebro.fakes import FakeConnector, FakeExtraction
    from cerebro.first_run import KEY, _begin, _save, discover
    from cerebro.models import TokenCount, cost

    root = _four(tmp_path, "{}\n")
    with Cerebro(root, extraction=FakeExtraction(), connectors=[FakeConnector("src", [])]) as probe:
        spec = probe.model_of(probe.agents[0])
    usd = cost(spec.provider, spec.model, TokenCount(input_tokens=100_000))
    (root / "settings.yaml").write_text(f"budget:\n  first_run_usd: {3 * usd}\ncompile:\n  concurrency: 4\n")
    said: list[str] = []
    with Cerebro(root, agent_run=Turns(10, 100_000, usd), extraction=FakeExtraction(),
                 connectors=[FakeConnector("src", [])]) as workspace:
        session = _begin(workspace)
        session.update(read=True, rounds=1)  # round 1 is behind it: a later round, as after a proposal woke them
        _save(workspace, session)
        pile = discover(workspace, say=said.append, ask_more=lambda spent, more: False)
        session = workspace.store.state(KEY)
        cut = sorted({r.data["agent"] for r in workspace.store.rows("agent-runs") if r.data["status"] == "cut"})
        assert cut  # the cap cut curators under way
        assert sorted(session.get("unfinished") or []) == cut  # cut at the cap: asked again first
        assert all(((session.get("lists") or {}).get(id) or {}).get("state") == "budget" for id in cut)
        assert pile is not None and pile.stopped and all(f"stopped   {id}:" in "\n".join(said) for id in cut)


@pytest.mark.usefixtures("every_curator_weighs")  # no source holds a record
def test_room_other_curators_hold_under_the_days_cap_does_not_stop_the_round(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from test_first_run_rules import Turns

    from cerebro import Cerebro
    from cerebro.budget import LOG
    from cerebro.fakes import FakeConnector, FakeExtraction
    from cerebro.first_run import discover

    now = datetime(2026, 11, 19, 12, tzinfo=UTC)
    root = _four(tmp_path, "budget:\n  compilation_daily_usd: 1\n  first_run_usd: 10\ncompile:\n  concurrency: 4\n")
    with Cerebro(root, agent_run=Turns(3, 0, 0.0), extraction=FakeExtraction(), clock=lambda: now,
                 connectors=[FakeConnector("src", [])]) as workspace:
        workspace.store.append(LOG, {"at": "2026-11-19T08:00:00Z", "day": "2026-11-19", "layer": "compilation",
                                 "usd": 0.999, "provider": "x", "model": "y", "run": ""})  # earlier today's work
        discover(workspace, say=lambda line: None)  # a signal, a refusal or a paused meter stops the round, no more
        assert workspace.ledger.spent(now, "compilation") < 1


# -- an address goes from a bracket, and the curator's other words in it stay

def test_an_address_goes_from_a_bracket_and_the_brackets_other_words_stay() -> None:
    from cerebro.first_run import without_domains

    assert without_domains("Left out 3: 2 cold pitches (one from plovarix.example, both unanswered), 1 invoice") == \
        "Left out 3: 2 cold pitches (one from, both unanswered), 1 invoice"
    assert without_domains("Left out 2: 2 vendors (billing@ledgerline.example sent 14 invoices since March)") == \
        "Left out 2: 2 vendors ( sent 14 invoices since March)"
    assert without_domains("Left out 1: a newsletter (news.example)") == "Left out 1: a newsletter"


def test_an_article_whose_evidence_empties_out_keeps_its_text_and_says_it_ran_and_wrote_nothing(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from test_compile import AGENT, setup

    from cerebro.compile import KEPT, compile_article
    from cerebro.fakes import ScriptedRun
    from cerebro.runner import _compiled_line, _compiled_step

    store, items, _, common = setup(tmp_path)
    first = compile_article(AGENT, agent_run=ScriptedRun(lambda p: {"Summary": "s [^r0]", "Next": "n [^r0]"}), **common)
    text = [part.text for part in first.article.compilations]
    items.clear()
    again = compile_article(AGENT, agent_run=ScriptedRun(lambda p: ""), **common)
    assert again.article is None and again.run.status == "wrote nothing" and KEPT in again.notes  # it ran
    kept = store.article(first.article.identity.id)
    assert [part.text for part in kept.compilations] == text  # its text stands
    workspace = SimpleNamespace(settings=SimpleNamespace(), ledger=None)
    assert "wrote nothing" in _compiled_line(workspace, AGENT.id, again) and "wrote articles" not in _compiled_line(
        workspace, AGENT.id, again)
    assert _compiled_step(AGENT, again)["mark"] == "ran"


# -- after a list declined whole, and a fresh first run whose curators propose nothing, each
#    curator's later admits wait for a person, whatever its authority

def test_a_declined_list_then_nothing_to_propose_leaves_each_curator_proposing(tmp_path: Path) -> None:
    from cerebro.curate import proposing
    from cerebro.first_run import KEY

    root = lay_out_workspace(tmp_path)
    for name in ("things", "parts"):  # the authority to admit on its own, which proposal mode outranks
        path = root / "agents" / name / "curator.md"
        path.write_text(path.read_text().replace("---\n", "---\nauthority: { admit: true }\n", 1))
    from datetime import timedelta
    from itertools import count

    from test_first_run_structure import NOW

    from cerebro import Cerebro
    from cerebro.fakes import FakeConnector, FakeExtraction

    script = Script({"things/curator": [by_record("T1")], "parts/curator": []})
    ticks = count()
    with Cerebro(root, agent_run=script, extraction=FakeExtraction(),
                 clock=lambda: NOW + timedelta(seconds=next(ticks)),  # time moves, as it does between two runs
                 connectors=[FakeConnector("src", list(RECORDS))]) as workspace:
        run(workspace, choose=review_rest(workspace), say=lambda line: None)  # declined whole
        assert workspace.store.state(KEY)["status"] == "declined"
        script.calls = {"things/curator": [], "parts/curator": []}
        out = run(workspace, choose=Choices.starter, say=lambda line: None)  # afresh: nothing
        assert out is not None and any(line.startswith("Nothing to propose") for line in out.lines)
        assert workspace.store.state(KEY)["status"] == "done"
        assert proposing(workspace.store, "things/curator") and proposing(workspace.store, "parts/curator")
