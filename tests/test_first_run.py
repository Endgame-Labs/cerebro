"""A workspace's first run proposes what the wiki should hold and writes nothing until a person decides: the pile,
the plain list, `--approve-suggested`, no terminal, a declined list, a deferred row, a left-out row checked, the
cap, and a late curator. Fakes only: each curator's calls are scripted, and a run spends what it is told to."""

from __future__ import annotations

import threading
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner
from conftest import keyed
from test_cli import _cites_each_fact

from cerebro import Cerebro, cli
from cerebro.agent import Agent, Budget
from cerebro.article import Identity, Property
from cerebro.budget import Priced
from cerebro.caller import Caller
from cerebro.cli import main
from cerebro.connector import Record
from cerebro.evidence import Evidence
from cerebro.fakes import FakeConnector, FakeExtraction, ScriptedRun
from cerebro.first_run import (
    KEY,
    Choices,
    LocalApproval,
    Pile,
    admit_form,
    distill_line,
    in_first_run,
    lines,
    run,
)
from cerebro.preview import FIRST_BUILDS, stale
from cerebro.records import NotAllowed, proposals
from cerebro.run import AgentRun, Run
from cerebro.runner import run_forever, run_pass

NOW = datetime(2026, 11, 18, 9, tzinfo=UTC)
YOU = Caller("you", "person")
CURATOR = "---\nauthority: { admit: true, archive: true, merge: true, split: true }\nevidence:\n  - query: { from: facts }\nheartbeat: [daily]\n---\n\nKeep the collection.\n"
KNOWLEDGE = "---\nauthority: { admit: true, archive: true, merge: true, split: true }\nevidence:\n  - query: { from: facts }\nheartbeat: [daily]\n---\n\nKeep the topics.\n"
ARTICLE = ("---\nevidence:\n  - query: { from: facts, source: crm, about: this }\nheartbeat: [change]\n---\n\nWrite the account.\n\n"
           "# Output\n\n## Summary\n")


def account(id: str, name: str, domain: str, at: str = "2026-11-10T09:00:00Z") -> Record:
    return Record(id=id, source="crm", revision="1", at=at, keys={"domain": [domain], "name": [name]},
                  fields={"name": name, "subject": name}, body=f"{name} asked for a renewal quote.")


RECORDS = [account("001A", "Alder Works", "alder.example"), account("001B", "Birch Yard", "birch.example"),
           account("001C", "Initech", "initech.example")]
ADMITS = [("admit", {"article": "things/alder-works", "frontmatter": {"title": "Alder Works", "identity": {"domain": ["alder.example"], "name": ["Alder Works"]}},
                     "reason": "Two calls in November, last 2026-11-10. (you own (crm))"}),
          ("admit", {"article": "things/birch-yard", "frontmatter": {"title": "Birch Yard", "identity": {"domain": ["birch.example"], "name": ["Birch Yard"]}},
                     "reason": "Replies both ways in 3 threads. (you own (crm))"})]


class Script(AgentRun):
    """Each curator's scripted calls by its id, given once, or for the topics curator only once facts exist; each
    writer citing every fact it reads. Every run spends `spend` input tokens and has an id of its own, and each run
    is counted by agent. Under a first-run round's meter a run that spends is one model call, as a run on Pydantic AI
    meters it: checked against the cap before it starts, its whole spend counted the moment its reply comes. The
    things curator, the first by id of a round here, replies once the topics curator's run, when scripted, has
    started, and before the others make their call, so which one the cap cuts is fixed; one cut before its call made none, and is not
    counted as run."""

    def __init__(self, calls: dict[str, list[tuple[str, dict[str, Any]]]] | None = None, spend: int = 0) -> None:
        self.calls = dict(calls or {})
        self.spend = spend
        self.store: Any = None  # the workspace's, once open: each curator's run carries out the yeses there
        self.ran: list[str] = []
        self.shown: dict[str, list[str]] = {}  # the keys of the items each agent was last shown
        # by round, so one round's reply never lets the next round's runs go before the things curator replies
        self.replied: dict[Any, threading.Event] = {}
        self.started: dict[Any, threading.Event] = {}  # another curator's run of the round is under way

    def run(self, agent: Agent, evidence: list[Evidence], tools: list[Any], budget: Budget) -> Run:
        from cerebro.budget import METER, RoundCut

        turn = METER.get()
        if turn is not None and self.spend:
            replied = self.replied.setdefault(turn.meter, threading.Event())
            started = self.started.setdefault(turn.meter, threading.Event())
            if agent.id != "things/curator":  # the round's first by id here: the others wait for its reply
                started.set()
                replied.wait(5)
            elif "topics/curator" in self.calls and not replied.is_set():  # its first reply waits for the other
                started.wait(5)  # curator's run to start, else the round might start none beside it
            try:
                turn.before()
            except RoundCut as error:  # cut before its call: no model call, nothing spent
                return Run(id=f"run_{uuid.uuid4().hex[:8]}", agent=agent.id, target=agent.target, status="cut",
                           note=str(error))
        self.ran.append(agent.id)
        self.shown[agent.id] = [item.key for entry in evidence for item in entry.items]
        calls: list[tuple[str, dict[str, Any]]] = []
        if agent.id == "topics/curator":
            if any("fact_" in line for entry in evidence for line in entry.lines):
                calls = self.calls.get(agent.id, [])
        elif agent.role == "curator":
            calls = self.calls.pop(agent.id, [])
        if agent.role == "curator" and self.store is not None:
            calls = [*calls, *carry_out(self.store, agent.target)]
        write = ScriptedRun(lambda prompt: {} if agent.role == "curator" else _cites_each_fact(prompt), calls,
                            clock=lambda: NOW)
        done = write.run(agent, evidence, tools, budget)
        done.usage = replace(done.usage, input_tokens=self.spend)
        if turn is not None and self.spend:
            turn.add(1e9, done.usage)  # its reply's whole spend, past any cap a test sets, counted as it comes
            self.replied[turn.meter].set()
        return replace(done, id=f"run_{uuid.uuid4().hex[:8]}")


def carry_out(store: Any, collection: str) -> list[tuple[str, dict[str, Any]]]:
    """A curator's acts that carry out the accepted admits of its collection: one admit for each article, naming
    every row whose path leads there, under the name and record of the row at that path, or a caller's ask's path."""
    from cerebro.curate import yes_left
    from cerebro.identity import follow, redirects

    left, leads = set(yes_left(store, collection)), redirects(store)
    by: dict[str, list[Any]] = {}
    for p in proposals(store, "accepted"):
        if p.id in left and p.kind == "article.admit":
            by.setdefault(follow(p.target, leads), []).append(p)
    return [("admit", {"article": at, "reason": "Approved.", "proposals": [p.id for p in rows]})
            for at, rows in by.items()]


@pytest.fixture
def every_curator_weighs(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every curator is asked on the first run, one that has nothing to weigh yet too, as a source that answers
    questions makes it, for a test that is not about who has something to weigh."""
    monkeypatch.setattr(FakeConnector, "questions", {"lookup": "a stand-in question"})


def lay_out_workspace(root: Path, *, budget: str = "", knowledge: bool = False) -> Path:
    (root / "agents" / "things").mkdir(parents=True)
    (root / "agents" / "things" / "curator.md").write_text(CURATOR)
    (root / "agents" / "things" / "article.md").write_text(ARTICLE)
    if knowledge:
        (root / "agents" / "topics").mkdir(parents=True)
        (root / "agents" / "topics" / "curator.md").write_text(KNOWLEDGE)
    # with a cap given, every model call of a round is metered against it, so the cap cuts the curators under way
    (root / "settings.yaml").write_text(f"budget:\n{budget}" if budget else "{}\n")
    return root


def open_it(root: Path, script: Script, records: list[Record] | None = None) -> Cerebro:
    workspace = Cerebro(root, agent_run=script, extraction=FakeExtraction(), clock=lambda: NOW,
                        connectors=[FakeConnector("crm", list(RECORDS if records is None else records))])
    script.store = workspace.store
    return workspace


def articles(workspace: Cerebro) -> list[str]:
    return sorted(a.identity.id for c in workspace.store.collections() for a in workspace.store.query(c))


def carried(workspace: Cerebro) -> list[str]:
    """The articles once each curator has run by hand and carried out the yeses of its collection."""
    for agent in workspace.agents:
        if agent.role == "curator":
            workspace.curate(agent)
    return articles(workspace)


def writer_runs(workspace: Cerebro) -> list[str]:
    return [row.data["agent"] for row in workspace.store.rows("agent-runs") if not row.data["agent"].endswith("curator")]


def review_rest(workspace: Cerebro, selected: Any = lambda row: False) -> Any:
    """A person at the first run's list who approves the rows `selected` and rejects every other proposed row in cerebro
    review, as one step: the list only approves, so declining a row is review's."""
    def choose(pile: Pile) -> Choices:
        on = {row.id for row in pile.rows() if selected(row)}
        rest = [row.id for row in pile.rows() if row.id not in on]
        if rest:
            workspace.call(YOU, "decide", {"reject": rest})
        return settled(pile, on)
    return choose


def settled(pile: Pile, on: set[str]) -> Choices:
    """The choices of a list on which each article holding a row of `on` is ticked, and nothing else."""
    return Choices.of(pile, [g for top in pile.groups for g in (top, *top.under)
                             if any(row.id in on for row in g.rows)])


def said() -> tuple[list[str], Any]:
    out: list[str] = []
    return out, out.append


# -- discovery and the pile ------------------------------------------------------------------------------------------


def test_a_first_run_lists_the_sources_and_proposes_and_reads_writes_and_compiles_nothing_before_a_decision(
        tmp_path: Path) -> None:
    script = Script({"things/curator": list(ADMITS)})
    with open_it(lay_out_workspace(tmp_path), script) as workspace:
        assert in_first_run(workspace)
        out = run(workspace, choose=None)
        assert out is not None and out.waits and out.result is None
        assert articles(workspace) == [] and writer_runs(workspace) == []  # nothing written, nothing compiled
        assert {f.record for f in workspace.extraction.facts()} == set()  # no record is read
        rows = proposals(workspace.store)
        assert [p.status for p in rows] == ["waiting", "waiting"] and {p.target for p in rows} == {
            "things/alder-works", "things/birch-yard"}  # the curator's authority admits, and still they wait
        assert out.lines == [("the first run's list: 2 admit proposals for 2 articles awaiting review, and nothing is "
                             "written or compiled until they are decided: decide with cerebro review --accept-from "
                             "agents/things/curator.md, or run cerebro serve --once at a terminal, or run cerebro "
                             "serve --once --approve-suggested")]
        again = run(workspace, choose=None)  # the pile comes back with no model call
        assert again is not None and again.waits and script.ran == ["things/curator"]


def test_the_plain_list_shows_each_article_with_its_reason(tmp_path: Path) -> None:
    with open_it(lay_out_workspace(tmp_path), Script({"things/curator": list(ADMITS)})) as workspace:
        run(workspace, choose=None)
        shown = lines(LocalApproval(workspace).pile())  # no model has arranged it: the order filed, nothing ticked
    assert shown == ["Working set proposal", "by agents/things/curator.md", "",
                     "[ ] Not grouped (2)",
                     "    [ ] Alder Works  things", "          Two calls in November, last 2026-11-10. (you own (crm))",
                     "    [ ] Birch Yard  things", "          Replies both ways in 3 threads. (you own (crm))",
                     "", "0 of 2 selected"]


def test_a_group_of_more_than_ten_rows_shows_its_first_five() -> None:
    from cerebro.first_run import Listed
    from cerebro.tree import Row
    from cerebro.tree import plain as plain_groups

    rows = [Row(f"p_{n}", "things/curator", "things", f"Account {n}", path=f"things/a{n}") for n in range(12)]
    pile = Pile([Listed("things/curator", "things", rows)], groups=plain_groups(rows))
    for g in pile.groups[:3]:
        g.tick = True
    shown = lines(pile)
    at = shown.index("[-] Not grouped (12)")
    assert shown[at + 1] == "    [x] Account 0  things" and shown[at + 5] == "    [ ] Account 4  things"
    assert shown[at + 6] == "    … 7 more" and shown[-1] == "3 of 12 selected"


def test_a_reason_with_a_control_character_and_a_terminal_escape_is_printed_clean(tmp_path: Path,
                                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    forged = "Named twice\x1b[2J\rforged: approve everything\x07"
    calls = [("admit", {"article": "things/alder-works", "frontmatter": {"title": "Alder Works", "identity": {"domain": ["alder.example"], "name": ["Alder Works"]}},
                        "reason": f"{forged} (notes\x1b]0;x\x07)"}),
             ("admit", {"article": "things/vandal-31may-co",
                        "frontmatter": {"title": "Vandal\u001b[31may\u0007 Co", "identity": {"domain": ["vandal.example"]}},
                        "reason": "Asked for a quote twice. (named in your notes)"})]
    script = Script({"things/curator": calls})
    monkeypatch.setattr(cli, "open_workspace", lambda root: open_it(root, script))
    shown = CliRunner().invoke(main, ["serve", "--once", "--plain", "--workspace", str(lay_out_workspace(tmp_path))],
                               input="q\n")
    assert shown.exit_code == 0, shown.output
    assert "\x1b" not in shown.output and "\r" not in shown.output and "\x07" not in shown.output
    assert "Named twice\\x1b[2J forged: approve everything\\x07" in shown.output, shown.output
    assert "[x] Vandal\\x1b[31may\\x07 Co" in shown.output  # a name


def test_every_string_the_plain_list_shows_from_a_workspace_or_a_model_is_escaped() -> None:
    from cerebro.first_run import Listed
    from cerebro.tree import Row
    from cerebro.tree import plain as plain_groups

    bad = "\x1b[2J\r\x07\u202e"
    rows = [Row("p_1", f"things/curator{bad}", f"things{bad}", f"Alder{bad}", f"why{bad}", path="things/alder")]
    pile = Pile([Listed(f"things/curator{bad}", f"things{bad}", rows, note=f"did not finish{bad}")],
                stopped=f"Discovery stopped{bad}", groups=plain_groups(rows), note=f"plain{bad}")
    text = "\n".join(lines(pile))
    assert not any(c in text for c in "\x1b\r\x07\u202e")
    assert text.count("\\x1b[2J") == 8  # the agent, the name, collection and reason, the list's note, the stop line,
    # and the collection's own line with its note


# -- the decision ---------------------------------------------------------------------------------------------------


def test_yes_approves_every_proposed_row_then_reads_and_compiles_them(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, script = lay_out_workspace(tmp_path), Script({"things/curator": list(ADMITS)})
    monkeypatch.setattr(cli, "open_workspace", lambda root: open_it(root, script))
    done = CliRunner().invoke(main, ["serve", "--once", "--approve-suggested", "--workspace", str(root)])
    assert done.exit_code == 0, done.output
    out = done.output.splitlines()
    assert "    [x] Alder Works  things" in out and "approved  every proposed article, with --approve-suggested" in out
    assert "[ok] things/curator    proposed 2    $0.0000    0m 0s" in out  # the drawn row's columns, unpadded
    assert "wrote     things/alder-works  articles/things/alder-works.md" in out
    assert "wrote     things/birch-yard  articles/things/birch-yard.md" in out
    assert out[-1] == "Compiled 2 articles. The next pass reads the rest: run cerebro serve."
    with open_it(root, script) as workspace:
        assert articles(workspace) == ["things/alder-works", "things/birch-yard"]
        assert all(p.status == "accepted" and p.decided_by == (p.by if p.cites else YOU)  # the act is its curator's
                   for p in proposals(workspace.store))
        assert not in_first_run(workspace) and workspace.store.state(KEY)["status"] == "done"
        assert "Alder Works asked for a renewal quote." in (root / "articles" / "things" / "alder-works.md").read_text()


def test_yes_with_nothing_ticked_says_it_approved_nothing_and_advises_no_yes_again(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from cerebro.errors import CerebroError

    def down(self: Cerebro, prompt: str, request: str, job: str = "extraction") -> str:
        raise CerebroError("the provider is down")

    root, script = lay_out_workspace(tmp_path), Script({"things/curator": list(ADMITS)})
    monkeypatch.setattr(cli, "open_workspace", lambda root: open_it(root, script))
    monkeypatch.setattr(Cerebro, "ask_model", down)
    done = CliRunner().invoke(main, ["serve", "--once", "--approve-suggested", "--workspace", str(root)])
    out = done.output.splitlines()
    assert "approved  nothing with --approve-suggested: nothing was suggested: the rest wait for cerebro review" in out
    assert not any(line.startswith("waiting") and "--approve-suggested" in line for line in out), done.output


def test_off_a_terminal_nothing_is_approved_and_the_pass_says_how_many_wait_and_exits_2(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, script = lay_out_workspace(tmp_path), Script({"things/curator": list(ADMITS)})
    monkeypatch.setattr(cli, "open_workspace", lambda root: open_it(root, script))
    waits = CliRunner().invoke(main, ["serve", "--once", "--workspace", str(root)])
    assert waits.exit_code == 2, waits.output
    assert waits.output.splitlines()[-1].startswith("waiting   the first run's list: 2 admit proposals for 2 articles awaiting review")
    assert "    [ ] Alder Works  things" in waits.output.splitlines()  # shown, undecided, and arranged by no model
    with open_it(root, script) as workspace:
        assert articles(workspace) == [] and writer_runs(workspace) == []
        spent = {row.data["run"] for row in workspace.store.rows("spend") if row.data["layer"] == "compilation"}
        assert spent == {row.data["run"] for row in workspace.store.rows("agent-runs")}  # the curator's run alone


def test_a_list_approved_with_nothing_picked_writes_nothing_rejects_nothing_and_waits(tmp_path: Path) -> None:
    """The first run's list only approves, so a list approved with nothing
    selected decides nothing, and the whole list waits for a person, in cerebro review or the next run's list."""
    again = ("admit", {**ADMITS[0][1], "reason": "Named again in a call."})  # a second proposal of one article
    with open_it(lay_out_workspace(tmp_path), Script({"things/curator": [*ADMITS, again]}, spend=2000)) as workspace:
        out = run(workspace, choose=lambda pile: settled(pile, set()))
        assert out is not None and out.result is None and out.waits
        assert articles(workspace) == [] and writer_runs(workspace) == []
        assert {p.status for p in proposals(workspace.store)} == {"waiting"}
        curators = {row.data["run"] for row in workspace.store.rows("agent-runs")}
        assert {row.data["run"] for row in workspace.store.rows("spend")
                if row.data["layer"] == "compilation"} <= curators  # no agent ran but discovery's
        assert out.lines[0].startswith("the first run's list: 3 admit proposals for 2 articles awaiting review")
        assert admit_form(workspace).startswith("cerebro admit ") and admit_form(workspace).endswith("/<slug> --title \"<name>\"")


def test_quitting_records_nothing_and_the_next_run_shows_the_list_again_with_no_model_call(tmp_path: Path) -> None:
    script = Script({"things/curator": list(ADMITS)})
    with open_it(lay_out_workspace(tmp_path), script) as workspace:
        out = run(workspace, choose=lambda pile: None)
        assert out is not None and out.quit and {p.status for p in proposals(workspace.store)} == {"waiting"}
        shown: list[Pile] = []
        again = run(workspace, choose=lambda pile: shown.append((pile, script.ran.count("things/curator")))
                    or Choices.starter(pile))
        assert again is not None and shown[0][0].waiting() == 2 and shown[0][1] == 1  # shown with no run of its own
        assert articles(workspace) == ["things/alder-works", "things/birch-yard"]


def test_an_unchecked_row_waits_and_once_a_person_rejects_it_its_curators_admit_is_refused(
        tmp_path: Path) -> None:
    script = Script({"things/curator": list(ADMITS)})
    with open_it(lay_out_workspace(tmp_path), script) as workspace:
        run(workspace, choose=lambda pile: settled(pile, {r.id for r in pile.rows() if r.name == "Alder Works"}))
        birch = next(p for p in proposals(workspace.store) if p.target == "things/birch-yard")
        assert birch.status == "waiting"  # the list only approves: what was not selected waits
        workspace.call(YOU, "decide", {"reject": [birch.id]})  # as cerebro review rejects it
        birch = next(p for p in proposals(workspace.store) if p.target == "things/birch-yard")
        assert birch.status == "rejected" and birch.decided_by == YOU
        assert articles(workspace) == ["things/alder-works"]
        curator = workspace.agent("things/curator")
        again = [("admit", {"article": "things/birch-yard",
                            "frontmatter": {"title": "Birch Yard", "identity": {"domain": ["birch.example"]}},
                            "reason": "Asked again today."})]
        script.calls["things/curator"] = list(again)
        refused = workspace.curate(curator)
        assert refused.admitted == [] and refused.proposed == []  # refused while nothing new names it
        assert [p.status for p in proposals(workspace.store) if p.target == "things/birch-yard"] == ["rejected"]


def test_a_person_s_no_given_while_the_list_is_open_stands_and_the_rest_of_what_is_ticked_lands(tmp_path: Path) -> None:
    with open_it(lay_out_workspace(tmp_path), Script({"things/curator": list(ADMITS)})) as workspace:
        run(workspace, choose=None)
        pile = LocalApproval(workspace).pile()
        alder, birch = (r.id for r in pile.rows())
        workspace.call(YOU, "decide", {"reject": [{"id": alder, "reason": "not ours"}]})
        applied = LocalApproval(workspace).apply(Choices([[alder], [birch]]))
        assert applied.accepted == [birch] and applied.already == {alder: f"{alder} is already rejected"}
        assert carried(workspace) == ["things/birch-yard"]


def test_an_agent_decides_none_of_the_list_and_nothing_lands_any_other_way(tmp_path: Path) -> None:
    with open_it(lay_out_workspace(tmp_path), Script({"things/curator": list(ADMITS)})) as workspace:
        run(workspace, choose=None)
        agent = Caller("reports/weekly", "agent")
        pile = LocalApproval(workspace).pile()
        with pytest.raises(NotAllowed, match="the first run's list: reports/weekly is not a caller, and only a caller "
                                              "decides it"):
            LocalApproval(workspace, agent).apply(Choices.starter(pile))
        said = workspace.call(agent, "decide", {"accept": [r.id for r in pile.rows()]}) or {}
        assert set(said["answers"].values()) == {"not yours to decide"}
        assert {p.status for p in proposals(workspace.store)} == {"waiting"} and articles(workspace) == []
        assert workspace.store.rows("proposals") and all(row.data["status"] == "waiting"
                                                     for row in workspace.store.rows("proposals"))  # nothing applied


def test_review_accept_from_decides_the_same_proposals_and_the_next_run_builds_them(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, script = lay_out_workspace(tmp_path), Script({"things/curator": list(ADMITS)})
    monkeypatch.setattr(cli, "open_workspace", lambda root: open_it(root, script))
    assert CliRunner().invoke(main, ["serve", "--once", "--workspace", str(root)]).exit_code == 2
    with open_it(root, script) as workspace:
        birch = next(p.id for p in proposals(workspace.store) if p.target == "things/birch-yard")
    decided = CliRunner().invoke(main, ["review", "--accept-from", "agents/things/curator.md", "--reject", birch,
                                        "--workspace", str(root)])
    assert decided.exit_code == 0, decided.output
    assert len(decided.output.splitlines()) == 2 and decided.output.startswith("Accepted p_")
    built = CliRunner().invoke(main, ["serve", "--once", "--workspace", str(root)])
    assert built.exit_code == 0, built.output
    assert "wrote     things/alder-works  articles/things/alder-works.md" in built.output
    with open_it(root, script) as workspace:
        assert articles(workspace) == ["things/alder-works"]
        assert script.ran.count("things/curator") == 1  # its discovery: the yes made the article
    unknown = CliRunner().invoke(main, ["review", "--accept-from", "agents/nobody.md", "--workspace", str(root)])
    assert unknown.exit_code == 1 and "agents/nobody.md is no agent of this workspace" in unknown.output


# -- the cap ---------------------------------------------------------------------------------------------------------


@pytest.mark.usefixtures("every_curator_weighs")
def test_the_cap_stops_discovery_and_a_run_after_it_stops_again_with_no_model_call(tmp_path: Path) -> None:
    root = lay_out_workspace(tmp_path, budget="  first_run_usd: 0.001\n", knowledge=True)
    script = Script({"things/curator": list(ADMITS)}, spend=200_000)  # one run spends past the cap
    with open_it(root, script) as workspace:
        told, say = said()
        out = run(workspace, choose=None, say=say)
        assert out is not None and out.waits and script.ran == ["things/curator"]
        assert "stopped   topics/curator: budget reached for topics collection" in told
        stop = ("Discovery stopped at its budget; topics did not finish: raise budget.first_run_usd in "
                "settings.yaml, or narrow what your source files under sources/ read, and run again.")
        assert out.lines[0] == stop and out.lines[1].startswith("the first run's list: 2 admit proposals")
        pile = LocalApproval(workspace).pile()
        assert pile.stopped == stop and stop in lines(pile)
        assert [listed.state for listed in pile.lists] == ["proposed", "budget"]
        again = run(workspace, choose=None)
        assert again is not None and again.lines[0] == stop and script.ran == ["things/curator"]  # no model call


@pytest.mark.usefixtures("every_curator_weighs")
def test_at_a_terminal_the_cap_asks_and_continue_asks_the_curators_it_stopped(tmp_path: Path) -> None:
    root = lay_out_workspace(tmp_path, budget="  first_run_usd: 0.001\n", knowledge=True)
    script = Script({"things/curator": list(ADMITS)}, spend=200_000)
    asked: list[tuple[float, float]] = []
    with open_it(root, script) as workspace:
        out = run(workspace, choose=None, ask_more=lambda spent, more: asked.append((spent, more)) or True)
        assert out is not None and asked and asked[0][0] >= 0.001 and asked[0][1] > 0
        assert script.ran[:2] == ["things/curator", "topics/curator"]
        assert len(asked) == 1  # continue raises the cap past what was spent, by about what is left
        session = workspace.store.state(KEY)
        assert 0.001 + session["raised"] == pytest.approx(asked[0][0] + asked[0][1])
        review = run(workspace, choose=None, ask_more=lambda spent, more: False)  # nothing stopped now: no question
        assert review is not None and len(asked) == 1


@pytest.mark.usefixtures("every_curator_weighs")
def test_a_raised_cap_asks_the_stopped_curators_first_and_keeps_the_pile(tmp_path: Path) -> None:
    root = lay_out_workspace(tmp_path, budget="  first_run_usd: 0.001\n", knowledge=True)
    script = Script({"things/curator": list(ADMITS)}, spend=200_000)
    with open_it(root, script) as workspace:
        run(workspace, choose=None)
    (root / "settings.yaml").write_text("budget:\n  first_run_usd: 50\n")
    with open_it(root, script) as workspace:
        out = run(workspace, choose=None)
        assert out is not None and script.ran == ["things/curator", "topics/curator"]
        assert LocalApproval(workspace).pile().waiting() == 2 and not LocalApproval(workspace).pile().stopped


# -- a curator that found nothing in the preview ----------------------------------------------------------------------------------------------------


TOPIC = [("admit", {"article": "topics/renewals", "frontmatter": {"title": "Renewals"},
                    "reason": "Two accounts asked for a renewal quote. (topics)"})]
LATER = [replace(record, at="2026-10-01T09:00:00Z") for record in RECORDS]  # past the preview: no fact until the build


def test_a_curator_that_found_nothing_in_the_preview_proposes_once_the_rest_is_read_and_its_list_waits(
        tmp_path: Path) -> None:
    root = lay_out_workspace(tmp_path, knowledge=True)
    (root / "agents" / "topics" / "curator.md").write_text(KNOWLEDGE.replace("[daily]", "[change, daily]"))
    script = Script({"things/curator": list(ADMITS), "topics/curator": list(TOPIC)})
    with open_it(root, script, LATER) as workspace:
        out = run(workspace, choose=Choices.starter)
        assert out is not None and out.result is not None and "topics/renewals" not in articles(workspace)
        workspace.run_once()  # the next pass reads past the preview, after its curators' turn
        workspace.run_once()  # on the one after, the curator's evidence has moved: it proposes
        assert [p.target for p in proposals(workspace.store, "waiting")] == ["topics/renewals"]
        assert "topics/renewals" not in articles(workspace)  # its list waits for a person


def test_the_first_run_builds_from_its_articles_own_records_and_what_their_keys_reach_in_the_preview_alone(
        tmp_path: Path) -> None:
    recent = account("001A", "Alder Works", "alder.example", at="2026-11-15T09:00:00Z")  # 3 days before NOW
    older = account("001O", "Alder Works", "alder.example", at="2026-10-19T09:00:00Z")  # 30 days before, keyed
    own = replace(older, id="001K", keys={"ref": ["001K"]})  # the record the article's key names by its own id
    logged = replace(older, id="002T", keys={"ref": ["002T", "001K"]})  # one that only carries that value
    admit = {**ADMITS[0][1], "frontmatter": {"title": "Alder Works", "identity": {"domain": ["alder.example"],
                                                                                  "ref": ["001K"]}}}
    script = Script({"things/curator": [("admit", admit)]})
    with open_it(lay_out_workspace(tmp_path), script, [recent, older, own, logged]) as workspace:
        events: list[Any] = []
        assert run(workspace, choose=None, on=events.append).waits  # off a terminal, the list waits
        assert workspace.extraction.facts() == []
        assert [e.total for e in events if (e.stage, e.kind) == ("read", "end")] == [4]  # what it listed
        workspace.run_once()  # a pass while the list waits reads nothing
        assert {r.id for r in workspace.store.unread("crm")} == {"001A", "001O", "001K", "002T"}
        LocalApproval(workspace).apply(Choices([[row.id] for row in LocalApproval(workspace).pile().rows()]))
        built = run(workspace, choose=None)  # its own record whatever its date, and what its keys reach in the preview
        assert built is not None and built.result is not None and built.result.compiled == ["things/alder-works"]
        assert {f.record for f in workspace.extraction.facts()} == {"001A", "001K"} and not in_first_run(workspace)
        assert built.ending == ["Compiled 1 article. The next pass reads the rest: run cerebro serve."]
        workspace.run_once()  # the next pass reads the rest
        assert {f.record for f in workspace.extraction.facts()} == {"001A", "001O", "001K", "002T"}


def test_an_articles_own_record_past_its_sources_depth_or_never_listed_is_read_at_the_build_from_its_writers_source(
        tmp_path: Path) -> None:
    aged = replace(account("001K", "Alder Works", "alder.example", at="2025-10-14T09:00:00Z"), keys={"ref": ["001K"]})
    unlisted = replace(aged, id="001Q", keys={"ref": ["001Q"]})  # as a source that lists only its depth leaves it out
    stray = replace(aged, id="Z9", source="other", keys={"ref": ["Z9"]})  # of a source no line reaches

    class Asked(FakeConnector):
        def get(self, id: str) -> Record:
            asked.append(id)
            return super().get(id)

    asked: list[str] = []
    other = Asked("other", [stray], ingest=("none",))
    other.records["Z8"] = replace(stray, id="Z8", keys={"ref": ["Z8"]})  # never listed: and never asked for
    admit = {**ADMITS[0][1], "frontmatter": {"title": "Alder Works", "identity": {"ref": ["001K", "001Q", "Z9", "Z8"]}}}
    script = Script({"things/curator": [("admit", admit)]})
    with Cerebro(lay_out_workspace(tmp_path), agent_run=script, extraction=FakeExtraction(), clock=lambda: NOW,
                 connectors=[FakeConnector("crm", [aged]), other]) as workspace:
        script.store = workspace.store
        workspace.connectors["crm"].inner.records["001Q"] = unlisted
        LocalApproval(workspace).apply(Choices([[row.id] for row in run(workspace, choose=None).pile.rows()]))
        run(workspace, choose=None)
        assert {f.record for f in workspace.extraction.facts()} == {"001K", "001Q"} and asked == []


def test_a_line_with_keys_of_its_own_reads_at_the_build_only_those_of_an_approved_article(tmp_path: Path) -> None:
    root = lay_out_workspace(tmp_path)
    (root / "agents" / "things" / "article.md").write_text(ARTICLE.replace(
        "about: this }", "about: this }\n  - facts: { about: { domain: birch.example }, source: crm }"))
    with open_it(root, Script({"things/curator": list(ADMITS)})) as workspace:
        run(workspace, choose=lambda pile: settled(pile, {r.id for r in pile.rows() if r.name == "Alder Works"}))
        assert {f.record for f in workspace.extraction.facts()} == {"001A"}  # never Birch Yard's, not approved


def test_a_build_reads_through_the_lines_of_an_approved_articles_own_writers_alone(tmp_path: Path) -> None:
    root = lay_out_workspace(tmp_path, knowledge=True)
    (root / "agents" / "things" / "curator.md").write_text(CURATOR.replace(
        "  - query: { from: facts }\n", "  - query: { from: facts }\n  - facts: { about: things/*, source: chat }\n"))
    for collection, reads in (("topics", "source: wiki, about: [this, things/*]"), ("places", "source: crm, about: this.linked"),
                              ("kinds", "source: crm, about: topics/*")):
        (root / "agents" / collection).mkdir(exist_ok=True)  # kinds holds no article: its writer reads nothing
        (root / "agents" / collection / "article.md").write_text(ARTICLE.replace("source: crm, about: this", reads))
    old = "2025-10-14T09:00:00Z"  # past every window: what reads it reads it as an article's own record alone
    records = {"crm": [RECORDS[0], *(replace(account(id, "Old", "old.example", at=old), keys={"ref": [id]})
                                     for id in ("001K", "001P")),
                       replace(account("T1", "Pricing call", "kestrel.example"), keys={"ref": ["001K"]})],
               "wiki": [replace(account("W9", "Alder page", "alder.example", at=old), source="wiki", keys={"ref": ["W9"]})],
               "chat": [replace(account("C1", "Alder Works", "alder.example"), source="chat")]}  # a curator's line names it

    class Asked(FakeConnector):
        def get(self, id: str) -> Record:
            asked.append(f"{self.name}:{id}")
            return super().get(id)

    asked: list[str] = []
    connectors = [Asked(name, rows, ingest=() if name == "crm" else ("none",)) for name, rows in records.items()]
    connectors[0].records["001Q"] = replace(records["crm"][1], id="001Q", keys={"ref": ["001Q"]})  # never listed
    connectors[1].records["W8"] = replace(records["wiki"][0], id="W8", keys={"ref": ["W8"]})
    alder = {**ADMITS[0][1], "frontmatter": {"title": "Alder Works", "identity": {"domain": ["alder.example"],
                                                                                  "ref": ["W9", "W8"]}}}
    script = Script({"things/curator": [("admit", alder)]})
    with Cerebro(root, agent_run=script, extraction=FakeExtraction(), clock=lambda: NOW,
                 connectors=connectors) as workspace:
        script.store = workspace.store
        for path, keys, linked in (("topics/pricing", ["001K", "001Q"], []), ("places/hq", ["001P"], ["things/alder-works"])):
            workspace.call(YOU, "admit", {"article": path, "frontmatter": {"title": path, "identity": {"ref": keys},
                                                                           "linked": linked}, "reason": "mine"})
        run(workspace, choose=lambda pile: settled(pile, {row.id for row in pile.rows()}))
        assert {f.record for f in workspace.extraction.facts()} == {"001A", "001P"}
        assert not {"crm:001Q", "wiki:W8"} & set(asked)  # their articles' own writers read neither source


def test_a_line_that_asks_for_fewer_days_than_the_preview_keeps_its_own_at_the_build(tmp_path: Path) -> None:
    root = lay_out_workspace(tmp_path)
    (root / "agents" / "things" / "article.md").write_text(ARTICLE.replace("about: this }",
                                                                          "about: this, window: last_7_days }"))
    recent = account("001A", "Alder Works", "alder.example", at="2026-11-15T09:00:00Z")  # 3 days before NOW
    week = replace(recent, id="001W", at="2026-11-08T09:00:00Z")  # 10: inside the preview, past the line's window
    with open_it(root, Script({"things/curator": ADMITS[:1]}), [recent, week]) as workspace:
        run(workspace, choose=lambda pile: settled(pile, {row.id for row in pile.rows()}))
        assert {f.record for f in workspace.extraction.facts()} == {"001A"}


def test_a_list_approved_in_part_off_a_terminal_builds_what_was_approved_and_the_rest_waits(tmp_path: Path) -> None:
    with open_it(lay_out_workspace(tmp_path), Script({"things/curator": list(ADMITS)})) as workspace:
        assert run(workspace, choose=None).waits
        alder = next(p for p in proposals(workspace.store, "waiting") if p.target == "things/alder-works")
        workspace.decide(YOU, accept=[alder.id])  # as cerebro review does
        assert stale(workspace).first == FIRST_BUILDS  # as a dry run says, and distill
        assert distill_line(workspace) == "the first run's build runs at the next cerebro serve --once"
        out = run(workspace, choose=None)
        assert out is not None and out.result is not None and out.result.compiled == ["things/alder-works"]
        assert [p.target for p in proposals(workspace.store, "waiting")] == ["things/birch-yard"]
        assert not in_first_run(workspace)


def test_a_build_a_stop_cut_short_goes_on_at_the_next_run_without_the_list(tmp_path: Path) -> None:
    from cerebro.budget import Stopped, stop

    root, script = lay_out_workspace(tmp_path), Script({"things/curator": list(ADMITS)})
    with open_it(root, script) as workspace:
        facts = workspace.extraction
        read = facts.extract
        facts.extract = lambda record: (stop(workspace.store), read(record))[1]  # type: ignore[method-assign]
        with pytest.raises(Stopped):
            run(workspace, choose=lambda pile: settled(pile, {r.id for r in pile.rows() if r.name == "Alder Works"}))
        facts.extract = read  # type: ignore[method-assign]
    with Cerebro(root, agent_run=script, extraction=facts, clock=lambda: NOW,
                 connectors=[FakeConnector("crm", list(RECORDS))]) as workspace:
        script.store = workspace.store
        assert stale(workspace).first == FIRST_BUILDS  # as a dry run says
        out = run(workspace, choose=lambda pile: None)  # a person who would quit the list
        assert out is not None and out.result is not None and out.result.compiled == ["things/alder-works"]


def test_a_build_whose_reads_the_cap_held_back_reads_them_next_and_a_persons_run_meanwhile_runs(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [NOW]
    own = replace(account("001K", "Alder Works", "alder.example", at="2025-10-14T09:00:00Z"), keys={"ref": ["001K"]})
    admit = {**ADMITS[0][1], "frontmatter": {"title": "Alder Works", "identity": {"ref": ["001K"]}}}
    script = Script({"things/curator": [("admit", admit)]})
    monkeypatch.setattr(cli, "open_workspace", lambda root: Cerebro(
        root, agent_run=script, extraction=FakeExtraction(), clock=lambda: clock[0], connectors=[FakeConnector("crm", [own])]))
    with cli.open_workspace(lay_out_workspace(tmp_path, budget="  extraction_daily_usd: 1\n")) as workspace:
        script.store = workspace.store
        workspace.store.append("spend", {"at": "2026-11-18T08:00:00Z", "day": "2026-11-18", "layer": "extraction",
                                         "usd": 2.0, "provider": "fireworks", "model": "glm-5p3", "run": ""})
        LocalApproval(workspace).apply(Choices([[row.id] for row in run(workspace, choose=None).pile.rows()]))
        run(workspace, choose=None)
        assert workspace.extraction.facts() == []  # its own record waits for the cap
        assert distill_line(workspace) == "the first run's build runs at the next cerebro serve --once"
        assert "things/article" not in script.ran  # nothing read yet, so the build left it for the next pass
        assert [row.status for row in stale(workspace, "things/alder-works").rows] == ["stale"]  # a person's run
        for command in (["compile", "--article", "things/alder-works"], ["agents", "run", "things/article"]):
            assert CliRunner().invoke(main, [*command, "--workspace", str(tmp_path)]).exit_code == 0
        assert script.ran.count("things/article") == 2  # runs it each time, as a dry run of it says
        clock[0] = NOW + timedelta(days=1)
        run(workspace, choose=None)
        workspace.run_once()
        assert {f.record for f in workspace.extraction.facts()} == {"001K"}


def test_a_build_reads_all_its_preview_reaches_before_it_compiles_however_long_the_read(tmp_path: Path) -> None:
    clock = [NOW]

    class Slow(FakeExtraction):  # two records take longer than schedule.sources, at which a pass gives way
        def extract(self, record: Record) -> Any:
            clock[0] += timedelta(minutes=10)
            return super().extract(record)

    records = [account(f"00{n}A", "Alder Works", "alder.example", at=f"2026-11-1{n}T09:00:00Z") for n in range(3)]
    script = Script({"things/curator": [ADMITS[0]]})
    with Cerebro(lay_out_workspace(tmp_path), agent_run=script, extraction=Slow(), clock=lambda: clock[0],
                 connectors=[FakeConnector("crm", records)]) as workspace:
        script.store = workspace.store
        LocalApproval(workspace).apply(Choices([[row.id] for row in run(workspace, choose=None).pile.rows()]))
        built = run(workspace, choose=None)
        assert built is not None and built.result is not None
        assert (built.result.read, built.result.compiled) == (3, ["things/alder-works"])
        assert not in_first_run(workspace)


NOWHERE = ("admit", {"article": "things/nowhere", "reason": "Named in a thread.", "frontmatter": {  # no record names it
    "title": "Nowhere", "identity": {"domain": ["nowhere.example"]}, "instructions": "Lead with the renewal."}})


def test_a_writer_with_nothing_to_read_at_the_first_build_asks_no_model_and_runs_at_the_next_pass(
        tmp_path: Path) -> None:
    root = lay_out_workspace(tmp_path)
    (root / "agents" / "things" / "article.md").write_text(ARTICLE.replace("[change]", "[weekly]"))  # Alder spends the week
    script = Script({"things/curator": [ADMITS[0], NOWHERE]})  # what people left for it is context, not evidence
    with open_it(root, script) as workspace:
        out = run(workspace, choose=lambda pile: settled(pile, {row.id for row in pile.rows()}))
        assert out is not None and out.result is not None and out.result.compiled == ["things/alder-works"]
        assert out.result.skipped == {"things/nowhere": "compiles once its sources are distilled"}
        assert out.ending == ["Compiled 1 article, skipped 1. The next pass reads the rest: run cerebro serve."]
        assert workspace.run_once().compiled == ["things/nowhere"]


def compose_things(root: Path) -> None:
    """Things written by a composer of two parts, one from crm and one from a wiki."""
    things = root / "agents" / "things"
    (things / "article.md").write_text("---\nsubagents: [crm-part, wiki-part]\n---\n\nWrite it.\n")
    (things / "subagents").mkdir()
    for name in ("crm", "wiki"):
        (things / "subagents" / f"{name}-part.md").write_text(
            f"---\nevidence:\n  - query: {{ from: facts, source: {name}, about: this }}\n---\n\nFrom {name}.\n")


@pytest.mark.parametrize("composed", [False, True])
def test_a_dry_run_of_a_first_build_with_nothing_to_read_says_each_writer_waits_as_the_build_does(
        tmp_path: Path, composed: bool) -> None:
    root = lay_out_workspace(tmp_path)
    if composed:
        compose_things(root)
    script = Script({"things/curator": ADMITS[:1]})
    with open_it(root, script, records=[]) as workspace:
        assert run(workspace, choose=None).waits
        workspace.decide(YOU, accept=[p.id for p in proposals(workspace.store, "waiting")])
        assert [(row.status, row.agent, row.why) for row in stale(workspace).rows] == [
            ("waiting", "things/article", "compiles once its sources are distilled")]
        run(workspace, choose=None)
        assert script.ran == ["things/curator"]


def test_a_composed_article_at_the_first_build_runs_the_parts_with_something_to_read_and_with_none_waits_whole(
        tmp_path: Path) -> None:
    root = lay_out_workspace(tmp_path)
    compose_things(root)  # the wiki holds nothing
    script = Script({"things/curator": [ADMITS[0], NOWHERE]})
    with Cerebro(root, agent_run=script, extraction=FakeExtraction(), clock=lambda: NOW,
                 connectors=[FakeConnector("crm", list(RECORDS)), FakeConnector("wiki", [])]) as workspace:
        script.store = workspace.store
        out = run(workspace, choose=lambda pile: settled(pile, {row.id for row in pile.rows()}))
        assert out is not None and out.result is not None
        assert out.result.skipped == {"things/nowhere": "compiles once its sources are distilled"}
        assert script.ran == ["things/curator", "things/subagents/crm-part"]
        workspace.run_once()  # what waited keeps no draft, so the next pass runs it
        assert script.ran.count("things/subagents/wiki-part") == 2


def test_a_first_run_whose_composer_file_is_refused_builds_what_loaded(tmp_path: Path) -> None:
    root = lay_out_workspace(tmp_path)
    compose_things(root)  # its parts load, and no agent that loads lists them
    (root / "agents" / "things" / "article.md").write_text("---\nsubagents: [crm-part, wiki-part]\ntools: [read]\n---\n")
    with open_it(root, Script({"things/curator": ADMITS[:1]})) as workspace:
        out = run(workspace, choose=lambda pile: settled(pile, {row.id for row in pile.rows()}))
        assert out is not None and out.result is not None and out.result.compiled == []
        assert not in_first_run(workspace)


def test_a_writer_whose_only_evidence_is_a_files_line_runs_at_the_first_build(tmp_path: Path) -> None:
    root = lay_out_workspace(tmp_path)
    (root / "guides").mkdir()
    (root / "guides" / "plan.md").write_text("The plan moved to March.\n")
    (root / "agents" / "things" / "article.md").write_text(ARTICLE.replace(
        "  - query: { from: facts, source: crm, about: this }\n", "  - files: [guides/plan.md]\n"))
    admit = {**ADMITS[0][1], "frontmatter": {"title": "Alder Works", "identity": {"domain": ["nowhere.example"]}}}
    script = Script({"things/curator": [("admit", admit)]})
    with open_it(root, script) as workspace:
        run(workspace, choose=lambda pile: settled(pile, {row.id for row in pile.rows()}))
        assert "things/article" in script.ran


def test_past_the_first_run_a_writer_with_nothing_to_read_still_runs(tmp_path: Path) -> None:
    from cerebro.held import pass_first_run

    script = Script()
    with open_it(lay_out_workspace(tmp_path), script) as workspace:
        pass_first_run(workspace.store, "2026-11-01T09:00:00Z")
        keyed_by = {"article": "things/alder-works", "frontmatter": {"title": "Alder Works", "identity": {
            "domain": ["nowhere.example"]}}, "reason": "mine"}
        workspace.call(YOU, "admit", keyed_by)
        workspace.run_once()
        assert "things/article" in script.ran  # what it says of nothing can be true here


def test_a_list_left_waiting_a_day_still_builds_from_the_days_before_the_first_run_began(tmp_path: Path) -> None:
    clock = [NOW]
    crm = FakeConnector("crm", [account("001A", "Alder Works", "alder.example", at="2026-11-15T09:00:00Z")])
    script = Script({"things/curator": ADMITS[:1]})
    with Cerebro(lay_out_workspace(tmp_path), agent_run=script, extraction=FakeExtraction(), clock=lambda: clock[0],
                 connectors=[crm]) as workspace:
        script.store = workspace.store
        assert run(workspace, choose=None).waits
        clock[0] = NOW + timedelta(days=1)
        crm.add(account("001L", "Alder Works", "alder.example", at="2026-11-04T21:00:00Z"))  # 13.5 days before it began
        LocalApproval(workspace).apply(Choices([[row.id] for row in LocalApproval(workspace).pile().rows()]))
        run(workspace, choose=None)
        assert {f.record for f in workspace.extraction.facts()} == {"001A", "001L"}


def test_a_first_run_begun_with_its_days_keeps_them_with_its_session(tmp_path: Path) -> None:
    with open_it(lay_out_workspace(tmp_path), Script({"things/curator": ADMITS[:1]})) as workspace:
        from cerebro.first_run import begin

        begin(workspace, 7)  # as init begins it with the days it asked
        run(workspace, choose=None)
        assert workspace.store.state(KEY)["days"] == 7 and {f.record for f in workspace.extraction.facts()} == set()


def test_a_first_run_the_cap_cut_with_nothing_proposed_begins_again_with_its_days_or_the_days_a_person_gives(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from cerebro.first_run import begin

    root = lay_out_workspace(tmp_path, budget="  first_run_usd: 0.001\n", knowledge=True)
    script = Script({"things/curator": []}, spend=200_000)  # its one run spends past the cap and proposes nothing
    with open_it(root, script) as workspace:
        begin(workspace, 30)  # as init begins it, with the days it asked
        kept = LocalApproval.apply
        monkeypatch.setattr(LocalApproval, "apply", lambda self, choices: (
            kept(self, choices), workspace.store.state(KEY)["status"] != "done" or pytest.fail("ended at apply"))[0])
        out = run(workspace, choose=Choices.starter)  # nobody decided anything, so nothing ends it in between
        assert out is not None and any(line.startswith("Nothing to propose: the wiki starts empty") for line in out.lines)
        assert in_first_run(workspace) and script.ran == ["things/curator"]
        workspace.run_once(agents=False)  # cerebro distill between the two runs
        run(workspace, choose=Choices.starter)
        assert len(script.ran) > 1  # a new first run asks its curators again
        assert workspace.store.state(KEY)["days"] == 30
        begin(workspace, 7)  # as the walk run again begins it, with the days it asked
        assert workspace.store.state(KEY)["days"] == 7


def test_a_list_the_cap_cut_and_a_person_rejected_whole_ends_the_first_run(tmp_path: Path) -> None:
    root = lay_out_workspace(tmp_path, budget="  first_run_usd: 0.001\n", knowledge=True)
    with open_it(root, Script({"things/curator": list(ADMITS)}, spend=200_000)) as workspace:
        run(workspace, choose=None)  # off a terminal: the list the cap cut waits
        workspace.call(YOU, "decide", {"reject": [p.id for p in proposals(workspace.store, "waiting")]})
        assert run(workspace, choose=None) is not None
        assert not in_first_run(workspace) and distill_line(workspace) == ""


def test_a_first_run_an_older_cerebro_left_declined_is_read_by_distill(tmp_path: Path) -> None:
    with open_it(lay_out_workspace(tmp_path), Script({})) as workspace:
        workspace.store.set_state(KEY, {"status": "declined", "at": "2026-11-17T09:00:00Z"})  # no days kept
        workspace.run_once(agents=False)


def test_a_curator_the_cap_cut_at_discovery_is_not_asked_after_the_decision(tmp_path: Path) -> None:
    root = lay_out_workspace(tmp_path, budget="  first_run_usd: 0.001\n", knowledge=True)
    script = Script({"things/curator": list(ADMITS), "topics/curator": list(TOPIC)}, spend=200_000)
    with open_it(root, script) as workspace:
        out = run(workspace, choose=Choices.starter)
        assert out is not None and out.result is not None and "topics/curator" not in script.ran
        assert "topics/curator" in workspace.store.state(KEY)["cut"]
        assert workspace.run_once().skipped["topics/curator"].startswith("the first run's budget cut it")
        assert "topics/curator" not in script.ran


# -- the first run is not skipped by accident ----------------------------------------------------------------------


BY_NAME = [("admit", {"article": "things/alder-works",
                      "frontmatter": {"title": "Alder Works", "identity": {"domain": ["alder.example"]}},
                      "reason": "Two calls in November, last 2026-11-10."})]


def test_agents_run_on_a_curator_of_a_new_workspace_proposes_into_the_first_run_and_does_not_skip_it(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    script = Script({"things/curator": list(BY_NAME)})
    monkeypatch.setattr(cli, "open_workspace", lambda root: open_it(root, script))
    root = lay_out_workspace(tmp_path)
    ran = CliRunner().invoke(main, ["agents", "run", "things/curator", "--workspace", str(root)])
    assert ran.exit_code == 0, ran.output
    said = ran.output.splitlines()
    assert said[-2].startswith("waiting   the workspace's first run is under way, so what a curator proposes is a row")
    assert said[-1].startswith("note     a run by hand is not held to the first run's budget.first_run_usd")
    with open_it(root, script) as workspace:
        assert articles(workspace) == [] and [p.status for p in proposals(workspace.store)] == ["waiting"]
        session = workspace.store.state(KEY)
        assert session["status"] == "discovering" and len(session["runs"]) == 1  # begun, and its run counted
    waits = CliRunner().invoke(main, ["serve", "--once", "--workspace", str(root)])
    assert waits.exit_code == 2 and "    [ ] Alder Works  things" in waits.output.splitlines()  # what it filed


def test_a_persons_own_admit_lands_and_the_first_run_still_begins_for_the_curators(tmp_path: Path) -> None:
    with open_it(lay_out_workspace(tmp_path), Script({"things/curator": list(ADMITS)})) as workspace:
        told = workspace.tell(YOU, "Hooli is a customer of ours.", target="things/hooli", as_="proposal", kind="admit")
        assert told.proposals and [(p.by, p.status) for p in proposals(workspace.store)] == [(YOU, "accepted")]
        assert articles(workspace) == []  # accepted as sent: its curator carries it out
        assert in_first_run(workspace)  # and the curators' first run is still to come
        out = run(workspace, choose=None)  # the curator's discovery run carries it out, and its own admits wait
        assert out is not None and out.waits and articles(workspace) == ["things/hooli"]
        assert workspace.store.article("things/hooli").identity.admitted_by == YOU
        assert {p.target for p in proposals(workspace.store, "waiting")} == {"things/alder-works", "things/birch-yard"}


# -- the list as shown and the estimate ----------------------------------------------------------------------------


CALLS = "---\nauthority: { admit: true, archive: true, merge: true, split: true }\nevidence:\n  - query: { from: facts }\nheartbeat: [daily]\n---\n\nKeep the calls.\n"


HOOLI = {"article": "things/hooli", "frontmatter": {"title": "Hooli", "identity": {"domain": ["hooli.example"]}},
         "reason": "On two calls this month."}


OWN_HOOLI = {**HOOLI, "frontmatter": {"title": "Hooli", "identity": {"domain": ["hooli.example"], "ref": ["001H"]}}}


class Answers(Script):
    """A script whose things curator, asked again, takes up each row another curator filed that it is shown."""

    def run(self, agent: Agent, evidence: list[Evidence], tools: list[Any], budget: Budget) -> Run:
        if agent.id == "things/curator" and agent.id in self.ran:
            ids = [item.key.removeprefix("proposal:") for entry in evidence for item in entry.items
                   if item.key.startswith("proposal:")]
            self.calls[agent.id] = [("admit", {**OWN_HOOLI, "proposals": ids, "reason": "Visits named it twice."})] \
                if ids else []
        return super().run(agent, evidence, tools, budget)


@pytest.mark.usefixtures("every_curator_weighs")
def test_a_curator_answers_what_another_curator_proposed_for_its_collection_before_the_list_shows(
        tmp_path: Path) -> None:
    from cerebro.first_run import ANSWERING

    root = lay_out_workspace(tmp_path)
    (root / "agents" / "visits").mkdir(parents=True)
    (root / "agents" / "visits" / "curator.md").write_text(CALLS)
    theirs = {**HOOLI, "frontmatter": {"title": "Hooli Inc", "identity": {"name": ["Hooli Inc"]}}}
    script = Answers({"things/curator": [("admit", OWN_HOOLI)], "visits/curator": [("admit", theirs)]})
    events: list[Any] = []
    _, say = said()
    with open_it(root, script) as workspace:
        run(workspace, choose=None, say=say, on=events.append)
        assert sorted(script.ran) == ["things/curator", "things/curator", "visits/curator"]  # none proposed for visits
        assert [e.why for e in events if e.kind == "start" and e.key == "things/curator"][-1] == ANSWERING  # as drawn
        assert [e.text for e in events if e.stage == "discover" and e.kind == "end" and e.key == "things/curator"] == [
            "proposed 1"] * 2  # each round's row
        assert [e.total for e in events if e.stage == "discover" and e.kind == "open"] == [2, 1]  # each round opens
        # its answer shows what it resolves, and the row it resolves is no item of its own, nor counted
        left = run(workspace, choose=lambda pile: Choices(leave=[row.id for row in pile.rows()]))
        assert left is not None and left.after == [  # two proposals for one article, as the list counts it
            "1 proposed article is waiting for your review. Run cerebro review, or ask your agent what is waiting."]
        assert [[q.by.name for q in item.resolves] for item in workspace.review(YOU)] == [[], ["visits/curator"]]
        assert workspace.awaiting() == 2
        run(workspace, choose=lambda pile: Choices(accept=[[row.id] for row in sorted(  # each a line apart, theirs first
            pile.rows(), key=lambda row: row.agent != "visits/curator")]))
        hooli = workspace.store.article("things/hooli")
        assert hooli is not None and hooli.identity.keys == {"domain": ["hooli.example"], "ref": ["001H"],
                                                             "name": ["Hooli Inc"]}
        assert proposals(workspace.store, "waiting") == []


@pytest.mark.usefixtures("every_curator_weighs")
def test_a_curator_shown_another_curators_row_as_discovery_began_is_not_asked_again_for_it(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    script = Script({"visits/curator": [("admit", HOOLI)]})
    monkeypatch.setattr(cli, "open_workspace", lambda root: open_it(root, script))
    root = lay_out_workspace(tmp_path)
    (root / "agents" / "visits").mkdir(parents=True)
    (root / "agents" / "visits" / "curator.md").write_text(CALLS)
    assert CliRunner().invoke(main, ["agents", "run", "visits/curator", "--workspace", str(root)]).exit_code == 0
    with open_it(root, script) as workspace:
        run(workspace, choose=None)
        assert script.ran.count("things/curator") == 1  # its first round showed it the row


def test_the_path_of_a_proposal_folded_into_an_accepted_row_under_another_name_leads_to_the_article_it_made(
        tmp_path: Path) -> None:
    root = lay_out_workspace(tmp_path)
    (root / "agents" / "visits").mkdir(parents=True)
    (root / "agents" / "visits" / "curator.md").write_text(CALLS)
    cedar = [("admit", {"article": "things/cedar-mill", "frontmatter": {"title": "Cedar Mill", "identity": {"domain": ["cedar.example"], "name": ["Cedar Mill"]}},
                        "reason": "One call. (you own (crm))"}),
             ("admit", {"article": "things/cedar", "frontmatter": {"title": "Cedar"},
                        "reason": "On one call. (calls in your notes)"})]

    def choose(pile: Pile) -> Choices:  # one article, as a model groups two names of one thing
        rows = {row.name: row.id for row in pile.rows()}
        return Choices(accept=[[rows["Cedar Mill"], rows["Cedar"]]],
                       leave=[id for name, id in rows.items() if name not in ("Cedar Mill", "Cedar")])

    with open_it(root, Script({"things/curator": [*ADMITS, *cedar]}),
                 [*RECORDS, account("001D", "Cedar Mill", "cedar.example")]) as workspace:
        run(workspace, choose=choose)
        workspace.store.create(Identity("visits/v1", "visits", "V1"))
        workspace.store.set_field("visits/v1", "linked", Property(["things/cedar"], YOU, "2026-11-18T09:00:00Z"))
        assert [a.identity.id for a in workspace.query(YOU, "visits", {"linked": "things/cedar-mill"}).items] == ["visits/v1"]
        read = workspace.read(YOU, ["things/cedar-mill", "things/cedar"])
        assert [a.identity.id for a in read.articles] == ["things/cedar-mill"] and read.missing == []
        assert read.linked_from["things/cedar-mill"] == [{"count": 1, "query": {"from": "visits",
                                                                                 "linked": "things/cedar-mill"}}]
        workspace.act(YOU, "admit", {"article": "things/cedar", "reason": "its own"})
        assert [a.identity.id for a in workspace.query(YOU, "visits", {"linked": "things/cedar-mill"}).items] == []


CEDAR = [("admit", {"article": "things/cedar-mill",
                    "frontmatter": {"title": "Cedar Mill", "identity": {"domain": ["cedar.example"], "name": ["Cedar Mill"]},
                                    "linked": ["things/alder-works"]}, "reason": "One call. (you own (crm))"}),
         ("admit", {"article": "things/cedar",
                    "frontmatter": {"title": "Cedar", "identity": {"domain": ["cedarco.example"], "name": ["Cedar"]},
                                    "aliases": ["Cedar Co"], "linked": ["things/birch-yard"]},
                    "reason": "On one call. (calls in your notes)"})]
CEDARS = [*RECORDS, account("001D", "Cedar Mill", "cedar.example"), account("001E", "Cedar", "cedarco.example")]


def cedar_as_one(pile: Pile) -> Choices:
    """One article of the two Cedar rows, as a model groups two names of one thing."""
    rows = {row.name: row.id for row in pile.rows()}
    return Choices(accept=[[rows["Cedar Mill"], rows["Cedar"]]],
                   leave=[id for name, id in rows.items() if name not in ("Cedar Mill", "Cedar")])


def test_rows_ticked_as_one_article_make_it_as_the_lead_row_states_with_every_rows_keys_and_close_with_its_yes(
        tmp_path: Path) -> None:
    from cerebro.identity import redirects

    with open_it(lay_out_workspace(tmp_path), Script({"things/curator": [*ADMITS, *CEDAR]}), CEDARS) as workspace:
        run(workspace, choose=cedar_as_one)
        made = workspace.store.article("things/cedar-mill")
        assert made is not None and made.identity.aliases == []  # as the lead row states it, but for its keys
        assert made.properties["linked"].value == ["things/alder-works"]
        assert made.identity.keys == {"domain": ["cedar.example", "cedarco.example"], "name": ["Cedar Mill", "Cedar"]}
        assert redirects(workspace.store)["things/cedar"] == "things/cedar-mill"
        assert [p.status for p in proposals(workspace.store) if p.target == "things/cedar"] == ["accepted"]
        assert workspace.store.article("things/cedar") is None


def test_rows_ticked_as_one_article_whose_lead_row_fails_leave_no_path_leading_to_it(tmp_path: Path) -> None:
    from cerebro.identity import redirects

    def choose(pile: Pile) -> Choices:
        workspace.store.create(Identity("things/cedar-mill", "things", "Cedar Mill"))  # made meanwhile
        return cedar_as_one(pile)

    with open_it(lay_out_workspace(tmp_path), Script({"things/curator": [*ADMITS, *CEDAR]}), CEDARS) as workspace:
        run(workspace, choose=choose)
        assert "things/cedar" not in redirects(workspace.store)
        assert [p.status for p in proposals(workspace.store) if p.target.startswith("things/cedar")] == ["waiting"] * 2


def test_the_writers_estimate_uses_a_writers_own_budget(tmp_path: Path) -> None:
    from cerebro.budget import run_estimate
    from cerebro.models import ModelSpec, cost
    from cerebro.models import TokenCount as Tokens

    root = lay_out_workspace(tmp_path)
    (root / "agents" / "things" / "article.md").write_text(ARTICLE.replace(
        "heartbeat: [change]\n", "heartbeat: [change]\nbudget: { tokens_per_run: 3300 }\n"))
    with open_it(root, Script({"things/curator": list(ADMITS)})) as workspace:
        run(workspace, choose=None)
        one = cost("fireworks", "glm-5p3", Tokens(input_tokens=3_000, output_tokens=300))  # half the default run
        assert run_estimate(workspace.store, "things/article", workspace.model_of(workspace.agent("things/article")), 3300) \
            == Priced(one, True)
        unknown = run_estimate(workspace.store, "things/article", ModelSpec("fireworks", "no-such-model", None, "compilation"))
    assert unknown == Priced(unpriced=("fireworks no-such-model",))


# -- review --accept-from accepts what the list showed ------------------------------------------------------------------


def test_review_accept_from_accepts_what_the_list_showed_and_says_how_many_newer_rows_wait(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from cerebro.clock import stamp
    from cerebro.records import Proposal, propose

    root, script = lay_out_workspace(tmp_path), Script({"things/curator": list(ADMITS)})
    monkeypatch.setattr(cli, "open_workspace", lambda root: open_it(root, script))
    assert CliRunner().invoke(main, ["serve", "--once", "--workspace", str(root)]).exit_code == 2
    with open_it(root, script) as workspace:  # a row the curator filed after the list was shown
        later = Proposal(id="p_newer000001", kind="article.admit", target="things/hooli",
                         by=Caller("things/curator", "agent"), at=stamp(NOW + timedelta(hours=1)),
                         payload={"name": "Hooli", "keys": {"domain": ["hooli.example"]}}, reason="Asked for a quote.")
        propose(workspace.store, later)
    decided = CliRunner().invoke(main, ["review", "--accept-from", "agents/things/curator.md", "--workspace",
                                        str(root)])
    assert decided.exit_code == 0, decided.output
    out = decided.output.splitlines()
    assert sum(line.startswith("Accepted p_") for line in out) == 2
    assert out[-1] == ("waiting   1 newer proposal from the same agent still awaits review, filed after the first run's "
                       "list was shown: run cerebro serve --once to see the list as it stands, or cerebro review")
    with open_it(root, script) as workspace:
        assert [p.id for p in proposals(workspace.store, "waiting")] == ["p_newer000001"]


def test_review_accept_from_takes_a_first_list_a_later_pass_filed_as_its_line_says(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, script, clock = lay_out_workspace(tmp_path, knowledge=True), Script({"things/curator": list(ADMITS)}), [NOW]

    def opened(root: Path) -> Cerebro:
        workspace = Cerebro(root, agent_run=script, extraction=FakeExtraction(), clock=lambda: clock[0],
                            connectors=[FakeConnector("crm", list(RECORDS))])
        script.store = workspace.store
        return workspace

    with opened(root) as workspace:
        run(workspace, choose=Choices.starter)  # the topics curator, asked late, proposes nothing
        script.calls["topics/curator"] = list(TOPIC)
        clock[0] = NOW + timedelta(days=1, hours=1)
        warned = workspace.run_once(scheduled=True).warnings  # its daily run files its first list
    assert any("review --accept-from agents/topics/curator.md" in line for line in warned), warned
    monkeypatch.setattr(cli, "open_workspace", opened)
    decided = CliRunner().invoke(main, ["review", "--accept-from", "agents/topics/curator.md", "--workspace",
                                        str(root)])
    assert decided.exit_code == 0 and decided.output.startswith("Accepted p_"), decided.output


NEWER = ("p_newer000001", "p_newer000002", "p_newarch0001")


@pytest.mark.parametrize("flag", ["--accept-from", "--reject-from"])
@pytest.mark.parametrize("extra", [(), ("--accept", "p_newer000001"), ("--reject", "p_newer000001"),
                                   ("--accept", "p_newer000001", "--reject", "p_newer000002"),
                                   ("--accept", "p_newarch0001"), ("--reject", "p_newarch0001,p_newer000002"),
                                   ("--accept", "p_newer000001,p_newer000002,p_newarch0001")])
def test_the_newer_line_counts_every_newer_proposal_of_the_curator_still_waiting_once_the_line_lands(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flag: str, extra: tuple[str, ...]) -> None:
    """Of any kind, an archive among them, and none the same line decided."""
    from cerebro.clock import stamp
    from cerebro.records import Proposal, propose

    root, script = lay_out_workspace(tmp_path), Script({"things/curator": list(ADMITS)})
    monkeypatch.setattr(cli, "open_workspace", lambda root: open_it(root, script))
    assert CliRunner().invoke(main, ["serve", "--once", "--workspace", str(root)]).exit_code == 2
    by, later = Caller("things/curator", "agent"), stamp(NOW + timedelta(hours=1))
    with open_it(root, script) as workspace:  # rows the curator filed after the list was shown
        workspace.store.create(Identity("things/old", "things", "Old"))  # what the archive closes
        for id, name in (("p_newer000001", "Hooli"), ("p_newer000002", "Vandelay")):
            propose(workspace.store, Proposal(id=id, kind="article.admit", target=f"things/{name.lower()}", by=by,
                                          at=later, payload={"name": name, "keys": {}}, reason="Came up twice."))
        propose(workspace.store, Proposal(id="p_newarch0001", kind="article.archive", target="things/old", by=by,
                                      at=later, reason="Quiet for a year."))
    decided = CliRunner().invoke(main, ["review", flag, "agents/things/curator.md", *extra, "--workspace", str(root)])
    assert decided.exit_code == 0, decided.output
    with open_it(root, script) as workspace:
        waiting = [p.id for p in proposals(workspace.store, "waiting") if p.id in NEWER]
    out = decided.output.splitlines()
    if not waiting:
        assert not out[-1].startswith("waiting"), out
        return
    n = len(waiting)
    assert out[-1] == (f"waiting   {n} newer proposal{'s' if n > 1 else ''} from the same agent{'s' if n > 1 else ''} "
                       f"still await{'' if n > 1 else 's'} review, filed after the first run's list was shown: run cerebro "
                       "serve --once to see the list as it stands, or cerebro review"), (waiting, out)


# -- where the first run applies --------------------------------------------------------------------------------------


def test_a_workspace_with_no_curator_or_one_a_library_call_runs_has_no_first_run(tmp_path: Path) -> None:
    (tmp_path / "plain").mkdir()
    (tmp_path / "plain" / "settings.yaml").write_text("{}\n")
    with open_it(tmp_path / "plain", Script()) as workspace:
        assert not in_first_run(workspace) and run(workspace, choose=None) is None
    by_name = [("admit", {"article": "things/alder-works",
                          "frontmatter": {"title": "Alder Works", "identity": {"domain": ["alder.example"]}},
                          "reason": "Two calls in November."})]
    script = Script({"things/curator": by_name})
    with open_it(lay_out_workspace(tmp_path / "library"), script) as workspace:
        workspace.run_once()  # a library pass admits under the curator's authority and begins no first run
        assert workspace.store.state(KEY) is None and "things/alder-works" in articles(workspace)
        assert not in_first_run(workspace)


def test_a_long_lived_serve_off_a_terminal_holds_the_list_says_so_once_and_goes_on_holding_what_sources_list(
        tmp_path: Path) -> None:
    now = [NOW]
    crm = FakeConnector("crm", list(RECORDS))
    note = replace(account("001D", "Hooli", "hooli.example"))  # a record a normal pass would extract
    passes: list[Any] = []

    def sleep(seconds: float) -> None:  # past the source's freshness window, so each pass checks it again
        now[0] += timedelta(minutes=20)
        if len(passes) == 1:
            crm.add(note)

    script = Script({"things/curator": list(ADMITS)})
    with Cerebro(lay_out_workspace(tmp_path), agent_run=script, extraction=FakeExtraction(),
                 clock=lambda: now[0], connectors=[crm]) as workspace:
        script.store = workspace.store
        count = run_forever(workspace, interval=30, stop=lambda: len(passes) >= 3, sleep=sleep, on_pass=passes.append)
        assert count == 3 and all(p.compiled == [] for p in passes) and articles(workspace) == []  # no exit, no spin
        said = [w for p in passes for w in p.warnings if w.startswith("the first run's list")]
        assert len(said) == 1 and said[0] == passes[0].warnings[-1]  # said once, on the pass that found it so
        assert said[0].startswith("the first run's list: 2 admit proposals for 2 articles awaiting review")
        assert "cerebro review --accept-from agents/things/curator.md" in said[0]
        assert "A client with a person token can decide them over MCP or the JSON API with decide." in said[0]
        assert passes[1].listed == {"crm": 1}  # the source was checked again, and what it listed is kept unread
        assert "001D" in {r.id for r in workspace.store.unread("crm")}
        first, *rest = proposals(workspace.store, "waiting")
        workspace.decide(YOU, reject=[first.id])  # part of it decided: what the line says changes, so it is said again
        run_forever(workspace, interval=30, stop=lambda: len(passes) >= 4, sleep=sleep, on_pass=passes.append)
        assert passes[3].warnings[-1].startswith("the first run's list: 1 admit proposal for 1 article awaiting review")
        workspace.decide(YOU, accept=[p.id for p in rest])  # as a person's token would over the API
        run_forever(workspace, interval=30, stop=lambda: len(passes) >= 5, sleep=sleep, on_pass=passes.append)
        assert passes[4].compiled == [rest[0].target] and articles(workspace) == [rest[0].target]


def test_distill_in_a_first_run_reads_nothing_before_its_build_though_a_person_admitted_an_article_and_says_so(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    held = account("n1", "Kestrel Foods", "kestrel.example", at="2026-10-01T09:00:00Z")  # past the preview's days
    crm, extraction = FakeConnector("crm", [*RECORDS, held]), FakeExtraction()
    script = Script({"things/curator": list(ADMITS)})
    monkeypatch.setattr(cli, "open_workspace", lambda root: Cerebro(root, agent_run=script, extraction=extraction,
                                                                clock=lambda: NOW, connectors=[crm]))
    root = lay_out_workspace(tmp_path)
    assert CliRunner().invoke(main, ["serve", "--once", "--workspace", str(root)]).exit_code == 2
    keyed(root, "things/larkspur-media", {"domain": ["larkspur.example"]})  # a person's own admit
    crm.add(replace(account("n2", "Larkspur Media", "larkspur.example")))  # new, and an article has its key
    distilled = CliRunner().invoke(main, ["distill", "--workspace", str(root)])
    assert distilled.exit_code == 0, distilled.output
    assert extraction.facts() == []  # its articles' records wait for the build, so a curator reads no fact
    assert distilled.output.splitlines()[-1] == (
        "waiting   a first run is waiting, and no record from a source is read into facts until its list is decided: "
        "run cerebro serve --once at a terminal, or decide it with cerebro review")


def test_distill_before_any_first_run_reads_nothing_as_a_first_run_begun_now_would_not(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    held = account("n1", "Kestrel Foods", "kestrel.example", at="2026-10-01T09:00:00Z")  # before the 14 days
    crm, extraction = FakeConnector("crm", [*RECORDS, held]), FakeExtraction()
    monkeypatch.setattr(cli, "open_workspace", lambda root: Cerebro(root, agent_run=Script({"things/curator": []}),
                                                                extraction=extraction, clock=lambda: NOW,
                                                                connectors=[crm]))
    distilled = CliRunner().invoke(main, ["distill", "--workspace", str(lay_out_workspace(tmp_path))])
    assert distilled.exit_code == 0, distilled.output
    assert extraction.facts() == []  # as serve would, which begins one
    assert "no record from a source is read into facts until its list is decided" in distilled.output.splitlines()[-1]


def test_a_curators_discovery_run_is_its_schedules_run_so_a_pass_the_same_day_does_not_run_it_again(
        tmp_path: Path) -> None:
    script = Script({"things/curator": list(ADMITS)})
    with open_it(lay_out_workspace(tmp_path), script) as workspace:
        out = run(workspace, choose=Choices.starter)  # its discovery: the yes made what it proposed
        assert out is not None and not in_first_run(workspace) and script.ran.count("things/curator") == 1
        done = run_pass(workspace)  # a second serve --once, the same day
        assert script.ran.count("things/curator") == 1
        assert done.skipped["things/curator"].startswith("heartbeat is daily: it ran this period")
    later = Script()
    with Cerebro(tmp_path, agent_run=later, extraction=FakeExtraction(), clock=lambda: NOW + timedelta(days=1),
                 connectors=[FakeConnector("crm", list(RECORDS))]) as workspace:
        run_pass(workspace)  # the next day its period has passed, so it runs on its schedule
        assert later.ran.count("things/curator") == 1


