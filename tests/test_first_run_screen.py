"""A first run on a terminal shows what it is doing: the sources read on a live step whose
sub-lines count what each listed, each curator of a round on a step of its own, queued, reviewing, then resolved to
what it proposed or why it failed, the approval on a step that resolves to what it admitted, and the build in the
pass's region, with a distill pass's records counted as it goes and a failure wrapped under its row. The clock is
driven by hand and the spinner stands still, so each frame is the same on every run."""

from __future__ import annotations

import re
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from test_first_run import every_curator_weighs  # noqa: F401  (a fixture)
from test_output import Terminal, env

from cerebro.first_run import ANSWERING, REVIEWING
from cerebro.output import Printer, strip_escapes
from cerebro.progress import FirstRunScreen, LiveProgress
from cerebro.runner import PassResult, Progress

CHECKS = Path(__file__).resolve().parents[1] / "checks"


def screen_of(drawn: str) -> str:
    """What a terminal shows after drawn: each \\r goes to the line's start, \\x1b[K clears the rest of it, \\x1b[A
    goes up one, as the printer's live lines use them, with every style dropped."""
    rows: list[str] = [""]
    row = col = 0
    for token in re.findall(r"\x1b\[[0-9;?]*[A-Za-z]|\r|\n|[^\x1b\r\n]+", drawn):
        if token == "\r":
            col = 0
        elif token == "\n":
            row, col = row + 1, 0
            if row == len(rows):
                rows.append("")
        elif token == "\x1b[K":
            rows[row] = rows[row][:col]
        elif token.startswith("\x1b[") and token.endswith("A"):
            row = max(row - int(token[2:-1] or 1), 0)
        elif token == "\x1b[J":  # the rest of the screen cleared, from the cursor
            rows[row] = rows[row][:col]
            del rows[row + 1:]
        elif token.startswith("\x1b["):
            continue
        else:
            rows[row] = rows[row][:col].ljust(col) + token + rows[row][col + len(token):]
            col += len(token)
    while rows and not rows[-1]:
        rows.pop()
    return "\n".join(rows)


def still(width: int = 100) -> tuple[FirstRunScreen, Terminal, list[float]]:
    """A first run's screen on a styled terminal whose clock stands until the test moves it."""
    clock = [0.0]
    stream = Terminal()
    p = Printer(stream, stream, getenv=env(TERM="xterm-256color").get, dark=True, width=lambda: width,
                now=lambda: clock[0], tick=3600)
    return FirstRunScreen(p, sources=["north", "east", "local", "west"], now=lambda: clock[0],
                          ticking=False, height=lambda: 60), stream, clock


# ---- listing the sources ---------------------------------------------------------------------------------------------


def test_listing_the_sources_counts_every_source_in_name_order_and_collapses_to_what_it_listed() -> None:
    # four sources: every source from the start, 0 included, in
    # name order whichever lists first, redrawn as each lists, collapsed to one line that counts what it listed
    screen, out, _ = still()
    screens = []
    screen(Progress("read", "start"))
    screens.append(screen_of(out.getvalue()))
    for name, n in (("north", 524), ("local", 0), ("west", 0), ("east", 25)):
        screen(Progress("check", "start", name))
        screen(Progress("check", "end", name, mark="done", total=n))
        screens.append(screen_of(out.getvalue()))
    screen(Progress("read", "end", total=549))
    screens.append(screen_of(out.getvalue()))
    assert screens == [
        "⠋ Listing sources  0.0s\n    east: 0 records\n    local: 0 records\n    north: 0 records\n    west: 0 records",
        "⠋ Listing sources  0.0s\n    east: 0 records\n    local: 0 records\n    north: 524 records\n    west: 0 records",
        "⠋ Listing sources  0.0s\n    east: 0 records\n    local: 0 records\n    north: 524 records\n    west: 0 records",
        "⠋ Listing sources  0.0s\n    east: 0 records\n    local: 0 records\n    north: 524 records\n    west: 0 records",
        "⠋ Listing sources  0.0s\n    east: 25 records\n    local: 0 records\n    north: 524 records\n    west: 0 records",
        "✓ Listed 549 records from 4 sources  0.0s",
    ]


def test_a_source_that_fails_its_listing_takes_the_warning_mark_with_why_and_one_record_reads_singular() -> None:
    screen, out, clock = still()
    screen(Progress("read", "start"))
    screen(Progress("check", "end", "east", mark="done", total=1))
    screen(Progress("check", "end", "west", mark="failed", why="ConnectError: refused"))
    assert screen_of(out.getvalue()) == ("⠋ Listing sources  0.0s\n    east: 1 record\n    local: 0 records\n"
                                         "    north: 0 records\n    west: ConnectError: refused")
    clock[0] = 12.4
    screen(Progress("read", "end", total=1))
    assert screen_of(out.getvalue()) == "! Listed 1 record from 1 source; west: ConnectError: refused  12s"


def test_a_failed_sources_line_shows_whole_wrapped_at_its_spaces_while_the_others_list() -> None:
    screen, out, _ = still(width=60)
    why = ("NotLoggedIn: west: the west login is gone or expired past renewing: run cerebro connect west --replace, "
           "sign in as the account that owns it, then list again")
    screen(Progress("read", "start"))
    screen(Progress("check", "end", "west", mark="failed", why=why))
    rows = screen_of(out.getvalue()).split("\n")
    assert " ".join(" ".join(rows[4:]).split()) == f"west: {why}", rows
    assert all(len(row) < 60 for row in rows), rows


def test_a_source_that_lists_page_after_page_counts_up_on_the_screen_as_each_page_lands(tmp_path: Path) -> None:
    from cerebro import Cerebro
    from cerebro.connector import Record
    from cerebro.fakes import FakeConnector, FakeExtraction
    from cerebro.runner import run_pass

    screen, out, _ = still()
    frames: list[str] = []

    class Paged(FakeConnector):
        def list(self, since: str | None = None) -> Any:
            frames.append(next(row for row in screen_of(out.getvalue()).split("\n") if "north:" in row))
            return super().list(since)

    notes = [Record(id=f"n{n}", source="north", revision="1", at="2026-11-17T09:00:00Z", body=f"Note {n}.")
             for n in range(5)]
    (tmp_path / "settings.yaml").write_text("{}\n")
    screen(Progress("read", "start"))
    with Cerebro(tmp_path, extraction=FakeExtraction(), connectors=[Paged("north", notes, page_size=2)]) as workspace:
        run_pass(workspace, agents=False, on=screen)
    assert frames == ["    north: 0 records", "    north: 2 records", "    north: 4 records"]


def test_a_read_that_lists_nothing_leaves_no_line() -> None:
    screen, out, _ = still()
    screen(Progress("read", "start"))
    screen(Progress("read", "end", total=0))
    assert screen_of(out.getvalue()) == ""


# ---- the curators of a round -----------------------------------------------------------------------------------------


def round_of(screen: FirstRunScreen, *curators: tuple[str, str]) -> None:
    screen(Progress("discover", "open", total=len(curators)))
    for id, collection in curators:
        screen(Progress("discover", "queue", id, text=collection))


def test_discovery_is_a_block_a_round_each_curators_row_with_what_it_proposed_spent_and_took() -> None:
    screen, out, clock = still()
    ids = [("parts/curator", "parts"), ("places/curator", "places"), ("things/curator", "things")]
    round_of(screen, *ids)
    for id, coll in ids:
        screen(Progress("discover", "start", id, text=coll, why=REVIEWING))
    clock[0] = 34.0
    screen(Progress("discover", "end", "parts/curator", mark="done", text="proposed 18", cost="$0.0126"))
    assert screen_of(out.getvalue()).split("\n") == [
        "Discovery", "  ✓ parts/curator     proposed 18    $0.0126    0m 34s",
        "  ⠋ places/curator                              0m 34s",  # its clock in the time column
        "  ⠋ things/curator                              0m 34s"]
    clock[0] = 64.0
    screen(Progress("discover", "end", "places/curator", mark="nothing", text="proposed nothing", cost="$0.0048"))
    screen(Progress("discover", "end", "things/curator", mark="failed",
                    text="Discovery for things collection did not finish", why="TimeoutError: no answer in 120s"))
    round_of(screen, ("parts/curator", "parts"))
    screen(Progress("discover", "start", "parts/curator", text="parts", why=ANSWERING))
    clock[0] = 84.0
    screen(Progress("discover", "end", "parts/curator", mark="done", text="proposed 6", cost="$0.0210"))
    screen.settle()
    assert screen_of(out.getvalue()).split("\n") == [
        "Discovery", "  ✓ parts/curator     proposed 18         $0.0126    0m 34s",
        "  ✓ places/curator    proposed nothing    $0.0048    1m 4s",
        "  ✗ things/curator    did not finish                 1m 4s",
        "    TimeoutError: no answer in 120s", "",  # why, muted under its row
        "Discovery round 2", "  ✓ parts/curator    proposed 6    $0.0210    0m 20s"]
    assert screen.p.dim("round 2") in out.getvalue()


def test_a_question_or_the_list_takes_the_screen_once_what_is_live_has_gone_after_a_blank_line() -> None:
    screen, out, _ = still()
    round_of(screen, ("parts/curator", "parts"), ("places/curator", "places"))
    screen(Progress("discover", "start", "parts/curator", text="parts", why=REVIEWING))
    screen(Progress("discover", "start", "places/curator", text="places", why=REVIEWING))
    screen(Progress("discover", "end", "parts/curator", mark="done", text="proposed 1"))
    screen.settle()
    shown = screen_of(out.getvalue())
    assert "⠋" not in shown and shown.endswith("  ✓ parts/curator    proposed 1    0m 0s")
    assert screen_of(out.getvalue() + "list").endswith("0m 0s\n\nlist")  # the list stands apart from the block


# ---- the approval ----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("n", "end", "want"), [
    (6, {"mark": "done", "text": "Approved 6 articles for things collection"},
     "✓ Approved 6 articles for things collection  0.0s"),
    (46, {"mark": "done", "text": "Approved 46 articles for 2 collections", "why": "parts: 25 articles\nthings: 21 articles"},
     ("✓ Approved 46 articles for 2 collections  0.0s\n"
      "    parts: 25 articles\n    things: 21 articles")),
])
def test_an_approval_is_recorded_on_a_step_that_resolves_to_what_it_admitted(n: int, end: dict[str, str],
                                                                               want: str) -> None:
    # an approval accepts articles for its collections
    screen, out, _ = still()
    screen(Progress("approve", "start", total=n))
    assert screen_of(out.getvalue()) == f"\n⠋ Recording {n} approvals  0.0s"
    screen(Progress("approve", "end", **end))
    assert screen_of(out.getvalue()) == "\n" + want


def test_under_the_approval_what_the_curators_set_aside_is_one_muted_line_its_command_accented() -> None:
    screen, out, _ = still()
    screen(Progress("approve", "set aside", text="Set aside 56 potential articles, run cerebro status for more."))
    assert screen_of(out.getvalue()) == "· Set aside 56 potential articles, run cerebro status for more."
    assert screen.p.key("cerebro status") in out.getvalue()


@pytest.mark.parametrize(("n", "noun"), [(1, "proposal"), (122, "proposals")])
def test_the_list_is_arranged_on_a_step_that_resolves_to_what_it_reviewed(n: int, noun: str) -> None:
    screen, out, clock = still()
    screen(Progress("arrange", "start", total=n))
    assert screen_of(out.getvalue()) == f"⠋ Reviewing {n} {noun}  0.0s"
    clock[0] = 64.0
    screen(Progress("arrange", "end", total=n))
    assert screen_of(out.getvalue()) == f"✓ Reviewed {n} {noun}  1m 4s"


def test_the_approvals_end_counts_the_articles_its_yes_made_by_collection_in_name_order() -> None:
    from cerebro.first_run import Applied, Choices, Listed, Pile, Row, _admitted

    pile = Pile([Listed("t/curator", "things", [Row(f"o{n}", "t/curator", "things", f"O{n}")
                                                       for n in range(21)]),
                 Listed("p/curator", "parts", [Row(f"c{n}", "p/curator", "parts", f"C{n}") for n in range(25)])])
    every = [row.id for row in pile.rows()]
    one_each = Choices([[id] for id in every])
    assert _admitted(pile, one_each, Applied(accepted=every)) == {
        "mark": "done", "text": "Approved 46 articles for 2 collections", "why": "parts: 25 articles\nthings: 21 articles"}
    assert _admitted(pile, Choices([["c1", "c2"], ["c3"]]), Applied(accepted=["c1", "c2", "c3"])) == {
        "mark": "done", "text": "Approved 2 articles for parts collection"}
    assert _admitted(pile, one_each, Applied()) == {}


# ---- the build's region ----------------------------------------------------------------------------------------------


def region(width: int = 100) -> tuple[LiveProgress, list[float]]:
    clock = [0.0]
    stream = Terminal()
    p = Printer(stream, stream, getenv=env(TERM="xterm-256color").get, dark=True, width=lambda: width,
                now=lambda: clock[0], tick=3600)
    return LiveProgress(p, now=lambda: clock[0], ticking=False, height=lambda: 60), clock


def test_a_distill_pass_under_way_counts_its_records_done_of_those_it_goes_through() -> None:
    # the region at 25s and 35s: the row reads as the one it leaves
    screen, clock = region()
    screen(Progress("distill", "open", total=2))
    clock[0] = 10.0
    screen(Progress("distill", "start", "parts"))
    screen(Progress("distill", "count", "parts", total=2, done=0, text="0 facts"))
    clock[0] = 25.0
    assert [strip_escapes(line) for line in screen.frame()] == [
        "Distilling", "  ⠋ parts    0 of 2 records    0 facts    0m 15s", "", "0 of 2 complete    1 in flight    25s"]
    screen(Progress("distill", "count", "parts", total=2, done=1, text="3 facts"))
    clock[0] = 70.0
    screen(Progress("distill", "end", "parts", mark="done", text="2 records • 5 facts"))
    assert [strip_escapes(line) for line in screen.frame()] == [
        "Distilling", "  ✓ parts    2 records    5 facts    1m 0s", "", "1 of 2 complete    0 in flight    1m 10s"]


def test_the_footer_counts_the_work_of_the_stage_since_it_opened() -> None:
    # the build's curators run under Agents with no count, then the late round opens it for its own
    screen, out, _ = still()
    screen(Progress("build", "start"))
    for key in ("parts/curator", "things/curator"):
        screen(Progress("agents", "start", key))
        screen(Progress("agents", "end", key, mark="done", text="admitted 1"))
    screen(Progress("agents", "open", total=1))
    screen(Progress("agents", "start", "places/curator"))
    screen(Progress("agents", "end", "places/curator", mark="done", text="proposed 1"))
    screen(Progress("build", "end"))
    screen.settle()
    assert screen_of(out.getvalue()).endswith("1 of 1 complete    0 in flight    0s")


def test_a_failure_threads_under_its_row_wrapped_at_its_spaces_and_a_line_said_goes_under_the_groups() -> None:
    screen, clock = region(width=40)
    screen(Progress("compile", "open", total=1))
    screen(Progress("compile", "start", "parts/gamma"))
    clock[0] = 30.0
    screen(Progress("compile", "end", "parts/gamma", mark="failed",
                    why="parts/writer: TimeoutError: the model gave no answer in 120s"))
    screen.say("took over the leases of pid 4242")
    assert [strip_escapes(line) for line in screen.frame()] == [
        "Compiling",
        "  ✗ parts/gamma    0m 30s",
        "    parts/writer: TimeoutError: the",
        "    model gave no answer in 120s",
        "",
        "took over the leases of pid 4242",
        "",
        "1 of 1 complete    0 in flight    30s"]


def test_a_region_under_lines_stands_apart_by_a_blank_line_and_leaves_one_after_its_last_frame() -> None:
    screen, _ = region()
    screen.above = True
    screen.begin()
    screen(Progress("compile", "open", total=1))
    screen(Progress("compile", "end", "a/b", mark="done", text="articles/a/b.md"))
    screen.finish()
    drawn = strip_escapes(screen.p.out.getvalue())  # type: ignore[attr-defined]
    assert drawn.startswith("\n") and drawn.endswith("1 of 1 complete    0 in flight    0s\n\n")


def test_the_build_is_the_passs_region_and_a_line_the_steps_show_is_not_said_again() -> None:
    screen, out, clock = still()
    screen.say("stage     discover: reading the sources")
    screen.say("note      took over the leases of pid 4242")
    assert screen_of(out.getvalue()) == "note      took over the leases of pid 4242"
    screen(Progress("build", "start"))
    screen(Progress("compile", "open", total=1))
    screen(Progress("compile", "start", "parts/gamma"))
    clock[0] = 5.0
    screen(Progress("compile", "end", "parts/gamma", mark="done", text="articles/parts/gamma.md"))
    screen(Progress("build", "end"))
    assert screen_of(out.getvalue()).split("\n")[1:] == [
        "", "Compiling", "  ✓ parts/gamma    0m 5s", "", "1 of 1 complete    0 in flight    5s"]


# ---- the engine hands the events --------------------------------------------------------------------------------------


def test_a_first_run_hands_its_screen_each_step_in_order_and_changes_nothing_it_decides(tmp_path: Path) -> None:
    sys.path.insert(0, str(CHECKS))
    from live_first_run import stand_in

    from cerebro import first_run
    from cerebro.first_run import Choices

    events: list[Progress] = []
    out = first_run.run(stand_in(tmp_path / "a"), choose=Choices.starter, on=events.append)
    plain = first_run.run(stand_in(tmp_path / "b"), choose=Choices.starter)
    assert out is not None and plain is not None
    assert [len(a.accepted) for a in out.applied] == [len(a.accepted) for a in plain.applied]
    assert sorted(out.result.compiled) == sorted(plain.result.compiled)  # type: ignore[union-attr]
    said = [(e.stage, e.kind) for e in events]
    assert said[:2] == [("read", "start"), ("check", "start")]
    assert said.index(("read", "end")) < said.index(("discover", "open")) < said.index(("approve", "start"))
    assert said.index(("discover", "open")) < said.index(("arrange", "start")) < said.index(("arrange", "end"))
    assert said.index(("arrange", "end")) < said.index(("approve", "start"))
    assert said.index(("approve", "end")) < said.index(("build", "start")) < said.index(("compile", "open"))
    assert said[-1] == ("build", "end")
    queued = [e.key for e in events if e.stage == "discover" and e.kind == "queue"]
    ended = [e.key for e in events if e.stage == "discover" and e.kind == "end" and e.mark]
    assert queued and sorted(ended[:len(queued)]) == sorted(queued)  # round 1's each resolves
    read = next(e for e in events if e.stage == "read" and e.kind == "end")
    assert read.total == 5 and any(e.stage == "check" and e.kind == "end" and e.total == 5 for e in events)  # all 5 listed
    approved = next(e for e in events if e.stage == "approve" and e.kind == "end")
    assert approved.mark == "done" and approved.text.startswith("Approved ")


# ---- the end of a run on a terminal ----------------------------------------------------------------------------------


def test_a_failed_curators_why_wraps_at_its_spaces_under_its_row() -> None:
    screen, out, _ = still(width=40)
    round_of(screen, ("parts/curator", "parts"))
    screen(Progress("discover", "start", "parts/curator", text="parts", why=REVIEWING))
    screen(Progress("discover", "end", "parts/curator", mark="failed", text="Discovery for parts collection did not "
                    "finish", why="TimeoutError: the stand-in model gave no answer in 120s"))
    rows = screen_of(out.getvalue()).split("\n")
    assert rows[-2:] == ["    TimeoutError: the stand-in model", "    gave no answer in 120s"], rows
    assert all(len(row) < 40 for row in rows)


def test_the_passs_warnings_thread_under_their_rows_three_at_most_and_the_rest_are_counted() -> None:
    screen, _clock = region()
    screen(Progress("compile", "open", total=2))
    screen(Progress("compile", "end", "parts/gamma", mark="done", text="articles/parts/gamma.md"))
    screen(Progress("compile", "end", "parts/delta", mark="failed", why="parts/writer: TimeoutError: no answer"))
    lines = [f"parts/writer on parts/gamma: Summary: dropped {n}: it cites nothing" for n in range(5)]
    lines += ["parts/writer on parts/delta: TimeoutError: no answer", "things/other: a line of no row here"]
    shown = screen.thread(lines)
    assert shown == {*lines[:3], lines[5]}  # past the cap, and of no row, it is said after the region
    frame = [strip_escapes(line) for line in screen.frame()]
    assert frame[:9] == ["Compiling", "  ✓ parts/gamma    0m 0s",
                         "    Summary: dropped 0: it cites nothing", "    Summary: dropped 1: it cites nothing",
                         "    Summary: dropped 2: it cites nothing", "    and 2 more",
                         "  ✗ parts/delta    0m 0s", "    parts/writer: TimeoutError: no answer", ""]


def test_a_pass_ends_on_a_terminal_with_a_table_and_says_only_what_its_region_did_not(
        capsys: pytest.CaptureFixture[str]) -> None:
    from cerebro import cli
    from cerebro.runner import PassResult

    screen, out, _ = still()
    screen(Progress("build", "start"))
    screen(Progress("compile", "open", total=1))
    screen(Progress("compile", "end", "parts/gamma", mark="done", text="articles/parts/gamma.md"))
    screen(Progress("build", "end"))
    result = PassResult(listed={"notes": 3}, read=3, extracted=7, retracted=2, compiled=["parts/gamma"],
                        warnings=["parts/writer on parts/gamma: Summary: dropped one: it cites nothing",
                                  "things/other: a warning of no row"])
    cli._print_end(screen, result, fails=False)
    shown = screen_of(out.getvalue())
    assert "    Summary: dropped one: it cites nothing" in shown
    for row in ("Sources checked   1", "Records landed    3", "Facts appended    7", "Facts withdrawn   2",
                "Articles written  1"):
        assert row in shown, row
    assert "Agents run" not in shown  # a count of none is left out
    # each said once, under its row or on stderr, and the first named by its path in the last line
    assert shown.count("dropped one") == 1 and shown.count("a warning of no row") == 1
    assert "cerebro: warning: things/other: a warning of no row" in shown
    last = " ".join(shown[shown.rindex("!"):].split())  # the last line, broken at a space past the width
    assert last == "! Done with warnings. Check: parts/writer on parts/gamma (and 1 more above)"
    assert all(len(row) < 100 for row in shown.split("\n"))
    assert "wrote     " not in shown and "listed    " not in shown


def test_a_first_run_with_nothing_waiting_ends_at_first_run_complete(tmp_path: Path) -> None:
    from test_first_run import ADMITS, Script, lay_out_workspace, open_it, settled

    from cerebro import cli
    from cerebro.first_run import run

    screen, out, _ = still()
    with open_it(lay_out_workspace(tmp_path), Script({"things/curator": ADMITS[:2]})) as workspace:
        out_ = run(workspace, on=screen, choose=lambda pile: settled(pile, {r.id for r in pile.rows()}))
        cli._print_first_run(out_, workspace, screen=screen)
    assert screen_of(out.getvalue()).split("\n")[-1] == "✓ First run complete"


def test_what_waits_for_the_person_is_what_the_last_line_names_and_nothing_follows_it(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from test_first_run import ADMITS, YOU, Script, lay_out_workspace, open_it, settled

    from cerebro import cli
    from cerebro.fakes import FakeConnector
    from cerebro.first_run import run

    listed = FakeConnector.list  # the source notes a line on its listing, which warns too
    monkeypatch.setattr(FakeConnector, "list", lambda self, since=None: replace(listed(self, since), notices=["noted"]))

    def choose(pile: Any) -> Any:  # Alder and Initech ticked, and a no to Initech given while the list is open
        initech = next(r.id for r in pile.rows() if r.name == "Initech")
        workspace.call(YOU, "decide", {"reject": [{"id": initech, "reason": "not ours"}]})
        return settled(pile, {r.id for r in pile.rows() if r.name in ("Alder Works", "Initech")})

    screen, out, _ = still()
    admits = [*ADMITS[:2], ("admit", {"article": "things/initech", "frontmatter": {"title": "Initech", "identity": {"domain": ["initech.example"], "name": ["Initech"]}},
                                      "reason": "One call. (you own (crm))"})]
    with open_it(lay_out_workspace(tmp_path), Script({"things/curator": admits})) as workspace:
        cli._print_first_run(run(workspace, on=screen, choose=choose), workspace, screen=screen)
    shown = screen_of(out.getvalue()).split("\n")
    assert any(line.startswith("notice    p_") and line.endswith(" is already rejected") for line in shown[:-2]), shown
    assert "cerebro: warning: sources/crm: noted" in shown and sum("waiting for your review" in line for line in shown) == 1
    assert shown[-3:] == ["! Done with warnings. Check: sources/crm", "",  # the run's own warning first
                          ("→ 1 proposed article is waiting for your review. Run cerebro review, or ask your agent what "
                          "is waiting.")], shown[-4:]
    assert screen.p.key("cerebro review") in out.getvalue() and capsys.readouterr().out == ""
    screen, out, _ = still()  # a run that fails names what to run last, so what waits is said above it
    screen(Progress("build", "start"))
    screen(Progress("build", "end"))
    failed = SimpleNamespace(applied=[], quit=False, result=PassResult(failed={"things/a": "a model error"}), lines=[],
                             after=["1 more is waiting."], ending=[])
    with pytest.raises(SystemExit):
        cli._print_first_run(failed, screen=screen)
    assert "cerebro: warning: 1 more is waiting." in screen_of(out.getvalue()).split("\n")


def test_ctrl_c_during_a_first_run_says_one_line_and_exits_130_with_no_traceback(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from click.testing import CliRunner

    from cerebro import cli, first_run
    from cerebro.app import Cerebro

    root = tmp_path / "w"
    assert CliRunner().invoke(cli.main, ["init", str(root), "--extraction-daily-usd", "1", "--timezone", "UTC"]).exit_code == 0
    monkeypatch.setattr(cli, "open_workspace", lambda path: Cerebro(path, trusted=True))

    def stopped(*args: object, **kwargs: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(first_run, "run", stopped)
    ran = CliRunner().invoke(cli.main, ["serve", "--once", "--workspace", str(root)])
    assert ran.exit_code == 130, ran.output
    assert "Traceback" not in ran.output and "Aborted" not in ran.output
    assert ran.output.rstrip().endswith("Stopped. Run cerebro serve --once to go on from where it stopped.")


# ---- tall and narrowed screens ---------------------------------------------------------------------------------------


def test_live_steps_taller_than_the_screen_show_their_tail_so_no_redraw_leaves_a_copy_behind() -> None:
    stream = Terminal()
    p = Printer(stream, stream, getenv=env(TERM="xterm-256color").get, dark=True, width=lambda: 100,
                now=lambda: 0.0, tick=3600, height=lambda: 5)
    step = p.step("Listing sources")
    step.lines(*(f"part{n}: 3 records" for n in range(12)))
    drawn = stream.getvalue().split("\r\x1b[K")[-1]
    assert len(drawn.split("\n")) == 4 and "part11" in drawn and "part7:" not in drawn  # the tail, a row to spare
    step.clear()


def test_a_terminal_narrowed_under_live_steps_keeps_the_lines_above_them() -> None:
    from cerebro.output import _climb

    assert _climb([60, 60], 100, 100) == 2 and _climb([60, 60], 100, 50) == 2  # narrowed: a row each, as drawn
    assert _climb([60, 60], 50, 50) == 4  # drawn at this width: each as it wraps now
    width = [100]
    stream = Terminal()
    p = Printer(stream, stream, getenv=env(TERM="xterm-256color").get, dark=True, width=lambda: width[0],
                now=lambda: 0.0, tick=3600)
    p.line("Listed 3 records from 1 source.")
    step = p.step("Listing sources, which takes a while to read")
    width[0] = 30
    step.lines()
    assert stream.getvalue().count("\x1b[A") == 0  # one live row: it climbs none, and the line above stays
    step.clear()


def test_a_resolved_step_breaks_at_a_space_on_a_narrow_terminal() -> None:
    stream = Terminal()
    p = Printer(stream, stream, getenv=env(TERM="xterm-256color").get, dark=True, width=lambda: 40,
                now=lambda: 0.0, tick=3600)
    p.step("Reviewing").done("Proposed 6 articles to opportunities collection, and 2 more to parts")
    shown = screen_of(stream.getvalue())
    assert all(len(row) < 40 for row in shown.split("\n")), shown
    assert "opportunities" in shown and "collection," in shown  # no word cut


def test_a_fault_of_the_drawing_stops_the_live_display_once_and_never_reaches_the_run() -> None:
    screen, out, _ = still()
    screen(Progress("build", "start"))

    def broken(*args: object, **kwargs: object) -> list[str]:
        raise RuntimeError("the drawing broke")

    assert screen.region is not None
    screen.region._frame = broken  # type: ignore[method-assign]
    screen(Progress("compile", "open", total=1))  # raises inside: the screen takes it
    screen(Progress("compile", "start", "parts/gamma"))
    screen.say("ran       parts/writer on parts/gamma: wrote articles/parts/gamma.md")
    screen.settle()
    screen.finish()
    drawn = strip_escapes(out.getvalue())
    assert screen.broken == "RuntimeError: the drawing broke"
    assert drawn.count("The live display stopped (RuntimeError: the drawing broke); the rest prints as plain "
                       "lines.") == 1
    assert drawn.rstrip().endswith("ran       parts/writer on parts/gamma: wrote articles/parts/gamma.md")


@pytest.mark.parametrize("under_init", [True, False])
def test_inside_init_the_run_stands_apart_from_the_walks_summaries_by_a_blank_line(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, under_init: bool) -> None:
    # inside init: a blank line under the Ready block, then the run
    import click
    from click.testing import CliRunner

    from cerebro import cli, first_run
    from cerebro.app import Cerebro

    root = tmp_path / "w"
    assert CliRunner().invoke(cli.main, ["init", str(root), "--extraction-daily-usd", "1", "--timezone", "UTC"]).exit_code == 0
    monkeypatch.setattr(cli, "open_workspace", lambda path: Cerebro(path, trusted=True))
    screen, out, _ = still()
    monkeypatch.setattr(cli, "_first_run_screen", lambda workspace, plain, **kwargs: screen)

    def reading(workspace: object, **kwargs: object) -> None:
        screen(Progress("read", "start"))
        raise KeyboardInterrupt

    monkeypatch.setattr(first_run, "run", reading)
    monkeypatch.setattr(cli, "_asking", lambda: True)
    with pytest.raises(click.exceptions.Exit):
        click.Context(cli.serve).invoke(cli.serve, root=root, once=True, port=None, host=None, allowed=(),
                                        under_init=under_init)
    drawn = out.getvalue()
    assert drawn.replace("\x1b[?25l", "").startswith("\n\r\x1b[K") == under_init  # a blank line, then the step, only under init
    assert "Listing sources" in drawn


# ---- the build ------------------------------------------------------------------------------------------------------


def test_the_builds_region_drawn_a_last_time_keeps_its_own_warnings_under_its_rows() -> None:
    screen, out, clock = still()
    screen(Progress("build", "start"))
    screen(Progress("compile", "open", total=2))
    screen(Progress("compile", "start", "parts/gamma"))
    screen(Progress("compile", "end", "parts/gamma", mark="done", text="articles/parts/gamma.md"))
    screen(Progress("compile", "end", "parts/delta", mark="fresh", text="nothing it reads has moved"))
    screen(Progress("agents", "open", total=1))
    screen(Progress("agents", "start", "things/curator"))
    clock[0] = 4.0
    screen(Progress("agents", "end", "things/curator", mark="done", text="proposed 2", cost="$0.0000"))
    screen(Progress("build", "end", why="parts/writer on parts/gamma: Summary: dropped one: it cites nothing"))
    screen.close(["parts/writer on parts/gamma: Summary: dropped one: it cites nothing"])  # the run's end
    shown = screen_of(out.getvalue())
    assert "    Summary: dropped one: it cites nothing" in shown  # the build's own warning, under its own row
    assert shown.count("dropped one") == 1 and "delta" not in shown  # once, and no line for a fresh article



def test_inside_init_the_approval_stands_a_blank_line_under_the_curators_once_the_list_is_gone(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # the drawn list leaves no line, so the blank line under the curators' steps stays the only one
    import click
    from click.testing import CliRunner

    from cerebro import cli, first_run, first_run_list
    from cerebro.app import Cerebro
    from cerebro.first_run import Listed, Pile
    from cerebro.tree import Group, Row

    root = tmp_path / "w"
    assert CliRunner().invoke(cli.main, ["init", str(root), "--extraction-daily-usd", "1", "--timezone", "UTC"]).exit_code == 0
    monkeypatch.setattr(cli, "open_workspace", lambda path: Cerebro(path, trusted=True))
    stream = Terminal()
    p = Printer(stream, stream, getenv=env(TERM="xterm-256color").get, dark=True, width=lambda: 100,
                now=lambda: 0.0, tick=3600, height=lambda: 40)
    monkeypatch.setattr(cli, "_first_run_screen", lambda workspace, plain: FirstRunScreen(p, ticking=False,
                                                                                         height=lambda: 40))
    monkeypatch.setattr(first_run_list, "draw", first_run.Choices.starter)

    def running(workspace: object, *, choose: Any, on: Any, **kwargs: object) -> None:
        on(Progress("discover", "open", total=1))
        on(Progress("discover", "start", "things/curator", text="things", why=REVIEWING))
        on(Progress("discover", "end", "things/curator", mark="done", text="proposed 1"))
        row = Row("p1", "things/curator", "things", "Thing")
        choose(Pile(lists=[Listed("things/curator", "things", [row])], groups=[Group([row], tick=True)]))
        on(Progress("approve", "start", total=1))
        on(Progress("approve", "end", mark="done", text="Admitted 1 article to things collection"))
        raise KeyboardInterrupt

    monkeypatch.setattr(first_run, "run", running)
    monkeypatch.setattr(cli, "_asking", lambda: True)
    with pytest.raises(click.exceptions.Exit):
        click.Context(cli.serve).invoke(cli.serve, root=root, once=True, port=None, host=None, allowed=(),
                                        under_init=True)
    assert "proposed 1    0m 0s\n\n✓ Admitted 1 article" in screen_of(stream.getvalue())
