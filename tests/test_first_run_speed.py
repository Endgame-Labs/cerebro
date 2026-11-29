"""When the first run's work happens, not what it gives: each test here holds that the same result comes with less
work."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cerebro.fakes import FakeConnector, FakeExtraction, ScriptedRun

NOW = datetime(2026, 11, 17, 9, tzinfo=UTC)


def test_the_list_reads_each_sources_held_records_once_however_many_rows_it_left_out(tmp_path: Path) -> None:
    from cerebro.app import Cerebro
    from cerebro.connector import Record
    from cerebro.first_run import LocalApproval, discover

    records = [Record(id=f"r{k}", source="crm", revision="1", at="2026-11-10T09:00:00Z",
                      keys={"domain": [f"t{k}.example"], "name": [f"Thing {k}"]}, fields={"name": f"Thing {k}"},
                      body=f"Thing {k} asked for a plan.") for k in range(40)]
    calls = [("admit", {"record": {"source": "crm", "id": "r0"}, "reason": "two calls with it", "group": "named"})]
    calls += [("leave_out", {"record": {"source": "crm", "id": f"r{k}"}, "reason": "a vendor"}) for k in range(1, 31)]
    root = tmp_path / "ws"
    (root / "agents" / "things").mkdir(parents=True)
    (root / "agents" / "things" / "curator.md").write_text(
        "---\nauthority: { admit: true, archive: true, merge: true, split: true }\nevidence:\n  - query: { from: facts }\nheartbeat: [daily]\nbudget: { tool_calls: 1000 }\n---\n\n"
        "Keep the things.\n")
    (root / "settings.yaml").write_text("{}\n")
    with Cerebro(root, agent_run=ScriptedRun(lambda p: {}, calls), extraction=FakeExtraction(),
                 connectors=[FakeConnector("crm", records)], trusted=True) as workspace:
        before = discover(workspace)
        assert before is not None
        reads: list[str] = []
        state = workspace.store.state

        def reading(key: str) -> Any:
            reads.append(key)
            return state(key)

        workspace.store.state = reading  # type: ignore[method-assign]
        pile = LocalApproval(workspace).pile()
    left = [(row.name, row.reason, row.keys) for row in pile.rows() if row.left_out]
    assert left == [(row.name, row.reason, row.keys) for row in before.rows() if row.left_out]
    assert ("Thing 1", "a vendor", {"domain": ["t1.example"], "name": ["Thing 1"]}) in left
    assert len([r for r in left if r[1] == "a vendor"]) == 30
    assert reads.count("held:crm") < 10, reads.count("held:crm")

