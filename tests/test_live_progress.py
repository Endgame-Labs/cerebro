"""A pass's live progress: on a terminal one region, drawn again in place as each event of the pass lands; off one,
with --plain or with NO_COLOR, the plain lines byte for byte as recorded, with no escape byte."""

from __future__ import annotations

import io
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner
from conftest import DESK, keyed
from test_cli import NOTE, EachHeading
from test_output import DATA, on_a_pty

from cerebro import cli
from cerebro.app import Cerebro
from cerebro.connector import Record
from cerebro.fakes import FakeConnector, FakeExtraction, FakeSecrets, MemoryStore
from cerebro.output import Printer, strip_escapes
from cerebro.progress import LiveProgress
from cerebro.runner import Progress

CHECKS = Path(__file__).resolve().parents[1] / "checks"
sys.path.insert(0, str(CHECKS))
import progress_demo

AGENT = ("---\nevidence:\n  - query: { from: facts, source: local }\nheartbeat: [change]\n---\n\nSummarize the notes.\n\n"
         "# Output\n\n## Summary\n")


def lay_out_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A blank workspace with one note, an article that reads it, and one writer on a fixed article, run by the
    scripted model."""
    extraction = FakeExtraction()
    monkeypatch.setattr(cli, "open_workspace", lambda root: Cerebro(root, agent_run=EachHeading(), extraction=extraction,
                                                                clock=lambda: datetime(2026, 11, 18, 9, tzinfo=UTC)))
    root = tmp_path / "team"
    assert CliRunner().invoke(cli.main, ["init", str(root), "--extraction-daily-usd", "1"]).exit_code == 0
    (root / "local" / "kickoff.md").write_text("Project: Atlas\n" + NOTE)
    keyed(root, "projects/atlas", {"project": ["Atlas"]})  # an article that reads the note
    (root / "agents" / "digests").mkdir(parents=True)
    (root / "agents" / "digests" / "weekly.md").write_text(AGENT)
    return root


def plain(output: str, root: Path) -> str:
    """output with the workspace's folder named <ws>, and with no notice, which says what this machine keeps."""
    return "".join(line for line in output.replace(str(root.resolve()), "<ws>").splitlines(True)
                   if not line.startswith("notice "))


def printer(dark: bool = True, width: int = 80) -> Printer:
    return Printer(io.StringIO(), io.StringIO(), terminal=lambda stream: True, dark=dark, width=lambda: width,
                   getenv=lambda name: {"COLORTERM": "truecolor"}.get(name))


# ---- off a terminal: the plain lines ---------------------------------------------------------------------------------


@pytest.mark.parametrize(("flags", "env"), [([], {}), (["--plain"], {}), ([], {"NO_COLOR": "1"})])
def test_off_a_terminal_with_plain_or_no_color_a_pass_prints_its_plain_lines_byte_for_byte_as_recorded(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flags: list[str], env: dict[str, str]) -> None:
    root = lay_out_workspace(tmp_path, monkeypatch)
    passed = CliRunner(env=env).invoke(cli.main, ["serve", "--once", "--workspace", str(root), *flags])
    assert passed.exit_code == 0, passed.output
    assert plain(passed.output, root) == (DATA / "progress-plain.txt").read_text()
    assert "\x1b" not in passed.output


def test_off_a_terminal_a_pass_leaves_out_each_count_of_none_but_a_source_listed_from_the_start(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "w"
    root.mkdir()
    (root / "settings.yaml").write_text("timezone: UTC\n")
    keyed(root, "desks/all", DESK)
    dated = Record(id="r1", source="dated", revision="1", body="Date: 2026-11-15", keys=DESK)  # a header alone gives no fact
    sources = [FakeConnector("empty", []), FakeConnector("dated", [dated])]
    monkeypatch.setattr(cli, "open_workspace", lambda folder: Cerebro(folder, extraction=FakeExtraction(),
                                                                      connectors=sources))
    first, again = (plain(CliRunner().invoke(cli.main, ["distill", "--workspace", str(root)]).output, root)
                    for _ in range(2))
    stages = ["stage     list: checking the sources", "stage     extract: reading what the sources listed into facts"]
    assert first.splitlines()[1:] == [*stages,  # listed from the start, a source that lists none holds none
                                      "listed    empty: 0 records", "listed    dated: 1 record",
                                      "facts     1 record read", "Done."], first
    assert again.splitlines()[1:] == [*stages, "Done."], again  # from the cursor each kept: nothing new


def test_a_failed_read_is_said_once_and_kept_or_cleared_as_it_ends_so_a_pass_stopped_before_its_end_loses_neither(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "w"
    root.mkdir()
    (root / "settings.yaml").write_text("timezone: UTC\n")
    keyed(root, "desks/all", DESK)
    records = [Record(id=f"r{n}", source="dated", revision="1", at=f"2026-11-1{n}T09:00:00Z", body=f"Thing {n}.",
                      keys=DESK) for n in (1, 2)]
    plan: dict[str, BaseException] = {"r2": RuntimeError("the model went away"), "r1": SystemExit(143)}

    class Planned(FakeExtraction):
        def extract(self, record: Record) -> Any:
            if record.id in plan:  # r2, the newer, is read first
                raise plan[record.id]
            return super().extract(record)

    store = MemoryStore()
    monkeypatch.setattr(cli, "open_workspace", lambda folder: Cerebro(
        folder, store=store, extraction=Planned(), connectors=[FakeConnector("dated", records)]))
    failed = "failed    sources/dated/r2: RuntimeError: the model went away"
    stopped = CliRunner().invoke(cli.main, ["distill", "--workspace", str(root)])
    assert stopped.exit_code == 143 and failed in stopped.output.splitlines()
    assert store.state("failed:dated") == ["r2"]
    del plan["r2"]  # read whole this time, and the pass is stopped again before its end
    assert CliRunner().invoke(cli.main, ["distill", "--workspace", str(root)]).exit_code == 143
    assert store.state("failed:dated") == []
    plan.update({"r2": RuntimeError("the model went away")})
    del plan["r1"]  # a pass that ends: the failure is said once, as it happens, and counted at the end
    lines = CliRunner().invoke(cli.main, ["distill", "--workspace", str(root)]).output.splitlines()
    assert lines.count(failed) == 1 and lines[-1] == "Done: 1 failed.", lines


def test_a_failed_read_said_as_it_happens_is_masked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    key = "fake_deadbeefc0ffee0123456789abcdef"
    (tmp_path / "settings.yaml").write_text("timezone: UTC\n")
    keyed(tmp_path, "desks/all", DESK)
    records = [Record(id="r1", source="notes", revision="1", at="2026-11-11T09:00:00Z", body="Thing.", keys=DESK)]

    class Fails(FakeExtraction):
        def extract(self, record: Record) -> Any:
            raise RuntimeError(f"the provider echoed {key}")

    monkeypatch.setattr(cli, "open_workspace", lambda root: Cerebro(
        root, store=MemoryStore(), extraction=Fails(), secrets=FakeSecrets({"vault": key}),
        connectors=[FakeConnector("notes", records)]))
    out = CliRunner().invoke(cli.main, ["distill", "--workspace", str(tmp_path)]).output
    assert "failed    sources/notes/r1: RuntimeError: the provider echoed [secret]" in out.splitlines() and key not in out


def _demo(tmp_path: Path, plain: bool, variables: dict[str, str]) -> str:
    code = (f"import sys\nsys.path.insert(0, {str(CHECKS)!r})\nimport progress_demo\n"
            f"sys.exit(progress_demo.stand_in_pass({plain}, pause=0))\n")
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    got = on_a_pty(code, {"HOME": str(home), "XDG_CONFIG_HOME": str(home / "config"), "TMPDIR": str(tmp_path),
                          "CEREBRO_SECRETS_STORE": "file", "PYTHON_KEYRING_BACKEND": "keyring.backends.fail.Keyring",
                          **variables}, seconds=60)
    return got.decode().replace("\r\n", "\n")


def _lines(output: str) -> list[str]:
    return sorted(re.sub(r"\S*cerebro-progress-demo-\S*", "<ws>", line) for line in output.splitlines()
                  if not line.startswith("notice "))


def test_on_a_pseudo_terminal_with_no_color_or_plain_a_pass_prints_the_plain_lines_with_no_escape_byte(
        tmp_path: Path) -> None:
    colorless = _demo(tmp_path / "a", False, {"TERM": "xterm-256color", "NO_COLOR": "1"})
    flagged = _demo(tmp_path / "b", True, {"TERM": "xterm-256color", "COLORFGBG": "15;0"})
    for got in (colorless, flagged):
        assert "\x1b" not in got and "stage     list: checking the sources\n" in got, got
        assert "ran       parts/writer: failed\n" in got
        assert got.rstrip().endswith("Done: 2 written, 1 failed.")
    assert _lines(colorless) == _lines(flagged)  # the same lines; side by side, the compiles' may end in any order


def test_on_a_pseudo_terminal_a_pass_draws_one_region_in_place_and_leaves_it_whole_above_the_summary(
        tmp_path: Path) -> None:
    got = _demo(tmp_path, False, {"TERM": "xterm-256color", "COLORFGBG": "15;0"})
    assert "\x1b[A\x1b[K" in got  # drawn again in place
    assert "stage     " not in got and "\nran       " not in got  # the region takes the plain lines' place
    text = strip_escapes(got)
    last = text[text.rindex("Distilling"):]  # the region's last frame, drawn whole, then the summary
    assert last.index("Distilling") < last.index("Compiling") < last.index("3 of 3 complete    0 in flight")
    assert "  ✓ local    5 records    5 facts    " in last
    assert "  ✓ things/notes     " in last and "  ✓ things/review    " in last and "  ✗ parts/writer     " in last
    assert "    parts/writer: TimeoutError: the stand-in model gave no answer\n" in last
    # then the end: a table of what the pass did, and the last line, which names what to check by its path; what the region
    # showed, as the listing, what was written and the writer's failure, is not said again
    assert last.index("0 in flight") < last.index("Sources checked   1") < last.index("Articles written  2")
    assert "listed    " not in last and "wrote     " not in last and "Done: " not in last
    flat = " ".join(last.split())  # lines broken at a space past the width read as one
    assert flat.count("the stand-in model gave no answer") == 1  # under its row alone
    assert flat.endswith("Done with warnings. Check: parts/writer failed")
    assert not re.search(r"[⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏]", last)  # nothing in flight once it ends


# ---- the frames ------------------------------------------------------------------------------------------------------


def test_the_regions_frames_in_a_light_and_a_dark_terminal_are_the_saved_ones_and_read_the_same() -> None:
    light, dark = progress_demo.frames(dark=False), progress_demo.frames(dark=True)
    assert light == (DATA / "progress-light.ansi").read_text() and dark == (DATA / "progress-dark.ansi").read_text()
    assert light != dark and strip_escapes(light) == strip_escapes(dark)
    middle, end = strip_escapes(dark).split("\n\n-- the pass ends --\n\n")
    assert middle.splitlines()[-1] == "1 of 4 complete    3 in flight    9s"
    assert "  ⠏ things/beta     0m 2s" in middle and "  ✓ things/alpha    0m 2s" in middle
    assert end.splitlines()[-1] == "4 of 4 complete    0 in flight    10s"
    assert all(len(line) < 80 for line in strip_escapes(dark).splitlines())


def test_the_region_shows_what_is_checked_before_a_count_opens_and_says_when_nothing_ran() -> None:
    clock = [0.0]
    screen = LiveProgress(printer(), now=lambda: clock[0], ticking=False)
    # the time in whole seconds, three spaces before it
    assert [strip_escapes(line) for line in screen.frame()] == ["⠋ Checking     sources   0s"]
    screen(Progress("check", "start", "notes"))
    clock[0] = 0.25
    assert [strip_escapes(line) for line in screen.frame()] == ["⠹ Checking     notes   0s"]
    screen(Progress("check", "end", "notes", mark="done"))
    assert [strip_escapes(line) for line in screen._frame(1.0, final=True)] == ["Checking     nothing to run"]


def test_the_agents_block_shows_what_each_curator_admitted_and_proposed_in_columns() -> None:
    clock = [0.0]
    screen = LiveProgress(printer(width=100), now=lambda: clock[0], ticking=False)
    screen(Progress("agents", "open", total=3))
    for key, text, cost, took in (("accounts/curator", "admitted 3, proposed 11", "$0.1642", 190),
                                  ("calls/curator", "admitted 25", "$0.1442", 102),
                                  ("opportunities/curator", "admitted 3", "$0.0576", 50)):
        screen(Progress("agents", "start", key))
        clock[0] += took
        screen(Progress("agents", "end", key, mark="done", text=text, cost=cost))
    assert [strip_escapes(line) for line in screen.frame() if "s/curator" in line] == [
        "  ✓ accounts/curator         admitted 3, proposed 11    $0.1642    3m 10s",
        "  ✓ calls/curator            admitted 25                $0.1442    1m 42s",
        "  ✓ opportunities/curator    admitted 3                 $0.0576    0m 50s"]
    screen(Progress("agents", "end", "risk/curator", mark="warning", text="stopped at its budget " + "x" * 120,
                    cost="$0.0010"))  # a warning's long words widen its column as far as the width lets them
    rows = [strip_escapes(line) for line in screen.frame() if "/curator" in line]
    assert len(rows) == 4 and len({row.index("$0.") for row in rows}) == 1 and rows[-1].endswith("$0.0010    0m 0s")
    assert all(len(row) < 100 for row in rows) and "stopped at its budget xxx" in rows[-1]
    alone = LiveProgress(printer(width=100), now=lambda: 0.0, ticking=False)
    alone(Progress("agents", "open", total=1))
    alone(Progress("agents", "end", "risk/curator", mark="warning", text="stopped at its budget", cost="$0.0010"))
    assert any("stopped at its budget" in strip_escapes(line) for line in alone.frame())


@pytest.mark.parametrize(("width", "key"), [(40, "opportunities/chainguard-new-business-2026"),
                                            (100, "things/" + "x" * 230)])
def test_a_long_id_or_a_narrow_terminal_cuts_the_names_and_every_row_keeps_its_time(width: int, key: str) -> None:
    clock = [0.0]
    screen = LiveProgress(printer(width=width), now=lambda: clock[0], ticking=False)
    screen(Progress("compile", "open", total=2))
    for article in (key, "people/kathryn-fish"):
        screen(Progress("compile", "start", article))
        clock[0] += 65
        screen(Progress("compile", "end", article, mark="done"))
    rows = [strip_escapes(line) for line in screen.frame()][1:3]
    assert rows[0].endswith("…    1m 5s") and rows[1].startswith("  ✓ people/kathryn-fish ")
    assert all(len(row) < width for row in rows) and rows[0].index("1m 5s") == rows[1].index("1m 5s")


def test_each_word_from_a_source_or_a_model_is_drawn_clean() -> None:
    screen = LiveProgress(printer(), now=lambda: 1.0, ticking=False)
    for stage in ("distill", "compile", "agents"):
        screen(Progress(stage, "open", total=1))
        screen(Progress(stage, "start", f"a\x1b[31mred\x07/{stage}"))
        screen(Progress(stage, "end", f"a\x1b[31mred\x07/{stage}", mark="failed", text="b\x1b]8;;x\x1b\\",
                        why="c\x1b[2J\u202e"))
    drawn = "\n".join(screen.frame())
    for raw in ("\x1b[31m", "\x07", "\x1b]8", "\x1b[2J", "\u202e"):
        assert raw not in drawn, repr(raw)
    assert "\\x1b[31mred\\x07" in drawn and "c\\x1b[2J\\u202e" in drawn


def test_the_footer_fits_the_width_or_breaks_at_a_word_and_a_tall_region_shows_its_tail() -> None:
    clock = [0.0]
    out = io.StringIO()
    narrow = Printer(out, io.StringIO(), terminal=lambda stream: True, dark=True, width=lambda: 24,
                     getenv=lambda name: None)
    screen = LiveProgress(narrow, now=lambda: clock[0], ticking=False, height=lambda: 6, limit=2)
    screen(Progress("compile", "open", total=120))
    for n in range(5):
        screen(Progress("compile", "start", f"parts/p{n}"))
    clock[0] = 3725
    footer = [strip_escapes(line) for line in screen.frame()[-2:]]
    assert footer == ["0 of 120 complete", "5 in flight    1h 2m"]  # broken between its parts
    assert all(len(line) < 24 for line in footer)
    assert "  … and 3 more" in [strip_escapes(line) for line in screen.frame()]
    screen.begin()
    drawn = out.getvalue().split("\r\x1b[K")[-1]
    assert len(drawn.split("\n")) == 5 and strip_escapes(drawn).endswith("5 in flight    1h 2m")  # its tail
    for n in range(5):
        screen(Progress("compile", "end", f"parts/p{n}", mark="done"))
    screen.finish()
    whole = strip_escapes(out.getvalue().split("\x1b[K")[-1]).splitlines()
    # the last frame is whole, taller than the screen as it is, and a blank line parts it from what follows
    assert whole[0] == "Compiling" and len(whole) == 10 and whole[-1] == ""
    assert whole[1] == "  ✓ parts/p0    62m 5s" and whole[-3:-1] == ["5 of 120 complete", "0 in flight    1h 2m"]


# ---- the pass's events -----------------------------------------------------------------------------------------------


def test_a_distill_row_counts_only_the_records_it_reads_and_how_many_of_them_it_reads_with_their_text(
        tmp_path: Path) -> None:
    text = Record(id="t1", source="crm", revision="1", at="2026-11-08T09:00:00Z", body="Alder asked for a quote.")
    fields = Record(id="f1", source="crm", revision="1", at="2026-11-13T09:00:00Z", fields={"stage": "open"},
                    extract="records")
    ahead = Record(id="t9", source="crm", revision="1", at="2026-12-10T09:00:00Z", body="Alder moved the quote.")
    # dated past where its floor ends, so it is not read, and the queue takes it first
    (tmp_path / "settings.yaml").write_text("{}\n")
    events: list[Progress] = []
    crm = FakeConnector("crm", [text, fields, ahead])
    with Cerebro(tmp_path, extraction=FakeExtraction(), clock=lambda: datetime(2026, 11, 18, 9, tzinfo=UTC),
                 connectors=[crm]) as workspace:
        workspace.run_once(agents=False, on=events.append)
    assert [(e.done, e.total, e.text) for e in events if (e.stage, e.kind) == ("distill", "count")] == [
        (0, 2, "0 facts • 1 with text"), (1, 2, "1 fact • 1 with text")]  # the record past its floor is no count
    assert [e.text for e in events if (e.stage, e.kind) == ("distill", "end")] == ["2 records • 2 facts"]
    crm.add(Record(id="t2", source="crm", revision="1", at="2026-11-17T09:00:00Z", body="Alder signed."))
    with Cerebro(tmp_path, extraction=FakeExtraction(), clock=lambda: datetime(2026, 11, 18, 9, tzinfo=UTC),
                 connectors=[crm]) as workspace:
        events = []
        workspace.run_once(agents=False, on=events.append)  # the record past its floor, kept unread, is no count either
    assert [(e.done, e.total) for e in events if (e.stage, e.kind) == ("distill", "count")] == [(0, 1)]


def test_each_sources_row_ends_once_its_own_records_are_read_so_its_time_is_its_own(tmp_path: Path) -> None:
    newer = Record(id="n1", source="east", revision="1", at="2026-11-16T09:00:00Z", body="Alder signed.")
    older = Record(id="o1", source="west", revision="1", at="2026-11-10T09:00:00Z", body="Birch asked for a quote.")
    (tmp_path / "settings.yaml").write_text("{}\n")
    events: list[Progress] = []
    with Cerebro(tmp_path, extraction=FakeExtraction(), clock=lambda: datetime(2026, 11, 18, 9, tzinfo=UTC),
                 connectors=[FakeConnector("east", [newer]), FakeConnector("none", []),
                             FakeConnector("west", [older])]) as workspace:
        workspace.run_once(agents=False, on=events.append)
    assert [(e.kind, e.key) for e in events if e.stage == "distill" and e.kind in ("count", "end")] == [
        ("end", "none"), ("count", "east"), ("end", "east"), ("count", "west"), ("end", "west")]


def test_a_pass_hands_its_events_in_order_each_masked_and_draws_nothing_itself(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = lay_out_workspace(tmp_path, monkeypatch)
    with cli.open_workspace(root) as workspace:
        events: list[Progress] = []
        workspace.mask = lambda line: line.replace("Vega", "****")  # type: ignore[method-assign]
        result = workspace.run_once(on=events.append)
    assert [(e.stage, e.kind, e.key, e.mark) for e in events] == [
        ("check", "start", "local", ""), ("check", "end", "local", "done"),
        ("distill", "open", "", ""), ("distill", "start", "local", ""), ("distill", "heard", "local", "moved"),
        ("distill", "count", "local", ""), ("distill", "end", "local", "done"),
        ("compile", "open", "", ""), ("compile", "start", "digests/weekly", ""),
        ("compile", "end", "digests/weekly", "done"), ("compile", "note", "digests/weekly", "")]
    assert (events[5].done, events[5].total, events[5].text) == (0, 1, "0 facts • 1 with text")  # as it goes
    assert events[6].text == "1 record • 2 facts" and events[7].total == 1
    assert events[-2].text == "articles/digests/weekly.md" and result.compiled == ["digests/weekly"]
    with cli.open_workspace(root) as workspace:
        (root / "local" / "kickoff.md").write_text(NOTE + "\nThe kickoff note changed.\n")
        workspace.mask = lambda line: line.replace("Vega", "****")  # type: ignore[method-assign]
        events = []
        workspace.run_once(on=events.append, only="local")
    assert all("Vega" not in f"{e.key} {e.text} {e.why}" for e in events)


def test_a_writer_given_no_heading_that_hands_in_nothing_shows_one_failure_line_with_no_heading_clause(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from pydantic_ai.messages import ModelResponse, TextPart
    from pydantic_ai.models.function import FunctionModel

    from cerebro.run import PydanticRun

    (tmp_path / "agents" / "digests").mkdir(parents=True)
    (tmp_path / "settings.yaml").write_text("{}\n")
    (tmp_path / "agents" / "digests" / "weekly.md").write_text(  # no heading to write under
        "---\nevidence:\n  - query: { from: facts, source: notes }\n---\n\nSummarize the notes.\n")
    said = FunctionModel(lambda messages, info: ModelResponse(parts=[TextPart("The launch moved.")]), model_name="x")
    notes = FakeConnector("notes", [Record(id="n0", source="notes", revision="1", at="2026-11-17T08:00:00Z",
                                           body="The launch moved.")])
    with Cerebro(tmp_path, extraction=FakeExtraction(), connectors=[notes], agent_run=PydanticRun(said),
                 trusted=True) as workspace:
        events: list[Progress] = []
        told: list[str] = []
        result = workspace.run_once(on=events.append, say=told.append)
    cli._print(result)  # off a terminal: the lines said as it ran, then the summary
    plain = [line for line in [*told, *capsys.readouterr().out.splitlines()] if "handed in nothing" in line]
    assert len(plain) == 1 and plain[0].startswith("failed    digests/weekly: run run_"), plain
    screen = LiveProgress(printer(width=200), now=lambda: 1.0, ticking=False)
    for event in events:
        screen(event)
    screen.thread([f"{key}: {why}" for key, why in result.failed.items()])
    under = [strip_escapes(line).strip() for line in screen.frame() if "handed in nothing" in line]
    assert len(under) == 1 and "heading" not in under[0] and under[0].startswith("digests/weekly: run run_"), under


def stalled_read(root: Path, monkeypatch: pytest.MonkeyPatch, said: str | None) -> list[list[str]]:
    """A read whose model call is heard failing with `said`, then none lands for as long as one call may take, then
    one lands: the lines status and the screen show of it just short of that bound, at it, once one landed, and once
    the read ended. The provider's key, fw-vega-0123, is kept as a secret."""
    from contextlib import nullcontext
    from datetime import timedelta

    from cerebro.facts import told
    from cerebro.runner import SAID_EVERY
    from cerebro.subscription import CALL_SECONDS

    clock, seen = [0.0], []

    def look() -> list[str]:
        shown = CliRunner().invoke(cli.main, ["status", "--workspace", str(root)]).output.splitlines()
        at = next((n for n, line in enumerate(shown) if line.startswith("distilling")), len(shown))
        return [*shown[at:at + 1], *(line for line in shown[at + 1:at + 2] if line.startswith(" " * 11)),
                *(strip_escapes(line) for line in screen.frame() if "stalled" in line)]

    class Quiet(FakeExtraction):
        def extract(self, record: Record) -> Any:
            told("fireworks/glm-5p3", said)
            for wait in (CALL_SECONDS + SAID_EVERY.total_seconds() - 1, 1):  # just short of the bound, then at it
                clock[0] += wait
                seen.append(look())
            told("fireworks/glm-5p3", landed=True)
            seen.append(look())
            return super().extract(record)

    root.mkdir(exist_ok=True)
    (root / "settings.yaml").write_text("{}\n")
    notes = FakeConnector("notes", [Record(id="n1", source="notes", revision="1", at="2026-11-17T09:00:00Z",
                                           body="Alder asked for a quote.")])
    workspace = Cerebro(root, extraction=Quiet(), connectors=[notes],
                        secrets=FakeSecrets({"fireworks": "fw-vega-0123"}),
                        clock=lambda: datetime(2026, 11, 18, 9, tzinfo=UTC) + timedelta(seconds=clock[0]))
    screen = LiveProgress(printer(width=200), now=lambda: clock[0], ticking=False)
    monkeypatch.setattr(cli, "open_workspace", lambda root: nullcontext(workspace))
    with workspace:
        workspace.run_once(agents=False, on=screen)
        seen.append(look())
    return seen


def test_a_read_whose_model_calls_stop_landing_says_so_in_status_and_on_the_screen_from_its_bound_with_what_was_heard(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """From the time no call of a read landed for as long as one call may take, status and the screen say for how
    long, and what the provider last said, masked. A call that lands again ends it, and the read's end takes its row."""
    seen = stalled_read(tmp_path, monkeypatch, "429 Too Many Requests: key fw-vega-0123 is over its limit")
    heard = ('Fireworks replied "429 Too Many Requests: key [secret] is over its limit": wait, or switch models with '
             "cerebro init")
    assert seen == [
        ["distilling notes: 1 record, in progress for 15m 59s"],
        ["distilling notes: 1 record, in progress for 16m 0s, stalled for 16m 0s", f"           {heard}",
         f"    stalled 16m 0s • {heard}"],
        ["distilling notes: 1 record, in progress for 16m 0s"], []]
