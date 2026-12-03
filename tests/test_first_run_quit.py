"""A list left with Escape or `q` says that nothing was recorded, a curator's first list that waits past the first run
comes up at the next run at a terminal, and the hand admit a list names is of a collection its rows were proposed to.
Fakes only: each curator's calls are scripted. Names are made up and neutral."""

from __future__ import annotations

from pathlib import Path

import click
import pytest
from click.testing import CliRunner
from test_first_run import (
    ADMITS,
    CURATOR,
    KNOWLEDGE,
    LATER,
    TOPIC,
    Script,
    articles,
    every_curator_weighs,  # noqa: F401  (a fixture)
    lay_out_workspace,
    open_it,
)

from cerebro import cli, first_run
from cerebro.first_run import Choices, Listed, Pile, Row, run
from cerebro.records import proposals

QUIT = 'Nothing recorded. Run again when you are ready, or admit one with cerebro admit {}/<slug> --title "<name>".'


def first_list_waits(root: Path, script: Script) -> None:
    """A first run built, then the passes after it, on which a curator that found nothing in the preview proposes:
    its first list waits."""
    lay_out_workspace(root, knowledge=True)
    (root / "agents" / "topics" / "curator.md").write_text(KNOWLEDGE.replace("[daily]", "[change, daily]"))
    with open_it(root, script, LATER) as workspace:
        run(workspace, choose=Choices.starter)
        workspace.run_once()  # reads past the preview
        workspace.run_once()  # the curator's evidence has moved: it proposes


def test_a_first_list_that_waits_comes_up_at_the_next_run_at_a_terminal_and_escape_records_nothing(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A run opens a curator's first list that waits, before its pass, at a terminal: Escape records nothing and runs
    no pass, off a terminal the pass goes on, and approving it lands its article."""
    script = Script({"things/curator": list(ADMITS), "topics/curator": list(TOPIC)})
    first_list_waits(tmp_path, script)
    monkeypatch.setattr(first_run, "_at_a_terminal", lambda: True)
    with open_it(tmp_path, script, LATER) as workspace:
        shown: list[Pile] = []
        ran = len(script.ran)
        out = run(workspace, choose=lambda pile: shown.append(pile))
        assert out is not None and out.quit and out.result is None and len(script.ran) == ran
        assert [listed.agent for listed in shown[0].lists] == ["topics/curator"] and shown[0].late
        assert out.lines == ["", QUIT.format("topics"), "", "1 proposal waiting · cerebro review",
                             "next      cerebro serve --once"]
        assert run(workspace, choose=None) is None  # off a terminal: the pass goes on and says the list waits
        out = run(workspace, choose=Choices.starter)
        assert out is not None and out.result is not None and "topics/renewals" in articles(workspace)
        assert not [p for p in proposals(workspace.store, "waiting") if p.by.name == "topics/curator"]


@pytest.mark.usefixtures("every_curator_weighs")  # alpha holds no record, and is asked all the same
def test_escape_names_a_collection_a_row_was_proposed_to_never_one_whose_curator_proposed_nothing(
        tmp_path: Path) -> None:
    """The hand admit is offered for the rows' own curators alone."""
    root = lay_out_workspace(tmp_path)
    (root / "agents" / "alpha").mkdir(parents=True)
    (root / "agents" / "alpha" / "curator.md").write_text(CURATOR)
    with open_it(root, Script({"things/curator": list(ADMITS), "alpha/curator": []})) as workspace:
        shown: list[Pile] = []
        out = run(workspace, choose=lambda pile: shown.append(pile))
        assert "alpha/curator" in [listed.agent for listed in shown[0].lists]  # asked, and proposed nothing
        assert out is not None and QUIT.format("things") in out.lines


def test_the_plain_accept_line_names_a_collection_a_row_was_proposed_to() -> None:
    pile = Pile([Listed("alpha/curator", "alpha", [], state="nothing"),
                 Listed("things/curator", "things", [Row("p_1", "things/curator", "things", "Alder Works")])])
    ran = CliRunner().invoke(click.command()(lambda: cli._accept_line(pile)), [], input="q\n")
    assert 'Accept admits the ticked ones, and the rest wait. Add with cerebro admit things/<slug> --title "<name>".' in ran.output


def test_off_a_terminal_a_waiting_first_list_is_never_asked_from_a_pipe_and_the_pass_goes_on(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A curator's first list opens only at a terminal or with --approve-suggested: --plain with its
    answers on a pipe would quit at the end of the input and never run its pass."""
    script = Script({"things/curator": list(ADMITS), "topics/curator": list(TOPIC)})
    first_list_waits(tmp_path, script)
    monkeypatch.setattr(first_run, "_at_a_terminal", lambda: False)
    asked: list[Pile] = []
    with open_it(tmp_path, script) as workspace:
        assert run(workspace, choose=lambda pile: asked.append(pile)) is None and asked == []
