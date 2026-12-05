"""Earlier saves of a record and retired facts: the facts a revision gave and the next one no longer does read as the
facts layer's `replaced`, and those a later fact superseded, ended or corrected as that status, out of every read
unless a query of facts says `latest: false`, and an article cites them only as history."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from mcp import Client
from test_mcp import over_mcp
from test_tokens import no_network  # noqa: F401  autouse: sockets reach 127.0.0.1 alone

from cerebro import Caller, Cerebro, Record
from cerebro.article import Identity
from cerebro.facts import Fact
from cerebro.fakes import FakeConnector, FakeExtraction, MemoryStore, ScriptedRun
from cerebro.lookup import StoreLookup
from cerebro.store import SQLiteStore, Store

AGENT = Caller("knowledge/article", "agent")
YOU = Caller("you", "person")
DOC = "local/knowledge/discounts.md"
TOPIC = {"topic": ["Discounts"]}  # the key the document carries, and its article has
V1 = Record(id=DOC, source="local", revision="sha256:aaa1", at="2026-09-01",
            body="The discount limit without approval is 10%.\n\nA deal over the limit needs the sales lead.",
            fields={"subject": "Discounts"}, keys=TOPIC)
V2 = Record(id=DOC, source="local", revision="sha256:bbb2", at="2026-11-10",
            body="The discount limit without approval is 15%.\n\nA deal over the limit needs the sales lead.",
            fields={"subject": "Discounts"}, keys=TOPIC)
V3 = Record(id=DOC, source="local", revision="sha256:ccc3", at="2026-11-12",
            body="The discount limit without approval is 20%.\n\nA deal over the limit needs the sales lead.",
            fields={"subject": "Discounts"}, keys=TOPIC)
MAST = Record(id="local/things/mast.md", source="local", revision="1", at="2026-09-01", body="The mast is tall.",
              fields={"subject": "Mast", "phase": "draft"}, keys=TOPIC)
MAST_DONE = replace(MAST, revision="2", at="2026-11-10", fields={"subject": "Mast", "phase": "done"})  # supersedes
NOW = datetime(2026, 11, 18, 9, tzinfo=UTC)


@pytest.fixture(params=["memory", "sqlite"])
def store(request: pytest.FixtureRequest) -> Iterator[Store]:
    made = MemoryStore() if request.param == "memory" else SQLiteStore()
    yield made
    made.close()


def facts_layer(store: Store) -> FakeExtraction:
    return FakeExtraction()


def texts(facts: list[Fact]) -> list[str]:
    return [f.text for f in facts]


def test_a_query_of_facts_gives_the_latest_save_alone_by_default(store: Store) -> None:
    layer = facts_layer(store)
    layer.extract(V1)
    layer.extract(V2)
    result = StoreLookup(store, layer).query(AGENT, "facts", {"record": DOC})
    assert texts(result.items) == ["The discount limit without approval is 15%.",
                                   "A deal over the limit needs the sales lead."]
    assert all(f.status == "current" and not f.replaced_at for f in result.items) and result.count == 2


def test_latest_false_adds_the_earlier_saves_each_marked_with_when_it_was_replaced_and_no_warning(
        store: Store) -> None:
    layer = facts_layer(store)
    layer.extract(V1)
    layer.extract(V2)
    result = StoreLookup(store, layer).query(AGENT, "facts", {"record": DOC, "latest": False})
    assert result.warnings == [] and result.count == 3
    old = [f for f in result.items if f.status == "replaced"]
    assert [(f.text, f.replaced_at, f.at) for f in old] == [
        ("The discount limit without approval is 10%.", "2026-11-10", "2026-09-01")]
    assert texts(result.items)[0] == "The discount limit without approval is 15%."  # newest first by its own time
    assert StoreLookup(store, layer).query(AGENT, "facts", {"latest": "false", "replaced_at": "2026-11-10"}).count == 1


def test_every_read_but_one_that_asks_leaves_a_replaced_fact_out(store: Store) -> None:
    layer = facts_layer(store)
    store.create(Identity("knowledge/discounts", "knowledge", "Discounts", keys=TOPIC))
    first = layer.extract(V1).facts
    layer.extract(V2)
    lookup = StoreLookup(store, layer)
    old = first[0].id
    read = lookup.read(AGENT, ["knowledge/discounts"])
    assert old not in {f.id for f in read.facts} and old not in read.linked["knowledge/discounts"]
    assert old not in {f.id for f in lookup.read(AGENT, [DOC]).facts}  # a record reads at its latest save
    assert old not in {f.id for f in layer.facts()} and old not in {h.id for h in layer.search("discount limit 10%")}
    assert old not in {f.id for f in lookup.query(AGENT, "facts", {"about": "knowledge/discounts"}).items}
    assert lookup.query(AGENT, "facts", {}).count == 2
    linked = lookup.query(AGENT, "facts", {"about": "knowledge/discounts", "latest": False})
    assert old in [f.id for f in linked.items]  # a query that asks reads it
    by_id = lookup.read(AGENT, [old]).facts
    assert [(f.id, f.status) for f in by_id] == [(old, "replaced")]


def test_a_replaced_fact_a_person_retracts_stays_retracted_through_later_saves(store: Store) -> None:
    layer = facts_layer(store)
    old = layer.extract(V1).facts[0]
    layer.extract(V2)
    lookup = StoreLookup(store, layer)
    assert lookup.retract(YOU, old.id).withdrew == [old.id]
    layer.extract(V3)
    assert old.id not in {f.id for f in layer.facts(latest=False)}
    assert [f.status for f in layer.facts(ids=[old.id])] == ["retracted"]


def test_a_caller_reads_a_retired_fact_marked_with_its_status_and_the_facts_that_retired_it() -> None:
    from cerebro.mcp import render_query
    from cerebro.reply import outside

    layer = FakeExtraction()
    layer.extract_fields(MAST)
    [done] = layer.extract_fields(MAST_DONE).facts
    result = StoreLookup(MemoryStore(), layer).query(YOU, "facts", {"latest": False})
    assert [(f["status"], f.get("retired_by")) for f in outside(result)["items"]] == [
        ("current", None), ("superseded", [done.id])]
    assert f"The phase of Mast is draft. \"draft\" [superseded by {done.id}]" in render_query(result)


# -- through a pass, MCP and the JSON API ---------------------------------------------------------------------------

def workspace_with_a_note(root: Path, run: ScriptedRun | None = None) -> tuple[Cerebro, FakeConnector]:
    (root / "agents" / "knowledge").mkdir(parents=True, exist_ok=True)
    (root / "settings.yaml").write_text("schedule: { articles: 0 }\n")  # a changed article is rewritten at once
    (root / "agents" / "knowledge" / "discounts.md").write_text(
        "---\nevidence:\n  - facts: { about: this }\n  - facts: { about: this, latest: false }\n"
        "heartbeat: [change]\n---\n\n# Output\n\n## Current\n\n## Versions\n")
    notes = FakeConnector("local", [V1])
    store = MemoryStore()
    store.create(Identity("knowledge/discounts", "knowledge", "Discounts", keys=TOPIC))
    workspace = Cerebro(root, store=store, extraction=FakeExtraction(), connectors=[notes], clock=lambda: NOW,
                    agent_run=run or ScriptedRun(lambda prompt: {}, clock=lambda: NOW))
    return workspace, notes


def test_a_record_removed_at_its_source_leaves_none_of_its_facts_standing(tmp_path: Path) -> None:
    workspace, notes = workspace_with_a_note(tmp_path)
    workspace.run_once()
    notes.add(V2)
    workspace.run_once()
    assert [f.status for f in workspace.extraction.facts(record=DOC, latest=False)].count("replaced") == 1
    notes.remove(DOC)
    result = workspace.run_once()
    assert result.retracted == 2 and workspace.extraction.facts(record=DOC) == []
    assert {f.status for f in workspace.extraction.facts(record=DOC, latest=False)} == {"replaced"}


def test_a_persons_correction_stands_through_a_new_save(tmp_path: Path) -> None:
    from cerebro.article import Property

    workspace, notes = workspace_with_a_note(tmp_path)
    workspace.run_once()
    workspace.store.set_field("knowledge/discounts", "discount_without_approval", Property("12%", YOU, "2026-11-11T09:00:00Z"))
    notes.add(V2)
    workspace.run_once()
    held = workspace.store.article("knowledge/discounts").properties["discount_without_approval"]
    assert held.value == "12%" and held.by == YOU


def write_both(prompt: str) -> dict[str, str]:
    """An article that states the old limit as current on the earlier save alone, and as history beside the new."""
    evidence = prompt.split("<evidence>")[-1]
    old = re.search(r"\[\^([^\]\s]+)\] The discount limit without approval is 10%.*an earlier save", evidence)
    new = re.search(r"\[\^([^\]\s]+)\] The discount limit without approval is 15%", evidence)
    if not (old and new):
        return {"Current": f"The discount limit without approval is 10%. [^{re.findall(r'f[a-z]+_[0-9a-z]+', evidence)[0]}]"}
    return {"Current": f"- The discount limit without approval is 10%. [^{old.group(1)}]\n"
                       f"- The discount limit without approval is 15%. [^{new.group(1)}]",
            "Versions": "| Version | Status |\n| --- | --- |\n"
                        f"| 2026-11-10 | current [^{new.group(1)}] |\n"
                        f"| 2026-09-01 | superseded [^{old.group(1)}] [^{new.group(1)}] |\n"
                        f"| 2026-09-01 | current [^{old.group(1)}] |"}


def test_a_line_with_latest_false_reads_earlier_saves_and_retired_facts_each_marked_and_a_line_without_reads_neither(
        tmp_path: Path) -> None:
    seen: list[str] = []
    workspace, notes = workspace_with_a_note(tmp_path, ScriptedRun(lambda p: seen.append(p) or write_both(p),
                                                            clock=lambda: NOW))
    notes.add(MAST)
    workspace.run_once()
    notes.add(V2)
    notes.add(MAST_DONE)
    workspace.run_once()
    plain, every = seen[-1].split("Facts, about this, every revision of each record and every retired fact")
    assert "The phase of Mast is done." in plain and "draft" not in plain and "10%" not in plain
    assert "an earlier save, stated on Sep 1, 2026, replaced on Nov 10, 2026 by a later save of " + DOC in every
    assert re.search(r"The phase of Mast is draft\..*\[superseded by \[\^f[a-z]*_[0-9a-z]+\] The phase of Mast is "
                     r"done\.", every)


def test_latest_false_reaches_an_outside_agent_over_mcp_and_the_json_api_alike(tmp_path: Path) -> None:
    from test_api import call
    from test_tokens import serving

    workspace, notes = workspace_with_a_note(tmp_path)
    workspace.run_once()
    notes.add(V2)
    workspace.run_once()

    async def calls(client: Client) -> list[Any]:
        return [await client.call_tool("query", {"from": "facts", "record": DOC, "latest": False}),
                await client.call_tool("query", {"from": "facts", "record": DOC})]

    every, latest = over_mcp(workspace, calls)
    assert every.structured_content["count"] == 3 and latest.structured_content["count"] == 2
    old = [f for f in every.structured_content["items"] if f.get("status") == "replaced"]
    assert [f["replaced_at"] for f in old] == ["2026-11-10"] and "revision" not in old[0]
    assert "[an earlier save, stated on Sep 1, 2026, replaced on Nov 10, 2026" in every.content[0].text
    assert "earlier save" not in latest.content[0].text and "warnings" not in every.structured_content
    token = workspace.make_token("desk-agent").token
    with serving(workspace) as client:
        answered = call(client, "query", {"from": "facts", "record": DOC, "latest": False}, token).json()
        refused = call(client, "query", {"from": "facts", "record": DOC, "latest": False}, None)
    old = [f for f in answered["items"] if f.get("status") == "replaced"]
    assert answered["count"] == 3 and [f["replaced_at"] for f in old] == ["2026-11-10"]
    assert refused.status_code == 401


