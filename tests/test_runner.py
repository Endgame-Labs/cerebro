"""A pass: what it lists, extracts and compiles, and what it holds back."""

from __future__ import annotations

import re
import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from cerebro import Cerebro, Record
from cerebro.article import Identity
from cerebro.caller import Caller
from cerebro.clock import Clock, stamp
from cerebro.fakes import FakeConnector, FakeExtraction, MemoryStore, ScriptedRun
from cerebro.lookup import reads
from cerebro.records import _slug, proposals, told_landed
from cerebro.run import WROTE_NOTHING, AgentRun

ON = datetime(2026, 11, 18, 9, tzinfo=UTC)  # a day after the notes, so no window leaves one out
WEEKLY = {"desk": ["weekly"]}  # the key the weekly report has, so a pass reads every note that carries it
NOTES = [Record(id=f"n{n}", source="notes", revision="1", at="2026-11-10T09:00:00Z", body=f"Note {n}.", keys=WEEKLY)
         for n in range(3)]


def workspace(tmp_path: Path, heartbeat: str = "[change]", extraction: FakeExtraction | None = None,
          notes: FakeConnector | None = None, clock: Clock | None = None, settings: str = "{}\n",
          run: AgentRun | None = None, line: str = "query: { from: facts, source: notes }") -> Cerebro:
    """A workspace whose weekly report reads its evidence `line`, by default every note, at `clock` or `ON`."""
    clock = clock or (lambda: ON)
    (tmp_path / "agents" / "reports").mkdir(parents=True, exist_ok=True)
    (tmp_path / "settings.yaml").write_text(settings)
    (tmp_path / "agents" / "reports" / "weekly.md").write_text(
        f"---\nevidence:\n  - {line}\nheartbeat: {heartbeat}\n---\n\n# Output\n\n## Summary\n")
    return Cerebro(tmp_path, store=desk(), extraction=extraction, clock=clock,
                   connectors=[notes or FakeConnector("notes", NOTES)],
                   agent_run=run or ScriptedRun(lambda prompt: cited(prompt), clock=clock))


def desk() -> MemoryStore:
    """A store whose weekly report has the key every note carries, so a pass reads them."""
    store = MemoryStore()
    store.create(Identity("reports/weekly", "reports", "Weekly", keys=WEEKLY))
    return store


def cited(prompt: str) -> dict[str, str]:
    """A summary that cites the first fact the prompt shows, as a run must for its line to land."""
    first = re.search(r"\[\^([^\]\s]+)\]", prompt.split("<evidence>")[-1])
    return {"Summary": f"x [^{first.group(1)}]"} if first else {"Summary": "x"}


class Hands:
    """A clock moved by hand."""

    def __init__(self, at: datetime):
        self.at = at

    def __call__(self) -> datetime:
        return self.at

    def move(self, **delta: float) -> None:
        self.at += timedelta(**delta)


def test_a_weekly_agent_runs_once_a_week_in_the_workspaces_zone_and_not_on_change(tmp_path: Path) -> None:
    hands = Hands(datetime(2026, 11, 15, 20, tzinfo=UTC))  # Sunday in UTC, Monday 05:00 in Tokyo
    notes = FakeConnector("notes", NOTES)
    cerebro = workspace(tmp_path, "[weekly]", FakeExtraction(), notes, hands, "timezone: Asia/Tokyo\n")
    first = cerebro.run_once()
    assert first.compiled == ["reports/weekly"] and first.due["reports/weekly"] == "weekly, and it never ran"
    notes.add(Record(id="n7", source="notes", revision="1", at="2026-11-16T09:00:00Z", body="A new note.", keys=WEEKLY))
    hands.move(days=6)  # Sunday 05:00 in Tokyo: the same week
    waits = cerebro.run_once()
    assert waits.compiled == [] and waits.extracted == 1
    assert waits.skipped["reports/weekly"] == "heartbeat is weekly: it ran this period, and runs next at 2026-11-23 00:00"
    hands.move(hours=19)  # Monday 00:00 in Tokyo
    assert cerebro.run_once().compiled == ["reports/weekly"]


class Cut(ScriptedRun):
    """Each run hands in one line for each fact it reads, so a new fact moves a draft, but the run of `cut`, which
    stops at its budget with nothing handed in."""

    cut = empty = ""  # empty: the agent whose run hands in nothing

    def run(self, agent: Any, *args: Any) -> Any:
        done = super().run(agent, *args)
        if agent.id == self.cut:
            done.status, done.result, done.note = "budget spent", None, "the run holds 120000 tokens, its budget of 100000"
        if agent.id == self.empty:
            done.status, done.result, done.note = WROTE_NOTHING, None, "it said there is nothing to write"
        return done


def built(tmp_path: Path, front: str = "") -> tuple[Cerebro, Hands, FakeConnector, Cut]:
    """A workspace on a Monday whose things/article.md, with `front` and instructions of its own, lists the subagent
    early, which reads every note: one article, things/first."""
    hands, notes, store = Hands(datetime(2026, 11, 16, 9, tzinfo=UTC)), FakeConnector("notes", NOTES), desk()
    folder = tmp_path / "agents" / "things"
    (folder / "subagents").mkdir(parents=True)
    (tmp_path / "settings.yaml").write_text("{}\n")
    (folder / "article.md").write_text(f"---\nsubagents: [early]\n{front}---\n\nOne thing.\n\n# Instructions\n\n"
                                       "Write it from the draft.\n")
    (folder / "subagents" / "early.md").write_text("---\nevidence:\n  - query: { from: facts, source: notes }\n---\n\n"
                                                   "# Output\n\n## Summary\n")
    store.create(Identity("things/first", "things", "First"))
    run = Cut(lambda prompt: " ".join(f"x [^{id}]." for id in re.findall(r"\[\^([^\]\s]+)\]",
                                                                        prompt.split("<evidence>")[-1])), clock=hands)
    return (Cerebro(tmp_path, store=store, extraction=FakeExtraction(), clock=hands, connectors=[notes], agent_run=run),
            hands, notes, run)


def test_an_article_built_from_parts_runs_whole_on_its_article_mds_heartbeat_and_on_an_edit_to_any_of_its_files(
        tmp_path: Path) -> None:
    cerebro, hands, notes, _ = built(tmp_path, "heartbeat: [weekly]\n")
    folder = tmp_path / "agents" / "things"
    (folder / "article.md").write_text((folder / "article.md").read_text().replace("[early]", "[early, late]"))
    (folder / "subagents" / "late.md").write_text(  # a part whose evidence never moves
        (folder / "subagents" / "early.md").read_text().replace("source: notes", "source: memos"))
    cerebro.agents_read()
    whole = ["things/subagents/early", "things/subagents/late", "things/article"]
    assert [run.agent for run in cerebro.run_once().runs] == whole
    notes.add(Record(id="n7", source="notes", revision="1", at="2026-11-16T09:00:00Z", body="A new note.", keys=WEEKLY))
    hands.move(days=1)  # its part's evidence moved, and no change wakes the article: it waits for its week
    assert cerebro.run_once().runs == []
    hands.move(days=6)  # its week: every part, then the article agent
    assert [run.agent for run in cerebro.run_once().runs] == whole
    part = tmp_path / "agents" / "things" / "subagents" / "early.md"
    part.write_text(part.read_text().replace("## Summary", "## Summary\n\nKeep it short."))
    hands.move(days=1)  # a file of it changed in its week: it runs whole at once, as a writer's does
    cerebro.agents_read()
    assert [run.agent for run in cerebro.run_once().runs] == whole


@pytest.mark.parametrize("cut", ["things/article", "things/subagents/early"])
def test_an_article_run_stopped_at_its_budget_with_nothing_handed_in_fails_and_waits_as_a_writers_does(
        tmp_path: Path, cut: str) -> None:
    from cerebro import preview

    cerebro, hands, notes, run = built(tmp_path)
    cerebro.run_once()
    run.cut = cut
    notes.add(Record(id="n7", source="notes", revision="1", at="2026-11-16T09:00:00Z", body="A new note.", keys=WEEKLY))
    hands.move(hours=5)  # past its cooldown: its part drafts again, and the run of `cut` stops with nothing handed in
    ran = cerebro.run_once()
    assert ran.runs[-1].status == "budget spent" and "things/article on things/first" in ran.failed, ran.failed
    dry = [(row.status, row.agent) for row in preview.stale(cerebro).rows if row.article == "things/first"]
    assert dry == [("waiting", "things/article")]  # the dry run says what the pass then does
    assert cerebro.run_once().skipped["things/article on things/first"].startswith(
        "its run stopped at its budget with nothing handed in (budget.tokens_per_run) 1 time, so it waits until ")
    run.cut = ""
    hands.move(seconds=30)  # its try after the wait runs what did not finish: a draft that did is kept
    assert [one.agent for one in cerebro.run_once().runs] == ["things/subagents/early", "things/article"][
        cut == "things/article":]


def test_an_article_agent_cut_with_nothing_handed_in_in_its_week_gets_one_more_try_as_a_writer_does(
        tmp_path: Path) -> None:
    cerebro, hands, _, run = built(tmp_path, "heartbeat: [weekly]\n")
    cerebro.run_once()
    run.cut, run.empty = "things/article", "things/subagents/early"  # its part keeps the text it had
    hands.move(days=7)
    assert "things/article on things/first" in cerebro.run_once().failed
    hands.move(hours=1)  # past the wait after it: its week's one more try runs what did not finish, and is cut again
    assert [run.agent for run in cerebro.run_once().runs] == ["things/article"]
    run.cut = run.empty = ""
    hands.move(days=7)  # the next week runs every part: a draft kept in a week that ended unfinished is not reused
    assert [run.agent for run in cerebro.run_once().runs] == ["things/subagents/early", "things/article"]


def test_a_writer_whose_run_fails_after_its_file_is_edited_waits_longer_after_each_failure(tmp_path: Path) -> None:
    hands, failed = Hands(datetime(2026, 11, 16, 9, tzinfo=UTC)), []

    class Fails(ScriptedRun):
        def run(self, agent: Any, *args: Any) -> Any:
            done = super().run(agent, *args)
            if failed:
                failed.append(hands())
                done.status, done.result, done.note = "failed", None, "the model went away"
            return done

    cerebro = workspace(tmp_path, extraction=FakeExtraction(), clock=hands, run=Fails(cited, clock=hands))
    cerebro.run_once()
    path = tmp_path / "agents" / "reports" / "weekly.md"
    path.write_text(path.read_text().replace("## Summary", "## Summary\n\nBe brief."))
    cerebro.agents_read()
    failed.append(hands())
    for _ in range(8):  # four minutes of passes 30 seconds apart
        cerebro.run_once()
        hands.move(seconds=30)
    assert [(at - failed[0]).seconds for at in failed[1:]] == [0, 30, 90, 210]  # it waits 30s, then 60s, then 120s


def test_under_serve_an_edited_agent_file_runs_on_the_next_pass_on_each_article_whatever_its_schedule(
        tmp_path: Path) -> None:
    """With no restart: the curator, and the writer on each article it wrote from the old file, though its week is
    owed for another. An article whose run on the new file failed runs again on a later pass, and new evidence on the
    other waits for the week."""
    from cerebro.runner import run_forever

    hands, store = Hands(datetime(2026, 11, 16, 9, tzinfo=UTC)), desk()  # a Monday
    (tmp_path / "agents" / "things").mkdir(parents=True)
    (tmp_path / "settings.yaml").write_text("{}\n")
    writer, curator = tmp_path / "agents" / "things" / "article.md", tmp_path / "agents" / "things" / "curator.md"
    writer.write_text("---\nevidence:\n  - query: { from: facts, source: notes }\nheartbeat: [weekly]\n---\n\nBe brief.\n\n"
                      "# Output\n\n## Summary\n")
    curator.write_text("---\nheartbeat: [daily]\n---\n\nKeep things.\n")
    for id in ("things/first", "things/second"):
        store.create(Identity(id, "things", id.removeprefix("things/").title()))
    failing, read, passes, notes = ["things/second"], [], [], FakeConnector("notes", NOTES)

    def write(prompt: str) -> dict[str, str]:
        read.append(prompt)
        if "Keep things" in prompt:
            return {}
        if any(id in prompt for id in failing):
            raise RuntimeError("the model went away")
        return cited(prompt)

    cerebro = Cerebro(tmp_path, store=store, extraction=FakeExtraction(), clock=hands, connectors=[notes],
                      agent_run=ScriptedRun(write, clock=hands))
    ran = cerebro.run_once()
    assert ran.compiled == ["things/first"] and "things/article on things/second" in ran.failed
    writer.write_text(writer.read_text().replace("Be brief.", "Be briefer."))
    curator.write_text(curator.read_text().replace("Keep things.", "Keep things and dates."))
    failing[:], read[:] = ["things/first"], []

    def sleep(seconds: float) -> None:  # past the wait after a failure and the cooldown, the same day
        failing.clear()
        notes.add(Record(id="n7", source="notes", revision="1", at="2026-11-16T10:00:00Z", body="A later note.", keys=WEEKLY))
        hands.move(hours=5)

    run_forever(cerebro, interval=60, stop=lambda: len(passes) == 2, sleep=sleep, on_pass=passes.append)
    assert passes[0].due["things/curator"] == "its agent file changed"
    assert passes[0].compiled == ["things/second"] and "things/article on things/first" in passes[0].failed
    assert passes[1].compiled == ["things/first"] and passes[1].due == {"things/article": "its agent file changed"}
    assert len(read) == 4 and all("Be briefer." in prompt or "Keep things and dates." in prompt for prompt in read)


def test_a_scheduled_writer_whose_files_moved_but_whose_article_is_fresh_gathers_once_then_waits_for_its_period(
        tmp_path: Path) -> None:
    """As on a workspace an earlier release ran, whose mark may name its files another way."""
    hands = Hands(datetime(2026, 11, 16, 9, tzinfo=UTC))  # a Monday
    cerebro = workspace(tmp_path, "[weekly]", FakeExtraction(), clock=hands)
    assert cerebro.run_once().compiled == ["reports/weekly"]
    beat = cerebro.store.state("heartbeat:reports/weekly")
    beat["articles"]["reports/weekly"]["file"] = "other files"
    cerebro.store.set_state("heartbeat:reports/weekly", beat)
    hands.move(days=1)
    assert cerebro.run_once().skipped["reports/weekly"].startswith("nothing it reads has moved")
    assert cerebro.run_once().skipped["reports/weekly"].startswith("heartbeat is weekly: it ran this period")


@pytest.mark.parametrize("how", ["its changed file", "a take-back"])
def test_a_scheduled_writer_is_not_woken_by_an_article_its_target_no_longer_matches(tmp_path: Path, how: str) -> None:
    from cerebro.caller import Caller

    hands, store = Hands(datetime(2026, 11, 16, 9, tzinfo=UTC)), desk()  # a Monday
    (tmp_path / "agents" / "meetings").mkdir(parents=True)
    (tmp_path / "settings.yaml").write_text("{}\n")
    prep = tmp_path / "agents" / "meetings" / "prep.md"
    prep.write_text("---\ntarget: { from: meetings, status: upcoming }\nevidence:\n  - query: { from: facts, source: notes }\n"
                    "heartbeat: [weekly]\n---\n\nPrep.\n\n# Output\n\n## Summary\n")
    for id in ("meetings/later", "meetings/soon"):
        store.create(Identity(id, "meetings", id, status="upcoming"))
    cerebro = Cerebro(tmp_path, store=store, extraction=FakeExtraction(), clock=hands,
                      connectors=[FakeConnector("notes", NOTES)], agent_run=ScriptedRun(cited, clock=hands))
    assert sorted(cerebro.run_once().compiled) == ["meetings/later", "meetings/soon"]
    store.set_identity(Identity("meetings/later", "meetings", "meetings/later", status="past"))
    if how == "a take-back":  # of the fact both articles cite
        cited_fact = re.search(r"\[\^([^\]\s]+)\]", store.article("meetings/later").compilations[0].text).group(1)
        cerebro.retract(Caller("you", "person"), cited_fact, "wrong")
    else:
        prep.write_text(prep.read_text().replace("Prep.", "Prep briefly."))
        cerebro.agents_read()  # as serve does before its next pass
    assert cerebro.run_once().compiled == ["meetings/soon"]
    assert cerebro.run_once().skipped["meetings/prep"].startswith("heartbeat is weekly: it ran this period")


def test_a_writer_whose_edited_target_does_not_read_fails_alone_and_the_pass_goes_on(tmp_path: Path) -> None:
    hands = Hands(datetime(2026, 11, 16, 9, tzinfo=UTC))  # a Monday
    cerebro = workspace(tmp_path, "[weekly]", FakeExtraction(), clock=hands)
    prep = tmp_path / "agents" / "meetings" / "prep.md"
    prep.parent.mkdir()
    prep.write_text("---\ntarget: { from: meetings }\nevidence:\n  - query: { from: facts, source: notes }\n"
                    "heartbeat: [weekly]\n---\n\nPrep.\n\n# Output\n\n## Summary\n")
    cerebro.store.create(Identity("meetings/soon", "meetings", "meetings/soon"))
    cerebro.agents_read()
    assert sorted(cerebro.run_once().compiled) == ["meetings/soon", "reports/weekly"]
    prep.write_text(prep.read_text().replace("{ from: meetings }", "{ from: meetings, start: this_fiscal_year }"))
    cerebro.agents_read()
    result = cerebro.run_once()
    assert "this_fiscal_year needs the fiscal year's start" in result.failed["meetings/prep"], result.failed
    assert result.skipped["reports/weekly"].startswith("heartbeat is weekly: it ran this period")


def test_under_serve_an_agent_file_that_stops_loading_is_said_once_a_pass_keeps_its_state_and_runs_once_mended(
        tmp_path: Path) -> None:
    from cerebro.runner import run_forever

    hands = Hands(datetime(2026, 11, 16, 9, tzinfo=UTC))  # a Monday
    cerebro = workspace(tmp_path, "[weekly]", FakeExtraction(), clock=hands)
    path, passes = tmp_path / "agents" / "reports" / "weekly.md", []
    good = path.read_text()

    def sleep(seconds: float) -> None:  # refused for two passes, then mended
        path.write_text(good.replace("[weekly]", "[weekly") if len(passes) < 3 else good + "\nBe brief.\n")
        hands.move(minutes=1)

    run_forever(cerebro, interval=60, stop=lambda: len(passes) == 4, sleep=sleep, on_pass=passes.append)
    assert [sum(line.startswith("agents/reports/weekly.md: ") for line in p.refused) for p in passes] == [0, 1, 1, 0]
    assert passes[3].compiled == ["reports/weekly"] and passes[3].due == {"reports/weekly": "its agent file changed"}


def test_an_agent_on_manual_alone_waits_for_a_person_even_once_a_caller_takes_back_what_it_cites(
        tmp_path: Path) -> None:
    from cerebro.caller import Caller

    cerebro = workspace(tmp_path, "[manual]", FakeExtraction())
    result = cerebro.run_once()
    assert result.compiled == [] and result.skipped["reports/weekly"] == "heartbeat is manual: run it by hand"
    cerebro.compile(cerebro.agent("reports/weekly"), "reports/weekly", scheduled=True, by_hand=True)
    cited_fact = re.search(r"\[\^([^\]\s]+)\]", cerebro.store.article("reports/weekly").compilations[0].text).group(1)
    cerebro.retract(Caller("you", "person"), cited_fact, "wrong")
    result = cerebro.run_once()
    assert result.compiled == [] and result.skipped["reports/weekly"] == "heartbeat is manual: run it by hand"
    parts, _, _, _ = built(tmp_path / "parts", "heartbeat: [manual]\n")  # an article built from parts, as one writer
    parts.run_once(agents=False)  # the notes read, and nothing runs
    parts.compile(parts.agent("things/article"), "things/first", scheduled=True)  # as cerebro agents run does
    cited_fact = re.search(r"\[\^([^\]\s]+)\]", parts.store.article("things/first").compilations[0].text).group(1)
    parts.retract(Caller("you", "person"), cited_fact, "wrong")
    assert parts.run_once().runs == []


def test_new_evidence_waits_out_a_cooldown_and_the_pass_says_until_when(tmp_path: Path) -> None:
    hands = Hands(datetime(2026, 11, 17, 9, tzinfo=UTC))
    notes = FakeConnector("notes", NOTES)
    cerebro = workspace(tmp_path, "{ on: [change], cooldown: 3h }", FakeExtraction(), notes, hands)
    assert cerebro.run_once(scheduled=True).compiled == ["reports/weekly"]
    notes.add(Record(id="n7", source="notes", revision="1", at="2026-11-17T10:00:00Z", body="A new note.", keys=WEEKLY))
    hands.move(hours=1)
    held = cerebro.run_once(scheduled=True)
    assert held.compiled == [] and held.extracted == 1
    assert held.skipped["reports/weekly"] == "cooling down: new evidence waits until 2026-11-17 12:00, cooldown 3h"
    hands.move(hours=2)
    assert cerebro.run_once(scheduled=True).compiled == ["reports/weekly"]


def test_a_record_its_source_removed_has_its_facts_retracted_and_its_article_rewritten(tmp_path: Path) -> None:
    notes = FakeConnector("notes", NOTES)
    extraction = FakeExtraction()
    seen: list[str] = []
    cerebro = workspace(tmp_path, extraction=extraction, notes=notes, settings="schedule: { articles: 0 }\n",
                    run=ScriptedRun(lambda prompt: seen.append(prompt) or cited(prompt)))
    assert cerebro.run_once().compiled == ["reports/weekly"] and "Note 1." in seen[0]
    notes.remove("n1")
    result = cerebro.run_once()
    assert result.retracted == 1 and extraction.facts(record="n1") == []
    assert result.compiled == ["reports/weekly"] and "Note 1." not in seen[1]


def test_agents_run_side_by_side_and_one_failure_stops_no_other(tmp_path: Path) -> None:
    import threading

    from cerebro.agent import Agent

    for name in ("daily", "monthly"):
        (tmp_path / "agents" / "reports").mkdir(parents=True, exist_ok=True)
        (tmp_path / "agents" / "reports" / f"{name}.md").write_text(
                "---\nevidence:\n  - query: { from: facts, source: notes }\nheartbeat: [change]\n---\n\n# Output\n\n"
                "## Summary\n")
    gate = threading.Barrier(3, timeout=2)

    class Wide(ScriptedRun):
        def run(self, agent: Agent, *args: object, **kwargs: object):  # type: ignore[override]
            gate.wait()  # all three at once, or the barrier breaks
            if agent.id == "reports/monthly":
                raise RuntimeError("the model went away")
            return super().run(agent, *args, **kwargs)  # type: ignore[arg-type]

    result = workspace(tmp_path, extraction=FakeExtraction(), run=Wide(lambda p: cited(p))).run_once()
    assert sorted(result.compiled) == ["reports/daily", "reports/weekly"]
    assert result.failed == {"reports/monthly": "RuntimeError: the model went away"}


def test_a_host_that_refused_a_call_holds_no_article_on_another_host_for_the_daily_cap(tmp_path: Path) -> None:
    from cerebro.run import Run, new_run_id

    class Hosts(AgentRun):  # daily's host refuses its key; weekly, on another host, spends its own budget
        def run(self, agent: Any, *args: Any) -> Run:
            if agent.id == "reports/daily":
                cerebro.gateway.route("anthropic").refused(401, "agent_run", "https://api.anthropic.com")
            return Run(id=new_run_id(), agent=agent.id, target=agent.target,
                       status="refused" if agent.id == "reports/daily" else "budget spent", note="as scripted")

    settings = ("models:\n  extraction: { provider: fireworks, model: glm-5p3-flash }\n  decision: { provider: typesafe, "
                "model: jev-1.13.0 }\n  compilation: { provider: anthropic, model: claude-opus-5-5 }\n"
                "compile: { concurrency: 1 }\n")
    (tmp_path / "settings.yaml").write_text(settings)
    (tmp_path / "agents" / "reports").mkdir(parents=True)
    for name, model in (("daily", ""), ("monthly", ""), ("weekly", "model: { provider: fireworks, model: glm-5p3 }\n")):
        (tmp_path / "agents" / "reports" / f"{name}.md").write_text(
            f"---\nevidence:\n  - query: {{ from: facts, source: notes }}\n{model}---\n\n# Output\n\n## Summary\n")
    cerebro = Cerebro(tmp_path, store=MemoryStore(), extraction=FakeExtraction(),
                      connectors=[FakeConnector("notes", NOTES)], agent_run=Hosts())
    result = cerebro.run_once()
    assert result.waiting_runs == ["reports/monthly"]  # on the host that refused: it waits for the next pass
    assert sorted(result.failed) == ["reports/daily", "reports/weekly"]  # its own ending, not the cap's


def test_a_record_that_fails_is_reported_retried_and_holds_back_no_other(tmp_path: Path) -> None:
    class Flaky(FakeExtraction):
        broken = True

        def extract(self, record: Record) -> list:
            if record.id == "n1" and self.broken:
                raise ValueError("cannot read n1")
            return super().extract(record)

    extraction = Flaky()
    cerebro = workspace(tmp_path, extraction=extraction)
    first = cerebro.run_once()
    assert first.extracted == 2 and "cannot read n1" in first.failed["sources/notes/n1"]
    assert cerebro.run_once().failed == {"sources/notes/n1": "ValueError: cannot read n1"}
    extraction.broken = False
    third = cerebro.run_once()
    assert third.extracted == 1 and third.failed == {} and cerebro.store.state("failed:notes") == []


def test_with_no_facts_layer_a_source_keeps_its_cursor_for_the_day_one_is_plugged_in(tmp_path: Path) -> None:
    notes = FakeConnector("notes", NOTES)
    cerebro = workspace(tmp_path, extraction=None, notes=notes)
    assert "no facts layer" in cerebro.run_once().skipped["sources/notes"]
    cerebro.extraction = FakeExtraction()
    assert cerebro.store.state("cursor:notes") is None and cerebro.run_once().extracted == 3


def test_one_clock_reaches_the_window_the_run_and_the_ledger(tmp_path: Path) -> None:
    from datetime import UTC, datetime
    from zoneinfo import ZoneInfo

    from cerebro.run import PydanticRun

    (tmp_path / "agents" / "reports").mkdir(parents=True)
    (tmp_path / "settings.yaml").write_text("timezone: Asia/Tokyo\n")
    (tmp_path / "agents" / "reports" / "weekly.md").write_text(
        "---\nevidence:\n  - query: { from: facts, window: last_7_days }\n---\n\n# Output\n\n## Summary\n")
    seen: list[str] = []
    at = datetime(2026, 11, 17, 20, 0, tzinfo=UTC)  # Wednesday in Tokyo, Tuesday in UTC
    note = Record(id="n", source="notes", revision="1", at="2026-11-11", body="A date-only note.", keys=WEEKLY)
    cerebro = Cerebro(tmp_path, store=desk(), extraction=FakeExtraction(), clock=lambda: at,
                      connectors=[FakeConnector("notes", [note])],
                      agent_run=PydanticRun.scripted(lambda p: seen.append(p) or cited(p)))
    cerebro.agent_run.clock, cerebro.agent_run.zone = cerebro.clock, ZoneInfo("Asia/Tokyo")
    assert cerebro.run_once().compiled == ["reports/weekly"]
    assert "Today is Wed Nov 18, 2026." in seen[0] and "A date-only note." in seen[0]
    assert cerebro.store.rows("spend")[0].data["at"] == "2026-11-17T20:00:00Z"


def test_cerebro_today_moves_the_day_windows_the_writer_and_the_judge_read_and_no_stamp(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from cerebro.fakes import FakeDecider
    from cerebro.held import FIRST_RUN_KEY
    from cerebro.reach import reach_of
    from cerebro.run import PydanticRun

    (tmp_path / "agents" / "reports").mkdir(parents=True)
    (tmp_path / "settings.yaml").write_text("timezone: UTC\n")
    (tmp_path / "agents" / "reports" / "weekly.md").write_text(
        "---\nevidence:\n  - query: { from: facts, window: last_7_days }\n---\n\n# Output\n\n## Summary\n")
    monkeypatch.setenv("CEREBRO_TODAY", "2026-11-20")
    seen: list[str] = []
    at = datetime(2027, 11, 20, 9, 0, tzinfo=UTC)  # a year on, the note is out of every window
    note = Record(id="n", source="notes", revision="1", at="2026-11-18", body="A note from that week.", keys=WEEKLY)
    decider = FakeDecider()
    cerebro = Cerebro(tmp_path, store=desk(), extraction=FakeExtraction(), clock=lambda: at, decider=decider,
                      connectors=[FakeConnector("notes", [note])],
                      agent_run=PydanticRun.scripted(lambda p: seen.append(p) or cited(p)))
    cerebro.agent_run.clock = cerebro.clock
    assert cerebro.run_once().compiled == ["reports/weekly"]
    assert "Today is Fri Nov 20, 2026." in seen[0] and "A note from that week." in seen[0] and "2027" not in seen[0]
    assert [state["today"] for state, _ in decider.asked if "passage" in state] == ["2026-11-20"]
    assert cerebro.store.rows("spend")[0].data["at"] == "2027-11-20T09:00:00Z"
    cerebro.store.set_state(FIRST_RUN_KEY, {"status": "discovering", "at": stamp(at), "days": 14})  # begun now
    assert reach_of(cerebro).preview[0].start.date().isoformat() == "2026-11-06"


def test_extraction_is_held_to_its_own_cap_and_its_cost_is_kept(tmp_path: Path) -> None:
    (tmp_path / "agents").mkdir()
    (tmp_path / "settings.yaml").write_text("budget:\n  extraction_daily_usd: 0.000000001\n")
    cerebro = Cerebro(tmp_path, clock=lambda: ON, store=desk(), extraction=FakeExtraction(),
                      connectors=[FakeConnector("notes", NOTES)])
    result = cerebro.run_once()
    rows = [row.data for row in cerebro.store.rows("spend")]
    assert result.extracted == 1 and len(rows) == 1 and rows[0]["layer"] == "extraction" and rows[0]["usd"] > 0
    assert result.failed == {}  # what the cap keeps from starting waits for the next pass, and is no failure
    assert result.stops[0].endswith("2 records wait.")


def test_a_record_that_waits_at_the_cap_stays_unread_and_is_read_after_a_newer_one_while_it_is_reached(
        tmp_path: Path) -> None:
    (tmp_path / "settings.yaml").write_text("budget:\n  extraction_daily_usd: 0.000000001\n")  # one record a day
    hands = Hands(datetime(2026, 11, 17, 9, tzinfo=UTC))
    dated = {"a": "2026-11-16", "b": "2026-11-15", "d": "2026-11-11"}
    notes = FakeConnector("notes", [Record(id=id, source="notes", revision="1", at=at, body=f"Note {id}.")
                                    for id, at in dated.items()], ingest=("last_7_days",))
    extraction = FakeExtraction()
    cerebro = Cerebro(tmp_path, store=MemoryStore(), extraction=extraction, clock=hands, connectors=[notes])
    first = cerebro.run_once()
    assert [f.record for f in extraction.facts()] == ["a"] and first.unread == {"notes": 2}
    assert cerebro.store.state("failed:notes") == [] and {r.id for r in cerebro.store.unread("notes")} == {"b", "d"}
    hands.move(days=2)  # a new day under the cap: d is 8 days old now, past the floor
    notes.add(Record(id="c", source="notes", revision="1", at="2026-11-19", body="Note c."))
    second = cerebro.run_once()
    assert sorted(f.record for f in extraction.facts()) == ["a", "c"] and second.unread == {"notes": 1}


def test_at_the_cap_a_source_listed_oldest_first_is_read_newest_first_and_the_rest_wait_unread(tmp_path: Path) -> None:
    from cerebro.budget import BudgetSpent

    class Refused(FakeExtraction):  # the record's own read meets the cap, as a facts layer's metered call is refused
        def __init__(self) -> None:
            super().__init__()
            self.handed: list[str] = []

        def extract(self, record: Record) -> Any:
            self.handed.append(record.id)
            raise BudgetSpent("extraction spent $1.00 of its $1 cap on 2026-11-17 (UTC)")

    (tmp_path / "settings.yaml").write_text("budget:\n  extraction_daily_usd: 1\n")
    notes = FakeConnector("notes", [Record(id=id, source="notes", revision="1", at=at, body=f"Note {id}.")
                                    for id, at in (("undated", ""), ("old", "2026-11-10"), ("new", "2026-11-14"))],
                          ingest=("all",))
    extraction, hands = Refused(), Hands(datetime(2026, 11, 17, 9, tzinfo=UTC))
    cerebro = Cerebro(tmp_path, store=MemoryStore(), extraction=extraction, clock=hands, connectors=[notes])
    assert cerebro.run_once(agents=False).failed == {} and extraction.handed == ["new"]  # the rest wait at the cap
    assert cerebro.store.state("failed:notes") == []
    assert sorted(r.id for r in cerebro.store.unread("notes")) == ["new", "old", "undated"]
    notes.remove("old")
    cerebro.run_once(agents=False)
    assert sorted(r.id for r in cerebro.store.unread("notes")) == ["new", "undated"]


def test_at_the_cap_a_tell_is_read_first_then_the_newest_record_whichever_source_lists_it(tmp_path: Path) -> None:
    from cerebro import Caller

    (tmp_path / "settings.yaml").write_text("budget:\n  extraction_daily_usd: 0.000000001\n")  # one record a day
    hands = Hands(datetime(2026, 11, 17, 9, tzinfo=UTC))
    alpha = FakeConnector("alpha", [Record(id="old", source="alpha", revision="1", at="2026-01-21", body="Old.")],
                          ingest=("all",))
    zulu = FakeConnector("zulu", [Record(id="new", source="zulu", revision="1", at="2026-11-16", body="New.")])
    extraction = FakeExtraction()
    cerebro = Cerebro(tmp_path, store=MemoryStore(), extraction=extraction, clock=hands, connectors=[alpha, zulu])
    cerebro.store.create(Identity("reports/alder", "reports", "Alder"))
    cerebro.store.append("spend", {"at": "2026-11-17T08:00:00Z", "layer": "extraction", "usd": 1.0})
    told = cerebro.tell(Caller("you", "person"), "The renewal moved to March.", "reports/alder", as_="fact")
    for _ in range(2):  # a new day each, under the cap
        hands.move(days=1)
        cerebro.run_once(agents=False)
    assert [f.record for f in extraction.facts()] == [told.record, "new"]
    assert [r.id for r in cerebro.store.unread("alpha")] == ["old"]


def test_a_workspace_past_its_compilation_cap_calls_no_model(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    called: list[str] = []
    cerebro = workspace(tmp_path, extraction=FakeExtraction())
    (tmp_path / "settings.yaml").write_text("budget:\n  compilation_daily_usd: 0.01\n")
    at = datetime(2026, 11, 17, 12, tzinfo=UTC)
    capped = Cerebro(tmp_path, store=cerebro.store, extraction=FakeExtraction(), clock=lambda: at,
                     connectors=[FakeConnector("notes", NOTES)],
                     agent_run=ScriptedRun(lambda prompt: called.append(prompt) or cited(prompt)))
    capped.store.append("spend", {"at": "2026-11-17T11:00:00Z", "layer": "compilation", "usd": 1.0})
    result = capped.run_once()
    assert result.compiled == [] and called == [] and result.failed == {} and result.waiting_runs == ["reports/weekly"]


def test_an_article_with_a_key_reads_the_facts_of_a_note_whose_header_carries_it(tmp_path: Path) -> None:
    from cerebro.caller import Caller

    headed = Record(id="n9", source="notes", revision="1", keys={"project": ["Atlas"]}, body="Project: Atlas\n\nIt moved.")
    cerebro = workspace(tmp_path, extraction=FakeExtraction(), notes=FakeConnector("notes", [headed]))
    cerebro.store.create(Identity("projects/atlas", "projects", "Atlas", {"project": ["atlas"]}))
    cerebro.run_once()
    read = cerebro.lookup.query(Caller("you", "person"), "facts", {"about": "projects/atlas"}).items
    assert [f.text for f in read] == ["It moved."]


def test_nothing_reaches_an_article_by_its_name_and_no_model_is_asked_about_one(tmp_path: Path) -> None:
    from cerebro.caller import Caller
    from cerebro.fakes import FakeDecider

    named = Record(id="n10", source="notes", revision="1", keys=WEEKLY, fields={"subject": "Atlas"}, body="Atlas grew.")
    cerebro = workspace(tmp_path, extraction=FakeExtraction(), notes=FakeConnector("notes", [named]))
    cerebro.decider = decider = FakeDecider()
    cerebro.store.create(Identity("projects/atlas", "projects", "Atlas", {"project": ["atlas"]}))
    assert cerebro.run_once().extracted == 1
    assert cerebro.lookup.query(Caller("you", "person"), "facts", {"about": "projects/atlas"}).items == []
    assert [state for state, _ in decider.asked if "candidates" in state] == []  # no judge asks of a name


def test_a_pass_reads_every_page_of_a_source(tmp_path: Path) -> None:
    cerebro = workspace(tmp_path, extraction=FakeExtraction(), notes=FakeConnector("notes", NOTES, page_size=1))
    result = cerebro.run_once()
    assert result.listed == {"notes": 3} and result.extracted == 3  # every page is extracted, not only the last


def test_an_agents_own_model_and_the_settings_zone_reach_the_workspace(tmp_path: Path) -> None:
    (tmp_path / "agents" / "reports").mkdir(parents=True)
    (tmp_path / "settings.yaml").write_text("timezone: Asia/Tokyo\n")
    (tmp_path / "agents" / "reports" / "weekly.md").write_text(
        "---\nmodel: { provider: fireworks, model: glm-5p3-flash }\n---\n\n# Output\n\n## Summary\n")
    cerebro = Cerebro(tmp_path, store=desk())
    assert cerebro.model_of(cerebro.agents[0]).model == "glm-5p3-flash"
    assert str(cerebro.lookup.zone) == "Asia/Tokyo"


def test_a_curator_runs_before_extraction_and_only_what_it_admits_is_extracted(tmp_path: Path) -> None:
    (tmp_path / "agents" / "notes").mkdir(parents=True)
    (tmp_path / "agents" / "notes" / "curator.md").write_text("---\nauthority: { admit: true, archive: true, merge: true, split: true }\n---\nKeep notes.\n")
    notes = FakeConnector("notes", [Record(id=f"n{n}", source="notes", revision="1", at="2026-11-10T09:00:00Z",
                                           body=f"Note {n}.", keys={"topic": [topic]})
                                    for n, topic in enumerate(["alpha", "beta"])], ingest=("none",))
    admits = ScriptedRun(lambda prompt: cited(prompt),
                         calls=[("admit", {"article": "notes/alpha",
                                           "frontmatter": {"title": "Alpha", "identity": {"topic": ["alpha"]}},
                                           "reason": "asked for"})])
    cerebro = workspace(tmp_path, extraction=FakeExtraction(), notes=notes, run=admits, line=ABOUT_NOTES)
    result = cerebro.run_once()
    assert result.due["notes/curator"] == "change" and "notes/curator" not in result.failed
    assert cerebro.store.article("notes/alpha").identity.keys == {"topic": ["alpha"]}
    assert result.extracted == 1 and cerebro.store.state("failed:notes") == []


def test_the_loop_behind_serve_runs_pass_after_pass_and_a_pass_that_raises_does_not_end_it(tmp_path: Path) -> None:
    from cerebro.runner import PassResult, run_forever

    hands = Hands(datetime(2026, 11, 17, 9, tzinfo=UTC))
    cerebro = workspace(tmp_path, extraction=FakeExtraction(), clock=hands)
    sources, slept, passes, errors = cerebro.connectors, [], [], []

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        cerebro.connectors = None if len(slept) == 1 else sources  # type: ignore[assignment]  # the second pass raises
        hands.move(seconds=seconds)

    def keep(result: PassResult) -> None:
        passes.append(result)

    count = run_forever(cerebro, interval=60, stop=lambda: len(passes) == 2, sleep=sleep, on_pass=keep,
                        on_error=errors.append)
    assert count == 3 and slept == [60, 60] and len(errors) == 1
    assert passes[0].compiled == ["reports/weekly"] and passes[1].compiled == []


def test_a_cursor_that_does_not_read_is_cleared_with_a_notice_and_the_next_pass_lists_from_the_start(
        tmp_path: Path) -> None:
    cerebro = workspace(tmp_path, extraction=FakeExtraction())
    cerebro.store.set_state("cursor:notes", "999")
    first = cerebro.run_once()
    assert "sources/notes" not in first.failed and cerebro.store.state("cursor:notes") is None
    assert any(line.startswith("sources/notes: its cursor did not read") for line in first.notices)
    assert cerebro.run_once().listed == {"notes": 3}


def test_a_tell_whose_extraction_failed_is_kept_and_extracted_by_a_later_pass(tmp_path: Path) -> None:
    from cerebro import Caller
    from cerebro.article import Identity
    from cerebro.budget import BudgetSpent

    class CapOnce(FakeExtraction):
        stopped = False

        def extract(self, record: Record) -> Any:
            if record.source == "tell" and not self.stopped:
                self.stopped = True
                raise BudgetSpent("extraction spent its cap")
            return super().extract(record)

    cerebro = workspace(tmp_path, extraction=CapOnce(), notes=FakeConnector("notes", []))
    cerebro.store.create(Identity("reports/alder", "reports", "Alder"))
    told = cerebro.tell(Caller("you", "person"), "The renewal moved to March.", "reports/alder", as_="fact")
    told_landed(cerebro.store)
    assert cerebro.store.record(told.record) is not None and cerebro.store.state("cerebro:failed:tell") == [told.record]
    assert cerebro.run_once().extracted == 1 and len(reads(cerebro.store, cerebro.extraction, "reports/alder")) == 1
    assert cerebro.store.state("cerebro:failed:tell") == []


def test_an_agent_another_pass_holds_waits_and_a_lapsed_lease_lets_it_run(tmp_path: Path) -> None:
    hands = Hands(datetime(2026, 11, 17, 9, tzinfo=UTC))
    cerebro = workspace(tmp_path, extraction=FakeExtraction(), clock=hands)
    cerebro.store.set_state("lease:reports/weekly", {"by": "another", "until": "2026-11-17T09:30:00+00:00"})
    held = cerebro.run_once()
    assert held.compiled == [] and "another process runs it now" in held.skipped["reports/weekly"]
    hands.move(minutes=31)
    assert cerebro.run_once().compiled == ["reports/weekly"]
    assert cerebro.store.state("lease:reports/weekly") is None


ABOUT_NOTES = "facts: { about: notes/* }"  # reads only the notes that carry a key of an article of notes


def curated_notes(tmp_path: Path, records: list[Record], **options: Any) -> Cerebro:
    """A workspace whose notes curator keeps the notes collection, and whose report reads only the notes that carry a
    key of one of its articles."""
    (tmp_path / "agents" / "notes").mkdir(parents=True, exist_ok=True)
    (tmp_path / "agents" / "notes" / "curator.md").write_text("---\nauthority: { admit: true, archive: true, merge: true, split: true }\n---\nKeep notes.\n")
    return workspace(tmp_path, notes=FakeConnector("notes", records, ingest=("none",)), line=ABOUT_NOTES, **options)


def note(id: str, topic: str, body: str = "A note.", **fields: Any) -> Record:
    return Record(id=id, source="notes", revision="1", at="2026-11-10T09:00:00Z", body=body,
                  keys={"topic": [topic]}, fields=dict(fields))


def test_a_daily_agent_runs_once_each_local_day(tmp_path: Path) -> None:
    hands = Hands(datetime(2026, 11, 17, 14, tzinfo=UTC))  # 23:00 in Tokyo
    cerebro = workspace(tmp_path, "[daily]", FakeExtraction(), clock=hands, settings="timezone: Asia/Tokyo\n")
    assert cerebro.run_once().due["reports/weekly"].startswith("daily")
    hands.move(minutes=30)
    assert "reports/weekly" not in cerebro.run_once().due  # the same local day
    hands.move(hours=1, minutes=30)  # 01:00 the next day in Tokyo
    assert cerebro.run_once().due["reports/weekly"].startswith("daily")


def test_a_scheduled_compile_runs_with_nothing_new(tmp_path: Path) -> None:
    hands = Hands(datetime(2026, 11, 16, 9, tzinfo=UTC))  # a Monday
    cerebro = workspace(tmp_path, "[weekly]", FakeExtraction(), clock=hands)
    assert cerebro.run_once().compiled == ["reports/weekly"]
    hands.move(days=7)
    assert cerebro.run_once().compiled == ["reports/weekly"]


def test_a_scheduled_run_that_fails_gets_one_more_try_in_its_period(tmp_path: Path) -> None:
    from cerebro.run import Run

    class Fails(AgentRun):
        def run(self, agent: Any, evidence: Any, tools: Any, budget: Any) -> Run:
            return Run("run_f", agent.id, agent.target, "failed", note="the provider refused it")

    hands = Hands(datetime(2026, 11, 16, 9, tzinfo=UTC))
    cerebro = workspace(tmp_path, "[weekly]", FakeExtraction(), clock=hands, run=Fails())
    for tried in (True, True, False):
        assert ("reports/weekly" in cerebro.run_once().failed) is tried
        hands.move(hours=1)


def test_a_curator_whose_run_failed_waits_as_a_failed_writer_does_then_runs_again(tmp_path: Path) -> None:
    from cerebro.run import Run

    class Fails(AgentRun):
        def run(self, agent: Any, evidence: Any, tools: Any, budget: Any) -> Run:
            return Run("run_f", agent.id, agent.target, "failed", note="the provider refused it")

    hands = Hands(datetime(2026, 11, 17, 9, tzinfo=UTC))
    cerebro = curated_notes(tmp_path, [], extraction=FakeExtraction(), clock=hands, run=Fails())
    assert [r.agent for r in cerebro.run_once().runs if r.agent == "notes/curator"] == ["notes/curator"]
    waited = cerebro.run_once()
    assert not [r for r in waited.runs if r.agent == "notes/curator"]
    assert waited.skipped["notes/curator"] == ("its run failed 1 time, so it waits until 2026-11-17T09:00:30Z before it "
                                               "runs again, or until its file, workspace.md or settings.yaml changes")
    hands.move(seconds=30)
    assert [r.agent for r in cerebro.run_once().runs if r.agent == "notes/curator"] == ["notes/curator"]
    assert "waits until 2026-11-17T09:01:30Z" in cerebro.run_once().skipped["notes/curator"]  # 60 s after the second


def test_a_pass_with_concurrency_left_null_runs_at_the_default_width(tmp_path: Path) -> None:
    from cerebro.fakes import FakeDecider

    cerebro = workspace(tmp_path, extraction=FakeExtraction(), settings="compile: { concurrency: null }\n")
    cerebro.decider = FakeDecider()
    result = cerebro.run_once()
    assert result.extracted == len(NOTES) and not result.failed


def test_a_fact_a_run_read_through_its_query_tool_may_be_cited_and_moves_its_digest(tmp_path: Path) -> None:
    (tmp_path / "agents" / "reports").mkdir(parents=True)
    (tmp_path / "settings.yaml").write_text("{}\n")
    (tmp_path / "agents" / "reports" / "weekly.md").write_text("---\nheartbeat: [change]\n---\n\n# Output\n\n## Summary\n")
    facts = FakeExtraction()

    def write(prompt: str) -> dict[str, str]:  # the model cites what its tool returned; its evidence holds nothing
        held = facts.facts(source="notes")
        return {"Summary": f"{held[0].text} [^{held[0].id}]"} if held else {}

    cerebro = Cerebro(tmp_path, clock=lambda: ON, store=desk(), extraction=facts, connectors=[FakeConnector("notes", NOTES[:1])],
                      agent_run=ScriptedRun(write, calls=[("query", {"source": "facts"})]))
    first = cerebro.run_once()
    assert first.compiled == ["reports/weekly"] and first.warnings == []
    compilation = cerebro.store.article("reports/weekly").compilations[0]
    assert [c.id for c in compilation.citations] == [f.id for f in facts.facts()]
    assert cerebro.run_once().runs == []  # what it read by tool has not moved
    facts.retract(facts.facts()[0].id)
    again = cerebro.run_once()
    assert len(again.runs) == 1 and again.skipped == {}  # a fact it read by tool moved, so it runs again


def test_read_counts_the_facts_last_said_after_the_articles_last_run_and_none_said_before(tmp_path: Path) -> None:
    from cerebro.caller import Caller

    hands = Hands(datetime(2026, 11, 18, 9, tzinfo=UTC))
    notes = FakeConnector("notes", NOTES[:2])
    cerebro = workspace(tmp_path, extraction=FakeExtraction(), notes=notes, clock=hands, run=ScriptedRun(cited, clock=hands))
    cerebro.run_once()
    you = Caller("you", "person")
    assert cerebro.lookup.read(you, ["reports/weekly"]).facts_since_compiled == {"reports/weekly": 0}
    notes.add(Record(id="later", source="notes", revision="1", at="2026-11-18T10:00:00Z", body="Said later.", keys=WEEKLY))
    notes.add(Record(id="older", source="notes", revision="1", at="2026-11-01T09:00:00Z", body="Said before.",
                     keys=WEEKLY))  # extracted after the run, and said before it
    hands.move(hours=2)
    cerebro.run_once(agents=False)
    read = cerebro.lookup.read(you, ["reports/weekly"])
    assert read.facts_since_compiled == {"reports/weekly": 1}
    assert [f.text for f in read.since_written["reports/weekly"]] == ["Said later."]


def test_a_source_that_fails_before_it_lists_anything_is_a_failure_and_not_a_listing(tmp_path: Path) -> None:
    class Down(FakeConnector):
        def list(self, since: str | None = None) -> Any:
            raise OSError("the source is down")

    result = workspace(tmp_path, extraction=FakeExtraction(), notes=Down("notes", [])).run_once()
    assert "notes" not in result.listed and result.failed["sources/notes"] == "OSError: the source is down"


def test_a_pass_says_when_an_agent_filters_facts_on_a_kind_no_fact_carries(tmp_path: Path) -> None:
    workspace(tmp_path)  # lays the workspace out
    for name, line in (("risks", "query: { from: facts, classes: risk_objection }"),
                       ("streams", "facts: { classes: [goal, note] }")):
        (tmp_path / "agents" / "reports" / f"{name}.md").write_text(
            f"---\nevidence:\n  - {line}\nheartbeat: [manual]\n---\n\n# Output\n\n## Risks\n")
    cerebro = workspace(tmp_path, extraction=FakeExtraction())
    assert cerebro.refused == []
    cerebro.run_once()  # the first pass makes the facts, each of the stand-in's one kind
    notices = [line for line in cerebro.run_once().notices if "filters facts" in line]
    said = ", a kind no fact here carries (note), so that line reads nothing: drop the filter, or give the facts layer that kind"
    assert sorted(notices) == [f"agents/reports/risks.md filters facts on risk_objection{said}",
                               f"agents/reports/streams.md filters facts on goal{said}"]


def test_a_left_line_says_on_the_next_run_what_left_since_the_last_write_and_a_script_prints_into_it_masked(
        tmp_path: Path) -> None:
    from cerebro.article import Property
    from cerebro.caller import Caller

    (tmp_path / "agents" / "reports").mkdir(parents=True)
    (tmp_path / "settings.yaml").write_text("{}\n")
    (tmp_path / "scripts").mkdir()
    script = tmp_path / "scripts" / "usage.sh"
    script.write_text("#!/bin/sh\necho \"seats in use: 40, key sekret-value-0001\"\n")
    script.chmod(0o755)
    (tmp_path / "agents" / "reports" / "weekly.md").write_text(
        "---\nevidence:\n  - query: { from: projects, stage: open }\n  - left: { from: projects, stage: open }\n"
        "  - script: { run: scripts/usage.sh }\nheartbeat: { on: [change], cooldown: 1m }\n---\n\n# Output\n\n"
        "## Summary\n")
    seen: list[str] = []
    hands = Hands(datetime(2026, 11, 18, 9, tzinfo=UTC))
    cerebro = Cerebro(tmp_path, store=desk(), extraction=FakeExtraction(), connectors=[], clock=hands,
                      agent_run=ScriptedRun(lambda prompt: seen.append(prompt) or {"Summary": "Open [^projects/apollo]."}, clock=hands))
    cerebro.mask.add("sekret-value-0001")
    you = Caller("you", "person")
    for id in ("projects/apollo", "projects/vega"):
        cerebro.store.create(Identity(id=id, collection="projects", title=id.split("/")[1].title()))
        cerebro.store.set_field(id, "stage", Property("open", you, "2026-11-01T09:00:00Z"))
    first = cerebro.run_once()
    assert first.compiled == ["reports/weekly"], (first.failed, first.warnings)
    assert "seats in use: 40" in seen[0] and "sekret-value-0001" not in seen[0]  # its output, masked
    assert "Why it left" not in seen[0]
    cerebro.store.set_field("projects/vega", "stage", Property("closed", you, "2026-11-02T09:00:00Z"))
    hands.move(minutes=2)
    cerebro.run_once()
    assert len(seen) == 2 and "Why it left: stage is now closed" in seen[1]


class Curators(AgentRun):
    """Two curators' runs: the zones curator admits Zone A after a short wait, and the alerts curator admits an
    alert for each zone its evidence holds, so what it admits depends on whether the zones curator ran first."""

    def run(self, agent: Any, evidence: Any, tools: Any, budget: Any) -> Any:
        import time

        if agent.id == "zones/curator":
            time.sleep(0.02)  # long enough that a run side by side starts before this one admits
            calls = [("admit", {"article": "zones/zone-a", "frontmatter": {"title": "Zone A"}, "reason": "a zone"})]
        else:
            seen = ScriptedRun(lambda prompt: {}).run(agent, evidence, [], budget).transcript[0].text
            calls = [("admit", {"article": f"alerts/{_slug(f"Alert {zone}")}",
                                "frontmatter": {"title": f"Alert {zone}"},
                                "reason": "a zone to watch"})
                     for zone in sorted(set(re.findall(r"zones/(zone-\w+)", seen)))]
        return ScriptedRun(lambda prompt: {}, calls=calls).run(agent, evidence, tools, budget)


def test_curators_run_one_at_a_time_after_what_they_read_so_a_pass_admits_the_same_every_time(tmp_path: Path) -> None:
    held = []
    for n in range(5):
        root = tmp_path / str(n)
        for collection, evidence in (("alerts", "evidence:\n  - query: { from: zones }\n"), ("zones", "")):
            (root / "agents" / collection).mkdir(parents=True)
            (root / "agents" / collection / "curator.md").write_text(f"---\nauthority: {{ admit: true, archive: true, merge: true, split: true }}\n{evidence}---\nKeep.\n")
        (root / "settings.yaml").write_text("compile: { concurrency: 8 }\n")  # the thread pool on, as wide as it goes
        cerebro = Cerebro(root, store=MemoryStore(), agent_run=Curators())
        ran = [run.agent for run in cerebro.run_once().runs]
        assert ran == ["zones/curator", "alerts/curator"]  # the one that reads zones runs after its curator
        held.append((sorted(a.identity.id for c in cerebro.store.collections() for a in cerebro.store.query(c)),
                     sorted(p.target for p in proposals(cerebro.store) if p.status == "waiting")))
    assert held == [(["zones/zone-a"], ["alerts/alert-zone-a"])] * 5  # zones left its first run: alerts is late


def test_a_tell_that_fails_while_a_pass_retries_the_told_list_stays_on_it(monkeypatch: Any) -> None:
    from types import SimpleNamespace

    from cerebro import runner
    from cerebro.records import RETRY
    from cerebro.store import SQLiteStore

    store = SQLiteStore()
    store.keep(Record(id="r_old", source="tell", revision="1", body="x"))
    store.set_state(RETRY, ["r_old"])

    def extract(store_: Any, extraction: Any, record: Record, at: str, **options: Any) -> list[str]:
        store.set_state(RETRY, [*(store.state(RETRY) or []), "r_new"])  # a tell over MCP failed meanwhile
        return ["f1"]

    monkeypatch.setattr(runner, "extract_told", extract)
    workspace = SimpleNamespace(store=store, lookup=SimpleNamespace(extraction=object()),
                            clock=lambda: datetime(2026, 11, 18, tzinfo=UTC))
    runner._retry_told(workspace, runner.PassResult())
    assert store.state(RETRY) == ["r_new"]


def test_a_lease_is_renewed_while_its_run_goes_on_and_given_back_when_it_ends(monkeypatch: Any) -> None:
    import threading
    from types import SimpleNamespace

    import pytest

    from cerebro import runner
    from cerebro.store import SQLiteStore

    now = [datetime(2026, 11, 18, 9, tzinfo=UTC)]
    workspace = SimpleNamespace(store=SQLiteStore(), clock=lambda: now[0])
    agent = SimpleNamespace(id="things/article")
    renewed = threading.Event()
    real = runner._renew
    monkeypatch.setattr(runner, "RENEW", 0.01)
    monkeypatch.setattr(runner, "_renew", lambda *a: (real(*a), renewed.set()))
    with runner.hold(workspace, agent):
        now[0] += timedelta(seconds=runner.LEASE + 1)  # the run goes on past its first lease
        renewed.clear()
        assert renewed.wait(2)
        with pytest.raises(runner.LeaseHeld, match="things/article is running in another process"), \
                runner.hold(workspace, agent):
            pass
    with runner.hold(workspace, agent):  # given back once the run ended
        pass


def test_a_readers_renewal_that_lands_once_it_lets_go_holds_nothing() -> None:
    from types import SimpleNamespace

    from cerebro import runner
    from cerebro.store import SQLiteStore

    reader = runner.Reader(SimpleNamespace(store=SQLiteStore(), clock=lambda: ON))
    reader.hold()
    reader.done.set()  # it lets go, while its keeper's renewal is still under way
    reader.hold(keep=False)
    reader.hold()  # the renewal lands
    assert reader.workspace.store.state(runner.READERS) == {}


def test_a_lease_renewal_that_fails_is_said_in_one_line_and_a_busy_store_is_not(
        tmp_path: Path, monkeypatch: Any, caplog: pytest.LogCaptureFixture) -> None:
    import threading
    from types import SimpleNamespace

    from cerebro import runner
    from cerebro.store import StoreBusy

    failures, tried = [StoreBusy("busy"), OSError("the disk is full")], threading.Event()

    def renew(*args: Any) -> None:
        if failures:
            raise failures.pop(0)
        tried.set()

    monkeypatch.setattr(runner, "RENEW", 0.01)
    monkeypatch.setattr(runner, "_renew", renew)
    with runner.hold(workspace(tmp_path), SimpleNamespace(id="reports/weekly")):
        assert tried.wait(2)
    assert [(r.getMessage(), r.exc_info) for r in caplog.records] == [
        ("renewing the leases of a run failed: the disk is full", None)]


def test_a_pass_whose_leases_were_not_given_back_leaves_them_to_the_next_pass_of_its_own_process(
        tmp_path: Path, monkeypatch: Any) -> None:
    from types import SimpleNamespace

    from cerebro import runner
    from cerebro.store import StoreBusy

    cerebro = workspace(tmp_path, "[manual]", FakeExtraction(), clock=Hands(datetime(2026, 11, 18, 9, tzinfo=UTC)))
    real = runner._release

    def busy(workspace: Any, agents: list[Any], token: str) -> None:  # the store is busy as the leases go back
        kind, held = type(workspace.store), type(workspace.store).exclusive
        kind.exclusive = lambda store: (_ for _ in ()).throw(StoreBusy("the store is busy")) if agents else held(store)
        try:
            real(workspace, agents, token)
        finally:
            kind.exclusive = held

    monkeypatch.setattr(runner, "_release", busy)
    with pytest.raises(StoreBusy):
        cerebro.run_once()
    monkeypatch.undo()
    again = cerebro.run_once()
    assert again.listed == {"notes": 0} and "sources" not in again.skipped  # listed again, with none new
    assert not [line for line in again.notices if "took over" in line]
    two = [SimpleNamespace(id="reports/a"), SimpleNamespace(id="reports/b")]  # a release that fails at the first
    assert [runner._lease(cerebro, agent, "first") for agent in two] == ["", ""]  # type: ignore[arg-type]
    with pytest.raises(StoreBusy):
        busy(cerebro, two, "first")
    assert [runner._lease(cerebro, agent, "next") for agent in two] == ["", ""]  # type: ignore[arg-type]
    monkeypatch.setattr(runner, "_release", busy)
    with pytest.raises(StoreBusy):
        cerebro.run_once()
    assert runner.let_go(cerebro) == 3 and cerebro.store.state("lease:#sources") is None  # the two held, and the left


def test_a_pass_whose_store_stops_opening_as_it_compiles_fails_once_in_the_stores_line_and_the_next_pass_runs(
        tmp_path: Path, monkeypatch: Any) -> None:
    from cerebro import runner
    from cerebro.store import StoreError

    cerebro, down, other, said = workspace(tmp_path, extraction=FakeExtraction()), [], threading.Event(), threading.Event()
    waited, real = threading.Event(), runner.wait

    def wait(*args: Any, **kwargs: Any) -> Any:  # the pass waits on its compiles once the store's line is said
        if said.is_set():
            waited.set()
        return real(*args, **kwargs)

    monkeypatch.setattr(runner, "wait", wait)
    (tmp_path / "agents" / "reports" / "daily.md").write_text(
        (tmp_path / "agents" / "reports" / "weekly.md").read_text())  # two articles to compile, side by side
    cerebro.agents_read()
    cerebro.store.create(Identity("reports/daily", "reports", "Daily", keys=WEEKLY))
    line = "the database does not open (server closed the connection)"

    def compile(agent: Any, *, this: str, **kwargs: Any) -> Any:
        if this == "reports/daily":  # fails first, while the other is still under way
            other.wait(10)
            down.append(True)
            raise StoreError(line)
        other.set()
        waited.wait(10)  # still under way until the pass waits on it
        raise StoreError(line)

    def cursor() -> int:
        if down:
            said.set()
            raise StoreError(line)
        return MemoryStore.cursor(cerebro.store)

    cerebro.compile, cerebro.store.cursor = compile, cursor  # type: ignore[method-assign]
    with pytest.raises(StoreError, match="the database does not open"):
        cerebro.run_once()
    down.clear()  # the database is back
    del cerebro.compile
    assert cerebro.run_once().compiled == ["reports/daily", "reports/weekly"]


def test_a_compile_the_busy_store_failed_fails_alone_and_the_pass_goes_on(tmp_path: Path) -> None:
    from cerebro.store import StoreBusy, StoreError

    cerebro = workspace(tmp_path, extraction=FakeExtraction())

    def compile(agent: Any, **kwargs: Any) -> Any:
        raise StoreBusy("the store is busy")

    def cursor() -> int:  # a store asked again while busy, which would wait, then fail the whole pass
        raise StoreError("the store is busy")

    cerebro.compile, cerebro.store.cursor = compile, cursor  # type: ignore[method-assign]
    passed = cerebro.run_once()
    assert list(passed.failed) == ["reports/weekly"] and "the store is busy" in passed.failed["reports/weekly"]


def test_a_pass_leaves_the_sources_to_a_pass_in_another_process_that_lists_them(tmp_path: Path) -> None:
    hands = Hands(datetime(2026, 11, 18, 9, tzinfo=UTC))
    extraction = FakeExtraction()
    cerebro = workspace(tmp_path, "[manual]", extraction, clock=hands)
    cerebro.store.set_state("lease:#sources", {"by": "another", "until": "2026-11-18T09:30:00Z"})
    held = cerebro.run_once()
    assert held.listed == {} and extraction.facts() == [] and "lapse at 2026-11-18T09:30:00Z" in held.skipped["sources"]
    hands.move(minutes=31)
    assert cerebro.run_once().listed == {"notes": 3}


def test_a_source_named_kept_keeps_its_own_state_and_one_named_tell_is_refused(tmp_path: Path) -> None:
    import pytest

    from cerebro.fakes import items_app
    from cerebro.project import WorkspaceError

    (tmp_path / "settings.yaml").write_text("{}\n")
    kept = [Record(id=f"k{n}", source="kept", revision="1", body=f"Note {n}.") for n in range(2)]
    cerebro = Cerebro(tmp_path, store=desk(), extraction=FakeExtraction(), apps=[items_app()],
                      connectors=[FakeConnector("kept", kept)], agent_run=ScriptedRun(lambda prompt: {}))
    assert cerebro.run_once().failed == {} and cerebro.store.state("cursor:kept") is not None
    assert cerebro.run_once().failed == {}
    with pytest.raises(WorkspaceError, match="a connector is named tell, the source Cerebro keeps what people tell"):
        Cerebro(tmp_path, store=desk(), connectors=[FakeConnector("tell", [])])
    (tmp_path / "sources").mkdir()
    (tmp_path / "sources" / "tell.yaml").write_text("kind: files\nselect:\n  - glob: \"t/*.md\"\n")
    with Cerebro(tmp_path, store=desk()) as loaded:
        assert "tell" not in loaded.connectors
        assert "sources/tell.yaml: the name tell is the source Cerebro keeps what people tell it under" in \
            loaded.refused[0]


def test_an_agent_whose_script_prints_something_new_each_time_waits_out_the_workspace_cooldown(tmp_path: Path) -> None:
    (tmp_path / "agents" / "reports").mkdir(parents=True)
    (tmp_path / "settings.yaml").write_text("{}\n")
    (tmp_path / "scripts").mkdir()
    script = tmp_path / "scripts" / "now.sh"
    script.write_text("#!/bin/sh\ndate +%s%N\n")
    script.chmod(0o755)
    (tmp_path / "agents" / "reports" / "clock.md").write_text(
        "---\nevidence:\n  - script: { run: scripts/now.sh }\nheartbeat: [change]\n---\n\n# Output\n\n## Summary\n")
    hands = Hands(datetime(2026, 11, 18, 9, tzinfo=UTC))
    runs: list[str] = []
    cerebro = Cerebro(tmp_path, store=desk(), extraction=FakeExtraction(), clock=hands,
                      agent_run=ScriptedRun(lambda prompt: runs.append(prompt) or {"Summary": "x [^script:scripts/now.sh:1]"}, clock=hands))
    assert cerebro.agent("reports/clock").cooldown is None  # the workspace's schedule.articles, 4h, covers it
    assert not any("cooldown" in line for line in cerebro.notices)
    for _ in range(3):
        cerebro.run_once(scheduled=True)
        hands.move(seconds=30)
    assert len(runs) == 1
    hands.move(hours=4)
    cerebro.run_once(scheduled=True)
    assert len(runs) == 2


def test_a_record_deleted_at_its_source_leaves_its_article_in_the_working_set_and_its_writer_runs_again(
        tmp_path: Path) -> None:
    (tmp_path / "agents" / "things").mkdir(parents=True)
    (tmp_path / "settings.yaml").write_text("{}\n")
    (tmp_path / "agents" / "things" / "article.md").write_text(
        "---\nevidence:\n  - facts: { about: this }\nheartbeat: [change]\n---\n\n# Output\n\n## Summary\n")
    part = Record(id="P1", source="parts", revision="1", at="2026-11-10T09:00:00Z", body="Alder ships in May.",
                  keys={"part_id": ["P1"]})
    source, runs = FakeConnector("parts", [part]), []
    cerebro = Cerebro(tmp_path, clock=lambda: ON, store=MemoryStore(), extraction=FakeExtraction(), connectors=[source],
                      agent_run=ScriptedRun(lambda prompt: runs.append(prompt) or cited(prompt)))
    cerebro.store.create(Identity("things/alder", "things", "Alder", {"part_id": ["P1"]}))
    cerebro.run_once()
    source.remove("P1")
    cerebro.run_once()
    assert cerebro.store.article("things/alder").identity.status == "active"
    assert len(runs) == 2  # its fact retired, so its writer wrote again from what is left


def test_the_state_of_a_source_or_an_agent_that_went_is_let_go(tmp_path: Path) -> None:
    hands = Hands(datetime(2026, 11, 18, 9, tzinfo=UTC))
    cerebro = workspace(tmp_path, "[change]", FakeExtraction(), clock=hands)
    cerebro.run_once()
    cerebro.store.keep_unread("notes", [Record(id="x", source="notes", revision="1")])
    cerebro.store.set_state("material:reports/weekly", {"reports/subagents/x": {"text": "returned"}})
    assert cerebro.store.state("heartbeat:reports/weekly") is not None
    (tmp_path / "agents" / "reports" / "weekly.md").unlink()
    gone = Cerebro(tmp_path, store=cerebro.store, extraction=FakeExtraction(), clock=hands,
                   agent_run=ScriptedRun(lambda prompt: {}))
    gone.run_once()
    assert cerebro.store.state("heartbeat:reports/weekly") is None and list(cerebro.store.unread("notes")) == []
    assert cerebro.store.state("material:reports/weekly") is None  # what its subagents returned goes with it


class Counting(FakeConnector):
    """A stand-in that counts each listing, as each would be a request to a real source."""

    def __init__(self, *args: Any, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self.asked = 0

    def list(self, since: str | None = None) -> Any:
        self.asked += 1
        return super().list(since)


def test_under_serve_a_source_is_checked_on_its_refresh_and_a_quiet_pass_costs_nothing(
        tmp_path: Path) -> None:
    hands = Hands(datetime(2026, 11, 18, 9, tzinfo=UTC))
    notes = Counting("notes", NOTES)
    runs: list[str] = []
    cerebro = workspace(tmp_path, "[change]", FakeExtraction(), notes, hands,
                    run=ScriptedRun(lambda prompt: runs.append(prompt) or cited(prompt), clock=hands))
    first = cerebro.run_once(scheduled=True)  # never checked: due
    assert notes.asked == 1 and first.listed == {"notes": 3} and len(runs) == 1
    check = cerebro.checks()["notes"]
    assert check == {"at": "2026-11-18T09:00:00Z", "finished": True, "next": "2026-11-18T09:15:00Z"}
    hands.move(seconds=30)
    quiet = cerebro.run_once(scheduled=True)  # the agents' ping: no source due, nothing moved
    assert notes.asked == 1 and quiet.listed == {} and len(runs) == 1 and quiet.runs == []
    assert cerebro.run_once().listed == {"notes": 0} and notes.asked == 2  # serve --once checks now
    hands.move(minutes=15)
    cerebro.run_once(scheduled=True)
    assert notes.asked == 3
    (tmp_path / "sources").mkdir()
    (tmp_path / "sources" / "notes.yaml").write_text("kind: github\nrefresh: 1h\n")  # read for its refresh
    cerebro.run_once()
    assert cerebro.checks()["notes"]["next"] == "2026-11-18T10:15:30Z"


class Slow(FakeExtraction):
    """A facts layer that takes six minutes of `hands` to read each record."""

    def __init__(self, hands: Hands):
        super().__init__()
        self.hands = hands

    def extract(self, record: Record) -> Any:
        self.hands.move(minutes=6)
        return super().extract(record)


def long_read(tmp_path: Path) -> tuple[Cerebro, Hands]:
    """A workspace whose five notes its report reads take half an hour to read, beside one nothing reaches, and whose
    source is checked once an hour and lists two notes a page, a minute a page."""
    hands = Hands(datetime(2026, 11, 18, 9, tzinfo=UTC))
    held = replace(NOTES[0], id="held", body="A note no line reaches.", keys={})
    notes = Counting("notes", [*(replace(NOTES[0], id=f"n{n}", body=f"Note {n}.") for n in range(5)), held],
                     page_size=2, ingest=("none",))
    listing = notes.list
    notes.list = lambda since=None: (hands.move(minutes=1), listing(since))[1]  # type: ignore[method-assign]
    cerebro = workspace(tmp_path, "[change]", Slow(hands), notes, hands,
                        line="query: { from: facts, source: notes, about: this }")
    (tmp_path / "sources").mkdir()
    (tmp_path / "sources" / "notes.yaml").write_text("kind: github\nrefresh: 1h\n")  # read for its refresh
    return cerebro, hands


def test_a_long_listings_and_a_long_reads_progress_lines_are_said_off_a_terminal_and_never_onto_the_drawn_screen(
        tmp_path: Path) -> None:
    said: dict[bool, list[str]] = {}
    for drawn in (False, True):  # the drawn screen counts each source's records on its own rows
        cerebro, _ = long_read(tmp_path / str(drawn))
        said[drawn] = []
        cerebro.run_once(scheduled=True, say=said[drawn].append, on=(lambda event: None) if drawn else None)
    assert "list      sources/notes: 2 records listed so far" in said[False]
    assert any(line.startswith("extract   ") for line in said[False])
    assert not any(line.startswith(("list      ", "extract   ")) for line in said[True])


def test_a_long_read_gives_way_to_compile_and_the_next_pass_under_serve_reads_on_though_its_source_is_not_due(
        tmp_path: Path) -> None:
    cerebro, hands = long_read(tmp_path)
    first = cerebro.run_once(scheduled=True)  # it reads for schedule.sources, 15 minutes, then compiles
    assert (first.read, first.compiled) == (3, ["reports/weekly"]) and cerebro.status()["unread"] == {"notes": 2}
    hands.move(seconds=30)
    second = cerebro.run_once(scheduled=True)  # within its hour: not listed again
    assert second.read == 2 and cerebro.status()["unread"] == {}  # the row nothing reaches is not counted
    assert [record.id for record in cerebro.store.unread("notes")] == ["held"]
    assert cerebro.connectors["notes"].inner.asked == 3  # its three pages, all in the first pass



def test_an_article_never_written_waits_while_none_of_its_own_records_is_read_but_not_for_one_whose_read_failed(
        tmp_path: Path) -> None:
    from cerebro import preview

    class Refused(FakeConnector):
        def get(self, id: str) -> Record:
            if id == "bad":
                raise RuntimeError("HTTP 403: forbidden")
            return super().get(id)

    hands, store = Hands(datetime(2026, 11, 18, 9, tzinfo=UTC)), MemoryStore()
    notes = Refused("notes", [replace(NOTES[0], id=f"r{n}", at=f"2026-11-1{n}T09:00:00Z", body=f"Part {n} moved.",
                                      keys={"part": [f"p{n}"]}) for n in range(4)]
                    + [replace(NOTES[0], id="bad", at="2026-11-17T12:00:00Z", keys={"part": ["p4"]})], ingest=("none",))
    (tmp_path / "agents" / "parts").mkdir(parents=True)
    (tmp_path / "settings.yaml").write_text("{}\n")
    (tmp_path / "agents" / "parts" / "article.md").write_text(
        "---\nevidence:\n  - facts: { about: this }\nheartbeat: [change]\n---\n\n# Output\n\n## Summary\n")
    for n in range(5):
        store.create(Identity(f"parts/p{n}", "parts", f"P{n}", keys={"part": [f"p{n}"]}))
    cerebro = Cerebro(tmp_path, store=store, extraction=Slow(hands), clock=hands, connectors=[notes],
                      agent_run=ScriptedRun(cited, clock=hands))
    first = cerebro.run_once()  # reads the three newest, then gives way to compile: p4's only record failed
    assert [article for article in first.skipped if article.startswith("parts/")] == ["parts/p0"]
    assert first.skipped["parts/p0"] == "compiles once its sources are distilled"
    assert [(row.article, row.status) for row in preview.stale(cerebro).rows] == [("parts/p0", "waiting")]  # as the pass
    assert "parts/p0" in cerebro.run_once().compiled
    for n in range(3):  # newer than p4's new record, so the pass gives way before it
        notes.add(replace(NOTES[0], id=f"more{n}", at=f"2026-11-17T1{n}:00:00Z", keys={"part": ["p1"]}))
    notes.add(replace(NOTES[0], id="late", at="2026-11-01T09:00:00Z", keys={"part": ["p4"]}))
    article = tmp_path / "agents" / "parts" / "article.md"
    article.write_text(article.read_text() + "Keep it short.\n")  # every article runs again
    cerebro.agents_read()
    assert "parts/p4" not in cerebro.run_once().skipped  # written once: it no longer waits for its own records


def test_under_serve_a_source_not_due_asks_again_for_no_record_that_failed_and_nothing_after_its_check_failed(
        tmp_path: Path) -> None:
    class Flaky(Counting):
        def get(self, id: str) -> Record:
            got.append(id)
            if id == "bad":
                raise RuntimeError("HTTP 503: try again later")
            return super().get(id)

        def list(self, since: str | None = None) -> Any:
            if down:
                raise RuntimeError("HTTP 429: too many requests")
            return super().list(since)

    got, down, hands = [], [], Hands(datetime(2026, 11, 18, 9, tzinfo=UTC))
    notes = Flaky("notes", [*NOTES, replace(NOTES[0], id="bad")])
    cerebro = workspace(tmp_path, "[change]", FakeExtraction(), notes, hands)
    (tmp_path / "sources").mkdir()
    (tmp_path / "sources" / "notes.yaml").write_text("kind: github\nrefresh: 1h\n")  # read for its refresh
    cerebro.run_once(scheduled=True)
    hands.move(seconds=30)
    cerebro.run_once(scheduled=True)  # not due: what failed waits for its next check
    assert got.count("bad") == 1
    hands.move(hours=1)
    down.append(True)
    cerebro.run_once(scheduled=True)  # due, and its check fails: it waits out its window
    notes.add(replace(NOTES[0], id="later"))
    cerebro.store.keep_unread("notes", [replace(NOTES[0], id="later", body=None)])
    hands.move(seconds=30)
    cerebro.run_once(scheduled=True)
    assert "later" not in got


def test_a_records_unread_row_goes_as_its_facts_are_kept_not_at_the_end_of_the_pass(tmp_path: Path) -> None:
    class Counted(FakeExtraction):
        def extract(self, record: Record) -> Any:
            left.append(len(list(cerebro.store.unread("notes"))))
            return super().extract(record)

    left: list[int] = []
    cerebro = workspace(tmp_path, "[change]", Counted(), clock=Hands(datetime(2026, 11, 18, 9, tzinfo=UTC)))
    cerebro.store.keep_unread("notes", [replace(record, body=None) for record in NOTES])  # an earlier pass left them
    cerebro.store.set_state("cursor:notes", "3")  # and listed them: this pass lists nothing new
    assert cerebro.run_once(agents=False).read == 3
    assert left == [3, 2, 1]


def test_under_serve_a_file_seen_first_is_read_at_once_and_a_change_waits_until_seen_unchanged_for_the_settle_time(
        tmp_path: Path) -> None:
    import os

    hands = Hands(datetime(2026, 11, 18, 9, tzinfo=UTC))
    (tmp_path / "settings.yaml").write_text("{}\n")
    (tmp_path / "sources").mkdir()
    (tmp_path / "sources" / "local.yaml").write_text("kind: files\ndefault_window: all\nselect:\n"
                                                     "  - glob: \"local/*.md\"\n")
    (tmp_path / "local").mkdir()
    note = tmp_path / "local" / "n.md"
    note.write_text("Harbor moved.\n")
    os.utime(note, (0, 0))  # what the disk says of when it was saved is never read as a time
    cerebro = Cerebro(tmp_path, store=desk(), extraction=FakeExtraction(), clock=hands,
                      agent_run=ScriptedRun(lambda prompt: {}))
    assert cerebro.run_once(scheduled=True).listed == {"local": 1}  # first seen: read at once
    note.write_text("Harbor moved again.\n")  # a change Cerebro sees happen
    hands.move(minutes=16)
    at = hands.at
    assert cerebro.run_once(scheduled=True).listed == {"local": 0}  # it waits to be seen unchanged
    assert cerebro.checks()["local"]["next"] == stamp(at + timedelta(minutes=2))  # once it has settled
    (tmp_path / "local" / "new.md").write_text("A new note.\n")
    hands.move(seconds=95)
    assert cerebro.run_once(scheduled=True).listed == {}  # not due until the change has settled
    hands.move(seconds=30)
    assert cerebro.run_once(scheduled=True).listed == {"local": 2}  # the settled change, and the new file at once
    note.write_text("Harbor moved a third time.\n")
    assert cerebro.run_once().listed == {"local": 1}  # a pass outside serve reads at once, as serve --once does


def test_a_kept_record_whose_extraction_failed_is_extracted_on_the_next_pass(tmp_path: Path) -> None:
    from cerebro.caller import Caller
    from cerebro.fakes import items_app

    (tmp_path / "settings.yaml").write_text("{}\n")
    tries: list[str] = []

    class FailsOnce(FakeExtraction):
        def extract(self, record: Record) -> Any:
            tries.append(record.id)
            if len(tries) == 1:
                raise RuntimeError("the model was down")
            return super().extract(record)

    cerebro = Cerebro(tmp_path, store=desk(), extraction=FailsOnce(), apps=[items_app()],
                      agent_run=ScriptedRun(lambda prompt: {}))
    kept = cerebro.handle.keep(Caller("you", "person"), "item", "Harbor moved.", {"collection": "items"})
    assert cerebro.run_once().failed
    second = cerebro.run_once()
    assert second.failed == {} and tries == [kept.id, kept.id] and second.extracted > 0


def kept_items(tmp_path: Path, extraction: FakeExtraction, clock: Clock | None = None) -> Cerebro:
    from cerebro.fakes import items_app

    (tmp_path / "settings.yaml").write_text("{}\n")
    return Cerebro(tmp_path, store=desk(), extraction=extraction, apps=[items_app()], clock=clock,
                   agent_run=ScriptedRun(lambda prompt: {}))


@pytest.mark.parametrize("taker", ["person", "app"])
def test_a_later_revision_of_a_retracted_kept_record_is_read_unless_a_caller_retracted_one_no_caller_made(
        tmp_path: Path, taker: str) -> None:
    from cerebro.caller import Caller

    you, app, sent = Caller("you", "person"), Caller("items", "app"), []
    takes = {"person": you, "app": app}[taker]

    class Reading(FakeExtraction):
        def extract(self, record: Record) -> Any:
            sent.append(record.body)
            return super().extract(record)

    extraction, hands = Reading(), Hands(datetime(2026, 11, 20, 9, tzinfo=UTC))
    cerebro = kept_items(tmp_path, extraction, hands)
    kept = cerebro.handle.keep(you, "item", "The east gate opens at nine.", {"collection": "items"})
    own = cerebro.handle.keep(app, "item", "The west gate opens at nine.", {"collection": "items"})
    assert kept.id in cerebro.retract(you, kept.id, "reworded").withdrew
    assert own.id in cerebro.retract(takes, own.id, "wrong").withdrew
    cerebro.run_once()
    hands.move(minutes=5)
    cerebro.handle.keep(you, "item", "The east gate opens at ten.", {"collection": "items"}, id=kept.id)
    assert kept.id in cerebro.retract(you, kept.id, "reworded again").withdrew  # before a pass reads that revision
    cerebro.run_once()
    hands.move(minutes=5)
    cerebro.handle.keep(you, "item", "The east gate opens at noon.", {"collection": "items"}, id=kept.id)
    cerebro.handle.keep(app, "item", "The west gate opens at noon.", {"collection": "items"}, id=own.id)
    cerebro.run_once()
    assert sent == ["The east gate opens at noon.", *(["The west gate opens at noon."] if taker != "person" else [])]
    assert [f.text for f in extraction.facts(record=kept.id)] == ["The east gate opens at noon."]


def test_a_callers_retract_after_an_apps_own_is_filed_and_holds_back_the_apps_later_saves(tmp_path: Path) -> None:
    from cerebro.caller import Caller

    you, app, hands = Caller("you", "person"), Caller("items", "app"), Hands(datetime(2026, 11, 20, 9, tzinfo=UTC))
    cerebro = kept_items(tmp_path, FakeExtraction(), hands)
    kept = cerebro.handle.keep(app, "item", "The gate opens at nine.", {"collection": "items"})
    cerebro.run_once()
    cerebro.retract(app, kept.id, "its own")
    hands.move(seconds=5)
    assert kept.id in cerebro.retract(you, kept.id, "gone for good").withdrew
    hands.move(seconds=5)
    cerebro.handle.keep(app, "item", "The gate opens at ten.", {"collection": "items"}, id=kept.id)
    assert cerebro.run_once().read == 0


def test_an_app_takes_back_nothing_a_caller_kept_and_decides_no_proposal_that_waits_for_a_caller(tmp_path: Path) -> None:
    from cerebro.caller import Caller
    from cerebro.records import NotAllowed

    you, app, extraction = Caller("you", "person"), Caller("items", "app"), FakeExtraction()
    cerebro = kept_items(tmp_path, extraction)
    kept = cerebro.handle.keep(you, "item", "The gate opens at nine.", {"collection": "items"})
    own = cerebro.handle.keep(app, "item", "The gate opens at ten.", {"collection": "items"})
    cerebro.run_once()
    with pytest.raises(NotAllowed, match="only a caller, or the one that said it, can take it back"):
        cerebro.handle.retract(app, kept.id, "wrong")
    asked = cerebro.handle.tell(app, "take it back", target=own.id, as_="proposal", kind="record.retract").proposals
    assert cerebro.handle.decide(app, accept=asked).answers == {asked[0]: "not yours to decide"}  # it waits for a caller
    assert extraction.facts(record=kept.id) and extraction.facts(record=own.id)


def test_a_retract_that_lands_while_a_pass_reads_its_kept_record_leaves_nothing_of_the_read(tmp_path: Path) -> None:
    from cerebro.caller import Caller

    you, held = Caller("you", "person"), {}

    class Racing(FakeExtraction):
        def extract(self, record: Record) -> Any:
            if not held:
                held["retract"] = cerebro.retract(you, record.id, "wrong")
            return super().extract(record)

    extraction = Racing(names=["Alder"])
    cerebro = kept_items(tmp_path, extraction)
    cerebro.store.create(Identity("things/alder", "things", "Alder"))
    kept = cerebro.handle.keep(you, "item", "Alder opens at eight.", {"collection": "items"})
    passed = cerebro.run_once()
    assert (passed.read, passed.extracted, passed.retracted) == (0, 0, 1)
    assert f"item/{kept.id}: record {kept.id} was retracted, so the facts read from it are withdrawn" in passed.notices
    assert extraction.facts(record=kept.id) == []


def test_a_retract_that_lands_mid_read_is_taken_back_with_the_store_free_and_a_crash_leaves_it_for_the_next_pass(
        tmp_path: Path) -> None:
    from cerebro.caller import Caller

    you, held, wrote = Caller("you", "person"), {}, threading.Event()

    class Crash(BaseException):
        """The process ends."""

    class Racing(FakeExtraction):
        def extract(self, record: Record) -> Any:
            if not held:
                held["retract"] = cerebro.retract(you, record.id, "wrong")
            return super().extract(record)

        def retract(self, fact_id: str) -> None:
            if not held.get("crashed"):
                held["crashed"] = True
                writer = threading.Thread(target=lambda: (cerebro.store.set_state("beside", 1), wrote.set()))
                writer.start()
                writer.join(10)
                held["landed"] = wrote.is_set()  # another writer landed while the facts were taken back
                raise Crash
            super().retract(fact_id)

    extraction = Racing(names=["Alder"])
    cerebro = kept_items(tmp_path, extraction)
    kept = cerebro.handle.keep(you, "item", "Alder opens at eight.", {"collection": "items"})
    with pytest.raises(Crash):
        cerebro.run_once()
    assert held["landed"] and extraction.facts(record=kept.id)
    cerebro.run_once()
    assert extraction.facts(record=kept.id) == []


def test_a_tell_that_takes_back_a_told_record_withdraws_it_with_the_store_free_and_a_crash_leaves_it_for_the_next_pass(
        tmp_path: Path) -> None:
    you, held, wrote = Caller("you", "person"), {}, threading.Event()

    class Crash(BaseException):
        """The process ends."""

    class Holding(FakeExtraction):
        def withdraw(self, source: str, record: str) -> list[str]:
            if not held.get("crashed"):
                held["crashed"] = True
                writer = threading.Thread(target=lambda: (cerebro.store.set_state("beside", 1), wrote.set()))
                writer.start()
                writer.join(10)
                held["landed"] = wrote.is_set()  # another writer landed while the record was withdrawn
                raise Crash
            return super().withdraw(source, record)

    extraction = Holding()
    cerebro = kept_items(tmp_path, extraction)
    told = cerebro.tell(you, "The south gate opens at six.", as_="fact").record
    told_landed(cerebro.store)
    with pytest.raises(Crash):
        cerebro.tell(you, "not so", target=told, as_="proposal", kind="record.retract")
    assert held["landed"] and extraction.facts(record=told)
    cerebro.run_once()
    assert extraction.facts(record=told) == []


def test_a_pass_withdraws_what_an_earlier_pass_saved_of_a_retracted_record_and_stopped_before_it_checked(
        tmp_path: Path) -> None:
    from cerebro.caller import Caller

    you, held = Caller("you", "person"), {}

    class Stopping(FakeExtraction):
        def extract(self, record: Record) -> Any:
            if held:
                return super().extract(record)
            held["retract"] = cerebro.retract(you, record.id, "wrong")  # it finds no fact to withdraw yet
            super().extract(record)  # the facts layer saves them
            raise RuntimeError("the store is busy")  # and the pass stops before it checks for a retract

    extraction = Stopping()
    cerebro = kept_items(tmp_path, extraction)
    kept = cerebro.handle.keep(you, "item", "The south gate opens at six.", {"collection": "items"})
    cerebro.run_once()
    assert cerebro.run_once().retracted == 1 and extraction.facts(record=kept.id) == []


@pytest.mark.parametrize("path, kind", [("retract", "record"), ("tell", "record"), ("decide", "record"),
                                        ("tell", "fact")])
def test_a_pass_finishes_a_retract_whose_take_back_stopped_partway(tmp_path: Path, path: str, kind: str) -> None:
    from cerebro.caller import Caller
    from cerebro.errors import CerebroError

    you, app, failing = Caller("you", "person"), Caller("items", "app"), [1, 1]  # the take-back, then the first finish

    class Failing(FakeExtraction):
        def retract(self, fact_id: str) -> None:
            if failing:
                failing.pop()
                raise OSError("the disk is full")
            super().retract(fact_id)

    extraction = Failing()
    cerebro = kept_items(tmp_path, extraction)
    kept = cerebro.handle.keep(app if path == "decide" else you, "item", "The east gate opens at six.",
                               {"collection": "items"})
    cerebro.run_once()
    target = kept.id if kind == "record" else extraction.facts(record=kept.id)[0].id
    if path == "decide":
        asked = cerebro.tell(app, "take it back", target=target, as_="proposal", kind=f"{kind}.retract").proposals
        assert len(cerebro.store.rows("proposals", {"id": asked[0]})) == 1  # an app's ask is filed once
        cerebro.decide(you, accept=asked)  # the store keeps it, and the facts layer then keeps the fact
    else:
        stopped = "withdrawing it failed (the disk is full). The next pass withdraws it." if kind == "fact" else \
            "withdrawing what it gave stopped partway (the disk is full). The next pass withdraws the rest."
        with pytest.raises(CerebroError, match=re.escape(f"retract: {target} is retracted, but {stopped}")):
            if path == "retract":
                cerebro.retract(you, target, "wrong")
            else:
                cerebro.tell(you, "take it back", target=target, as_="proposal", kind=f"{kind}.retract")
    tried = cerebro.run_once()
    assert tried.failed == {f"retract of {target}": "OSError: the disk is full. The next pass tries again."}
    passed = cerebro.run_once()  # the record did not change, and its retract is finished all the same
    notice = f"item/{kept.id}: record {kept.id} was retracted, so the facts read from it are withdrawn" \
        if kind == "record" else f"{target} is withdrawn now, as its retract asked"
    assert passed.retracted == 1 and [n for n in passed.notices if "retract" in n] == [notice]
    assert extraction.facts(record=kept.id) == [] and not [n for n in cerebro.run_once().notices if "retract" in n]


def test_a_facts_layer_error_withdrawing_a_retracted_records_facts_fails_that_record_alone(tmp_path: Path) -> None:
    from cerebro.caller import Caller

    you, app, busy = Caller("you", "person"), Caller("items", "app"), []

    class Busy(FakeExtraction):
        def facts(self, **filters: Any) -> list[Any]:
            if filters.get("record") in busy:
                busy.remove(filters["record"])
                raise OSError("database is locked")
            return super().facts(**filters)

    extraction = Busy()
    cerebro = kept_items(tmp_path, extraction)
    held = cerebro.handle.keep(app, "item", "The west gate opens at nine.", {"collection": "items"})
    cerebro.run_once()
    cerebro.retract(you, held.id, "wrong")
    cerebro.handle.keep(app, "item", "The west gate opens at ten.", {"collection": "items"}, id=held.id)
    other = cerebro.handle.keep(app, "item", "The east gate opens at eight.", {"collection": "items"})
    busy.append(held.id)
    passed = cerebro.run_once()
    assert passed.failed == {f"item/{held.id}": "OSError: database is locked"} and extraction.facts(record=other.id)
    assert cerebro.run_once().tried["cerebro:failed:kept"] == [held.id]


def test_a_retract_is_filed_before_its_take_back_reads_the_records_facts(tmp_path: Path) -> None:
    from cerebro.caller import Caller
    from cerebro.records import retracted_records, was_retracted

    you, held = Caller("you", "person"), {}

    class Reading(FakeExtraction):
        def facts(self, **filters: Any) -> list[Any]:
            if filters.get("record") == held.get("id"):  # what a pass that checks now finds of the retract
                record = cerebro.store.record(held["id"])
                held.setdefault("seen", was_retracted(record, retracted_records(cerebro.store)))  # type: ignore[arg-type]
            return super().facts(**filters)

    cerebro = kept_items(tmp_path, Reading())
    held["id"] = cerebro.handle.keep(you, "item", "The west gate opens at eight.", {"collection": "items"}).id
    cerebro.retract(you, held["id"], "wrong")
    assert held["seen"] is True


def test_a_revision_a_caller_keeps_while_a_retract_takes_back_the_last_one_keeps_its_facts(tmp_path: Path) -> None:
    from cerebro.caller import Caller

    you, held, hands = Caller("you", "person"), {}, Hands(datetime(2026, 11, 20, 9, tzinfo=UTC))

    class Racing(FakeExtraction):
        def facts(self, **filters: Any) -> list[Any]:
            if filters.get("record") == held.get("id") and held.pop("retracting", False):
                hands.move(seconds=2)  # the take-back is slow: the maker keeps a new revision, and a pass reads it
                cerebro.handle.keep(you, "item", "The north gate opens at ten.", {"collection": "items"}, id=held["id"])
                cerebro.run_once()
            return super().facts(**filters)

    extraction = Racing()
    cerebro = kept_items(tmp_path, extraction, hands)
    kept = cerebro.handle.keep(you, "item", "The north gate opens at nine.", {"collection": "items"})
    cerebro.run_once()
    held.update(id=kept.id, retracting=True)
    cerebro.retract(you, kept.id, "wrong")
    assert [f.text for f in extraction.facts(record=kept.id)] == ["The north gate opens at ten."]


@pytest.mark.parametrize("taker", ["person", "app"])
def test_a_retract_takes_back_what_an_apps_later_save_gave_though_a_pass_read_it_before_the_retract_landed(
        tmp_path: Path, taker: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from cerebro.caller import Caller

    you, app, held = Caller("you", "person"), Caller("items", "app"), {}

    class Sweeping(FakeExtraction):
        def facts(self, **filters: Any) -> list[Any]:
            if filters.get("record") == held.get("id") and held.pop("sweeping", False):
                saved_again()  # the app's own retract is dated as it sweeps
            return super().facts(**filters)

    def saved_again() -> None:  # the app saves again, and a pass reads it, before the retract lands
        hands.move(seconds=2)
        cerebro.handle.keep(app, "item", "The south gate opens at ten.", {"collection": "items"}, id=kept.id)
        cerebro.run_once()

    extraction, hands = Sweeping(), Hands(datetime(2026, 11, 20, 9, tzinfo=UTC))
    cerebro = kept_items(tmp_path, extraction, hands)
    kept = cerebro.handle.keep(app, "item", "The south gate opens at nine.", {"collection": "items"})
    asked = cerebro.tell(app, "take it back", target=kept.id, as_="proposal", kind="record.retract").proposals
    cerebro.run_once()
    if taker == "person":
        held_open, first = type(cerebro.store).exclusive, [True]

        def saves_first(store: Any) -> Any:  # the decide's write waits for the app's save and the pass, once dated
            if first.pop() if first else False:
                saved_again()
            return held_open(store)

        monkeypatch.setattr(type(cerebro.store), "exclusive", saves_first)
        cerebro.lookup.decide(you, accept=asked)
        monkeypatch.undo()
    else:  # an app's own retract takes back only what was kept up to it
        held.update(id=kept.id, sweeping=True)
        cerebro.retract(app, kept.id, "its own")
    later = [] if taker == "person" else ["The south gate opens at ten."]
    assert [f.text for f in extraction.facts(record=kept.id)] == later


def test_status_gives_todays_spend_alone_and_counts_what_waits(tmp_path: Path) -> None:
    from cerebro.budget import LOG
    from cerebro.caller import Caller
    from cerebro.records import Proposal, propose

    hands = Hands(datetime(2026, 11, 18, 9, tzinfo=UTC))
    cerebro = workspace(tmp_path, "[manual]", FakeExtraction(), clock=hands)
    cerebro.store.append(LOG, {"at": "2026-11-17T09:00:00Z", "layer": "compilation", "usd": 5.0})
    cerebro.store.append(LOG, {"at": "2026-11-18T08:00:00Z", "layer": "compilation", "usd": 0.25})
    curator = Caller("projects/curator", "agent")
    propose(cerebro.store, Proposal("p_1", "article.admit", "projects/lumen", curator, "2026-11-18T08:00:00Z"))
    status = cerebro.status()
    assert status["spent_today"]["total"] == 0.25 and status["waiting"] == 1


def test_an_agent_that_reads_a_file_is_due_once_the_file_changes(tmp_path: Path) -> None:
    (tmp_path / "agents" / "reports").mkdir(parents=True)
    (tmp_path / "settings.yaml").write_text("schedule: { articles: 0 }\n")
    (tmp_path / "plan.md").write_text("The launch is on 8 December.\n")
    (tmp_path / "agents" / "reports" / "plan.md").write_text(
        "---\nevidence:\n  - files: [plan.md]\nheartbeat: [change]\n---\n\n# Output\n\n## Summary\n")
    runs: list[str] = []
    cerebro = Cerebro(tmp_path, store=desk(), extraction=FakeExtraction(),
                      agent_run=ScriptedRun(lambda prompt: runs.append(prompt) or {"Summary": "x [^file:plan.md]"}))
    cerebro.run_once()
    cerebro.run_once()
    assert len(runs) == 1  # nothing moved
    (tmp_path / "plan.md").write_text("The launch is on 15 December.\n")
    assert cerebro.run_once().due.get("reports/plan") == "change" and len(runs) == 2


def own_runs_workspace(tmp_path: Path, seen: list[str], calls: list[tuple[str, dict[str, Any]]] | None = None) -> Cerebro:
    """A workspace whose weekly report reads the logs its own runs write and its own article, and sets a field of its
    own article on each run."""
    hands = Hands(datetime(2026, 11, 17, 9, tzinfo=UTC))
    (tmp_path / "agents" / "reports").mkdir(parents=True, exist_ok=True)
    (tmp_path / "settings.yaml").write_text("schedule: { articles: 0 }\n")
    (tmp_path / "agents" / "reports" / "weekly.md").write_text(
        "---\nevidence:\n  - query: { from: facts, source: notes }\n  - query: { from: agent-runs }\n"
        "  - query: { from: spend }\n  - query: { from: proposals }\n  - articles: [reports/weekly]\n"
        "  - query: { from: reports }\nheartbeat: [change]\n---\n\n# Output\n\n## Summary\n")
    return Cerebro(tmp_path, store=desk(), extraction=FakeExtraction(), clock=hands, trusted=True,
                   connectors=[FakeConnector("notes", NOTES)],
                   agent_run=ScriptedRun(lambda prompt: seen.append(prompt) or cited(prompt),
                                         calls=calls or [("override", {"field": "level", "value": "high"})],
                                         clock=hands))


def test_an_agent_that_reads_its_own_runs_spend_and_article_makes_one_model_call_in_three_passes_with_nothing_new(
        tmp_path: Path) -> None:
    seen: list[str] = []
    cerebro = own_runs_workspace(tmp_path, seen)
    passes = [cerebro.run_once() for _ in range(3)]
    assert [p.compiled for p in passes] == [["reports/weekly"], [], []] and len(seen) == 1
    assert passes[2].skipped["reports/weekly"].startswith("nothing it reads has moved")
    assert cerebro.store.rows("agent-runs") and cerebro.store.rows("spend")  # it wrote them, and they wake nothing
    assert cerebro.store.article("reports/weekly").properties["level"].value == "high"
    logs = [row.data for log in ("proposals", "merges", "agent-runs", "mcp-requests", "spend")
            for row in cerebro.store.rows(log)]
    assert "set level" not in str(logs)  # a run's transcript is kept nowhere a line reads, so it wakes nothing


def test_an_agent_that_reads_its_own_runs_still_reads_them_and_wakes_on_another_agents_run(tmp_path: Path) -> None:
    seen: list[str] = []
    cerebro = own_runs_workspace(tmp_path, seen)
    cerebro.run_once()
    (tmp_path / "agents" / "reports" / "monthly.md").write_text(
        "---\nevidence:\n  - query: { from: facts, source: notes }\nheartbeat: [manual]\n---\n\n# Output\n\n"
        "## Summary\n")
    other = Cerebro(tmp_path, store=cerebro.store, extraction=cerebro.extraction, clock=cerebro.clock, trusted=True,
                    agent_run=ScriptedRun(cited))
    other.compile(other.agent("reports/monthly"))
    assert cerebro.run_once().compiled == ["reports/weekly"] and len(seen) == 2
    assert '"agent": "reports/monthly"' in seen[1] and '"agent": "reports/weekly"' in seen[1]
    assert cerebro.run_once().compiled == []


def test_extraction_keeps_the_names_of_a_records_own_parties_and_its_removal_drops_them(tmp_path: Path) -> None:
    mine = Record(id="n7", source="notes", revision="1", keys={"topic": ["Apollo"], **WEEKLY}, fields={"ours": ["Kim Vale"]},
                  body="Topic: Apollo\n\nKim Vale ran the review.")
    plain = Record(id="n8", source="notes", revision="1", keys={"topic": ["Apollo"], **WEEKLY},
                   body="Topic: Apollo\n\nNo one.")
    notes = FakeConnector("notes", [mine, plain])
    cerebro = workspace(tmp_path, extraction=FakeExtraction(), notes=notes)
    cerebro.run_once()
    assert cerebro.store.state("ours:notes") == {"n7": ["Kim Vale"]}  # a record with no own party keeps nothing
    notes.remove("n7")
    cerebro.run_once()
    assert cerebro.store.state("ours:notes") == {}


def test_a_pass_hands_a_records_fields_to_the_facts_layer_as_its_source_gave_them(tmp_path: Path) -> None:
    (tmp_path / "settings.yaml").write_text("{}\n")
    part = Record(id="P1", source="parts", revision="1", at="2026-11-10T09:00:00Z", body=None,
                  keys={"part_id": ["P1"]}, fields={"phase": "draft", "parent": "G9"}, extract="records")
    source = FakeConnector("parts", [part])
    facts = FakeExtraction()
    cerebro = Cerebro(tmp_path, clock=lambda: ON, store=desk(), extraction=facts, connectors=[source],
                      agent_run=ScriptedRun(lambda prompt: {}))
    cerebro.store.create(Identity("things/alder", "things", "Alder", {"part_id": ["P1"]}))
    cerebro.store.create(Identity("groups/nine", "groups", "Group Nine", {"part_id": ["G9"]}))
    result = cerebro.run_once()
    assert result.failed == {} and result.extracted == 2
    said = sorted(f.text for f in facts.facts(record="P1"))
    assert said == ["The parent of P1 is G9.", "The phase of P1 is draft."]  # named by the record itself
    read = cerebro.lookup.query(Caller("you", "person"), "facts", {"about": "things/alder"}).items
    assert sorted(f.id for f in read) == sorted(f.id for f in facts.facts(record="P1"))
    assert cerebro.store.article("things/alder").properties == {}  # a pass writes no field
    again = cerebro.run_once()
    assert again.extracted == 0  # the same fields again give nothing new


def test_a_records_fields_that_fail_once_wait_with_its_text_and_come_in_on_a_later_pass(tmp_path: Path) -> None:
    from cerebro.facts import Extracted, ExtractionFailed

    class FailsOnce(FakeExtraction):
        failed = False

        def extract_fields(self, record: Record) -> Extracted:
            if not self.failed:
                self.failed = True
                raise ExtractionFailed("stand-in failure", Extracted([]))
            return super().extract_fields(record)

    (tmp_path / "settings.yaml").write_text("{}\n")
    part = Record(id="P1", source="parts", revision="1", at="2026-11-10T09:00:00Z", body="Alder moved along.",
                  keys={"part_id": ["P1"]}, fields={"phase": "draft"})
    facts = FailsOnce()
    cerebro = Cerebro(tmp_path, clock=lambda: ON, store=desk(), extraction=facts, connectors=[FakeConnector("parts", [part])],
                      agent_run=ScriptedRun(lambda prompt: {}))
    cerebro.store.create(Identity("things/alder", "things", "Alder", {"part_id": ["P1"]}))
    first = cerebro.run_once()
    assert "sources/parts/P1#fields" in first.failed and cerebro.store.state("failed:parts") == ["P1"]
    cerebro.run_once()
    assert "The phase of P1 is draft." in [f.text for f in facts.facts(record="P1")]
    assert cerebro.store.state("failed:parts") == []


def test_a_removed_record_whose_id_is_a_number_is_forgotten_by_its_text() -> None:
    from types import SimpleNamespace

    from cerebro.fakes import MemoryStore
    from cerebro.runner import _keep_ours

    store = MemoryStore()
    store.set_state("ours:files", {"7": ["Halden"], "8": ["Ada"]})
    _keep_ours(SimpleNamespace(store=store), "files", 7)  # type: ignore[arg-type]
    assert store.state("ours:files") == {"8": ["Ada"]}


def test_a_field_its_record_no_longer_gives_is_shown_retired_to_the_articles_writer_and_a_contradicted_one_stands(
        tmp_path: Path) -> None:
    from cerebro.agent import load_agent
    from cerebro.article import Property
    from cerebro.caller import Caller
    from cerebro.gather import gather, render

    (tmp_path / "settings.yaml").write_text("{}\n")
    (tmp_path / "agents" / "things").mkdir(parents=True)
    (tmp_path / "agents" / "things" / "article.md").write_text("---\nevidence:\n  - facts: { about: this }\n---\n\nWrite it.\n")
    part = Record(id="P1", source="parts", revision="1", at="2026-11-10T09:00:00Z", body=None,
                  keys={"part_id": ["P1"]}, fields={"phase": "draft", "owner": "Ada"}, extract="records")
    source = FakeConnector("parts", [part])
    cerebro = Cerebro(tmp_path, clock=lambda: ON, store=desk(), extraction=FakeExtraction(), connectors=[source],
                      agent_run=ScriptedRun(lambda prompt: {}))
    cerebro.store.create(Identity("things/alder", "things", "Alder", {"part_id": ["P1"]}))
    cerebro.run_once(agents=False)
    for name, value in (("owner", "Ada"), ("phase", "draft")):
        cerebro.store.set_field("things/alder", name, Property(value, Caller("things/article", "agent"),
                                                               "2026-11-10T10:00:00Z"))
    source.add(Record(id="P1", source="parts", revision="2", at="2026-11-11T09:00:00Z", body=None,
                      keys={"part_id": ["P1"]}, fields={"phase": "done"}, extract="records"))
    cerebro.run_once(agents=False)
    for fact in cerebro.extraction.by_record["P1#fields"]:
        if fact.text == "The phase of P1 is done.":
            fact.status = "contradicted"  # as a fact of another record contradicts it: the field still stands
    agent = load_agent(tmp_path / "agents" / "things" / "article.md", tmp_path / "agents")
    read = render(gather(agent, cerebro.lookup, {}, this="things/alder"))
    assert ("retired: The owner of P1 is Ada. Its record no longer gives the field owner, so this fact no longer "
            "stands.") in read
    assert "The phase of P1 is done." in read and "field phase" not in read  # its field's fact stands


def test_an_admitted_article_no_writer_has_written_has_its_copy_at_once_front_matter_and_the_empty_note(
        tmp_path: Path) -> None:
    from cerebro.article import NOTE_LEAD, NOTE_RAN_LEAD

    (tmp_path / "settings.yaml").write_text("{}\n")
    (tmp_path / "agents" / "things").mkdir(parents=True)
    (tmp_path / "agents" / "things" / "curator.md").write_text("---\nauthority: { admit: true, archive: true, merge: true, split: true }\n---\n\nKeep the things.\n")
    admits = ScriptedRun(lambda prompt: {}, calls=[("admit", {"article": "things/alder", "reason": "a thing we keep",
                                                              "frontmatter": {"title": "Alder",
                                                                              "identity": {"part_id": ["P1"]}}})])
    cerebro = Cerebro(tmp_path, store=MemoryStore(), extraction=FakeExtraction(), agent_run=admits)
    cerebro.run_once()
    copy = tmp_path / "articles" / "things" / "alder.md"
    assert cerebro.store.article("things/alder") is not None and copy.is_file()  # a link to it opens
    text = copy.read_text()
    assert text.startswith("---\nid: things/alder\ntitle: Alder\n") and (NOTE_LEAD in text or NOTE_RAN_LEAD in text)
    assert cerebro.store.article("things/alder").compilations == []  # only a run writes its text
    # an outside caller over MCP finds, queries and reads it, each reply marking it pending, as status lists it
    import anyio
    from mcp import Client

    async def ask() -> list[str]:
        async with Client(cerebro.mcp_server()) as client:
            return [(await client.call_tool(name, args)).content[0].text for name, args in (
                ("find", {"name": "Alder"}), ("query", {"from": "things"}), ("read", {"ids": ["things/alder"]}))]

    found, queried, read = anyio.run(ask)
    assert "things/alder (matched on name) [pending: article admitted but not yet written]" in found
    assert "things/alder: Alder [pending]" in queried
    assert "pending: article admitted but not yet written" in read and "compiled_at" not in read
    assert cerebro.status()["pending"] == ["things/alder"] and "things" not in cerebro.status()["articles"]
    assert "unwritten" not in cerebro.status()
    # a search of every collection labels it in the data too, and gives its title as no passage of text
    from cerebro.caller import Caller
    from cerebro.reply import outside

    [item] = outside(cerebro.lookup.query(Caller("you", "person"), None, {}, matching="alder"))["items"]
    assert item == {"kind": "article", "id": "things/alder", "title": "Alder", "pending": True}


def test_a_copy_whose_lists_sit_level_with_their_keys_is_left_as_it_is_until_its_next_compile_rewrites_it(
        tmp_path: Path) -> None:
    import yaml

    from cerebro.article import Property
    from cerebro.caller import Caller

    hands = Hands(datetime(2026, 11, 16, 9, tzinfo=UTC))
    notes = FakeConnector("notes", NOTES)
    cerebro = workspace(tmp_path, "[change]", FakeExtraction(), notes, hands)
    assert cerebro.run_once().compiled == ["reports/weekly"]
    writer = Caller("reports/weekly", "agent")
    cerebro.store.set_field("reports/weekly", "tags", Property(["alpha", "beta"], writer, stamp(hands())))
    cerebro.store.set_field("reports/weekly", "parts", Property({"ids": ["p1"]}, writer, stamp(hands())))
    copy = tmp_path / "articles" / "reports" / "weekly.md"
    head, body = copy.read_text().split("\n---\n", 1)
    front = {**yaml.safe_load(head.removeprefix("---\n")), "tags": ["alpha", "beta"], "parts": {"ids": ["p1"]}}
    level = "---\n" + yaml.safe_dump(front, sort_keys=False, allow_unicode=True, width=1 << 20) + "---\n" + body
    assert "\ntags:\n- alpha\n" in level and "\n  ids:\n  - p1\n" in level
    mode = copy.stat().st_mode
    copy.chmod(mode | 0o200)  # the copy is read-only: a person makes it writable to edit it
    copy.write_text(level)
    copy.chmod(mode)
    hands.move(hours=5)
    quiet = cerebro.run_once()
    assert (quiet.compiled, quiet.failed, quiet.warnings, quiet.refused) == ([], {}, [], [])
    assert copy.read_text() == level and "unwritten" not in cerebro.status()  # left as it is, and nothing complains
    notes.add(Record(id="n9", source="notes", revision="1", at="2026-11-16T12:00:00Z", body="Note 9.", keys=WEEKLY))
    hands.move(hours=5)
    again = cerebro.run_once()
    assert again.compiled == ["reports/weekly"] and (again.failed, again.warnings, again.refused) == ({}, [], [])
    text = copy.read_text()
    assert "\ntags:\n  - alpha\n  - beta\n" in text and "\nparts:\n  ids:\n    - p1\n" in text
    assert yaml.safe_load(text.split("\n---\n")[0].removeprefix("---\n")) | {"compiled_at": None} == \
        front | {"compiled_at": None}


def test_a_new_accepted_proposal_wakes_its_curator_whatever_its_heartbeat_and_again_after_budget_spent(
        tmp_path: Path) -> None:
    from cerebro.caller import Caller

    class Acts(AgentRun):
        """The curator's acts for each run in turn, each run ending as `ends` says."""

        def __init__(self) -> None:
            self.calls: list[list[tuple[str, dict[str, Any]]]] = []
            self.ends: list[str] = []

        def run(self, agent: Any, evidence: Any, tools: Any, budget: Any) -> Any:
            done = ScriptedRun(lambda prompt: {}, self.calls.pop(0)).run(agent, evidence, tools, budget)
            return replace(done, status=self.ends.pop(0))

    (tmp_path / "agents" / "things").mkdir(parents=True)
    (tmp_path / "settings.yaml").write_text("{}\n")
    (tmp_path / "agents" / "things" / "curator.md").write_text("---\nheartbeat: [manual]\n---\n\nKeep the things.\n")
    acts = Acts()
    cerebro = Cerebro(tmp_path, store=desk(), extraction=FakeExtraction(), agent_run=acts,
                      clock=lambda: datetime(2026, 11, 17, 9, tzinfo=UTC))
    you = Caller("you", "person")
    alder, birch = (cerebro.tell(you, f"{name} is ours.", target=f"things/{name.lower()}", as_="proposal",
                                 kind="admit").proposals[0] for name in ("Alder", "Birch"))

    def carry(id: str, name: str) -> list[tuple[str, dict[str, Any]]]:
        return [("admit", {"article": f"things/{_slug(name)}", "frontmatter": {"title": name}, "reason": "Asked for.",
                           "proposals": [id]})]

    acts.calls, acts.ends = [carry(alder, "Alder"), carry(birch, "Birch")], ["budget spent", "done"]
    woken = cerebro.run_once()  # a hand-run curator, woken by a new yes; its run stops at its budget after one
    assert "things/curator" in woken.due and cerebro.store.article("things/alder") is not None
    again = cerebro.run_once()  # a yes is left after a run that carried one out and stopped at its budget
    assert "things/curator" in again.due and cerebro.store.article("things/birch") is not None
    quiet = cerebro.run_once()  # what it carried out landing is no new yes
    assert "things/curator" not in quiet.due and acts.calls == []


def test_a_decision_or_a_rejected_admit_does_not_wake_its_curator(tmp_path: Path) -> None:
    from test_held import PerAgent

    from cerebro.caller import Caller
    from cerebro.records import Decision

    (tmp_path / "agents" / "things").mkdir(parents=True)
    (tmp_path / "settings.yaml").write_text("{}\n")
    (tmp_path / "agents" / "things" / "curator.md").write_text("---\nheartbeat: [change]\n---\n\nKeep the things.\n")
    run = PerAgent()
    with Cerebro(tmp_path, store=desk(), extraction=FakeExtraction(), agent_run=run,
                 clock=lambda: datetime(2026, 11, 17, 9, tzinfo=UTC)) as cerebro:
        run.calls["things/curator"] = [("admit", {"article": "things/alder", "frontmatter": {"title": "Alder"},
                                                  "reason": "a maker"})]
        cerebro.curate(cerebro.agent("things/curator"))
        [asked] = proposals(cerebro.store, "waiting")
        # a caller's decision on proposals of several curators is not measured as one curator's act
        cerebro.lookup.decide(Caller("you", "person"), reject=[Decision(asked.id, "not one of ours")])
        assert "things/curator" not in cerebro.run_once().due


@pytest.mark.parametrize("status", ["archived", "merged"])
def test_an_article_out_of_the_working_set_keeps_no_copy_in_articles(tmp_path: Path, status: str) -> None:
    from cerebro.compile import unmirrored

    cerebro = workspace(tmp_path, extraction=FakeExtraction())
    for id in ("projects/atlas", "projects/vega"):
        cerebro.store.create(Identity(id, "projects", id.split("/")[1].title()))
        unmirrored(cerebro.store, id, True)  # as an admit leaves it, for the pass to write
    cerebro.run_once(agents=False)
    copy = tmp_path / "articles" / "projects" / "atlas.md"
    assert copy.is_file() and (tmp_path / "articles" / "projects" / "vega.md").is_file()
    for id in ("projects/atlas", "projects/vega"):  # one gone after its copy was written, one before it is
        found = cerebro.store.article(id)
        found.identity.status = status
        cerebro.store.set_identity(found.identity)
    unmirrored(cerebro.store, "projects/vega", True)
    cerebro.run_once(agents=False)
    assert not copy.exists() and not (tmp_path / "articles" / "projects" / "vega.md").exists()


@pytest.mark.parametrize("when", ["listed before", "listed now"])
def test_a_record_an_article_a_curator_admits_mid_pass_has_a_key_of_is_read_before_its_writer_runs(
        tmp_path: Path, when: str) -> None:
    from test_held import ALL, CURATOR, NOW, PerAgent

    from cerebro.first_run import KEY
    from cerebro.records import Proposal, propose

    written: list[str] = []

    class Both(PerAgent):  # the curator's scripted calls, and a writer that cites what it reads
        def run(self, agent: Any, evidence: Any, tools: Any, budget: Any) -> Any:
            if agent.role == "curator":
                return super().run(agent, evidence, tools, budget)
            return ScriptedRun(lambda prompt: written.append(prompt) or cited(prompt)).run(agent, evidence, tools, budget)

    (tmp_path / "agents" / "people").mkdir(parents=True)
    (tmp_path / "settings.yaml").write_text("{}\n")
    (tmp_path / "agents" / "people" / "curator.md").write_text(
        CURATOR.format(authority=ALL, extra="", prompt="Keep the people.").replace("[change]", "[daily]"))
    (tmp_path / "agents" / "people" / "article.md").write_text(
        "---\nevidence:\n  - facts: { about: this }\nheartbeat: [change]\n---\n\nWrite it.\n\n# Output\n\n## Summary\n")
    note = Record(id="n1", source="notes", revision="1", at="2026-11-10T09:00:00Z", keys={"email": ["kim@vale.example"]},
                  body="Kim Vale sends the plan.")
    notes, run = FakeConnector("notes", [note] if when == "listed before" else [], ingest=("none",)), Both()
    cerebro = Cerebro(tmp_path, store=MemoryStore(), extraction=FakeExtraction(), connectors=[notes],
                      agent_run=run, clock=lambda: NOW)
    cerebro.store.set_state(KEY, {"status": "done", "at": "2026-11-01T09:00:00Z"})  # past its first run, and the
    propose(cerebro.store, Proposal("p_1", "article.admit", "people/ann-ross", Caller("people/curator", "agent"),
                                    "2026-11-01T09:00:00Z", status="accepted", decided_by=Caller("you", "person"),
                                    decided_at="2026-11-02T09:00:00Z"))  # curator's own, which a person accepted
    cerebro.run_once(agents=False)  # what the source lists stays unread: no article has its key
    if when == "listed now":
        notes.add(note)
    run.calls["people/curator"] = [("admit", {"article": "people/kim-vale", "reason": "She sends the plan.", "frontmatter": {
        "title": "Kim Vale", "identity": {"email": ["kim@vale.example"]}}})]
    result = cerebro.run_once()
    assert "people/kim-vale" in result.compiled and "Kim Vale sends the plan." in written[-1], (result.skipped, result.warnings, result.notices, result.failed)

