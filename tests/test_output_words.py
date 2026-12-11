"""What a person or an outside agent sees never calls a part of an article a section, and never names how a run
hands in its text: that is the run's own business. The three hand-in names reach only the model, in the tool list it
is given, and the one refusal of a file that lists one of them. The command line's help, the MCP surface, the
bundled prompts as `cerebro prompts` shows them, the gtm template's agent files, a read, and every message the
framework's code spells are held to it, and each writes frontmatter as one word."""

from __future__ import annotations

import ast
import json
import os
import re
from pathlib import Path
from typing import Any

import anyio
import pytest
from click.testing import CliRunner
from conftest import GTM
from mcp import Client
from test_archive_command import carry
from test_facts import refused_older_index
from test_workspace_words import commands

from cerebro import Caller, Cerebro, prompts
from cerebro.article import Compilation, Identity
from cerebro.cli import main
from cerebro.fakes import FakeExtraction, MemoryStore
from cerebro.reply import outside

WORDS = re.compile(r"\bsections?\b|\bfront[\s-]+matter\b|write_section|write_article|return_content|nothing_to_write",
                   re.IGNORECASE)
ASK = re.compile(r"\b(?:an|the|our|their|your) asks?\b", re.IGNORECASE)  # ask is a verb: what is asked is a request
SRC = Path(__file__).resolve().parents[1] / "src" / "cerebro"
# What code spells that no person or outside agent sees, or that must name what it names, by file.
SPELLED_ALONE = {
    "run.py": {"write_article", "return_content", "nothing_to_write"},  # the model's own tool list
    "connectors/gmail_text.py": {"section"},  # an HTML tag
    "facts.py": {"section"},  # a column of Factoid's quotes, read as Factoid reads it
    "checklist.py": {"section"},  # the terminal's style of a heading, which names no part of an article
    "output.py": {"section"},
}


def test_no_command_help_names_a_section_or_a_hand_in() -> None:
    for path, _ in commands():
        shown = CliRunner().invoke(main, [*path, "--help"])
        assert shown.exit_code == 0 and not WORDS.search(shown.output), (path, shown.output)


def test_no_bundled_prompt_and_no_gtm_agent_file_names_a_section_or_a_hand_in_or_says_ask_as_a_noun() -> None:
    from cerebro.ground import CONTRACT
    from cerebro.judge import JUDGE_SYSTEM
    from cerebro.run import REPLY_LIMIT, TURN_SYSTEM

    texts = {name: prompts.load(name) for name in prompts.names()} | {"the judge's contract": CONTRACT,
                                                                       "a general model's judging": JUDGE_SYSTEM,
                                                                       "a plan's turn": TURN_SYSTEM,
                                                                       "a reply's limit": REPLY_LIMIT}
    texts |= {str(path): path.read_text(encoding="utf-8") for path in sorted(GTM.rglob("*.md"))}
    for name, text in texts.items():
        assert not WORDS.search(text) and not ASK.search(text), name
    shown = CliRunner().invoke(main, ["prompts", "list"])
    assert not WORDS.search(shown.output)


def test_no_mcp_tool_description_and_no_read_names_a_section_or_a_hand_in(tmp_path: Path) -> None:
    root = tmp_path / "desk"
    root.mkdir()
    (root / "settings.yaml").write_text("{}\n")
    store = MemoryStore()
    store.create(Identity("calls/kickoff", "calls", "Kickoff"))
    store.write_compilation(Compilation("calls/kickoff", "calls/article", "They met.\n\n## Decisions\n\nA pilot.",
                                "calls/article", whole=True))
    workspace = Cerebro(root, store=store)
    served = workspace.mcp_server()

    async def listed() -> list[Any]:
        async with Client(served) as client:
            return (await client.list_tools()).tools

    try:
        tools = anyio.run(listed)
        read = outside(workspace.lookup.read(Caller("you", "person"), ["calls/kickoff"]))
    finally:
        workspace.close()
    for tool in tools:
        assert not WORDS.search(tool.description or ""), (tool.name, tool.description)
        assert not WORDS.search(json.dumps(tool.input_schema)), (tool.name, tool.input_schema)
    assert read["articles"][0]["text"] == "They met.\n\n## Decisions\n\nA pilot." and not WORDS.search(json.dumps(read))


def test_every_message_the_code_spells_calls_a_part_a_part_and_names_no_hand_in() -> None:
    found = []
    stores = SRC.parents[1] / "stores"  # the store packages kept beside Cerebro, whose lines a person reads too
    for path in sorted([*SRC.rglob("*.py"), *stores.glob("*/src/**/*.py")]):
        name = path.relative_to(SRC if path.is_relative_to(SRC) else stores).as_posix()
        allowed = SPELLED_ALONE.get(name, set())
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docs = {id(node.body[0].value) for node in ast.walk(tree)
                if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body
                and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs \
                    and WORDS.search(node.value) and allowed is not None and node.value not in allowed:
                found.append(f"{name}:{node.lineno}: {node.value[:80]!r}")
    assert found == []


def test_what_a_person_reads_of_a_joined_article_a_wait_and_the_new_refusals_says_no_section_brain_or_page(
        tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from cerebro.agent import AgentFileError, load_agent, load_agents
    from cerebro.compile import _backs_off, _tried, compile_article
    from cerebro.fakes import ScriptedRun
    from cerebro.lookup import StoreLookup

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    folder = tmp_path / "agents" / "briefs"
    (folder / "subagents").mkdir(parents=True)
    part = "---\nevidence:\n  - items: {}\n---\n\n# Instructions\n\nDraft it.\n\n# Output\n\n## {}\n"
    (folder / "subagents" / "risks.md").write_text(part.replace("{}", "Risks"))
    (folder / "subagents" / "people.md").write_text(part.replace("{}", "People"))
    (folder / "article.md").write_text("---\nsubagents: [risks, people]\n---\n\nA brief.\n")
    agents = {a.id: a for a in load_agents(tmp_path / "agents")[0]}
    store = MemoryStore()
    store.create(Identity("briefs/acme", "briefs", "Acme"))
    compile_article(agents["briefs/article"], lookup=StoreLookup(store), store=store, root=tmp_path,
                    functions={"items": lambda: [{"id": "r0", "text": "one"}]}, agent_tools={},
                    agent_run=ScriptedRun(lambda p: "One [^r0]."), this="briefs/acme")
    joined = next(r.data for r in store.rows("agent-runs") if r.data.get("status") == "joined")
    seen = [joined["status"], joined["note"]]
    now = datetime(2026, 11, 18, 9, tzinfo=UTC)
    _tried(store, agents["briefs/subagents/risks"], "briefs/acme", "sha256:x", now, True)
    seen.append(_backs_off(store, agents["briefs/subagents/risks"], "briefs/acme", "sha256:x", now))
    (folder / "subagents" / "people.md").write_text(part.replace("---\nevidence", "---\nheading: Risks\nevidence"))
    seen += load_agents(tmp_path / "agents")[1]
    for rel, front in (("article.md", "subagents: [risks]\ntarget: { from: notes }"),
                       ("article.md", "subagents: [risks]\nmodel: { provider: fireworks, model: glm-5p3 }"),
                       ("subagents/risks.md", "heartbeat: [daily]"), ("curator.md", "heartbeat: { cooldown: 3h }"),
                       ("curator.md", "heartbeat: { }")):
        (folder / rel).write_text(f"---\n{front}\n---\n\nA brief.\n")
        try:
            load_agent(folder / rel, tmp_path / "agents")
        except AgentFileError as error:
            seen.append(str(error))
    assert len(seen) == 9 and all(seen) and seen[0] == "joined" and "with no model call and no cost" in seen[1]
    assert not [line for line in seen if words.search(line) or WORDS.search(line)], seen


def test_a_curators_refusals_of_what_would_undo_a_callers_decision_say_no_section_brain_or_page(tmp_path: Path) -> None:
    """An archive of what a caller admitted, and a merge that folds away what a caller admitted or kept, or brings
    back what a caller archived."""
    from test_curate import ARCHIVE, TWO, YOU, curate, hour, said, things, told

    from cerebro.records import Decision, decide, proposals

    agent = things(tmp_path, admit=True, archive=True, merge=True)
    fold = ("merge", {"article": "things/alder", "other": "things/alder-works", "reason": "one maker"})
    seen, store = [], MemoryStore()
    curate(store, agent, [TWO[0]], tmp_path, at=hour(0))
    asked = told(store, "article.admit", "things/alder-works", "keep Alder Works", hour(0))
    curate(store, agent, [(TWO[1][0], {**TWO[1][1], "proposals": [asked]})], tmp_path, at=hour(0))
    seen += said(curate(store, agent, [("archive", {"article": "things/alder-works", "reason": "quiet"}), fold],
                        tmp_path, at=hour(1)))
    store = MemoryStore()
    curate(store, agent, TWO, tmp_path, at=hour(0))
    curate(store, things(tmp_path), [("archive", {"article": "things/alder-works", "reason": "quiet"})], tmp_path,
           at=hour(1))
    decide(store, YOU, reject=[Decision(proposals(store, "waiting")[0].id, "we still buy")], clock=lambda: hour(2))
    gone = told(store, "article.archive", "things/alder", "we stopped buying", hour(3))
    curate(store, agent, [(ARCHIVE[0], {**ARCHIVE[1], "proposals": [gone]})], tmp_path, at=hour(3))
    seen += said(curate(store, agent, [fold], tmp_path, at=hour(4)))
    seen += said(curate(store, agent, [("merge", {"article": "things/alder-works", "other": "things/alder",
                                                  "reason": "one maker"})], tmp_path, at=hour(4)))
    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    assert len(seen) == 4 and all("refused" in line for line in seen), seen
    assert not [line for line in seen if words.search(line) or WORDS.search(line)], seen


def test_a_passs_live_progress_says_no_section_brain_or_page_in_its_frames_or_its_plain_lines() -> None:
    import sys

    from cerebro.output import strip_escapes

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "checks"))
    import progress_demo

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    data = Path(__file__).parent / "data" / "tui"
    for drawn in (progress_demo.frames(dark=False), progress_demo.frames(dark=True),
                  (data / "progress-plain.txt").read_text()):
        assert not words.search(strip_escapes(drawn)) and not WORDS.search(strip_escapes(drawn))


def test_a_first_runs_live_steps_and_its_region_say_no_section_brain_or_page() -> None:
    """Every line a first run's screen draws: the sources read, discovery's line, each curator's step
    queued, reviewing, answering and resolved every way, the approval, a line said and the build's region."""
    import io

    from cerebro.first_run import ANSWERING, REVIEWING
    from cerebro.output import Printer, strip_escapes
    from cerebro.progress import FirstRunScreen
    from cerebro.runner import Progress

    class Tty(io.StringIO):
        def isatty(self) -> bool:
            return True

    out = Tty()
    p = Printer(out, out, getenv={"TERM": "xterm-256color"}.get, dark=True, width=lambda: 100, tick=3600)
    screen = FirstRunScreen(p, sources=["notes", "mail"], ticking=False, height=lambda: 60)
    events = [Progress("read", "start"), Progress("check", "end", "notes", mark="done", total=3),
              Progress("check", "end", "mail", mark="failed", why="refused"), Progress("read", "end", total=3),
              Progress("discover", "open", total=4)]
    events += [Progress("discover", "queue", f"{c}/curator", text=c) for c in ("parts", "things", "places", "kinds")]
    events += [Progress("discover", "start", "parts/curator", text="parts", why=REVIEWING),
               Progress("discover", "end", "parts/curator", mark="done", text="proposed 2", cost="$0.0126"),
               Progress("discover", "open", total=1),
               Progress("discover", "start", "things/curator", text="things", why=ANSWERING),
               Progress("discover", "end", "things/curator", mark="done", text="proposed nothing"),
               Progress("discover", "end", "places/curator", mark="budget"),
               Progress("discover", "end", "kinds/curator", mark="failed", why="Discovery for kinds collection did not "
                        "finish: TimeoutError: no answer"),
               Progress("arrange", "start", total=2), Progress("arrange", "end", total=2),
               Progress("approve", "start", total=2),
               Progress("approve", "end", mark="done", text="Approved 2 articles for 2 collections", why="parts: 1 "
                        "article\nthings: 1 article"),
               Progress("build", "start"), Progress("distill", "open", total=1), Progress("distill", "start", "notes"),
               Progress("distill", "count", "notes", total=3, done=1, text="2 facts • 1 with text"),
               Progress("compile", "open", total=1), Progress("compile", "start", "parts/alder"),
               Progress("compile", "end", "parts/alder", mark="done")]
    for event in events:
        screen(event)
    screen.say("note      took over the leases of pid 42")
    screen(Progress("build", "end"))
    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    drawn = strip_escapes(out.getvalue())
    for line in ("Listing sources", "Listed 3 records from 1 source",
                 "Discovery", "parts/curator", "proposed 2", "Discovery round 2", "proposed nothing", "did not finish",
                 "Reviewed 2 proposals", "Recording 2 approvals", "Approved 2 articles for 2 collections",
                 "Distilling", "1 of 3 records    2 facts    1 with text", "Compiling", "parts/alder    0m 0s",
                 "1 of 1 complete    1 in flight"):
        assert line in drawn, line
    assert not words.search(drawn) and not WORDS.search(drawn)


def test_connects_lobby_and_its_lists_to_tick_say_no_section_brain_or_page() -> None:
    import sys

    from cerebro.output import strip_escapes

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "checks"))
    import connect_demo

    from cerebro.connect_screen import written_line

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    offer = connect_demo.made_up_offer()
    said = [connect_demo.frames(dark=False), connect_demo.frames(dark=True), connect_demo.frames(None),
            connect_demo.views(dark=False), connect_demo.views(dark=True), connect_demo.views(None),
            written_line(offer, "code", ["a/b"]), written_line(offer, "code", []), written_line(offer, "code", None),
            prompts.load("slack-channel-grouping")]
    for drawn in said:
        assert not words.search(strip_escapes(drawn)) and not WORDS.search(strip_escapes(drawn))


def test_the_admit_lines_the_review_and_connect_waits_the_cooldown_and_the_compile_order_say_no_section_brain_or_page(
        tmp_path: Path, monkeypatch: Any) -> None:
    """Each of these lines a person sees, as it prints: admit's lines and refusals, review's list and its
    exit-2 line, a decision that stood already, connect's exit-2 line, the cooling line, the order line of a pass and
    of status, and the at-once reasons."""
    from datetime import UTC, datetime, timedelta

    from cerebro import cli, runner
    from cerebro.connector import Record
    from cerebro.fakes import FakeConnector, FakeExtraction, ScriptedRun
    from cerebro.records import Proposal, propose
    from cerebro.runner import _at_once, _file_stamp, _setting_stamp

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    root = tmp_path / "w"
    (root / "agents" / "projects").mkdir(parents=True)
    (root / "agents" / "places").mkdir()
    (root / "agents" / "reports").mkdir()
    (root / "sources").mkdir()
    (root / "settings.yaml").write_text("{}\n")
    (root / "sources" / "code.yaml").write_text("kind: github\n")
    curator = "---\nevidence:\n  - query: { from: facts }\nheartbeat: [manual]\n---\n\nKeep it.\n"
    (root / "agents" / "projects" / "curator.md").write_text(curator)
    (root / "agents" / "places" / "curator.md").write_text(curator)
    (root / "agents" / "projects" / "article.md").write_text("---\nevidence:\n  - articles: [places]\n---\n\n# Output\n\n## Summary\n")
    (root / "agents" / "places" / "article.md").write_text("---\nevidence:\n  - articles: [projects]\n---\n\n# Output\n\n## Summary\n")
    (root / "agents" / "reports" / "article.md").write_text("---\nevidence:\n  - query: { from: facts }\n---\n\n# Output\n\n## Summary\n")
    extraction = FakeExtraction()
    monkeypatch.setattr(cli, "open_workspace", lambda folder: Cerebro(folder, extraction=extraction,
                                                                   agent_run=ScriptedRun(lambda p: {"Summary": "x"})))
    monkeypatch.setenv("CEREBRO_SECRETS_STORE", "file")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))

    def run(*args: str, input: str | None = None) -> str:
        return CliRunner().invoke(main, [*args, "--workspace", str(root)], input=input).output

    seen = [run("admit", "projects/apollo-launch", "--title", "Apollo Launch"),
            run("admit", "places/north-depot", "--title", "North depot", "--identity", "code=nd"),
            run("admit", "projects/a", "projects/b", "--title", "A"), run("admit", "projects/a", "--identity", "code")]
    seen += [run("admit", "projects/apollo-launch"),
            run("admit", "Ada Park"), run("admit", "reports/Weekly"), run("admit", "plaecs/north-depot"),
            run("admit", "projects/Apollo Rollout"), run("admit", "projects/Apollo"), run("admit")]
    with Cerebro(root, extraction=extraction) as workspace:
        propose(workspace.store, Proposal(id="p_one", kind="article.admit", target="projects/lumen",
                                      by=Caller("projects/curator", "agent"), at="2026-11-18T09:00:00Z"))
        propose(workspace.store, Proposal(id="p_two", kind="article.admit", target="projects/vega",
                                          by=Caller("places/curator", "agent"), at="2026-11-18T09:00:00Z"))
    extraction.extract(Record(id="n0", source="notes", revision="1", body="Alder ships late."))
    extraction.by_record["n0"][0].status = "contradicted"  # as a fact of another record contradicts it
    seen += [walked := run("review", input=""), run("review", "--accept", "p_one"), run("review", "--accept", "p_one"),
             run("connect", "code", input=""), run("status")]
    acts = [("edit", {"article": "projects/apollo-launch", "frontmatter": {"identity": {"code": ["al"]},
                                                                             "aliases": ["Apollo"]}}),
            ("admit", {"article": "projects/apollo-two", "frontmatter": {"identity": {"code": ["a2"]}}}),
            ("merge", {"article": "projects/apollo-launch", "other": "projects/apollo-two",
                       "frontmatter": {"identity": {"code": ["al"]}}}),
            ("split", {"article": "projects/apollo-launch", "into": [{"article": "projects/apollo-three"}]}),
            ("edit", {"article": "projects/apollo-launch", "frontmatter": {"aliases": []}}),
            ("archive", {"article": "projects/apollo-three"})]
    seen += [run("tools", name, "--json", json.dumps({**args, "reason": "x"})) for name, args in acts]
    with Cerebro(root, extraction=extraction) as workspace:
        from cerebro.records import set_by
        seen += set_by(workspace.store, "projects/apollo-launch")
        propose(workspace.store, Proposal(id="p_gone", kind="article.archive", target="projects/apollo-two",
                                          by=Caller("projects/curator", "agent"), at="2026-11-18T09:00:00Z"))
    seen.append(refused := run("review", "--accept", "p_gone"))
    assert "p_gone was not decided: " in refused and any(" set by " in line for line in seen), refused
    hands = [datetime(2026, 11, 17, 9, tzinfo=UTC)]
    with Cerebro(root, extraction=extraction, clock=lambda: hands[0], connectors=[FakeConnector("notes", [])],
                 agent_run=ScriptedRun(lambda p: {"Summary": "x"})) as workspace:
        first = workspace.run_once(scheduled=True)
        hands[0] += timedelta(hours=1)
        (root / "agents" / "places" / "article.md").write_text(
            "---\nevidence:\n  - articles: [projects]\n---\n\n# Output\n\n## Summary\n\nShort.\n")
        article = workspace.store.query("places")[0].identity.id
        agent, mark = workspace.agent("places/article"), {"ran": "2026-11-17T09:00:00Z", "file": "", "setting": ""}
        [cited] = extraction.extract(Record(id="n1", source="notes", revision="1", body="Alder ships.")).facts
        extraction.retract(cited.id)
        gone = {**mark, "file": _file_stamp(workspace, agent), "setting": _setting_stamp(workspace)}
        seen += [*first.warnings, *first.skipped.values(), *workspace.run_once(scheduled=True).skipped.values(),
                 _at_once(workspace, agent, article, mark)]
        monkeypatch.setattr(runner, "_cited", lambda *_: extraction.facts(ids=[cited.id]))  # as if its text cites it
        seen.append(_at_once(workspace, agent, article, gone))
    assert any("no longer stands" in line for line in seen), seen
    assert any("facts      0 current, 1 contradicted, from 1 record" in line for line in seen), seen
    assert any("compile order: places <-> projects" in line for line in seen), seen
    assert any("is in the working set already: edit changes it" in line for line in seen), seen
    assert any("is already accepted, nothing to do" in line for line in seen), seen
    assert any("input is not a terminal" in line for line in seen), seen
    assert "1 proposal waits with its collection's curator" in walked, walked
    assert not [line for line in seen if words.search(line) or WORDS.search(line)], seen


def test_a_runs_own_lines_on_its_hand_in_and_its_room_say_no_section_brain_or_page() -> None:
    """The lines a run gives the model or a person about its hand-in and its room: the line that names the article
    it writes, the note on a reply taken as text, on a run that handed in nothing at each ending, the step and the
    pass's line of a run that ran and wrote nothing, with its cost split into writing and checks, the line to decide
    now, the note before a curator's turn, and what a curator out of room or calls is told, which never asks it to
    hand in text, since it hands in none, and the texts of its own query and read tools."""
    from types import SimpleNamespace

    from cerebro.compile import agent_surface
    from cerebro.lookup import StoreLookup
    from cerebro.run import (
        CUT_AGAIN,
        CUT_LATER,
        CUT_NOTHING,
        DECIDE_NOTE,
        DECIDED_CUT,
        HANDED_NOTHING,
        NO_CALLS,
        NO_CALLS_DECIDING,
        NO_ROOM,
        NO_ROOM_DECIDING,
        REFUSED_CALL,
        SPENT_NOTHING,
        TOOK_REPLY,
        UNCOUNTED,
        WRITES,
        WROTE_NOTHING,
        _Room,
        _told,
    )
    from cerebro.runner import _compiled_line, _compiled_step

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    tools = [tool.__doc__ or "" for tool in agent_surface(StoreLookup(MemoryStore()), Caller("things/article", "agent"))]
    floor = _Room(100_000, "", 40, deciding=True, decisions=["admit", "reject"]).floor_line()
    ran = SimpleNamespace(skipped=False, article=None, runs=[], checks=0.01,
                          run=SimpleNamespace(status=WROTE_NOTHING, note=HANDED_NOTHING))
    step = _compiled_step(SimpleNamespace(id="things/article"), ran)["text"]
    told = _compiled_line(SimpleNamespace(), "things/article", ran)
    lines = [WRITES, TOOK_REPLY, HANDED_NOTHING, SPENT_NOTHING, CUT_NOTHING, CUT_AGAIN, CUT_LATER, DECIDED_CUT,
             REFUSED_CALL, step, told, DECIDE_NOTE, floor, NO_ROOM, NO_CALLS, NO_ROOM_DECIDING, NO_CALLS_DECIDING, UNCOUNTED, *tools,
             *_told(SimpleNamespace(role="curator")).values()]  # type: ignore[arg-type]
    assert all(tools) and not [line for line in lines if words.search(line) or WORDS.search(line)]
    assert "admit or reject" in floor and "(writing $" in told
    assert not [line for line in (DECIDE_NOTE, floor, NO_ROOM_DECIDING, NO_CALLS_DECIDING) if "hand in" in line.lower()]


def test_the_lines_a_pass_and_a_run_by_hand_end_with_for_a_run_that_wrote_nothing_say_no_section_brain_or_page(
        capsys: Any) -> None:
    """A pass's line for each run that ran and wrote nothing, its count of what landing made safe and its closing count,
    and a run by hand's line for one."""
    from cerebro import cli
    from cerebro.compile import Compiled
    from cerebro.run import HANDED_NOTHING, WROTE_NOTHING, Run, Usage
    from cerebro.runner import PassResult

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    cli._print(PassResult(compiled=["things/first"], ran={"things/article on things/second": HANDED_NOTHING},
                          lost={"things/first": 2}))
    run = Run(id="r1", agent="things/article", target="things", status=WROTE_NOTHING, transcript=[],
              usage=Usage(model="scripted"), note=HANDED_NOTHING)
    cli._print_compiled("things/article", "things/second", Compiled(run=run, article=None, runs=[run]))
    lines = capsys.readouterr().out.splitlines()
    assert any("ran and wrote nothing" in line for line in lines) and any(line.startswith("ran      ") for line in lines)
    assert not [line for line in lines if words.search(line) or WORDS.search(line)], lines


def test_agents_run_on_many_articles_and_a_run_by_hand_over_earlier_text_say_no_section_brain_or_page(
        tmp_path: Path, monkeypatch: Any) -> None:
    """The failed line of each article `agents run` names, its closing count, and the lines of a run by hand that
    wrote nothing over its earlier text."""
    from test_handin_cli import Workspace

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    w = Workspace(tmp_path / "w", monkeypatch)
    for name in ("alpha", "beta"):
        assert w.cli("admit", f"things/{name}").exit_code == 0
    with w.open() as workspace:
        carry(workspace)
    w.failing.add("things/alpha")
    many = w.cli("agents", "run", "things/article")
    assert w.cli("agents", "run", "reports/weekly").exit_code == 0
    w.said[0] = lambda prompt: ""
    again = w.cli("agents", "run", "reports/weekly")
    lines = [*many.stdout.splitlines(), *many.stderr.splitlines(), *again.output.splitlines()]
    assert any(line.startswith("failed   ") for line in lines) and any("runs failed" in line for line in lines), lines
    assert any(line.startswith("ran      reports/weekly") for line in lines), lines
    assert not [line for line in lines if words.search(line) or WORDS.search(line)], lines


def test_a_composed_articles_failed_and_dropped_lines_and_agents_runs_skipped_lines_say_no_section_brain_or_page(
        tmp_path: Path, monkeypatch: Any) -> None:
    """The `failed` line of a composed article a subagent's failure failed, in a pass, by hand and in `status`; the
    notes of one whose content was all withdrawn; and `agents run`'s `skipped` line and its line when every article
    skipped."""
    from test_handin_composed import CURATOR, Workspace, cited, composed

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    failing = composed(tmp_path / "a", monkeypatch, subs=("risks", "next"))
    failing.run.how |= {"things/subagents/risks": "fail", "things/subagents/next": cited}
    lines = failing.cli("serve", "--once", "--plain").output.splitlines()
    lines += failing.cli("agents", "run", "things/article").output.splitlines()
    lines += failing.cli("status").output.splitlines()
    assert any("a subagent's run failed, so nothing of the article's run lands" in line for line in lines), lines
    dropped = composed(tmp_path / "b", monkeypatch)
    said: list[str] = []
    dropped.run.how["things/subagents/overview"] = lambda prompt: said.append(cited(prompt)) or said[-1]
    dropped.cli("agents", "run", "things/article")
    dropped.move()
    dropped.run.how["things/subagents/overview"] = ""
    lines += dropped.cli("agents", "run", "things/article").output.splitlines()
    assert any("withdrawn since" in line for line in lines), lines
    kept = composed(tmp_path / "d", monkeypatch)
    kept.run.how["things/subagents/overview"] = cited
    kept.cli("agents", "run", "things/article")
    kept.notes.add(kept.note("yard", 1))  # its evidence moves, and what it cited still stands, so its part grounds
    kept.take_in()
    kept.run.how["things/subagents/overview"] = ""
    lines += kept.cli("agents", "run", "things/article").output.splitlines()
    assert any("the article keeps what it held" in line for line in lines), lines
    curator = ("---\nevidence:\n  - query: { from: facts, source: notes }\nheartbeat: [change]\n---\n\n"
               "Keep the things.\n")
    curating = Workspace(tmp_path / "e", monkeypatch, {"agents/things/curator.md": curator}, admitted=("things/alpha",))
    curating.take_in()
    curating.run.how["things/curator"] = "fail"
    lines += curating.cli("serve", "--once", "--plain").output.splitlines()
    assert any(line.startswith("failed    things/curator: ") for line in lines), lines
    writer = ("---\nevidence:\n  - facts: { about: this, window: last_365_days }\n---\n\nWrite the thing.\n\n# Output\n\n## Summary\n")
    many = Workspace(tmp_path / "c", monkeypatch, {"agents/things/article.md": writer, "agents/things/curator.md": CURATOR},
                     admitted=("things/alpha", "things/beta"), notes=())
    lines += many.cli("agents", "run", "things/article").output.splitlines()
    assert any(line.startswith("ran      things/article on things/beta: wrote nothing") for line in lines), lines  # run
    assert not [line for line in lines if words.search(line) or WORDS.search(line)], lines


def test_a_composers_own_failed_run_a_run_whose_text_went_whole_and_a_curator_by_hand_say_no_section_brain_or_page(
        tmp_path: Path, monkeypatch: Any) -> None:
    """The `failed` lines of a composed article whose agent's own run failed, by hand and in a pass, and the warning
    of a run that landed nothing whose earlier text went whole, each line of it citing only retracted facts."""
    from test_handin_composed import CURATOR, OWN, SUB, WRITER, Workspace, cited

    from cerebro.compile import NONE_LEFT

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    own = Workspace(tmp_path / "a", monkeypatch, {"agents/things/article.md": OWN, "agents/things/curator.md": CURATOR,
                                                  "agents/things/subagents/overview.md": SUB.format(heading="Overview")},
                    admitted=("things/alpha",))
    own.take_in()
    own.run.how |= {"things/subagents/overview": cited, "things/article": "fail"}
    by_hand = own.cli("agents", "run", "things/article")
    lines = [*by_hand.stdout.splitlines(), *by_hand.stderr.splitlines()]
    own.at[0] = own.at[0].replace(hour=11)
    lines += own.cli("serve", "--once", "--plain").output.splitlines()
    assert any(line.startswith("failed    things/article on things/alpha: run ") for line in lines), lines
    gone = Workspace(tmp_path / "b", monkeypatch, {"agents/reports/weekly.md": WRITER})
    gone.take_in()
    gone.run.how["reports/weekly"] = lambda prompt: f"## Summary\n\n{cited(prompt)}"
    gone.cli("agents", "run", "reports/weekly")
    gone.move()
    gone.run.how["reports/weekly"] = ""
    lines += gone.cli("agents", "run", "reports/weekly").output.splitlines()
    assert any(NONE_LEFT in line for line in lines), lines
    curator = ("---\nevidence:\n  - query: { from: facts, source: notes }\n---\n\nKeep the things.\n")
    for n, ending in enumerate((("wrote nothing", "it ended with an empty reply"), ("budget spent", "its budget"))):
        curating = Workspace(tmp_path / f"c{n}", monkeypatch, {"agents/things/curator.md": curator},
                             admitted=("things/alpha",))
        curating.take_in()
        curating.run.how["things/curator"] = ending
        lines += curating.cli("agents", "run", "things/curator").output.splitlines()
    assert sum(line.startswith("ran      things/curator: changed nothing, ") for line in lines) == 2, lines
    assert not [line for line in lines if words.search(line) or WORDS.search(line)], lines


def test_a_sql_rows_footnote_in_an_articles_copy_says_no_section_brain_or_page(tmp_path: Path) -> None:
    import sqlite3

    from cerebro.agent import load_agent
    from cerebro.article import markdown
    from cerebro.connectors.database import DatabaseConnector
    from cerebro.evidence import gather
    from cerebro.lookup import Lookup
    from cerebro.source import load_sources

    (tmp_path / "sources").mkdir()
    (tmp_path / "sources" / "warehouse.yaml").write_text("kind: database\nurl: sqlite:warehouse.sqlite\n")
    with sqlite3.connect(tmp_path / "warehouse.sqlite") as db:
        db.execute("create table deals (region text)")
        db.execute("insert into deals values ('North')")
    (tmp_path / "agents" / "reports").mkdir(parents=True)
    (tmp_path / "agents" / "reports" / "pipeline.md").write_text(
        '---\nevidence:\n  - sql: { source: warehouse, query: "select region from deals" }\n---\n\nWrite it.\n')
    writer = load_agent(tmp_path / "agents" / "reports" / "pipeline.md", tmp_path / "agents")
    (source,) = load_sources(tmp_path, {"database": lambda found, at: DatabaseConnector(found, at)}).connectors
    (entry,) = gather(writer, Lookup(), {}, root=tmp_path, sources={"warehouse": source})
    store = MemoryStore()
    store.create(Identity("reports/pipeline", "reports", "Pipeline"))
    store.write_compilation(Compilation("reports/pipeline", "Deals", f"North sells [^{entry.citations[0].id}].",
                                        by="reports/pipeline", citations=entry.citations))
    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    notes = [line for line in markdown(store.article("reports/pipeline")).splitlines()  # type: ignore[arg-type]
             if line.startswith("[^sql:")]
    assert len(notes) == 1 and "`sql:warehouse, agents/reports/pipeline.md evidence 1`" in notes[0], notes
    assert not [line for line in notes if words.search(line) or WORDS.search(line)], notes


def test_every_line_connects_lobby_its_lists_and_their_writes_spell_says_no_section_brain_or_page() -> None:
    """Every string the connect lobby's code spells, docstrings left out: its screens, the command's lines, the
    writer's refusals and each connector's offer and notes."""
    src = Path(__file__).resolve().parents[1] / "src" / "cerebro"
    checks = Path(__file__).resolve().parents[1] / "checks"
    where = {src / "connect_screen.py": None,
             src / "cli.py": {"_drawing", "_NoSource", "_rows", "_places", "_table", "_answer", "_connect_one",
                              "_text", "_pick", "_offer", "_open", "_fails", "_no_connect", "_failed", "_end",
                              "_lobby", "_walk", "_pick_off_terminal", "connect_command", "_connect", "_ConnectUsage",
                              "_ConnectCommand", "_known", "_unwrite", "_guided_init",
                              "_budget_and_zone", "_init_summary", "_run_tool", "init", "_public_mail",
                              "_prove_on", "_own_command", "_client_environ", "secrets",
                              "_keys_alone", "_key_session"},
             src / "scaffold.py": {"own_domains", "set_identity", "set_model", "check_email", "check_days",
                                   "check_text", "check_domain", "website_domain", "org_guess", "check_answers",
                                   "_workspace_text", "_profile_text", "PLACEHOLDER", "PROFILE_BODY", "init", "CAPPED",
                                   "settings_text"},
             src / "connect.py": {"picks", "answers", "logs_in", "places", "write_source", "new_source", "add_source",
                                  "_nothing", "_read", "connect", "_Check", "_take_back", "_set_profile",
                                  "_profile_list"},
             src / "connectors" / "gong.py": {"find_you", "_users", "prove", "prove_key"},
             src / "connectors" / "gmail.py": {"UNCHECKED"},
             src / "connectors" / "mcp_oauth.py": {"authorize"},
             src / "connector.py": {"with_list", "_block", "_item", "_comment_of"},
             src / "connectors" / "slack.py": {"offer", "_choice", "_grouped", "_grouping_request", "_grouping",
                                               "find_you"},
             src / "connectors" / "github.py": {"offer"}, src / "connectors" / "linear.py": {"offer"},
             src / "app.py": {"asking", "ask_room", "ask_model", "prove_key"}, src / "run.py": {"rewrite"},
             checks / "live_channel_grouping.py": None, src / "guided.py": None, src / "mcp_clients.py": None,
             checks / "init_demo.py": None, src / "keys.py": None,
             checks / "secrets_demo.py": None}
    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    said = []
    for path, names in where.items():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef | ast.ClassDef) or (names is not None and node.name not in names):
                continue
            docs = {id(n.value) for n in ast.walk(node) if isinstance(n, ast.FunctionDef | ast.ClassDef)
                    and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)
                    for n in [n.body[0]]}
            said += [c.value for c in ast.walk(node) if isinstance(c, ast.Constant) and isinstance(c.value, str)
                     and id(c) not in docs]
        for node in tree.body:  # module constants too, such as a line a step says or a file's body
            targets = [t.id for t in (node.targets if isinstance(node, ast.Assign) else [node.target]
                                      if isinstance(node, ast.AnnAssign) else []) if isinstance(t, ast.Name)]
            if targets and (names is None or set(targets) & names):
                said += [c.value for c in ast.walk(node) if isinstance(c, ast.Constant) and isinstance(c.value, str)]
    assert len(said) > 100
    bad = [line for line in said if words.search(line) or WORDS.search(line)]
    assert not bad, bad



def test_the_lines_show_prompt_and_a_dry_run_add_say_no_section_brain_or_page(tmp_path: Path, monkeypatch: Any) -> None:
    """The lines `agents run --show-prompt` and `compile --dry-run` write around what a run sends: the headers, each
    note, each row and count, and their refusals. What the model is given, the prompt and its tool list, is shown as
    it is sent."""
    from test_try_first import TIGHT_WRITER, Workspace, note, own_lines

    from cerebro import preview
    from cerebro.evidence import INTRO

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    many = [note(f"b{i}", f"Detail number {i} of the week: " + "words " * 60) for i in range(60)]
    w = Workspace(tmp_path, monkeypatch, note("n1", "The launch moved to March 3."), *many)
    (tmp_path / "agents" / "reports" / "tight.md").write_text(TIGHT_WRITER)
    tight = w.run("agents", "run", "reports/tight", "--show-prompt").output.splitlines()
    assert any(line.startswith("sent with tool_choice none") for line in tight), tight
    seen = [w.run("agents", "run", "reports/weekly", "--show-prompt").output,
            w.run("agents", "run", "things/article", "--show-prompt").output,
            w.run("agents", "run", "things/article", "gamma", "--show-prompt").output,
            w.run("agents", "run", "things/curator", "alpha", "--show-prompt").output,
            w.run("compile", "--dry-run").output, w.run("compile", "--dry-run", "--article", "things/gamma").output]
    lines = [line for out in seen for line in own_lines(out)]
    lines += [line for line in tight if line.startswith("sent with tool_choice none")]
    lines += [preview.HAND_IN_ONLY, preview.NEXT_PASS, preview.FIRST_RUN, preview.FIRST_WAITS,
              preview.FIRST_BUILDS, preview.SERVE_HOLDS, preview.NOT_DUE]
    lines += [preview.SHOWN_END, preview.DRY_END, preview.UNSEARCHED, INTRO, preview.UNJUDGED, preview.UNRANKED,
              preview.UNTOLD, preview.UNREAD, preview.DROPPED, *preview.NOT_KNOWN.values(),
              preview.UNRUN, preview.NOT_RUN, preview.UNREAD_SOURCES, preview.NO_TOOL, preview.THEN,
              "things/gamma is archived, left alone",
              preview.UNKNOWN_OWN, "1 written, 0 fresh, 1 failed.",
              "Invalid value for '--article': give an article's id, its path under articles/, or a collection's folder",
              ("no article or collection beta: name an article by its id or its path under articles/, or a "
               "collection by its folder"), "Error: 1 agent run failed and 1 agent file refused: see their lines above"]
    assert len(lines) > 12 and not [line for line in lines if words.search(line) or WORDS.search(line)], lines


# Rule 1 of AGENTS.md: the engine is domain agnostic, in its code, its comments, its docstrings and its examples.
SALES = re.compile(r"(?-i:(?<![a-z]))(accounts?|deals?|opportunit(?:y|ies)|contacts?|crms?|salesforce|prospects?"
                   r"|customers?|vendors?|invoices?|pitch(?:es)?|sales|acme[a-z-]*|globex|compan(?:y|ies)|close_date|last_activity"
                   r"|pipelines?|quotas?|stakeholders?)"
                   r"(?-i:(?![a-z]))", re.IGNORECASE)
# Source the engine's rule does not reach, each with its reason.
NOT_ENGINE = {
    "templates/": "a template holds its own domain's words",
    **{f"connectors/{name}": "a connector's own file names its own service's things" for name in (
        "calendar.py", "calendar_ical.py", "calendar_rrule.py", "github.py", "github_render.py", "gmail.py",
        "gmail_imap.py", "gmail_text.py", "gong.py", "granola.py", "granola_parse.py", "linear.py", "salesforce.py",
        "salesforce_id.py", "slack.py")},
}
# Stated departures: by file, each phrase the engine still spells, with why it stays. A phrase is taken out of a
# line before the line is read, so a new sales word beside it still fails.
SALES_KEPT: dict[str, dict[str, str]] = {
    "cli.py": {
        "other accounts on this machine": "an operating system's account, not a sales one",
    },
    "connectors/__init__.py": {
        "from .salesforce import": "the Salesforce connector's module",
        "SalesforceConnector": "the Salesforce connector's class",
        '"salesforce": SalesforceConnector': "a connector's kind name, the registry's key",
        "linear, mcp_source, salesforce, slack": "the connectors' modules, each by its kind's name",
        '"salesforce": salesforce': "a connector's kind name, the key of its module",
    },
    "connectors/questions.py": {
        '"invoice", "invoices"': "a data list of machine senders that code matches addresses on",
    },
    "curate.py": {
        '{"domain": ["acme.example"]}': "the admit tool's description, which a model reads: it waits for a live run",
    },
    "evals.py": {
        '("accounts/article", "accounts/eval")': "the grounding eval's agent ids, which its saved cases name",
        '"Synthetic accounts, for an eval of grounding."': "what the grounding judge is given",
    },
    "evidence.py": {
        '"vendor"': "a folder name code skips, as package managers name it",
        "VENDORED": "the name of that list of folders",
        "accounts/fireworks/": "a provider's own model path",
    },
    "facts.py": {"account write access to it, or run cerebro status once as an account that has":
                 "an operating system's account, not a sales one"},
    "models.py": {"accounts/fireworks/": "a provider's own model path"},
    "private.py": {"other accounts on this": "an operating system's account, not a sales one"},
    "run.py": {"accounts/fireworks/": "a provider's own model path"},
    "secrets.py": {
        "account: str": "the keyring API's own parameter name",
        "{account}": "the keyring API's own parameter name",
        '_password", account)': "the keyring API's own parameter name",
        "_read(account)": "the keyring API's own parameter name",
    },
}


def sales_words(name: str, text: str) -> list[str]:
    kept = sorted(SALES_KEPT.get(name, {}), key=len, reverse=True)
    found = []
    for n, line in enumerate(text.splitlines(), 1):
        rest = line
        for phrase in kept:
            rest = rest.replace(phrase, " ")
        if SALES.search(rest):
            found.append(f"{name}:{n}: {line.strip()[:100]}")
    return found


def test_no_engine_source_outside_templates_and_connectors_says_a_sales_word() -> None:
    found = []
    for path in sorted(p for p in SRC.rglob("*") if p.suffix in (".py", ".md", ".j2", ".yaml")):
        name = path.relative_to(SRC).as_posix()
        if not any(name == skipped or name.startswith(skipped) for skipped in NOT_ENGINE):
            found += sales_words(name, path.read_text(encoding="utf-8"))
    assert found == []


def test_the_sales_word_guard_finds_a_word_in_a_comment_a_docstring_and_a_key_and_reads_past_a_kept_phrase() -> None:
    assert sales_words("x.py", '"""Bind a deal to its Account."""\n# the CRM row\nkey = "salesforce_id"\nfine = 1\n') == [
        'x.py:1: """Bind a deal to its Account."""', "x.py:2: # the CRM row", 'x.py:3: key = "salesforce_id"']
    assert sales_words("models.py", "discount = 1  # recount, dealt, accountable\n") == []
    assert len(sales_words("x.py", "AccountId = 1\ncustomerName = 2\nclass DealStage: ...\nCRMs\n")) == 4
    assert len(sales_words("x.md", "sort by close_date\nlast_activity: 1\nthe pipeline\nquotas\n")) == 4
    SALES_KEPT["x.py"] = {"accounts/fireworks/": "a provider's own path"}
    try:
        assert sales_words("x.py", 'a = "accounts/fireworks/models/m"\n') == []
        assert sales_words("x.py", 'a = "accounts/fireworks/models/m"  # an account\n') != []
    finally:
        del SALES_KEPT["x.py"]


def test_reviews_refusals_of_a_curators_flag_and_of_a_faulty_line_say_no_section_brain_or_page(
        tmp_path: Path, monkeypatch: Any) -> None:
    from cerebro import cli
    from cerebro.fakes import FakeExtraction
    from cerebro.records import Proposal, propose

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    root = tmp_path / "w"
    (root / "agents" / "projects").mkdir(parents=True)
    (root / "settings.yaml").write_text("{}\n")
    (root / "agents" / "projects" / "curator.md").write_text(
        "---\nevidence:\n  - query: { from: facts }\nheartbeat: [manual]\n---\n\nKeep it.\n")
    (root / "agents" / "projects" / "article.md").write_text("---\nheartbeat: [manual]\n---\n\nWrite it.\n")
    monkeypatch.setattr(cli, "open_workspace", lambda folder: Cerebro(folder, extraction=FakeExtraction()))

    def run(*args: str) -> str:
        return CliRunner().invoke(main, ["review", *args, "--workspace", str(root)]).output

    seen = [run("--reject-from", "agents/projects/article.md"), run("--accept-from", "agents/projects/curator.md"),
            run("--reject-from", "agents/projects/curator.md,projects/curator"), run("--accept", "p_nothing")]
    (root / "agents" / "places").mkdir()
    (root / "agents" / "places" / "curator.md").write_text((root / "agents" / "projects" / "curator.md").read_text())
    with Cerebro(root, extraction=FakeExtraction()) as workspace:  # one curator with an admit waiting, one with none
        propose(workspace.store, Proposal("p_east00000001", "article.admit", "places/east", Caller("places/curator",
                                          "agent"), "2026-11-18T09:00:00Z", payload={"name": "East"}, reason="Named."))
    seen.append(run("--accept-from", "agents/projects/curator.md,agents/places/curator.md"))
    assert any("curates no collection" in line for line in seen), seen
    assert any(line.startswith("skipped") for line in seen[-1].splitlines()), seen
    assert any("no admit from agents/projects/curator.md is awaiting your review" in line for line in seen), seen
    assert not [line for line in seen if words.search(line) or WORDS.search(line)], seen


def test_reviews_lines_for_a_line_that_cannot_land_a_value_that_names_nothing_and_evals_summary_say_no_section_brain_or_page(
        tmp_path: Path, monkeypatch: Any) -> None:
    from test_review import Workspace, facts_of, filed, retract_by

    from cerebro import evals
    from cerebro.facts import FactNotFound
    from cerebro.records import Proposal

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    workspace = Workspace(tmp_path / "w", monkeypatch)
    fact, twice = facts_of(workspace, "Lumen moved to the east wing.", "Harbor closed for a week.")
    retract_by(workspace, "p_retract00001", fact)
    retract_by(workspace, "p_retract00002", twice)
    retract_by(workspace, "p_retract00003", twice)

    def refused(fact_id: str) -> None:
        raise FactNotFound(f"{fact_id} stays")

    by = Caller("projects/curator", "agent")
    filed(workspace, *(Proposal(f"p_lumen000000{n}", "article.admit", "projects/lumen", by, "2026-11-19T09:00:00Z",
                                cites=["p_lumen0000001"] if n == 2 else [], reason="named") for n in (1, 2, 3)))
    seen = [workspace.run("review", "--accept", "p_retract00002,p_retract00003").output,
            workspace.run("review", "--accept", ",").output, workspace.run("review", "--reject-from", " ").output,
            workspace.run("review", "--accept", "p_lumen0000002,p_lumen0000001,p_lumen0000003", "--json").output]
    monkeypatch.setattr(workspace.extraction, "retract", refused)
    seen.append(workspace.run("review", "--accept", "p_retract00001").output)
    assert any("is retracted already" in line for line in seen), seen
    assert any("it names no curator" in line for line in seen), seen
    assert any("the next pass withdraws it" in line for line in seen), seen
    seen += evals.lines(evals.Report("s", "questions", "none", [], 0.5, {"all": evals.Group(2, 0.5, 1),
                                                                        "g": evals.Group(2, 0.5, 1)}))
    assert not [line for line in seen if words.search(line) or WORDS.search(line)], seen


def test_what_a_tell_whose_facts_wait_says_has_no_section_brain_or_page(tmp_path: Path) -> None:
    from test_tell_retry import SAID, YOU, RetractFails, in_memory, telling, told

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    said = []
    (tmp_path / "waiting").mkdir()
    (tmp_path / "taken").mkdir()
    waiting = in_memory(tmp_path / "waiting", None)
    said += waiting.tell(YOU, SAID, "projects/harbor", "fact").notes
    layer = RetractFails(RuntimeError("the facts layer is down"), 1)
    taken = in_memory(tmp_path / "taken", layer)
    thread, out = telling(taken)
    assert layer.started.wait(10)
    taken.retract(YOU, told(taken), "said in error")
    layer.go.set()
    thread.join(10)
    said += out[0].notes
    assert any("its facts did not come out yet" in n for n in said)
    assert any("taken back while its facts came out" in n for n in said)
    assert not [n for n in said if words.search(n)]


def test_the_underived_row_of_status_and_a_pass_that_leaves_a_claimed_tell_say_no_section_brain_or_page(
        tmp_path: Path, monkeypatch: Any) -> None:
    from test_tell_retry import SAID, YOU, harbor, in_memory, make_workspace
    from test_tell_waiting import Down, kept

    from cerebro.fakes import FakeExtraction
    from cerebro.records import Claimed

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    harbor(tmp_path)
    with make_workspace(tmp_path, Down()) as workspace:
        workspace.tell(YOU, SAID, "projects/harbor", "fact")
    said = [line for line in CliRunner().invoke(main, ["status", "--workspace", str(tmp_path)]).output.splitlines()
            if line.startswith("underived ")]
    (tmp_path / "held").mkdir()
    held = in_memory(tmp_path / "held", Down())
    kept(held, {"pid": 1, "until": "2099-01-01T00:00:00Z"})
    monkeypatch.setattr("os.kill", lambda pid, signal: (_ for _ in ()).throw(PermissionError(1, "refused")))
    said += held.run_once(agents=False).skipped.values()
    monkeypatch.undo()

    def lost(*args: Any, **options: Any) -> list[str]:
        raise Claimed("taken over")

    monkeypatch.setattr("cerebro.records.extract_told", lost)
    said += in_memory(tmp_path / "held", FakeExtraction()).tell(YOU, SAID, "projects/harbor", "fact").notes
    assert len(said) == 3 and not [line for line in said if words.search(line)]


def test_the_lines_a_stop_of_serve_says_and_the_refusal_of_a_stopped_call_say_no_section_brain_or_page() -> None:
    import inspect

    from cerebro import cli, mcp, runner

    lines = [*cli._cut_lines(1, 0), *cli._cut_lines(2, 3), mcp.STOPPED_NOTHING, mcp.STOPPED_WROTE]
    spelled = inspect.getsource(cli._serving) + inspect.getsource(runner._lease)
    lines += re.findall(r'"(stopped   [^"]*|note      [^"]*|the store is locked[^"]*)"', spelled)
    assert len(lines) >= 9, lines
    for line in lines:
        assert not re.search(r"\b(sections?|brains?|pages?)\b", line, re.IGNORECASE), line


def test_the_lines_a_long_read_and_status_after_it_say_as_it_reads_and_gives_way_say_no_section_brain_or_page(
        tmp_path: Path, monkeypatch: Any) -> None:
    from test_runner import long_read

    from cerebro import cli

    said: list[str] = []
    long_read(tmp_path / "drawn")[0].run_once(scheduled=True, on=lambda event: said.append(event.text))
    cerebro, _ = long_read(tmp_path)
    result = cerebro.run_once(scheduled=True, say=said.append)
    monkeypatch.setattr(cli, "open_workspace", lambda root: cerebro)
    shown = CliRunner().invoke(main, ["status", "--workspace", str(tmp_path)]).output
    seen = [*said, *result.notices, *shown.splitlines()]
    for wording in ("list      sources/notes: 2 records listed so far", "extract   1 record read, 4 wait, 1 fact kept",
                    "extraction paused for article compilation: 2 records wait",
                    "3 of 5 records • 3 facts"):
        assert any(wording in line for line in seen), (wording, seen)
    assert "unread     2 records wait to be read" in seen  # one source: not named again
    assert not [line for line in seen if re.search(r"\b(sections?|brains?|pages?)\b", line, re.IGNORECASE)
                or WORDS.search(line)], seen


def test_the_lines_status_and_the_screen_show_of_a_stalled_read_say_no_section_brain_or_page(
        tmp_path: Path, monkeypatch: Any) -> None:
    """A read's row in status, and the line under its source on the screen once it stalled, with the provider's
    words and with none."""
    from test_live_progress import stalled_read

    seen = [line for said in ("429 Too Many Requests", None)
            for lines in stalled_read(tmp_path / str(said), monkeypatch, said) for line in lines]
    assert any("no reply from Fireworks" in line for line in seen) and any("replied" in line for line in seen), seen
    assert not [line for line in seen if re.search(r"\b(sections?|brains?|pages?)\b", line, re.IGNORECASE)
                or WORDS.search(line)], seen


def test_the_lines_said_of_work_a_daily_cap_kept_from_starting_say_no_section_brain_or_page(
        tmp_path: Path, monkeypatch: Any) -> None:
    """Each of these lines a person sees, as it prints: an article's line when a part did not run for want of a
    price, the `waiting` line and stop line of `agents run`, `status`'s line of what the day spent, `serve`'s line
    when calls resume, the line of the ways past the cap, the refusals of `--approve-overage` for a curator, for
    compile with no article, and for more than one article, and the note of an approved run past the cap."""
    from datetime import timedelta

    from test_pass_at_cap import DAY, PART, Logged, collection, composed, opener

    from cerebro import cli

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    seen: list[str] = []
    capped = composed(tmp_path / "capped")
    seen += opener(capped, Logged(capped, cross_at=1))().run_once().warnings
    priced = composed(tmp_path / "priced")
    (priced.root / "agents" / "things" / "subagents" / "risks.md").write_text(PART.format(h="Risks").replace(
        "\n---\n\n#", "\nmodel: { provider: fireworks, model: made-up-7 }\n---\n\n#"))
    unpriced = opener(priced, Logged(priced))().run_once()
    seen += unpriced.warnings + [f"failed    {key}: {why}" for key, why in unpriced.failed.items()]
    waits = collection(tmp_path / "waits", ("a", "b"))
    monkeypatch.setattr(waits, "open", opener(waits, Logged(waits, cross_at=1)))
    seen += waits.cli(monkeypatch, "agents", "run", "things/article").output.splitlines()
    seen += waits.cli(monkeypatch, "status").output.splitlines()
    (waits.root / "agents" / "things" / "curator.md").write_text("---\nheartbeat: [manual]\n---\n\nAdmit things.\n")
    seen += waits.cli(monkeypatch, "agents", "run", "things/curator", "--approve-overage").output.splitlines()
    seen += waits.cli(monkeypatch, "compile", "--dry-run", "--approve-overage").output.splitlines()
    seen += waits.cli(monkeypatch, "agents", "run", "things/article", "--approve-overage").output.splitlines()
    seen += waits.cli(monkeypatch, "compile", "--article", "things", "--approve-overage").output.splitlines()
    seen.append(cli.JUDGED)  # an approved run whose judges the cap held ends with it
    said: list[str] = []
    monkeypatch.setattr(cli, "_echo", lambda message="", **kw: said.append(str(message)))
    workspace = waits.open()
    printed = cli._passes(workspace)
    printed(workspace.run_once(scheduled=True))
    waits.clock.at = DAY + timedelta(days=1)
    printed(workspace.run_once(scheduled=True))
    seen += said
    for wording in ("UnpricedModel: fireworks model made-up-7 has no known price",
                    "waiting  things/b: the daily compilation budget is spent", "Daily budgets reset at",
                    "so model calls resume", "approve one article's run past the budget: cerebro agents run",
                    "things/curator is a curator", "--approve-overage approves the run --article names",
                    "--approve-overage approves one article's run: give one article, as cerebro agents run",
                    "--approve-overage approves one article's run: give one article, as cerebro compile",
                    "grounding leaves this run's sentences unscored, and an articles line with keep: loads every passage"):
        assert any(wording in line for line in seen), (wording, seen)
    assert not [line for line in seen if words.search(line) or WORDS.search(line)], seen


def test_the_lines_said_of_runs_that_did_not_finish_say_no_section_brain_or_page(
        tmp_path: Path, monkeypatch: Any) -> None:
    """Each line a person sees of a run that did not finish, as it prints: a pass's line for an article a part
    failed, `agents run`'s line for a failed article and its count, a run that spent its own budget, and `serve`'s
    lines when a cap read again lifts or a settings file does not read."""

    from test_pass_at_cap import collection, composed, opener
    from test_unfinished_runs import RISKS, Unfinished, passes

    from cerebro.runner import _read_caps

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    seen: list[str] = []
    failing = composed(tmp_path / "failing")
    seen += [f"{key}: {why}" for key, why in passes(failing, Unfinished(failing, RISKS, "things/b", times=99), 2)[1]
             .failed.items()]
    cut = composed(tmp_path / "cut")  # a part that spent its own budget stops the article's run
    seen += [f"{key}: {why}" for key, why in passes(cut, Unfinished(cut, RISKS, "things/b", how="own"), 1)[0]
             .failed.items()]
    article = collection(tmp_path / "article", ("a", "b"))
    monkeypatch.setattr(article, "open", opener(article, Unfinished(article, "things/article", "things/a")))
    seen += article.cli(monkeypatch, "agents", "run", "things/article").output.splitlines()
    own = collection(tmp_path / "own", ("a", "b"))
    monkeypatch.setattr(own, "open", opener(own, Unfinished(own, "things/article", "things/b", how="own")))
    seen += own.cli(monkeypatch, "agents", "run", "things/article").output.splitlines()
    capped = collection(tmp_path / "capped", ("a",))
    capped.spent("2026-11-19T00:05:00Z", "compilation", 60.0)
    workspace, kept = capped.open(), {}
    for spoiled in ("budget: { compilation_daily_usd: [\n", "\ufeff \n"):
        capped.settings(spoiled)
        _read_caps(workspace, kept, seen.append)
    capped.settings("budget: { compilation_daily_usd: 500 }\n")
    _read_caps(workspace, kept, seen.append)
    for wording in ("a subagent's run failed, so nothing of the article's run lands",
                    "a subagent's run stopped at its budget before it handed in text",
                    "failed   things/article on things/a: run", "Error: things/article: 1 of 2 runs failed",
                    "spent its own budget, not a daily cap", "so serve keeps the caps it read before",
                    "settings.yaml is empty, as a save may leave it for a moment",
                    "Daily compilation budget: cap is now $500.00, so compilation calls resume"):
        assert any(wording in line for line in seen), (wording, seen)
    assert not [line for line in seen if words.search(line) or WORDS.search(line)], seen


def test_what_a_tell_whose_claim_was_taken_over_says_has_no_section_brain_or_page(tmp_path: Path) -> None:
    from test_tell_retry import YOU, in_memory
    from test_tell_waiting import TWO, Fresh, lapsed, taken_over

    from cerebro.records import retract

    said = []
    for name, act in [("over", lambda workspace, layer: taken_over(workspace, layer)),
                      ("back", lambda workspace, layer: retract(workspace.store, layer, YOU, lapsed(workspace), "in error"))]:
        (tmp_path / name).mkdir()
        layer = Fresh()
        workspace = in_memory(tmp_path / name, layer)
        layer.before = lambda workspace=workspace, layer=layer, act=act: act(workspace, layer)
        said += workspace.tell(YOU, TWO, "projects/harbor", "fact").notes
    assert len(said) == 2 and not [n for n in said if re.search(r"\b(sections?|brains?|pages?)\b", n, re.IGNORECASE)]


def test_a_busy_or_closed_stores_line_and_the_search_behind_note_say_no_section_brain_or_page() -> None:
    from pathlib import Path

    from cerebro.lookup import SEARCH_BEHIND
    from cerebro.store import busy_line
    from cerebro.tokens import CLOSED

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    lines = [busy_line(Path(".cerebro/cerebro.sqlite")), busy_line(None), SEARCH_BEHIND, CLOSED.decode()]
    assert not [line for line in lines if words.search(line) or WORDS.search(line)], lines


def test_the_postgres_stores_lost_connection_lost_tables_and_vector_lines_say_no_section_brain_or_page(
        monkeypatch: pytest.MonkeyPatch) -> None:
    import socket
    from types import SimpleNamespace

    psycopg = pytest.importorskip("psycopg")
    from cerebro_store_postgres import store as module
    from cerebro_store_postgres.schema import APPLICATION, LAYOUT

    from cerebro.cli import _failed_pass
    from cerebro.errors import Dropped

    quiet, far = socket.socketpair()  # a socket the server never writes to

    class Server:  # a connection each of whose statements `answer` answers, for a server that is not there
        broken, fileno, close = False, quiet.fileno, lambda self: None
        info = SimpleNamespace(transaction_status=psycopg.pq.TransactionStatus.IDLE)

        def answer(self, sql: str) -> list[Any]:
            return [(None, {"application": APPLICATION, "layout": LAYOUT, "workspace": "wiki-1"})]

        def execute(self, sql: str, params: Any = ()) -> Any:
            rows = self.answer(sql)
            return SimpleNamespace(fetchone=lambda: rows[0], fetchall=lambda: rows)

    def failing(sql: str) -> None:
        raise psycopg.OperationalError("server closed the connection unexpectedly")

    def missing(sql: str, stands: bool | None) -> list[Any]:  # a table that stands, found from a session that lost
        if "to_regclass" in sql:  # the schema, or one gone
            return [(stands,)]
        raise psycopg.errors.UndefinedTable('relation "state" does not exist')

    def lost(sql: str) -> None:
        server.broken = True
        failing(sql)

    server, words, lines = Server(), re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE), []
    monkeypatch.setattr(module, "connected", lambda dsn: server)
    store = module.PostgresStore("postgresql://u:pw-0123456@db.example/wiki", "wiki-1")
    for answer, call in ((failing, store.facts_settings), (lambda sql: [("extensions",)], store.facts_settings),
                         (lambda sql: missing(sql, True), lambda: store.state("n")),
                         (lambda sql: missing(sql, None), lambda: store.state("n"))):
        server.answer = answer
        with pytest.raises(Exception) as refused:
            call()
        lines.append(str(refused.value))
    server.answer = lost
    for docs in (module.PostgresStore.docs_url, ""):  # a store with no page of its own, as SQLite
        store.docs_url = docs
        with pytest.raises(Dropped) as dropped:
            store.state("n")
        for error in (dropped.value, Dropped("a facts call failed (a timeout)", docs)):
            lines += [str(error), _failed_pass(SimpleNamespace(mask_every=lambda: str), error)]
    quiet.close(), far.close()
    assert len(lines) == 12 and not [line for line in lines if words.search(line) or WORDS.search(line)], lines


def test_a_cut_reply_and_a_search_its_limit_cut_say_no_section_brain_or_page(tmp_path: Path) -> None:
    """The lines that say how to ask for the rest: a cut read, a read's facts since written past the most it gives, a
    cut search across everything, and an evidence line whose limit kept the best of a search."""
    from cerebro.agent import load_agent
    from cerebro.article import Article
    from cerebro.connector import Record
    from cerebro.evidence import gather
    from cerebro.facts import Fact
    from cerebro.fakes import FakeExtraction
    from cerebro.lookup import QueryResult, ReadResult, StoreLookup
    from cerebro.mcp import render_query, render_read
    from cerebro.search import EVERYTHING, FACT, Found

    # a page here is a page of matches, as offset pages through them, and never an article
    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpin(s|ned)?\b|\bbind(s|ing)?\b", re.IGNORECASE)
    facts = [Fact(f"f_{n}", f"Fact {n} says a good deal. " * 8, "", "fact", "2026-11-01T09:00:00Z", "notes", "r1")
             for n in range(22)]
    apollo = Article(Identity("projects/apollo", "projects", "Apollo"))
    read = render_read(ReadResult([apollo], facts, linked={"projects/apollo": [f.id for f in facts]},
                                  since_written={"projects/apollo": facts}), budget=400)
    query = render_query(QueryResult(EVERYTHING, [Found(FACT, f.id, f.source, f.text, f) for f in facts], 22),
                         budget=400)
    extraction = FakeExtraction()
    extraction.extract(Record(id="memo", source="notes", revision="1", body="The budget moved.\n\nThe launch moved."))
    (tmp_path / "agents" / "reports").mkdir(parents=True)
    (tmp_path / "agents" / "reports" / "weekly.md").write_text(
        "---\nevidence:\n  - query: { from: facts, matching: budget, limit: 1 }\n---\n\nWrite it.\n")
    [entry] = gather(load_agent(tmp_path / "agents" / "reports" / "weekly.md", tmp_path / "agents"),
                     StoreLookup(MemoryStore(), extraction), {})
    lines = [*read.splitlines(), *query.splitlines(), *entry.notes]
    assert "query from: facts, about: projects/apollo" in read and "pass matching" in read
    assert "from, to search one collection or the facts" in query and "the best 1 of the 2" in entry.notes[0]
    assert not [line for line in lines if words.search(line) or WORDS.search(line)]


def test_the_lines_a_failed_model_call_says_for_a_refused_key_and_any_other_status_say_no_section_brain_or_page(
        tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from factoid.models import ModelError
    from suites.extraction import MEMO
    from test_facts import on_factoid

    from cerebro.facts import ExtractionFailed
    from cerebro.gateway import Gateway, Route
    from cerebro.models import DecisionError, HttpDecider, ModelSpec, YesNo

    def through(provider: str) -> Gateway:  # a gateway, which holds the line that stops the pass
        return Gateway({provider: Route(provider, "http://gateway.example.internal:8769")},
                       lambda: datetime(2026, 11, 18, 9, tzinfo=UTC), UTC)

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    seen: list[str] = []
    for status in (401, 402, 404, 503):  # direct, and through a gateway
        for gateway in (None, through("typesafe")):
            decider = HttpDecider(ModelSpec("typesafe", "jev-1.13.0", job="decision", retries=0), key=lambda: "k",
                                  send=lambda url, headers, data, status=status: (status, {}, b""),
                                  route=gateway.route("typesafe") if gateway else None)
            with pytest.raises(DecisionError) as refused:
                decider.decide("The sky is blue.", {"q": YesNo("Is the sky blue?")})
            seen += [str(refused.value), *map(str, gateway.stopped.values() if gateway else ())]
    for status, spent in ((401, False), (429, True)):  # a refusal on the provider's own host, which also stops it
        own = Gateway({}, lambda: datetime(2026, 11, 18, 9, tzinfo=UTC), UTC)
        own.route("anthropic").refused(status, "agent_run", "https://api.anthropic.com", spent)
        seen += map(str, own.stopped.values())
    for n, gateway in enumerate((None, through("fireworks"))):
        (tmp_path / str(n)).mkdir()
        handler, models = on_factoid(tmp_path / str(n), gateway)
        for status in (401, 402, 408, 400):
            models.fail = ModelError(f"fireworks/glm-5p3-flash: HTTP {status}: refused")
            with pytest.raises(ExtractionFailed) as failed:
                handler.extract(MEMO)
            seen.append(str(failed.value))
        handler.close()
    assert not [line for line in seen if words.search(line) or WORDS.search(line)], seen


def test_a_find_or_query_with_no_match_some_left_out_or_a_retracted_record_says_no_section_brain_or_page(
        tmp_path: Path) -> None:
    from test_runner import kept_items

    from cerebro.article import Property
    from cerebro.connector import Record
    from cerebro.errors import CerebroError
    from cerebro.fakes import FakeExtraction
    from cerebro.lookup import StoreLookup
    from cerebro.records import decide, finish_retracts, retract, tell

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    you, store = Caller("you", "person"), MemoryStore()
    lookup = StoreLookup(store, FakeExtraction(), kinds=["item"])
    store.keep(Record(id="item_1", source="item", revision="1", body="x", by=you))
    retract(store, lookup.extraction, you, "item_1")
    said = lookup.find(you, "Orion").warnings + lookup.query(you, "facts").warnings + lookup.query(you, "item").warnings
    store.create(Identity("things/a", "things", "A", status="archived"))
    store.append("proposals", {"id": "p_1", "kind": "admit"})
    for source, filters in (("facts", {"kind": "decision"}), ("facts", {"about": "things/none"}), ("proposals", {"kind": "merge"}), ("merges", {}),
                            ("things", {}), ("things", {"status": "waiting"}), ("things", {"id": "things/a"})):
        said += lookup.query(you, source, filters).warnings
    for id in ("things/b", "things/c"):
        store.create(Identity(id, "things", id[-1].upper()))
    store.set_field("things/b", "stage", Property("open", you, "2026-11-01T09:00:00Z"))
    said += lookup.query(you, "things", {"stage": "open"}).warnings  # things/c has no stage
    said += lookup.query(you, "facts", {"about": "this"}, this="things/c").warnings  # an article with no keys

    class Failing(FakeExtraction):  # a retract whose take-back stops partway
        def retract(self, fact_id: str) -> None:
            raise OSError("the disk is full")

    failing = Failing()
    store.keep(Record(id="item_2", source="item", revision="1", body="The gate opens at five.", by=you))
    failing.extract(store.record("item_2"))  # type: ignore[arg-type]
    try:
        retract(store, failing, you, "item_2")
    except CerebroError as error:
        said.append(str(error))
    said += [f"{k}: {v}" for k, v in finish_retracts(store, failing, "2026-11-20T09:00:00Z")[1].items()]  # it fails
    store.keep(Record(id="note_3", source="note", revision="1", body="The gate shuts at nine.", by=you))
    fact = failing.extract(store.record("note_3")).facts[0].id  # type: ignore[arg-type]
    for told in (False, True):  # the retract tool, then a told retract, of a fact the facts layer keeps
        try:
            tell(store, failing, you, "x", target=fact, as_="proposal", kind="fact.retract") if told else \
                retract(store, failing, you, fact)
        except CerebroError as error:
            said.append(str(error))
    store.keep(Record(id="note_4", source="note", revision="1", body="The gate shuts at ten.", by=you))
    fact = failing.extract(store.record("note_4")).facts[0].id  # type: ignore[arg-type]
    asked = tell(store, None, Caller("things/curator", "agent"), "x", target=fact, as_="proposal", kind="fact.retract")
    said += decide(store, you, accept=asked.proposals, extraction=failing).notes.values()  # its fact stays

    class Racing(FakeExtraction):  # a retract lands as a pass reads the item
        def extract(self, record: Record) -> Any:
            if not raced:
                raced.append(cerebro.retract(you, record.id, "wrong"))
            return super().extract(record)

    raced: list[Any] = []
    cerebro = kept_items(tmp_path, Racing())
    cerebro.handle.keep(you, "item", "The gate opens at six.", {"collection": "items"})
    said += [line for line in cerebro.run_once().notices if "retracted" in line]
    kept = cerebro.handle.keep(you, "item", "The gate opens at seven.", {"collection": "items"})
    cerebro.run_once()
    held, cerebro.extraction.retract = cerebro.extraction.retract, failing.retract  # type: ignore[method-assign]
    fact = cerebro.extraction.facts(record=kept.id)[0].id
    with pytest.raises(CerebroError):  # said above: it is filed, and the next pass finishes it
        cerebro.tell(you, "x", target=fact, as_="proposal", kind="fact.retract")
    cerebro.extraction.retract = held  # type: ignore[method-assign]
    said += [line for line in cerebro.run_once().notices if fact in line]
    said += cerebro.query(you, "facts", {"source": ["item", "gong"]}).warnings  # a source the workspace lacks
    said += lookup.query(you, "things", matching="pricing").warnings  # a search that found none of them
    assert any("the next pass withdraws it" in line for line in said) and len(said) == 22
    assert not [line for line in said if words.search(line) or WORDS.search(line)], said


def test_the_first_runs_nothing_to_propose_row_and_its_build_line_say_no_section_brain_or_page() -> None:
    import io

    from cerebro.compile import UNREAD_YET
    from cerebro.first_run import ANSWERING, REVIEWING, built_line
    from cerebro.output import Printer, strip_escapes
    from cerebro.progress import FirstRunScreen
    from cerebro.runner import Progress

    class Tty(io.StringIO):
        def isatty(self) -> bool:
            return True

    out = Tty()
    p = Printer(out, out, getenv={"TERM": "xterm-256color"}.get, dark=True, width=lambda: 100, tick=3600)
    screen = FirstRunScreen(p, ticking=False, height=lambda: 60)
    screen(Progress("discover", "open", total=1))
    screen(Progress("discover", "start", "parts/curator", text="parts", why=REVIEWING))
    screen(Progress("discover", "end", "parts/curator", mark="nothing", text="proposed nothing"))
    drawn = strip_escapes(out.getvalue())
    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    for line in ("[ok] parts/curator  proposed nothing  $0.0048  0m 34s", built_line(1, 0), built_line(12, 0),
                 built_line(12, 3),
                 built_line(0, 1), f"skipped   accounts/acme: {UNREAD_YET}",
                 f"skipped   accounts/acme at 2026-11-18T09:00:00Z: {UNREAD_YET}",
                 f"stage     discover: {ANSWERING} accounts collection",
                 "  resolves p_1 admit of accounts/acme, by people/curator, a context agent: Named on a call."):
        assert not words.search(line) and not WORDS.search(line), line
    assert "proposed nothing" in drawn


def test_the_pending_mark_in_find_query_read_a_search_and_status_says_no_section_brain_or_page(tmp_path: Path) -> None:
    from cerebro.article import PENDING
    from cerebro.mcp import render_find, render_query, render_read
    from cerebro.store import SQLiteStore

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b|\bunwritten\b", re.IGNORECASE)
    CliRunner().invoke(main, ["init", str(tmp_path), "--extraction-daily-usd", "20"])
    with SQLiteStore.from_settings(tmp_path) as store:
        for n in range(7):
            store.create(Identity(f"calls/c{n}", "calls", f"Kickoff {n}"))
    said = [line for line in CliRunner().invoke(main, ["status", "--workspace", str(tmp_path)]).output.splitlines()
            if line.startswith(("pending ", " " * 11))]
    workspace = Cerebro(tmp_path)
    try:
        you = Caller("you", "person")
        said += [render_find(workspace.lookup.find(you, "Kickoff 0")), render_query(workspace.lookup.query(you, "calls")),
                 render_read(workspace.lookup.read(you, ["calls/c0"])),
                 json.dumps(outside(workspace.lookup.read(you, ["calls/c0"]))),
                 json.dumps(outside(workspace.lookup.query(you, None, {}, matching="kickoff")))]
    finally:
        workspace.close()
    text = "\n".join(said)
    assert "pending    7 articles not yet written:" in text and "and 2 more" in text and PENDING in text
    assert "[pending]" in text and '"pending": true' in text
    assert not words.search(text), words.findall(text)


def test_the_authority_lines_a_person_and_a_curator_read_say_no_section_brain_or_page(tmp_path: Path) -> None:
    """The line a caller is refused with on a row it may not decide, and the waiting lists a curator is shown."""
    from cerebro.agent import load_agent
    from cerebro.curate import _on_yours, _waiting
    from cerebro.records import Proposal, decide, propose

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    (tmp_path / "agents" / "things").mkdir(parents=True)
    (tmp_path / "agents" / "things" / "curator.md").write_text(
        "---\nauthority: { admit: true, merge: true }\nevidence:\n  - query: { from: facts }\nheartbeat: [manual]\n---\n\nKeep.\n")
    by, store = Caller("parts/curator", "agent"), MemoryStore()
    admit = Proposal(id="p_1", kind="article.admit", target="things/alder", by=by, at="2026-11-20T09:00:00Z",
                     payload={"name": "Alder", "keys": {"domain": ["alder.example"]}}, reason="named twice")
    apart = Proposal(id="p_2", kind="article.merge", target="things/birch", by=by, at="2026-11-20T09:00:00Z",
                     payload={"with": "things/cedar", "distinct": True}, reason="two firms")
    for row in (admit, apart):
        propose(store, row)
    lines = list(decide(store, by, reject=["p_1"], root=tmp_path).notes.values())
    lines += [line for e in _waiting([admit] * 60, [apart] * 60) for line in [e.heading, *e.lines]]
    shown = _on_yours(store, load_agent(tmp_path / "agents" / "things" / "curator.md", tmp_path / "agents"))
    lines += [line for e in shown for line in [e.heading, *e.lines]]
    assert len(shown[0].lines) == 3 and not [line for line in lines if words.search(line) or WORDS.search(line)], lines


def test_a_facts_status_an_earlier_save_a_later_saying_an_older_store_and_a_retired_key_say_no_section_brain_or_page(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """How a writer, the judge and an outside agent read a fact in each of Factoid's statuses, the one line an older
    Cerebro's store, or an older Factoid's index opened read-only, is refused with, and the notice of a facts line
    that says latest or of collections: in settings.yaml."""
    import sqlite3
    from dataclasses import replace

    from cerebro.agent import load_agent
    from cerebro.evidence import _item
    from cerebro.facts import Fact, Quote, earlier_save
    from cerebro.mcp import _fact_line
    from cerebro.project import load
    from cerebro.reply import _fact as replied
    from cerebro.store import SchemaError, SQLiteStore

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    fact = Fact("f_1", "Vega leads the review.", "Vega", "fact", "2026-09-01T09:00:00Z", "notes", "a",
                [Quote("Vega leads the review.", "", "2026-11-20T09:00:00Z")])
    old = replace(fact, status="replaced", replaced_at="2026-11-02T09:00:00Z")
    lines = [_item(replace(fact, status=status)).text
             for status in ("current", "contradicted", "superseded", "ended", "corrected", "retracted")]
    gone = replace(old, taken_back=True)  # its record taken back at its source
    retired = replace(fact, status="superseded", retired_by=[fact])
    lines += [_item(old).text, _fact_line(old), earlier_save(old), json.dumps(replied(old, {})), earlier_save(gone),
              _item(retired).text, _fact_line(retired), json.dumps(replied(retired, {}))]
    SQLiteStore(tmp_path / "old.sqlite").close()
    with sqlite3.connect(tmp_path / "old.sqlite") as db:
        db.execute("pragma user_version = 1")
    with pytest.raises(SchemaError) as refused:
        SQLiteStore(tmp_path / "old.sqlite")
    lines += [str(refused.value), str(refused_older_index(tmp_path / "index", monkeypatch))]
    (tmp_path / "things").mkdir()
    (tmp_path / "things" / "a.md").write_text("---\nevidence:\n  - facts: { latest: false }\n---\nbody")
    lines += load_agent(tmp_path / "things" / "a.md", tmp_path).warnings  # a facts line that still says latest
    (tmp_path / "settings.yaml").write_text("collections:\n  things: { description: x }\n")
    lines += load(tmp_path).notices
    assert not [line for line in lines if words.search(line) or WORDS.search(line)], lines


def test_the_lines_reading_by_key_brings_say_no_section_brain_page_pin_or_bind(tmp_path: Path) -> None:
    from test_connector_github import SAMPLE_REPOS, StandIn, github_source, make, world

    from cerebro.agent import AgentFileError, load_agent
    from cerebro.article import PROTECTED, READ_ONLY
    from cerebro.lookup import own_label
    from cerebro.source import GONE

    github = make(StandIn(world("sample")), github_source(SAMPLE_REPOS))
    github.list(repos=["octo/elsewhere"])  # a value no repository of the file gives: it reads nothing

    (tmp_path / "reports").mkdir()
    refusals = []
    for line in ("query: { from: facts, about: [] }", "facts: { source: [notes, 7] }", "facts: { matching: '' }",
                 "query: { from: facts, window: always }"):
        (tmp_path / "reports" / "a.md").write_text(f"---\nevidence:\n  - {line}\n---\nWrite.\n")
        with pytest.raises(AgentFileError) as refused:
            load_agent(tmp_path / "reports" / "a.md", tmp_path)
        refusals.append(str(refused.value))
    assert refusals[-1].endswith("this_quarter or this_fiscal_year, or all")
    lines = [READ_ONLY, *PROTECTED.values(), *GONE.values(), *refusals, own_label('"Kim Vale"'), *github.notices]
    assert github.notices and "of this workspace's own side" in lines[-2]
    from suites.connector import every_page
    from test_connector_salesforce import FakeOrg, seed
    from test_connector_salesforce import make as salesforce

    org = FakeOrg(seed())
    org.refuse = lambda asked: (400, "INVALID_FIELD", "No such column 'CurrencyIsoCode'") if "CurrencyIsoCode" in asked \
        else (403, "INSUFFICIENT_ACCESS", "no") if "connect" in asked else None  # an org of one currency
    short = salesforce(org, admitted=["001A0000006VM9R"], holders=lambda id: ["accounts/acme"]).list()
    lines += short.notices + every_page(salesforce(org)).notices  # it refuses to name its currency too
    assert short.notices and "refused to name its currency" in lines[-1]
    org.refuse = lambda asked: (400, "INVALID_FIELD", "No such column 'CurrencyIsoCode'") if "CurrencyIsoCode" in asked \
        else (404, "NOT_FOUND", "no") if "connect" in asked else None
    lines += every_page(salesforce(org)).notices
    assert "did not say its currency" in lines[-1]
    barred = re.compile(r"\b(sections?|brains?|pages?|pin(s|ned)?|bind(s|ing)?|bound)\b", re.IGNORECASE)
    assert not [line for line in lines if barred.search(line)]


def test_what_each_source_reads_the_preview_and_the_checks_ranges_say_no_section_brain_page_pin_or_bind(
        tmp_path: Path) -> None:
    from cerebro import guided, sources_check
    from cerebro.reach import reads_line

    (tmp_path / "sources").mkdir()
    (tmp_path / "settings.yaml").write_text("{}\n")
    (tmp_path / "sources" / "notes.yaml").write_text('kind: files\ningest: none\nselect:\n  - glob: "notes/*.md"\n')
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / ".draft.md").write_text("Hidden.\n")
    with Cerebro(tmp_path, store=MemoryStore(), extraction=FakeExtraction()) as workspace:
        listed = sources_check.check(workspace, "notes").lines()
    assert listed[0].startswith("listed    notes: ") and any("notes/.draft.md: a wildcard" in line for line in listed)
    lines = [guided.PREVIEW, *guided.READY, guided.WRITING.format(app="Claude Code"), sources_check.FACTS,
             sources_check.TRIED, sources_check.UNHELD, sources_check.REFUSED,
             *(reads_line("notes", reads) for reads in ({"floor": "all", "evidence": "all"},
                                                         {"evidence": "2026-09-01"},
                                                         {"floor": "2026-09-01", "evidence": "2025-11-30"})), *listed]
    barred = re.compile(r"\b(sections?|brains?|pages?|pin(s|ned)?|bind(s|ing)?|bound)\b", re.IGNORECASE)
    assert not [line for line in lines if barred.search(line)]


def test_what_a_workspace_on_a_plan_says_of_its_program_keys_cost_and_limit_says_no_section_brain_or_page(
        tmp_path: Path, monkeypatch: Any) -> None:
    import datetime
    import subprocess

    from test_try_first import Records, Workspace, note

    from cerebro import guided, subscription
    from cerebro.budget import CallRefused
    from cerebro.fakes import FakeDecider
    from cerebro.gateway import Gateway
    from cerebro.models import ModelSpec

    codex = tmp_path / "codex"
    codex.write_text("#!/bin/sh\nexit 1\n")
    codex.chmod(0o755)
    monkeypatch.setenv("CEREBRO_CODEX", str(codex))
    root = tmp_path / "wiki"
    made = CliRunner().invoke(main, ["init", str(root), "--provider", "codex", "--timezone", "UTC"])
    status = CliRunner().invoke(main, ["--workspace", str(root), "status"])
    secrets = CliRunner().invoke(main, ["--workspace", str(root), "secrets", "set", "codex"], input="x\n")
    lines = [line for line in made.output.splitlines() + status.output.splitlines() if line.startswith("plan")]
    lines += [line for line in status.output.splitlines() if "not ready" in line] + secrets.output.splitlines()
    gateway = Gateway({}, lambda: datetime.datetime(2026, 12, 1, 15, tzinfo=datetime.UTC), datetime.UTC)
    with monkeypatch.context() as unblocked, pytest.raises(CallRefused) as unready:  # a pass's stop: not signed in
        unblocked.setattr(subscription, "BLOCKED", False)
        Gateway({}, gateway.clock, gateway.zone).check("codex")
    lines.append(str(unready.value))
    limited = json.dumps({"type": "turn.failed", "error": {"message": "You've hit your usage limit. Try again later."}})
    with pytest.raises(subscription.PlanLimited):
        subscription.ask(ModelSpec("codex", "gpt-6-luna"), "s", "p", route=gateway.route("codex"),
                         run=lambda argv, **_: subprocess.CompletedProcess(argv, 0, limited, ""))
    with pytest.raises(CallRefused) as stopped:
        gateway.check("codex")
    lines.append(str(stopped.value))
    slots, taken = subscription._slots["codex"], 0  # every call of the plan's program under way
    while slots.acquire(timeout=0):
        taken += 1
    token = subscription.DEADLINE.set(0.0)
    try:
        with pytest.raises(subscription.ProgramError, match="had no free slot") as busy:
            subscription.ask(ModelSpec("codex", "gpt-6-luna"), "s", "p", run=lambda argv, **_: None)
    finally:
        subscription.DEADLINE.reset(token)
        for _ in range(taken):
            slots.release()
    lines.append(str(busy.value))
    monkeypatch.setenv("CEREBRO_CLAUDE", str(codex))  # any program: the call's reply is given
    unread = json.dumps({"type": "result", "subtype": "success", "result": "Sure, here it is."})
    with pytest.raises(subscription.ProgramError, match="couldn't be read") as unreadable:
        subscription.ask(ModelSpec("claude-code", "claude-haiku-5-5", retries=0), "s", "p", {"type": "object"},
                         run=lambda argv, **_: subprocess.CompletedProcess(argv, 0, unread, ""))
    lines.append(str(unreadable.value))
    w = Workspace(tmp_path / "unpriced", monkeypatch, note("n1", "The launch moved."), decider=FakeDecider(),
                  settings="models:\n  extraction: { provider: fireworks, model: glm-5p3-flash }\n"
                           "  decision: { provider: typesafe, model: jev-1.13.0 }\n"
                           "  compilation: { provider: fireworks, model: made-up-9 }\n")
    lines += [line for line in w.run("compile", "--dry-run").output.splitlines() if line.startswith("estimate")]
    for n, settings in enumerate(("{}\n", ("models:\n  extraction: { provider: claude-code, model: claude-haiku-5-5 }\n"
                                         "  decision: { provider: claude-code, model: claude-haiku-5-5 }\n"
                                         "  compilation: { provider: claude-code, model: claude-opus-5-5 }\n"))):
        w = Workspace(tmp_path / f"try{n}", monkeypatch, note("n1", "The launch moved."), settings=settings,
                      decider=FakeDecider())
        lines += [line for line in w.run("compile", "--dry-run").output.splitlines() if line.startswith("estimate")]
        w.model = Records(w.hands, tmp_path)
        lines += [line for line in w.run("serve", "--once", "--plain").output.splitlines() if line.startswith("ran")]
        lines += [line for line in w.run("status").output.splitlines() if line.startswith("spent")]
    lines.append(guided._price(ModelSpec("codex", "gpt-6-luna")))  # the model picker's
    assert len([line for line in lines if "(included in plan)" in line]) >= 5 and len(lines) >= 14, lines
    assert any("has no list price" in line for line in lines), lines
    for line in lines:
        assert not WORDS.search(line) and not re.search(r"\b(sections?|brains?|pages?)\b", line, re.IGNORECASE), line

def test_a_passs_last_line_and_what_the_curators_set_aside_say_no_section_brain_or_page(capsys: Any) -> None:
    import io
    from types import SimpleNamespace

    from cerebro import cli
    from cerebro.first_run import Listed, Pile, set_aside_line
    from cerebro.output import Printer
    from cerebro.runner import PassResult

    printer = Printer(io.StringIO(), io.StringIO(), terminal=lambda stream: False)
    screen = SimpleNamespace(p=printer, broken="", close=lambda lines: set(), shown_keys=set)
    cli._print_end(screen, PassResult(warnings=["things/a: dropped one: it cites nothing"],
                                      failed={"things/b": "a model error"}), fails=False)
    cli._print_set_aside({"things": [(2, "named once")]})
    cli._print(PassResult(lost={"things/a": 2}))
    said = [printer.err.getvalue(), capsys.readouterr().out,
            set_aside_line(Pile([Listed("things/curator", "things", left_out=[(2, "named once")])]))]
    assert "Check: things/b failed (and 1 more above)" in said[0] and "Set aside 2 potential articles" in said[1]
    assert "markup    things/a: dropped 2 spots that could not show" in said[1]
    assert not [line for line in said if re.search(r"\b(sections?|brains?|pages?)\b", line, re.IGNORECASE)], said


def test_the_lines_a_failed_read_says_in_a_pass_and_in_status_say_no_section_brain_or_page(
        tmp_path: Path, monkeypatch: Any) -> None:
    from conftest import DESK, keyed

    from cerebro import cli
    from cerebro.connector import Record
    from cerebro.fakes import FakeConnector

    (tmp_path / "settings.yaml").write_text("timezone: UTC\n")
    keyed(tmp_path, "desks/all", DESK)
    records = [Record(id=f"r{n}", source="notes", revision="1", at=f"2026-11-1{n}T09:00:00Z", body=f"Thing {n}.",
                      keys=DESK) for n in (1, 2)]

    class Fails(FakeExtraction):
        def extract(self, record: Record) -> Any:
            raise RuntimeError("the model went away")

    store, extraction = MemoryStore(), Fails()
    monkeypatch.setattr(cli, "open_workspace", lambda root: Cerebro(
        root, store=store, extraction=extraction, connectors=[FakeConnector("notes", records)]))
    seen = [*CliRunner().invoke(main, ["distill", "--workspace", str(tmp_path)]).output.splitlines(),
            *CliRunner().invoke(main, ["status", "--workspace", str(tmp_path)]).output.splitlines(),
            *json.loads(CliRunner().invoke(main, ["status", "--json", "--workspace", str(tmp_path)]).output)["check"]]
    for wording in ("failed    sources/notes/r2: RuntimeError: the model went away",
                    "failed     2 records failed on their last try, and each pass tries them again",
                    "2 records failed on their last try: see the failed line"):
        assert any(wording in line for line in seen), (wording, seen)
    assert not [line for line in seen if re.search(r"\b(sections?|brains?|pages?)\b", line, re.IGNORECASE)]


def test_the_line_said_when_extraction_lacks_a_key_and_the_decision_model_notice_say_no_section_brain_or_page(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from cerebro.facts import FACTOID_DECISION
    from cerebro.models import DEFAULTS

    class AsFactoid(FakeExtraction):
        def needs(self) -> list[Any]:
            return [DEFAULTS["extraction"], FACTOID_DECISION]

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    (tmp_path / "settings.yaml").write_text("models:\n  extraction: { provider: fireworks, model: glm-5p3-flash }\n"
                                            "  decision: { provider: typesafe, model: jev-1.14.0 }\n"
                                            "  compilation: { provider: fireworks, model: glm-5p3 }\n")
    with Cerebro(tmp_path, trusted=True, extraction=AsFactoid()) as workspace:
        both = workspace.keys_lacking()
        monkeypatch.setenv("FIREWORKS_API_KEY", "fw-test-key")
        seen = [both, workspace.keys_lacking(), *(n for n in workspace.notices if n.startswith("models.decision is "))]
    assert all(seen) and not [line for line in seen if words.search(line) or WORDS.search(line)], seen


def test_the_refusal_of_a_store_that_defines_a_method_cerebro_masks_through_says_no_section_brain_or_page() -> None:
    from cerebro.store import Store, StoreError

    words, lines = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE), []
    for names in (["append"], ["append", "create"]):
        try:
            type("Own", (Store,), dict.fromkeys(names, lambda self: None))
        except StoreError as error:
            lines.append(str(error))
    assert len(lines) == 2 and not [line for line in lines if words.search(line) or WORDS.search(line)], lines


def test_the_lines_init_says_of_a_store_and_its_login_say_no_section_brain_or_page(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any) -> None:
    import psycopg
    from cerebro_store_postgres.store import refused
    from test_init_store import Typed, made, shelf

    from cerebro.cli import DAYS_NOT_KEPT, FIRST_WAITS, STORE_KEPT, STORE_LOGIN, _store_login

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b", re.IGNORECASE)
    lines = [line.format("PostgreSQL", "postgres", "/home/you/wikis/team-wiki") for line in (STORE_LOGIN, FIRST_WAITS)]
    lines += [STORE_KEPT.format("PostgreSQL"), DAYS_NOT_KEPT.format(7, "PostgreSQL"),
              *(str(refused(psycopg.OperationalError(driver), "")) for driver in (
        "password authentication failed", "Connection refused", 'database "wiki" does not exist', "SSL required")),
              str(refused(psycopg.ProgrammingError('missing "=" after "x"'), ""))]
    root = shelf(tmp_path, monkeypatch)
    for args in (["--store", "shlef"], ["--store", "shelf", "--template", "gtm", "--preview-days", "7"]):
        lines.append(CliRunner().invoke(main, ["init", str(tmp_path / "refused"), *args, "--no-cap"]).output)
    made(root)
    assert CliRunner().invoke(main, ["init", str(tmp_path / "on-sqlite"), "--no-cap"]).exit_code == 0
    for there, store in ((root, "sqlite"), (tmp_path / "on-sqlite", "postgres")):  # a workspace init doesn't move
        lines.append(CliRunner().invoke(main, ["init", str(there), "--store", store]).output)
    assert "already keeps its data in SQLite: to move it to PostgreSQL, follow the steps at" in lines[-1], lines[-1]
    lines.append(CliRunner().invoke(main, ["init", str(root), "--store", "shelf"], input="shelf://other").output)
    capsys.readouterr()
    screen = Typed(["postgresql://u:pw-0123456@db.example/wiki"])
    _store_login(root, screen, "PostgreSQL", "postgres", "https://example.com/stores/postgres")
    lines += [*screen.lines(), *capsys.readouterr().out.splitlines()]
    lines.append(CliRunner().invoke(main, ["status", "--workspace", str(root)]).output)  # its login not set yet
    from cerebro.secrets import secrets_dir
    from cerebro.trust import records

    (secrets_dir().parent / "trusted.json").write_text(json.dumps([{k: v for k, v in entry.items() if k != "settings"}
                                                                   for entry in records()]))  # as an older Cerebro kept it
    lines.append(CliRunner().invoke(main, ["secrets", "set", "fireworks", "--workspace", str(root)], input="k\n").output)
    assert "connection string isn't set" in lines[-2] and "trusted by an older Cerebro" in lines[-1], lines[-2:]
    assert any("database you make first" in line for line in lines) and not [line for line in lines if words.search(line) or WORDS.search(line)], lines


def test_what_an_upgrade_says_says_no_section_brain_page_pin_or_bind(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from test_upgrade import FIXTURES, UPGRADE_DUE, _as_in, _made_by, _opens

    from cerebro import __version__, scaffold, upgrade
    from cerebro.errors import CerebroError
    from cerebro.fakes import MemoryStore
    from cerebro.store import RELEASE, SQLiteStore, Store, behind_line, release

    words = re.compile(r"\bsections?\b|\bbrains?\b|\bpages?\b|\bpin\b|\bbind\b", re.IGNORECASE)
    root = tmp_path / "ws"
    _made_by(min(os.listdir(FIXTURES), key=release), root)
    lines = upgrade.upgrade(root, dry_run=True) + upgrade.upgrade(root) + upgrade.upgrade(root)
    lines += (root / upgrade.UPGRADE / __version__ / "AGENTS.md").read_text().splitlines()
    lines += upgrade.revert(root)
    clone = scaffold.init(tmp_path / "clone", template="gtm", environ={}).root
    _as_in("0.1.9", clone, "agents/digests/index.md")
    with _opens(clone) as workspace:
        lines += workspace.status()["notices"]  # the line that says this release has new definitions for it
    newer = MemoryStore()
    newer.set_state(RELEASE, "99.0.0")
    lines += [UPGRADE_DUE, behind_line(newer, "0.1.11"),
              behind_line(SimpleNamespace(migrate_layout=lambda dry_run=False: ["a step"]), "0.1.11")]
    _made_by(min(os.listdir(FIXTURES), key=release), tmp_path / "other")
    upgrade.upgrade(tmp_path / "other")
    store = SQLiteStore(tmp_path / "other" / ".cerebro" / "cerebro.sqlite")
    refusals = [lambda: store.set_state("later", 1), lambda: upgrade.revert(tmp_path / "other"),
                lambda: store.set_state("lease:#serve", {"by": "x", "until": "2999-01-01T00:00:00Z", "holder": ""}),
                lambda: upgrade.upgrade(tmp_path / "other"), lambda: upgrade.revert(tmp_path / "ws"),
                lambda: Store().backup("x"), lambda: Store().restore("x")]
    for refused in refusals:
        try:
            refused()
        except (CerebroError, NotImplementedError) as error:
            lines.append(str(error))
    store.close()
    (root / upgrade.BACKUPS / "part").mkdir()  # as an upgrade a kill stopped before its manifest was kept
    lines += upgrade.revert(root)
    lines += [upgrade.UpgradeError.__doc__ or "", "--dry-run and --revert do not go together: give one",
              str(upgrade._stopped("upgrade", "cerebro upgrade", OSError(28, "No space left on device"))),
              "cerebro upgrade is running on this workspace: try again once it ends"]
    assert len(lines) > 16, lines
    assert not [line for line in lines if words.search(line) or WORDS.search(line)], lines
