"""A curator's `edit` of an article that exists, and what a pass does with the records and facts a changed key
reaches."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from test_held import PerAgent

from cerebro import Cerebro, Record
from cerebro.agent import load_agent
from cerebro.article import Identity
from cerebro.caller import Caller
from cerebro.curate import run_curator
from cerebro.evidence import gather
from cerebro.fakes import FakeConnector, FakeExtraction, MemoryStore, ScriptedRun
from cerebro.lookup import StoreLookup
from cerebro.records import proposals
from cerebro.reply import outside

NOW = datetime(2026, 11, 24, 9, tzinfo=UTC)
CURATOR = ("---\nauthority: {{ admit: {admit}, archive: {archive}, merge: true, split: true }}\n"
           "evidence:\n  - held: {{}}\n  - query: {{ from: things }}\nheartbeat: [change]\n---\n\nKeep the things.\n")
ALDER = "things/alder-works"


def agents(root: Path, admit: bool = True, archive: bool = True) -> Path:
    (root / "agents" / "things").mkdir(parents=True, exist_ok=True)
    (root / "agents" / "things" / "curator.md").write_text(CURATOR.format(admit=str(admit).lower(),
                                                                         archive=str(archive).lower()))
    return root / "agents"


def curate(store: MemoryStore, root: Path, calls: list[tuple[str, dict[str, Any]]], admit: bool = True) -> list[str]:
    folder = agents(root, admit)
    done = run_curator(load_agent(folder / "things" / "curator.md", folder), store=store, root=root,
                       lookup=StoreLookup(store, FakeExtraction(), clock=lambda: NOW), functions={}, agent_tools={},
                       agent_run=ScriptedRun(lambda prompt: {}, calls), clock=lambda: NOW,
                       sources={"src": FakeConnector("src", [])})
    assert done.run is not None
    return [e.text for e in done.run.transcript if e.role == "tool"]


def things(store: MemoryStore, **keys: dict[str, list[str]]) -> None:
    for name, held in keys.items():
        store.create(Identity(f"things/{name}", "things", name.capitalize(), held, "active"))


def thing(id: str, name: str, at: str = "2026-11-20T09:00:00Z", **keys: list[str]) -> Record:
    return Record(id=id, source="src", revision="1", at=at, keys=keys, fields={"name": name}, body=f"{name} news.",
                  into="things")


def workspace(root: Path, *records: Record, clock: list[datetime] | None = None,
              archive: bool = True) -> tuple[Cerebro, PerAgent]:
    agents(root, archive=archive)
    (root / "settings.yaml").write_text("{}\n")
    run, now = PerAgent(), clock or [NOW]
    return Cerebro(root, store=MemoryStore(), extraction=FakeExtraction(), clock=lambda: now[0], agent_run=run,
                   connectors=[FakeConnector("src", list(records))], trusted=True), run


def act(ws: Cerebro, run: PerAgent, *calls: tuple[str, dict[str, Any]]) -> list[str]:
    """The things curator run once by hand with these calls, and its replies."""
    run.calls["things/curator"] = list(calls)
    ws.curate(next(a for a in ws.agents if a.id == "things/curator"))
    return run.replies["things/curator"][-len(calls):]


def on(ws: Cerebro, article: str) -> set[str]:
    """The records whose facts are tied to the article."""
    ids = set(ws.store.facts_of(article))
    return {f.record for f in ws.extraction.facts() if f.id in ids}  # type: ignore[union-attr]


def held(ws: Cerebro) -> list[str]:
    return [row["id"] for row in ws.store.state("held:src") or []]


# -- what a pass does with the records and facts a changed key binds -------------------------------------------------

def test_facts_kept_before_an_article_gained_a_key_tie_to_it_on_the_next_pass(tmp_path: Path) -> None:
    loose = Record(id="L1", source="src", revision="1", at="2026-11-20T09:00:00Z",
                   keys={"email": ["ops@alder.example"]}, body="Ops at Alder asked for a quote.")
    ws, run = workspace(tmp_path, thing("T1", "Alder Works", code=["t-alder"]), loose)
    ws.run_once(agents=False)
    run.calls["things/curator"] = [("admit", {"article": ALDER, "record": {"source": "src", "id": "T1"},
                                              "reason": "a maker"})]
    ws.run_once()
    act(ws, run, ("edit", {"article": ALDER, "frontmatter": {"identity": {"email": ["ops@alder.example"]}},
                           "reason": "its ops address"}))
    ws.run_once(agents=False)
    assert on(ws, ALDER) == {"T1", "L1"}


def test_a_told_fact_stays_on_its_article_when_the_articles_keys_change(tmp_path: Path,
                                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    mentions = FakeExtraction._mentions  # a real tell need not name its article, as the stand-in's subject does
    monkeypatch.setattr(FakeExtraction, "_mentions", lambda self, record, paragraph: (
        [] if record.source == "tell" else mentions(self, record, paragraph)))
    ws, run = workspace(tmp_path, thing("T1", "Alder Works", code=["t-alder"]))
    ws.run_once(agents=False)
    act(ws, run, ("admit", {"article": ALDER, "record": {"source": "src", "id": "T1"},
                            "reason": "a maker"}))
    ws.run_once(agents=False)
    ws.tell(Caller("you", "person"), "The plant moved to Leeds in October.", ALDER, "fact")
    act(ws, run, ("edit", {"article": ALDER, "frontmatter": {"identity": {"domain": ["alder.example"]}},
                           "reason": "its sales address"}))
    ws.run_once(agents=False)
    tied = set(ws.store.facts_of(ALDER))
    assert any("Leeds" in f.text for f in ws.extraction.facts() if f.id in tied)  # type: ignore[union-attr]


def test_a_key_change_brings_nothing_new_that_lifts_a_rejected_archive(tmp_path: Path) -> None:
    clock = [NOW]
    ws, run = workspace(tmp_path, thing("T1", "Alder Works", code=["t-alder"]), clock=clock, archive=False)
    ws.run_once(agents=False)
    act(ws, run, ("admit", {"article": ALDER, "record": {"source": "src", "id": "T1"},
                            "reason": "a maker"}))
    ws.run_once(agents=False)
    act(ws, run, ("archive", {"article": ALDER, "reason": "quiet for a year"}))
    clock[0] = NOW + timedelta(hours=1)
    ws.decide(Caller("you", "person"), reject=[p.id for p in proposals(ws.store, "waiting")])
    clock[0] = NOW + timedelta(hours=2)
    act(ws, run, ("edit", {"article": ALDER, "frontmatter": {"identity": {"domain": ["alder.example"]}},
                           "reason": "its sales address"}))
    ws.run_once(agents=False)
    [again] = act(ws, run, ("archive", {"article": ALDER, "reason": "quiet for a year"}))
    assert "rejected archive" in again, again


def test_a_recording_joins_its_meetings_article_by_a_link_of_its_own_id(tmp_path: Path) -> None:
    meeting = thing("E1", "Weekly sync", calendar_event_id=["evt-1#20261120"])
    recording = Record(id="G1", source="src", revision="1", at="2026-11-20T09:02:00Z",
                       keys={"gong_call_id": ["g-1"], "email": ["dana@alder.example"]}, carried=["email"],
                       fields={"name": "Weekly sync"}, body="Dana asked for the price list.", into="things")
    ws, run = workspace(tmp_path, meeting, recording)
    ws.run_once(agents=False)
    run.calls["things/curator"] = [("admit", {"article": "things/weekly-sync", "record": {"source": "src", "id": "E1"},
                                              "reason": "a weekly meeting"})]
    ws.run_once()
    assert "G1" in held(ws)
    [edited] = act(ws, run, ("edit", {"article": "things/weekly-sync", "reason": "the recording of this meeting",
                                     "frontmatter": {"identity": {"gong_call_id": ["g-1"]}}}))
    assert "key gong_call_id set" in edited, edited
    ws.run_once(agents=False)
    assert "G1" not in held(ws) and "G1" in on(ws, "things/weekly-sync")


# -- what is shown ----------------------------------------------------------------------------------------------

def test_read_and_query_and_evidence_show_an_articles_keys(tmp_path: Path) -> None:
    store = MemoryStore()
    things(store, alder={"code": ["t-alder"]})
    folder = agents(tmp_path)
    (folder / "things" / "alder.md").write_text("---\nevidence:\n  - query: { from: things }\n---\n\n# Output\n")
    lookup = StoreLookup(store, FakeExtraction(), clock=lambda: NOW)
    reader = Caller("things/curator", "agent")
    assert outside(lookup.read(reader, ["things/alder"]))["articles"][0]["keys"] == {"code": ["t-alder"]}
    assert outside(lookup.query(reader, "things", {}))["items"][0]["keys"] == {"code": ["t-alder"]}
    shown = {}
    for agent in ("curator", "alder"):
        evidence = gather(load_agent(folder / "things" / f"{agent}.md", folder), lookup, {}, root=tmp_path)
        shown[agent] = "t-alder" in "\n".join(line for entry in evidence for line in entry.lines)
    assert shown == {"curator": True, "alder": False}
