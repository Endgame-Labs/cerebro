"""The first run's rules. Neutral names only: the collections `things`, `parts` and `members`.
Fakes only."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import Mute
from test_first_run import Script, carried, every_curator_weighs, review_rest, settled  # noqa: F401  (a fixture)
from test_first_run_structure import by_record, lay_out_workspace, loose_and_its_holder, open_it

from cerebro.first_run import KEY, Choices, run
from cerebro.run import LEFT_OUT, Entry

MEMBERS = "---\nevidence:\n  - facts: { about: members/* }\nheartbeat: [daily]\n---\n\nKeep the members.\n"


def left_out(*counted: tuple[str, int]) -> Entry:
    """A curator's run ending on left_out, with each reason and its count."""
    return Entry("call", tool=LEFT_OUT, args={"reasons": [{"reason": why, "count": n} for why, n in counted]})


# -- a curator with nothing to weigh, and no source that answers questions, is left out with no model call


def test_a_curator_that_fetches_nothing_and_has_nothing_to_weigh_is_not_asked_and_is_off_the_screen(
        tmp_path: Path) -> None:
    from cerebro.first_run import LocalApproval, lines

    root = lay_out_workspace(tmp_path)
    (root / "agents" / "members").mkdir()
    (root / "agents" / "members" / "curator.md").write_text(MEMBERS)  # no fact is about a member
    said: list[str] = []
    script = Script({"things/curator": [], "parts/curator": []})
    with open_it(root, script, source=Mute) as workspace:
        run(workspace, choose=None, say=said.append)
        assert workspace.store.state(KEY)["lists"]["members/curator"]["state"] == "empty"
        shown = lines(LocalApproval(workspace).pile())
        run(workspace, choose=Choices.starter, say=said.append)
    assert "members/curator" not in script.ran  # neither at discovery nor after the build
    assert not any("members" in line for line in [*said, *shown])  # never shown as reviewing, nor on the list


def test_a_declined_row_is_nothing_to_weigh(tmp_path: Path) -> None:
    import uuid

    from cerebro.caller import Caller
    from cerebro.records import Proposal, propose

    no_held = "---\nevidence:\n  - query: { from: facts }\nheartbeat: [daily]\n---\n\nKeep the members.\n"
    root = lay_out_workspace(tmp_path)
    (root / "agents" / "members").mkdir()
    (root / "agents" / "members" / "curator.md").write_text(no_held)
    script = Script({"things/curator": [], "parts/curator": []})
    with open_it(root, script, source=Mute) as workspace:
        declined = Proposal(id=f"p_{uuid.uuid4().hex[:12]}", kind="article.admit", target="members/kim-vale",
                            by=Caller("members/curator", "agent"), at="2026-11-01T09:00:00Z",
                            payload={"name": "Kim Vale", "collection": "members"}, reason="Named.",
                            status="rejected", decided_by=Caller("you", "person"), decided_at="2026-11-01T10:00:00Z")
        propose(workspace.store, declined)
        assert workspace.weighs_nothing(workspace.agent("members/curator"))  # what a person declined is no candidate


def test_a_curator_is_asked_with_nothing_held_when_a_source_answers_questions(tmp_path: Path) -> None:
    from typing import ClassVar

    from test_first_run_structure import NOW, RECORDS, Source

    from cerebro import Cerebro
    from cerebro.fakes import FakeExtraction

    class Asked(Source):
        questions: ClassVar[dict[str, str]] = {"members": "every member; params: none"}

    root = lay_out_workspace(tmp_path)
    (root / "agents" / "members").mkdir()
    (root / "agents" / "members" / "curator.md").write_text(MEMBERS)
    script = Script({"things/curator": [by_record("T1")], "parts/curator": []})
    with Cerebro(root, agent_run=script, extraction=FakeExtraction(), clock=lambda: NOW,
                 connectors=[Asked("src", list(RECORDS))]) as workspace:
        run(workspace, choose=Choices.starter, say=lambda line: None)
    assert "members/curator" in script.ran


def test_a_long_listing_at_discovery_off_a_terminal_says_how_far_it_is_once_a_minute_and_no_other_line_of_the_pass(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from test_first_run_structure import NOW, RECORDS, Source
    from test_runner import Hands

    from cerebro import Cerebro, runner
    from cerebro.fakes import FakeExtraction

    hands = Hands(NOW)

    class Slow(Source):
        def list(self, since: str | None = None):  # type: ignore[no-untyped-def]
            hands.move(seconds=30)
            return super().list(since)

    extract_all = runner._extract_all

    def failing(workspace, sources, result, compiles):  # type: ignore[no-untyped-def]
        result.tell("failed    sources/src/T1: unread")  # a pass's line that discovery says itself, masked
        return extract_all(workspace, sources, result, compiles)
    monkeypatch.setattr(runner, "_extract_all", failing)
    said: list[str] = []
    script = Script({"things/curator": [], "parts/curator": []})
    with Cerebro(lay_out_workspace(tmp_path), agent_run=script, extraction=FakeExtraction(), clock=hands,
                 connectors=[Slow("src", list(RECORDS), page_size=1)]) as workspace:
        script.store = workspace.store
        run(workspace, choose=None, say=said.append)
    assert said[0].startswith("stage     discover: listing the sources")
    # one line a minute, and the pass's failed line, which discovery says itself, is not said between
    assert said[1:3] == ["list      sources/src: 2 records listed so far", "listed    src: 4 records"]


# -- a declined list starts fresh on the next run


def test_a_list_declined_whole_builds_nothing_and_the_next_run_asks_the_curators_again(tmp_path: Path) -> None:
    from cerebro.first_run import in_first_run

    root = lay_out_workspace(tmp_path)
    script = Script({"things/curator": [by_record("T1")], "parts/curator": []})
    with open_it(root, script) as workspace:
        first = run(workspace, choose=review_rest(workspace), say=lambda line: None)
        assert first is not None and first.result is None  # nothing is built
        # the hand admit names a collection the list's rows were in, from the curators that proposed them, not the
        # first curator of all by id
        assert 'Nothing approved: the wiki starts empty; add with cerebro admit things/<slug> --title "<name>".' in first.lines
        assert first.next == 'cerebro admit things/<slug> --title "<name>"'
        assert in_first_run(workspace) and workspace.store.article("things/alder-works") is None
        asked = script.ran.count("things/curator")
        script.calls["things/curator"] = [by_record("T2")]
        again = run(workspace, choose=Choices.starter, say=lambda line: None)
        assert again is not None and script.ran.count("things/curator") > asked  # its curators are asked again
        assert [row.name for row in again.pile.rows()] == ["Birch Hall"]
        assert not in_first_run(workspace)


def test_a_first_run_that_proposes_nothing_says_what_comes_next_unlabelled_and_each_curators_line_once(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from dataclasses import replace

    from test_first_run_structure import RECORDS, thing

    from cerebro import cli

    class Says(Script):  # each curator's run ends counting what it left out
        def run(self, agent, evidence, tools, budget):  # type: ignore[no-untyped-def]
            done = super().run(agent, evidence, tools, budget)
            return replace(done, transcript=[*done.transcript, left_out((f"{agent.target} named once", 1))])

    root = lay_out_workspace(tmp_path)
    script = Says({"things/curator": [], "parts/curator": []})
    older = replace(thing("N1", "Old Note", "t-old"), at="2026-10-01T09:00:00Z")  # bound to no collection
    said: list[str] = []
    with open_it(root, script, [*RECORDS, older]) as workspace:
        out = run(workspace, choose=Choices.starter, say=said.append)
        cli._print_first_run(out, workspace)
    printed = [*said, *capsys.readouterr().out.splitlines()]  # as --plain says it
    assert ("Nothing to propose yet. The next pass reads your sources, and your curators propose from them: run "
            "cerebro serve, then cerebro review.") in printed  # no warning: it says what comes next
    assert printed.count("[-] Set aside 2 potential articles, run cerebro status for more.") == 1
    assert not any(line.startswith(("Built", "Nothing approved")) for line in printed)  # nothing was built
    assert out is not None and not any("older record" in line for line in out.result.notices)  # no article to rewrite


# -- the curators of a round are asked side by side


def test_the_curators_of_a_round_are_asked_side_by_side_and_land_in_the_order_of_their_ids(tmp_path: Path) -> None:
    import threading

    both = threading.Barrier(2, timeout=5)  # passes only when the two runs are under way at the same time

    class Together(Script):
        def run(self, agent, evidence, tools, budget):  # type: ignore[no-untyped-def]
            if len(self.ran) < 2:
                self.ran.append("waiting")
                both.wait()
                self.ran.remove("waiting")
            return super().run(agent, evidence, tools, budget)

    said: list[str] = []
    script = Together({"things/curator": [by_record("T1")], "parts/curator": [by_record("P5")]})
    with open_it(lay_out_workspace(tmp_path), script, loose_and_its_holder()) as workspace:
        run(workspace, choose=None, say=said.append)
        lists = workspace.store.state(KEY)["lists"]
    assert {lists[id]["state"] for id in ("things/curator", "parts/curator")} == {"proposed"}
    assert [line.split()[1] for line in said if line.startswith("[ok] ")][:2] == ["parts/curator", "things/curator"]


# -- under the selection count, what each curator left out, counted by reason in its words, with every domain and
#    address taken out


def test_a_left_out_line_names_no_domain_and_is_otherwise_the_curators_own() -> None:
    from cerebro.first_run import without_domains

    for given, want in [  # a left-out line names no domain
        ("Left out 14: 9 single inbound messages, 3 vendors, 2 machine-sent invites",
         "Left out 14: 9 single inbound messages, 3 vendors, 2 machine-sent invites"),
        ("Left out 3: 2 cold pitches (plovarix.example, oneway.example), 1 invoice (billing@ledgerline.example).",
         "Left out 3: 2 cold pitches, 1 invoice."),
        ("Left out 1: a calendar machine at mail.provider.example [1 invite]", "Left out 1: a calendar machine at [1 invite]"),
        ("Left out 4: e.g. 4 newsletters", "Left out 4: e.g. 4 newsletters"),
        ("Left out 1: a draft kept in notes/acme/brief.md", "Left out 1: a draft kept in notes/acme/brief.md"),
        ("Left out 1: a page at https://mail.provider.example/x", "Left out 1: a page at"),
        ("Left out 2: globex.example/initech.example share a domain", "Left out 2: share a domain"),
        ("Left out 1: the owner is jane/jane.doe@globex.example", "Left out 1: the owner is jane/"),
        ("Left out 1 (acme.example/globex.example)", "Left out 1"),
        ("Left out 1: see https://globex.example/about", "Left out 1: see"),
        ("Left out 1: notes/acme/brief.md", "Left out 1: notes/acme/brief.md"),
        ("Left out 1: a rule in agents/things/curator.md, 2 in sources/globex.example",
         "Left out 1: a rule in agents/things/curator.md, 2 in sources/"),
        ("Left out 1: x/globex.example.json", "Left out 1: x/"),
        ("Left out 1: data/acme.example.yaml", "Left out 1: data/"),
        ("Left out 1: agents/acme.example/curator.md", "Left out 1: agents/curator.md"),
        ("Left out 1: notes/a.md/b.md", "Left out 1: notes/b.md"),
        ("Left out 1 / 2 of them, one at oneway.example", "Left out 1 / 2 of them, one at"),
    ]:
        assert without_domains(given) == want, given


def test_what_each_curator_set_aside_is_kept_by_collection_and_reason_with_no_address(tmp_path: Path) -> None:
    from cerebro.first_run import set_aside

    class Says(Script):
        def run(self, agent, evidence, tools, budget):  # type: ignore[no-untyped-def]
            done = super().run(agent, evidence, tools, budget)
            if agent.id == "things/curator":
                done.transcript.append(left_out(("cold pitch (oneway.example)", 1),
                                                ("machine-sent\tinvite (noreply@initech.example).", 1)))
            return done

    script = Says({"things/curator": [by_record("T1"), by_record("T2")], "parts/curator": []})
    with open_it(lay_out_workspace(tmp_path), script) as workspace:
        run(workspace, choose=None, say=lambda line: None)
        assert set_aside(workspace) == {"things": [(1, "cold pitch"), (1, "machine-sent invite")]}


def test_status_shows_what_the_curators_set_aside_counts_aligned_reasons_wrapped_under_themselves_and_clean(
        capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    import os

    from cerebro import cli

    monkeypatch.setattr(cli, "_terminal_out", lambda: True)  # wrapped to the terminal's width, here 61 columns
    monkeypatch.setattr("shutil.get_terminal_size", lambda *a, **k: os.terminal_size((61, 24)))
    long = "recent calls with companies it does not track, which the mandate's lines never reach"
    cli._print_set_aside({"calls": [(22, "older calls of accounts with an open deal"), (4, long)],
                        "notes": [(1, "a\x1b[2J forged\x07 line")]})
    assert capsys.readouterr().out.splitlines() == [
        "[-] Set aside 27 potential articles", "    calls: 26", "      22  older calls of accounts with an open deal",
        "       4  recent calls with companies it does not track,", "          which the mandate's lines never reach",
        "    notes: 1", "      1  a\\x1b[2J forged\\x07 line"]  # a terminal's escape shown as text, never sent


# -- a curator that proposed nothing proposes at its own heartbeat


READS_A_FILE = "---\nevidence:\n  - files: [members.md]\nheartbeat: [daily]\n---\n\nKeep the members.\n"


@pytest.mark.usefixtures("every_curator_weighs")
def test_a_curator_that_proposed_nothing_waits_for_its_own_heartbeat_and_proposes_there(tmp_path: Path) -> None:
    from datetime import timedelta

    from test_first_run_structure import NOW, RECORDS

    from cerebro import Cerebro
    from cerebro.fakes import FakeConnector, FakeExtraction
    from cerebro.records import proposals

    root = lay_out_workspace(tmp_path)
    (root / "agents" / "members").mkdir()
    (root / "agents" / "members" / "curator.md").write_text(READS_A_FILE)
    (root / "members.md").write_text("Kim Vale joined.\n")  # something it reads, and passes over
    said: list[str] = []
    script = Script({"things/curator": [by_record("T1")], "parts/curator": [],
                     "members/curator": []})
    now = [NOW]
    with Cerebro(root, agent_run=script, extraction=FakeExtraction(), clock=lambda: now[0],
                 connectors=[FakeConnector("src", list(RECORDS))]) as workspace:
        run(workspace, choose=Choices.starter, say=said.append)
        assert script.ran.count("members/curator") == 1  # not asked again in the pass that built
        assert not any("agents/members/curator.md" in line for line in said if line.startswith("stage     late"))
        script.calls["members/curator"] = [("admit", {"article": "members/kim-vale",
                                                      "frontmatter": {"title": "Kim Vale"},
                                                      "reason": "Placed now. (met)"})]
        now[0] = NOW + timedelta(days=1, hours=1)
        workspace.run_once()
        assert script.ran.count("members/curator") == 2  # at its own next heartbeat
        [waits] = [p for p in proposals(workspace.store, "waiting") if p.by.name == "members/curator"]
        assert waits.target == "members/kim-vale"  # still in proposal mode: it waits for a person


# -- deciding every row is one write, so a stop leaves nothing decided


def test_a_stop_while_a_list_is_decided_leaves_nothing_decided(tmp_path: Path) -> None:
    import pytest

    from cerebro.first_run import LocalApproval
    from cerebro.records import proposals

    script = Script({"things/curator": [by_record("T1")], "parts/curator": []})
    with open_it(lay_out_workspace(tmp_path), script) as workspace:
        run(workspace, choose=None, say=lambda line: None)
        before = sorted((p.id, p.status) for p in proposals(workspace.store))
        pile = LocalApproval(workspace).pile()
        decide = workspace.decide

        def stops(*args, **kwargs):  # type: ignore[no-untyped-def]
            raise RuntimeError("the process stopped")

        workspace.decide = stops  # type: ignore[method-assign]
        with pytest.raises(RuntimeError):
            LocalApproval(workspace).apply(settled(pile, {row.id for row in pile.rows()}))
        workspace.decide = decide  # type: ignore[method-assign]
        assert sorted((p.id, p.status) for p in proposals(workspace.store)) == before


# -- a list declined whole starts afresh however it was declined: its session
#    is cleared whenever nothing waits and nothing of the session was approved


def _session(workspace):  # type: ignore[no-untyped-def]
    return workspace.store.state(KEY) or {}


def test_a_list_declined_with_decide_between_runs_starts_afresh_builds_nothing_and_a_pass_runs_meanwhile(
        tmp_path: Path) -> None:
    from cerebro.caller import Caller
    from cerebro.records import proposals

    script = Script({"things/curator": [by_record("T1")], "parts/curator": []})
    with open_it(lay_out_workspace(tmp_path), script) as workspace:
        run(workspace, choose=None, say=lambda line: None)
        waiting = [{"id": p.id, "reason": "not these"} for p in proposals(workspace.store, "waiting")]
        workspace.call(Caller("you", "person"), "decide", {"reject": waiting})
        out = run(workspace, choose=None, say=lambda line: None)
        assert out is not None and out.result is None and workspace.store.article("things/alder-works") is None
        assert 'Nothing approved: the wiki starts empty; add with cerebro admit things/<slug> --title "<name>".' in out.lines
        assert _session(workspace).get("status") == "declined"
        workspace.run_once(agents=False)  # cerebro distill, before the next run begins a new list
        asked = script.ran.count("things/curator")
        run(workspace, choose=None, say=lambda line: None)
        assert script.ran.count("things/curator") > asked  # the next run asks the curators again


def test_an_admit_accepted_by_hand_before_the_first_run_is_no_approval_of_its_list(tmp_path: Path) -> None:
    import uuid

    from cerebro.caller import Caller
    from cerebro.records import Proposal, propose

    script = Script({"things/curator": [by_record("T1")], "parts/curator": []})
    with open_it(lay_out_workspace(tmp_path), script) as workspace:
        propose(workspace.store, Proposal(id=f"p_{uuid.uuid4().hex[:12]}", kind="article.admit", target="things/elm-yard",
                                      by=Caller("you", "person"), at="2026-10-01T09:00:00Z", payload={"name": "Elm Yard"},
                                      reason="By hand.", status="accepted", decided_by=Caller("you", "person"),
                                      decided_at="2026-10-01T09:00:00Z"))
        out = run(workspace, choose=review_rest(workspace), say=lambda line: None)
        assert out is not None and out.result is None and _session(workspace).get("status") == "declined"


def test_a_list_cut_at_the_cap_and_declined_whole_starts_afresh_and_builds_nothing(tmp_path: Path) -> None:
    from test_first_run import ADMITS
    from test_first_run import Script as Spending
    from test_first_run import lay_out_workspace as capped
    from test_first_run import open_it as open_capped

    root = capped(tmp_path, budget="  first_run_usd: 0.001\n", knowledge=True)
    with open_capped(root, Spending({"things/curator": list(ADMITS)}, spend=200_000)) as workspace:
        out = run(workspace, choose=review_rest(workspace), say=lambda line: None)
        assert out is not None and out.result is None and _session(workspace).get("status") == "declined"
        assert any(line.startswith("Nothing approved: the wiki starts empty") for line in out.lines)


def test_serve_prints_a_declined_list_plain_with_a_next_line(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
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
    out = done.output.splitlines()
    assert done.exit_code == 0, done.output
    assert 'Nothing approved: the wiki starts empty; add with cerebro admit things/<slug> --title "<name>".' in out
    assert 'next      cerebro admit things/<slug> --title "<name>"' in out and not any(line.startswith("waiting") for line in out)


# -- a round's curators side by side under one cap: every model call is checked against the cap, the runs under way counted
#    as each reply comes, so the cap cuts them at their next call; a paused budget, a provider's refusal or an interrupt
#    stops the round, which does not count; a line is said as each curator starts


def test_a_run_under_a_meter_is_cut_at_its_next_call_and_keeps_what_its_turns_spent() -> None:
    from pydantic_ai.messages import ModelResponse, ToolCallPart
    from pydantic_ai.models.function import FunctionModel
    from suites.agent_run import AGENT, EVIDENCE, lookup_tool

    from cerebro.agent import Budget
    from cerebro.budget import METER, Meter
    from cerebro.run import PydanticRun

    meter = Meter(1.0, lambda: 0.0)

    def reply(messages: object, info: object) -> ModelResponse:
        meter.stop("another run of the round spent the rest of the cap")  # the cap is reached while this one runs
        return ModelResponse(parts=[ToolCallPart("lookup_tool", {"id": "n"})])

    turn = meter.turn(AGENT.id)
    held = METER.set(turn)
    try:
        run = PydanticRun(FunctionModel(reply)).run(AGENT, EVIDENCE, [lookup_tool], Budget())
    finally:
        METER.reset(held)
    assert run.status == "cut" and turn.cut and "spent the rest of the cap" in run.note
    assert run.usage.requests == 1 and run.usage.input_tokens > 0  # the turn it made counts


def test_an_interrupt_keeps_the_spend_of_the_turns_a_run_made(tmp_path: Path) -> None:
    import pytest
    from pydantic_ai.messages import ModelResponse, ToolCallPart
    from pydantic_ai.models.function import FunctionModel
    from suites.agent_run import AGENT, EVIDENCE, lookup_tool

    from cerebro.budget import Ledger, read_caps
    from cerebro.compile import run_agent
    from cerebro.models import ModelSpec
    from cerebro.run import PydanticRun
    from cerebro.store import SQLiteStore

    calls = []

    def reply(messages: object, info: object) -> ModelResponse:
        calls.append(1)
        if len(calls) > 1:
            raise KeyboardInterrupt
        return ModelResponse(parts=[ToolCallPart("lookup_tool", {"id": "n"})])

    store = SQLiteStore(tmp_path / "store.db")
    ledger = Ledger(store, read_caps({}))
    with pytest.raises(KeyboardInterrupt):
        run_agent(AGENT, EVIDENCE, [lookup_tool], agent_run=PydanticRun(FunctionModel(reply)), store=store,
                  ledger=ledger, model=ModelSpec("fireworks", "glm-5p3"))
    [row] = store.rows("agent-runs")
    assert row.data["status"] == "stopped" and row.data["requests"] == 1  # the turn made before the interrupt
    assert [r.data["run"] for r in store.rows("spend")] == [row.data["run"]] and store.rows("spend")[0].data["usd"] > 0


class Turns:
    """A curator's run of several model calls, each checked against the round's meter before it starts and counted on
    it as it ends, as a run on Pydantic AI is: cut, it stops there, and its turns made count."""

    def __init__(self, turns: int, tokens: int, usd: float) -> None:
        import threading

        self.turns, self.tokens, self.usd, self.ran, self.lock = turns, tokens, usd, [], threading.Lock()

    def run(self, agent, evidence, tools, budget):  # type: ignore[no-untyped-def]
        import time
        import uuid

        from cerebro.budget import METER, RoundCut
        from cerebro.run import Run, Usage

        with self.lock:
            self.ran.append(agent.id)
        made, status, note, turn = 0, "done", "", METER.get()
        for _ in range(self.turns):
            try:
                if turn is not None:
                    turn.before()
            except RoundCut as error:
                status, note = "cut", str(error)
                break
            time.sleep(0.005)
            made += 1
            if turn is not None:
                turn.add(self.usd, Usage("glm-5p3", 1, self.tokens))
        return Run(id=f"run_{uuid.uuid4().hex[:8]}", agent=agent.id, target=agent.target, status=status, note=note,
                   usage=Usage("glm-5p3", made, made * self.tokens, 0, 0, 0, 0))


EIGHT = ("ash", "beech", "cedar", "elm", "fir", "hazel", "larch", "oak")


def _eight(root: Path, cap: float) -> Path:
    for name in EIGHT:
        (root / "agents" / name).mkdir(parents=True)
        (root / "agents" / name / "curator.md").write_text(MEMBERS)
    (root / "settings.yaml").write_text(f"budget:\n  first_run_usd: {cap}\ncompile:\n  concurrency: 8\n")
    return root


@pytest.mark.usefixtures("every_curator_weighs")
def test_eight_curators_at_once_are_held_to_the_cap_within_one_reply_each(tmp_path: Path) -> None:
    from cerebro import Cerebro
    from cerebro.fakes import FakeConnector, FakeExtraction
    from cerebro.first_run import discover
    from cerebro.models import TokenCount, cost

    tokens = 100_000
    probe = _eight(tmp_path / "probe", 1.0)
    with Cerebro(probe, extraction=FakeExtraction(), connectors=[FakeConnector("src", [])]) as workspace:
        spec = workspace.model_of(workspace.agents[0])
    usd = cost(spec.provider, spec.model, TokenCount(input_tokens=tokens))
    assert usd > 0
    cap = 6 * usd  # eight curators of ten turns each would spend 80
    run = Turns(10, tokens, usd)
    said: list[str] = []
    with Cerebro(_eight(tmp_path / "w", cap), agent_run=run, extraction=FakeExtraction(),
                 connectors=[FakeConnector("src", [])]) as workspace:
        pile = discover(workspace, say=said.append)
        session = workspace.store.state(KEY)
        spent = workspace.ledger.spent_by_runs([row.data["run"] for row in workspace.store.rows("agent-runs")])
        assert spent >= cap and spent <= cap + 8 * usd + 1e-9, (spent / usd)  # cut the moment it is reached
        assert pile is not None and pile.stopped.startswith("Discovery stopped at its budget")
        assert session["status"] == "stopped" and session["unfinished"]  # the cut ones are asked again first
    starts = [n for n, line in enumerate(said) if line.startswith("stage     discover: reviewing sources for ")]
    assert len(starts) >= 2 and starts[1] < min(n for n, line in enumerate(said) if line.startswith("stopped  "))


@pytest.mark.usefixtures("every_curator_weighs")
def test_a_paused_budget_stops_the_round_which_does_not_count_and_its_curators_are_asked_again(
        tmp_path: Path) -> None:
    import pytest

    from cerebro.budget import BudgetSpent
    from cerebro.first_run import RoundStopped

    class Paused(Script):
        def run(self, agent, evidence, tools, budget):  # type: ignore[no-untyped-def]
            if agent.id == "parts/curator" and self.paused:
                self.ran.append(agent.id)
                raise BudgetSpent("compilation spent $5.00 of its $5 cap on 2026-11-18 (UTC)")
            return super().run(agent, evidence, tools, budget)

    script = Paused({"things/curator": [by_record("T1")], "parts/curator": []})
    script.paused = True
    with open_it(lay_out_workspace(tmp_path), script) as workspace:
        with pytest.raises(RoundStopped, match=r"^compilation spent \$5.00 of its \$5 cap on 2026-11-18 \(UTC\)\. "
                                               "The curators that did not finish are asked again on the next run$"):
            run(workspace, choose=None, say=lambda line: None)
        session = workspace.store.state(KEY)
        assert "parts/curator" in session["todo"]  # the round does not count
        script.paused = False
        out = run(workspace, choose=None, say=lambda line: None)
        assert out is not None and script.ran.count("parts/curator") >= 2  # asked again on the next run


# -- the curator's own line, as the list takes it


def test_the_counts_are_what_the_run_ended_with_by_reason_and_none_when_it_left_out_nothing() -> None:
    from cerebro.first_run import left_out_counts
    from cerebro.run import Run

    def ran(*entries: Entry) -> Run:
        return Run(id="r", agent="things/curator", target="things", status="done", transcript=list(entries))

    said = Entry("model", "Admitted 2.\nLeft out 1: 1 named once.")
    assert left_out_counts(ran(Entry("call", tool="admit"), said)) == []  # text is not read
    assert left_out_counts(ran(left_out(("named once", 0)), said)) == []  # nothing left out: no line
    refused = Entry("call", tool=LEFT_OUT, args={"reasons": [{"reason": "named once"}]})  # asked again
    below = left_out(("named once", -3), ("a vendor", 5))  # a count below 0 does not read either
    assert left_out_counts(ran(refused, below, left_out(("named once", 2), ("already in the wiki", 1), ("a vendor", 0)),
                               left_out(("a later call", 4)))) == [(2, "named once"), (1, "already in the wiki")]


def test_a_failed_or_cut_run_keeps_no_own_line() -> None:
    from cerebro.first_run import _keep_left_out
    from cerebro.run import Run
    from cerebro.runner import PassResult

    class Masking:
        def mask(self, text: str) -> str:
            return text

    for status, kept in (("done", [[1, "named once"]]), ("failed", None), ("cut", None), ("budget spent", None)):
        result = PassResult()
        result.runs.append(Run(id="r", agent="things/curator", target="things", status=status,
                               transcript=[left_out(("named once", 1))]))
        state: dict[str, object] = {}
        _keep_left_out(Masking(), state, "things/curator", result)  # type: ignore[arg-type]
        assert state.get("left_out") == kept, status


def test_the_set_aside_line_counts_potential_articles_and_is_none_when_nothing_was() -> None:
    from cerebro.first_run import Listed, Pile, set_aside_line

    calls = Listed("calls/curator", "calls", left_out=[(22, "older calls"), (34, "calls of the most active")])
    notes = Listed("notes/curator", "notes", left_out=[(3, "named once")])
    assert set_aside_line(Pile([calls, Listed("parts/curator", "parts")])) == \
        "Set aside 56 potential articles, run cerebro status for more."
    assert set_aside_line(Pile([calls, notes])) == "Set aside 59 potential articles, run cerebro status for more."
    assert set_aside_line(Pile([Listed("parts/curator", "parts")])) == ""


def test_a_late_list_never_repeats_a_line_said_at_discovery(tmp_path: Path) -> None:
    from cerebro.first_run import LocalApproval

    script = Script({"things/curator": [by_record("T1")], "parts/curator": []})
    with open_it(lay_out_workspace(tmp_path), script) as workspace:
        run(workspace, choose=None, say=lambda line: None)
        session = workspace.store.state(KEY)
        session["lists"]["things/curator"]["left_out"] = [[3, "named once"]]
        workspace.store.set_state(KEY, session)
        late = LocalApproval(workspace, agents=["things/curator"], late=True).pile()
        assert not any(listed.left_out for listed in late.lists)  # what it set aside was said at discovery


def test_an_address_inside_brackets_goes_and_the_brackets_other_words_stay() -> None:
    from cerebro.first_run import without_domains

    # only the address goes
    assert without_domains("Fixing the source's command (install from https://tools.example/cli) would let the next "
                           "run find these.") == "Fixing the source's command (install from would let the next run " \
                                                 "find these."


# -- the one write: the deferrals filed and the list decided at once. A batch that would make an
#    article while a compile of its collection runs decides nothing; rejects alone decide whatever runs


def test_a_list_that_would_make_an_article_while_its_collection_compiles_decides_nothing(tmp_path: Path) -> None:
    import pytest

    from cerebro.first_run import FirstRunError, LocalApproval
    from cerebro.records import proposals

    root = lay_out_workspace(tmp_path)
    (root / "agents" / "things" / "article.md").write_text(
        "---\nevidence:\n  - facts: { about: this, window: last_90_days }\n---\n\n# Instructions\n\nWrite it.\n")
    script = Script({"things/curator": [by_record("T1"), by_record("T2")], "parts/curator": []})
    with open_it(root, script) as workspace:
        run(workspace, choose=None, say=lambda line: None)
        workspace.store.set_state("lease:things/article", {"by": "another pass", "until": "2099-01-01T00:00:00Z"})
        pile = LocalApproval(workspace).pile()
        before = sorted((p.id, p.status) for p in proposals(workspace.store))
        [alder, birch] = [row.id for row in pile.rows()]
        with pytest.raises(FirstRunError, match="a compile of things collection runs now"):
            LocalApproval(workspace).apply(Choices(accept=[[alder]], leave=[birch]))
        assert sorted((p.id, p.status) for p in proposals(workspace.store)) == before  # nothing decided


def test_status_and_review_end_with_what_the_curators_set_aside_while_their_list_waits_and_json_holds_none(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import json

    from click.testing import CliRunner

    from cerebro import cli, first_run
    from cerebro.app import Cerebro

    root = tmp_path / "w"
    assert CliRunner().invoke(cli.main, ["init", str(root), "--template", "gtm", "--extraction-daily-usd", "1",
                                         "--timezone", "UTC"]).exit_code == 0
    with Cerebro(root, trusted=True) as workspace:
        workspace.store.set_state(KEY, {"status": "done", "lists": {"calls/curator": {"left_out": [[2, "older calls"]]}}})
    def said() -> list[str]:
        return [CliRunner().invoke(cli.main, [*command, "--workspace", str(root)]).output
                for command in (["status"], ["review"], ["status", "--json"])]

    assert not any("Set aside" in out for out in said())  # nothing of its list waits
    monkeypatch.setattr(first_run, "first_list", lambda workspace, agent: ["p_1"])  # its list awaits review
    out = said()
    assert all("[-] Set aside 2 potential articles\n    calls: 2\n      2  older calls\n" in each for each in out[:2])
    assert "set_aside" not in json.loads(out[2])


def test_a_review_that_decides_the_list_ends_with_no_set_aside_block(tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    from click.testing import CliRunner

    from cerebro import cli, first_run
    from cerebro.app import Cerebro

    root = tmp_path / "w"
    assert CliRunner().invoke(cli.main, ["init", str(root), "--template", "gtm", "--extraction-daily-usd", "1",
                                         "--timezone", "UTC"]).exit_code == 0
    with Cerebro(root, trusted=True) as workspace:
        workspace.store.set_state(KEY, {"status": "done", "lists": {"calls/curator": {"left_out": [[2, "older calls"]]}}})
    waiting = [["p_1"]]
    monkeypatch.setattr(first_run, "first_list", lambda workspace, agent: waiting[0])

    def walk(*args: object, **kwargs: object) -> list[object]:
        waiting[0] = []  # the review decides the whole list
        return []

    monkeypatch.setattr(cli.reviewing, "walk", walk)
    monkeypatch.setattr(cli.reviewing, "summary", lambda walked: "reviewed  every proposal")
    said = CliRunner().invoke(cli.main, ["review", "--workspace", str(root)]).output
    assert "reviewed  every proposal" in said and "Set aside" not in said, said
