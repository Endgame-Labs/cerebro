"""An article out of the working set, archived or merged away, is left to no agent however a run starts. Fakes
only: scripted runs, a fake connector, a fake extraction."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner
from test_archive_command import Workspace, carry
from test_archived_articles import Weekly
from test_runner import cited

from cerebro.agent import load_agent
from cerebro.caller import Caller
from cerebro.cli import main
from cerebro.curate import run_curator
from cerebro.fakes import ScriptedRun
from cerebro.records import Proposal, propose

YOU = Caller("you", "person")
AT = "2026-11-10T09:00:00Z"


def refused(replies: list[str], id: str) -> bool:
    """Whether the curator's one act was refused, naming the caller's archive of `id` by its proposal's id."""
    return len(replies) == 1 and f"'refused': 'a caller archived {id} in p_" in replies[0] and \
        "an admit of it is not done until a new fact or record about it arrives" in replies[0]


def _settled(w: Workspace, collection: str = "things") -> None:
    """A caller accepted an earlier admit of this curator, carried out, so its run is no first run."""
    with w.open() as workspace:
        first = next(a.identity.id for a in workspace.store.query(collection))
        propose(workspace.store, Proposal(id=f"p_in_{collection}", kind="article.admit", target=first,
                                      by=Caller(f"{collection}/curator", "agent"), at=AT, status="accepted",
                                      decided_by=YOU, decided_at=AT, applied={"at": AT, "article": first}))


def _curate(w: Workspace, calls: list[tuple[str, dict]], collection: str = "things"):  # type: ignore[no-untyped-def]
    curator = load_agent(w.root / "agents" / collection / "curator.md", w.root / "agents")
    with w.open() as workspace:
        done = run_curator(curator, lookup=workspace.lookup, store=workspace.store,
                           agent_run=ScriptedRun(lambda p: {}, calls), root=w.root, functions={},
                           agent_tools={}, clock=workspace.clock)
        return done, [e.text for e in done.run.transcript if e.role == "tool"]  # type: ignore[union-attr]


def _runs(workspace: Any, agent: str) -> list[str]:
    """The runs of `agent`, each once: a run's row is written again as what grounding said of it is kept."""
    return list(dict.fromkeys(r.data["run"] for r in workspace.store.rows("agent-runs") if r.data["agent"] == agent))


def _articles(w: Workspace, collection: str = "things") -> dict[str, str]:
    with w.open() as workspace:
        return {a.identity.id: a.identity.status for a in workspace.store.query(collection)}


# -- a fixed agent's article a real merge folded away is left alone

def _merged_weekly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Weekly:
    """reports/weekly written once, then merged by a caller into reports/hub, the first article named."""
    from cerebro.article import Identity

    weekly = Weekly(tmp_path / "w", monkeypatch)
    assert weekly.pass_().compiled == ["reports/weekly"]
    with weekly.open() as workspace:
        workspace.store.create(Identity("reports/hub", "reports", "Hub", {"alias": ["a", "b", "c"]}, "active", YOU, AT,
                                    "kept"))
        workspace.tell(YOU, "merge with reports/weekly", target="reports/hub", kind="article.merge")
        carry(workspace)
        assert workspace.store.article("reports/weekly").identity.status == "merged"
    return weekly


def test_a_pass_leaves_alone_a_fixed_agents_article_a_real_merge_folded_away(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    weekly = _merged_weekly(tmp_path, monkeypatch)
    weekly.note(7)
    later = weekly.pass_()
    assert later.compiled == [] and not later.failed, later
    assert later.skipped["reports/weekly"] == "reports/weekly is out of the working set, left alone"
    with weekly.open() as workspace:
        assert len(_runs(workspace, "reports/weekly")) == 1  # only the run before the merge
        assert workspace.store.article("reports/weekly").identity.status == "merged"


@pytest.mark.parametrize("args", [("agents", "run", "reports/weekly"), ("compile", "--article", "reports/weekly")])
def test_a_run_by_hand_of_a_fixed_agent_whose_article_was_merged_away_runs_nothing(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, args: tuple[str, ...]) -> None:
    weekly = _merged_weekly(tmp_path, monkeypatch)
    told = weekly.command(*args)
    assert told.exit_code == 0, told.output
    assert told.output == "Nothing to run. reports/weekly is out of the working set, left alone.\n"
    with weekly.open() as workspace:
        assert len(_runs(workspace, "reports/weekly")) == 1


# -- every way a run starts leaves an archived article alone

def test_compile_of_one_archived_article_runs_no_agent_and_says_so(tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    weekly = Weekly(tmp_path / "w", monkeypatch)
    weekly.pass_()
    weekly.carried("archive", "reports/weekly")
    weekly.note(7)
    told = weekly.command("compile", "--article", "reports/weekly")
    assert told.exit_code == 0, told.output
    assert told.output == "Nothing to run. reports/weekly is archived, left alone.\n"
    with weekly.open() as workspace:
        assert len(_runs(workspace, "reports/weekly")) == 1
        assert workspace.store.article("reports/weekly").identity.status == "archived"


def test_the_compile_of_one_article_itself_runs_no_agent_on_an_article_out_of_the_working_set(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The check sits inside the compile of one article, so no caller can go around it: a collection's
    agent named on an archived article of it runs nothing either."""
    w = Workspace(tmp_path / "w", monkeypatch, "things")
    (w.root / "agents" / "things" / "article.md").write_text(
        "---\nevidence:\n  - query: { from: facts }\nheartbeat: [change]\n---\n\n# Output\n\n## Summary\n")
    w.make("things/blue-widget", "Blue Widget")
    w.archive("things/blue-widget")
    from cerebro import Cerebro

    with Cerebro(w.root, extraction=w.extraction, agent_run=ScriptedRun(lambda p: {"Summary": "x"}),
                 connectors=[]) as workspace:
        compiled = workspace.compile(workspace.agent("things/article"), this="things/blue-widget", scheduled=True)
        assert compiled.run is None and compiled.skipped and not compiled.runs
        assert compiled.left_alone == "things/blue-widget is archived, left alone"
        assert _runs(workspace, "things/article") == []
    told = CliRunner().invoke(main, ["compile", "--article", "things/blue-widget", "--workspace",
                                     str(w.root)])
    assert told.exit_code == 0 and told.output == "Nothing to run. things/blue-widget is archived, left alone.\n"


# -- a collection's agent whose articles are all archived is told what is true

def test_a_collection_agent_whose_articles_are_all_archived_has_nothing_to_run_and_no_failure(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = Workspace(tmp_path / "w", monkeypatch, "things")
    (w.root / "agents" / "things" / "article.md").write_text(
        "---\nevidence:\n  - query: { from: facts }\nheartbeat: [change]\n---\n\nWrite about the thing.\n")
    w.make("things/blue-widget", "Blue Widget")
    w.archive("things/blue-widget")
    told = CliRunner().invoke(main, ["agents", "run", "things/article", "--workspace", str(w.root)])
    assert told.exit_code == 0, told.output
    assert told.output == "Nothing to run. things/blue-widget is out of the working set, left alone.\n"
    w.make("things/red-widget", "Red Widget")
    w.archive("things/red-widget")
    told = CliRunner().invoke(main, ["agents", "run", "things/article", "--workspace", str(w.root)])
    assert told.exit_code == 0 and told.output == "Nothing to run. 2 articles out of the working set left alone.\n"
    from cerebro import Cerebro

    with Cerebro(w.root, extraction=w.extraction, agent_run=ScriptedRun(lambda p: {"Summary": "x"}),
                 connectors=[]) as workspace:
        passed = workspace.run_once()
    assert passed.skipped["things/article"] == "2 articles out of the working set left alone", passed.skipped
    assert not passed.failed


# -- an archive carried out while a writer runs: what it wrote does not land

def test_an_archive_carried_out_while_a_writer_runs_lands_nothing_of_that_run(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    weekly = Weekly(tmp_path / "w", monkeypatch)
    weekly.pass_()
    with weekly.open() as workspace:
        before = [s.text for s in workspace.store.article("reports/weekly").compilations]
    said: list = []

    def writer(prompt: str):  # type: ignore[no-untyped-def]
        if not said:  # a caller archives the article, and the curator carries it out, while this writer runs on it
            with weekly.open() as other:
                said.append(other.tell(YOU, "archive reports/weekly", target="reports/weekly", kind="article.archive"))
                carry(other)
        return cited(prompt)

    weekly.run = ScriptedRun(writer)
    weekly.note(7)
    passed = weekly.pass_()
    assert said, "the writer never ran"
    assert passed.compiled == [] and not passed.failed, passed
    assert passed.skipped["reports/weekly"] == "reports/weekly is archived, left alone"
    with weekly.open() as workspace:
        found = workspace.store.article("reports/weekly")
        assert found.identity.status == "archived"
        assert [s.text for s in found.compilations] == before
