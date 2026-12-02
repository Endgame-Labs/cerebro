"""A run by hand cut short by a caller's archive lands nothing, and an agent's admit of a merged article is listed
as what it does, and its curator carries out the yes. Fakes only."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_archive_admit import YOU, _articles, _settled
from test_archive_command import Workspace, carry

X = ("things/x", "X Thing", {"domain": ["x.example"]})
CAFE = ("things/cafe", "Café Zoë", {})
NEW = "is a new article in the working set"


# -- every spelling of an article's path reads as the path


# -- a different subject spelled like an article in the working set gets its own


# -- the title of an article a merge folded away names the article it was merged into


def _merged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, archive_survivor: bool) -> Workspace:
    w = Workspace(tmp_path / "w", monkeypatch, "things")
    w.make("things/orion-rollout", "Orion Rollout", {"domain": ["orion.example"]})
    w.make("things/orion-program", "Orion Program", {"domain": ["program.example"], "alias": ["Hunter", "Op"]})
    _settled(w)
    with w.open() as workspace:  # the first article named stays, and the other leads to it
        workspace.tell(YOU, "merge with things/orion-rollout", target="things/orion-program", kind="article.merge")
        carry(workspace)
        assert workspace.store.article("things/orion-rollout").identity.status == "merged"
    if archive_survivor:
        w.archive("things/orion-program")
    return w


# -- a run by hand an archive cut short says it ran, what it cost, and that nothing landed


@pytest.mark.parametrize("command", [("agents", "run", "reports/weekly"), ("compile", "--article", "reports/weekly")])
def test_a_run_by_hand_cut_short_by_a_persons_archive_says_it_ran_and_nothing_landed(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: tuple[str, ...]) -> None:
    from test_archived_articles import Weekly
    from test_runner import cited

    from cerebro.fakes import ScriptedRun

    weekly = Weekly(tmp_path / "w", monkeypatch)
    weekly.pass_()
    with weekly.open() as workspace:
        before = [s.text for s in workspace.store.article("reports/weekly").compilations]
    counted = json.loads(weekly.command("status", "--json").output)["grounding"]
    told: list = []

    def writer(prompt: str):  # type: ignore[no-untyped-def]
        if not told:  # a caller archives the article, and the curator carries it out, while this writer runs on it
            with weekly.open() as other:
                told.append(other.act(YOU, "archive", {"article": "reports/weekly", "reason": "done with it"}))
        cite = cited(prompt)["Summary"].removeprefix("x ")  # three sentences, where the pass's text had one
        return {"Summary": f"The note moved {cite}. The review moved {cite}. The date moved {cite}."}

    weekly.run = ScriptedRun(writer)
    weekly.note(7)
    done = weekly.command(*command)
    assert told, "the writer never ran"
    assert done.exit_code == 0, done.output
    assert "Nothing to run" not in done.output, done.output
    [line] = done.output.splitlines()
    assert line.startswith("ran      reports/weekly: run "), line
    assert ", $" in line and "and nothing of it landed: a person archived reports/weekly while it ran" in line, line
    with weekly.open() as workspace:
        found = workspace.store.article("reports/weekly")
        assert found.identity.status == "archived" and [s.text for s in found.compilations] == before
    assert counted and json.loads(weekly.command("status", "--json").output)["grounding"] == counted  # as it was


def test_a_first_run_by_hand_that_wrote_nothing_on_an_article_archived_meanwhile_says_nothing_landed(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from test_archived_articles import Weekly

    from cerebro.fakes import ScriptedRun

    weekly = Weekly(tmp_path / "w", monkeypatch)
    told: list = []

    def writer(prompt: str) -> str:  # a caller archives the article while this writer runs on it, and it writes nothing
        with weekly.open() as other:
            told.append(other.act(YOU, "archive", {"article": "reports/weekly", "reason": "done with it"}))
        return ""

    weekly.run = ScriptedRun(writer, calls=[("override", {"field": "level", "value": "high"})])
    [line] = weekly.command("agents", "run", "reports/weekly").output.splitlines()
    assert told and "and nothing of it landed: a person archived reports/weekly while it ran" in line, line
    with weekly.open() as workspace:
        found = workspace.store.article("reports/weekly")
        assert found.compilations == [] and "level" not in found.properties  # not the field it set either
    assert not (weekly.root / "articles" / "reports" / "weekly.md").exists()  # an archived article has no copy


# -- an agent's admit of a merged article is listed as what it does, and its curator carries out the yes


@pytest.mark.parametrize("archive_survivor", [False, True])
def test_an_agents_admit_of_a_merged_article_is_listed_truly_and_its_curator_carries_out_the_yes(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, archive_survivor: bool) -> None:
    from cerebro.caller import Caller
    from cerebro.curate import close_moot, yes_left
    from cerebro.records import proposals, review

    w = _merged(tmp_path, monkeypatch, archive_survivor)
    with w.open() as workspace:
        workspace.tell(Caller("scout", "agent"), "Orion Rollout is back", target="things/orion-rollout",
                       kind="article.admit")
        [listed] = review(workspace.store, extraction=workspace.extraction)
        if archive_survivor:
            assert listed.change == ("things/orion-rollout was merged into things/orion-program, so "
                                     "things/orion-program joins the working set again"), listed.change
        else:
            assert listed.change == ("things/orion-rollout was merged into things/orion-program, which is in the "
                                     "working set already"), listed.change
        workspace.decide(YOU, accept=[listed.proposal.id])
        close_moot(workspace.store, ["things"])  # as a pass does before its curators run
        carry(workspace)
        assert proposals(workspace.store, "waiting") == [] and yes_left(workspace.store, "things") == []
    assert _articles(w) == {"things/orion-program": "active", "things/orion-rollout": "merged"}


