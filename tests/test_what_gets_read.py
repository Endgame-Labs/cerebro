"""What a pass reads: each source's `ingest:` floor, and what each agent line reaches, by its source, its window or
each source's `default_window:`, and what its `about:` names. Neutral names only, on a files source and a stand-in.
Fakes only."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from cerebro import Cerebro, Record
from cerebro.article import Identity
from cerebro.fakes import FakeConnector, FakeExtraction, MemoryStore, ScriptedRun
from cerebro.held import pass_first_run

NOW = datetime(2026, 11, 30, 9, tzinfo=UTC)
WRITER = "---\nevidence:\n  - {line}\n---\n\n# Output\n\n## Summary\n"


def note(days: int | None, head: str = "") -> str:
    """A note dated `days` before now, or undated for None, with its header lines."""
    dated = "" if days is None else f"Date: {(NOW - timedelta(days=days)).date().isoformat()}\n"
    return f"{dated}{head}\nA thing happened.\n"


def files(folder: str, keys: str = "") -> str:
    return f"kind: files\n{keys}select:\n  - glob: \"{folder}/*.md\"\n    extract: facts\n"


def laid(root: Path, sources: dict[str, str], notes: dict[str, str], agents: dict[str, str] | None = None) -> Path:
    (root / "sources").mkdir(parents=True)
    (root / "settings.yaml").write_text("timezone: UTC\n")
    for name, text in sources.items():
        (root / "sources" / f"{name}.yaml").write_text(text)
    for rel, text in {**notes, **{f"agents/{id}.md": text for id, text in (agents or {}).items()}}.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    return root


def opened(root: Path, extraction: FakeExtraction, run: ScriptedRun | None = None) -> Cerebro:
    return Cerebro(root, extraction=extraction, clock=lambda: NOW, agent_run=run or ScriptedRun(lambda prompt: {}))


def read(extraction: FakeExtraction) -> set[str]:
    return {fact.record for fact in extraction.facts()}


def unread(workspace: Cerebro, source: str) -> list[str]:
    return sorted(record.id for record in workspace.store.unread(source))


def test_a_source_reads_what_its_floor_holds_with_no_agent_and_no_article(tmp_path: Path) -> None:
    root = laid(tmp_path, {"notes": files("notes", "ingest: last_30_days\n")},
                {"notes/new.md": note(10), "notes/old.md": note(60)})
    extraction = FakeExtraction()
    with opened(root, extraction) as workspace:
        workspace.run_once()
        assert read(extraction) == {"notes/new.md"} and unread(workspace, "notes") == ["notes/old.md"]


def test_under_ingest_none_a_note_waits_unread_until_a_writer_line_about_its_article_reaches_it(tmp_path: Path) -> None:
    root = laid(tmp_path, {"notes": files("notes", "ingest: none\n")}, {"notes/beta.md": note(10, "Topic: beta")},
                {"things/article": WRITER.format(line="facts: { about: this }")})
    extraction = FakeExtraction()
    with opened(root, extraction) as workspace:
        workspace.run_once(agents=False)
        assert read(extraction) == set() and unread(workspace, "notes") == ["notes/beta.md"]
        workspace.store.create(Identity("things/beta", "things", "Beta", {"topic": ["beta"]}))
        workspace.run_once(agents=False)
        assert read(extraction) == {"notes/beta.md"} and unread(workspace, "notes") == []


@pytest.mark.parametrize(("agent", "line", "reads"), [
    ("things/curator", "facts: { source: notes, window: last_14_days }", {"notes/vega.md", "notes/atlas.md"}),
    ("things/article", "facts: { about: { project: Atlas }, window: last_14_days }", {"notes/atlas.md"}),
    ("things/article", "facts: { source: notes, window: All }",  # any case, as a window is read
     {"notes/vega.md", "notes/atlas.md", "notes/month.md", "notes/old.md"}),
])
def test_each_line_reaches_the_records_of_its_source_inside_its_window_that_its_about_names(
        tmp_path: Path, agent: str, line: str, reads: set[str]) -> None:
    root = laid(tmp_path, {"notes": files("notes", "ingest: none\ndefault_window: last_30_days\n"),
                           "other": files("other", "ingest: none\n")},
                {"notes/vega.md": note(5, "Project: Vega"), "notes/atlas.md": note(3, "Project: Atlas"),
                 "notes/month.md": note(20), "notes/old.md": note(400), "other/near.md": note(5)},
                {agent: WRITER.format(line=line) if agent.endswith("article") else f"---\nevidence:\n  - {line}\n---\n"
                                                                                   "Keep things.\n"})
    extraction = FakeExtraction()
    with opened(root, extraction) as workspace:
        pass_first_run(workspace.store, "2026-11-01T09:00:00Z")  # past its first run: no preview, the line decides
        workspace.run_once(agents=False)
    assert read(extraction) == reads


def test_an_articles_keys_reach_records_only_through_a_line_that_names_them(tmp_path: Path) -> None:
    root = laid(tmp_path, {"notes": files("notes", "ingest: none\n")},
                {"notes/alpha.md": note(200, "Topic: alpha"), "notes/beta.md": note(10, "Topic: beta")},
                {"a/article": WRITER.format(line="facts: { about: this, window: last_365_days }")})
    extraction = FakeExtraction()
    with opened(root, extraction) as workspace:
        workspace.store.create(Identity("a/alpha", "a", "Alpha", {"topic": ["alpha"]}))
        workspace.store.create(Identity("b/beta", "b", "Beta", {"topic": ["beta"]}))  # no line reaches its records
        workspace.run_once(agents=False)
        assert read(extraction) == {"notes/alpha.md"} and unread(workspace, "notes") == ["notes/beta.md"]


class Deep(FakeConnector):
    """A stand-in that lists from no cursor only what its depth reaches, as a source's own listing does."""

    def __init__(self, records: list[Record], now: Any) -> None:
        super().__init__("notes", records, ingest=("none",))
        self.now, self.got = now, []

    def list(self, since: str | None = None) -> Any:
        listing = super().list(since)
        if since is None and (start := self.depth.reach(self.now())[0]) is not None:
            listing.records = [r for r in listing.records if r.at >= start.date().isoformat()]
        return listing

    def get(self, id: str) -> Record:
        self.got.append(id)
        return super().get(id)


def test_under_serve_a_line_that_reaches_further_back_lists_its_source_again_and_reads_only_what_is_new(
        tmp_path: Path) -> None:
    from cerebro.runner import run_forever

    clock = [NOW]
    notes = Deep([Record(id=f"n{days}", source="notes", revision="1", at=(NOW - timedelta(days=days)).date().isoformat(),
                         body=f"Note {days}.", keys={"topic": ["alpha"]}) for days in (10, 200, 500)], lambda: clock[0])
    (tmp_path / "agents" / "things").mkdir(parents=True)
    (tmp_path / "settings.yaml").write_text("{}\n")
    writer = tmp_path / "agents" / "things" / "article.md"
    writer.write_text(WRITER.format(line="facts: { about: this, window: last_30_days }"))
    extraction, passes = FakeExtraction(), []

    def sleep(seconds: float) -> None:  # the file is edited while serve waits, and the source is due again
        writer.write_text(WRITER.format(line="facts: { about: this, window: last_365_days }"))
        clock[0] += timedelta(minutes=20)

    with Cerebro(tmp_path, store=MemoryStore(), extraction=extraction, clock=lambda: clock[0], connectors=[notes],
                 agent_run=ScriptedRun(lambda prompt: {})) as workspace:
        workspace.store.create(Identity("things/alpha", "things", "Alpha", {"topic": ["alpha"]}))
        run_forever(workspace, interval=60, stop=lambda: len(passes) == 2, sleep=sleep, on_pass=passes.append)
    assert [result.read for result in passes] == [1, 1] and notes.got == ["n10", "n200"]  # n10 is not got again
    assert read(extraction) == {"n10", "n200"}


def test_an_undated_note_is_inside_every_range(tmp_path: Path) -> None:
    root = laid(tmp_path, {"notes": files("notes", "ingest: last_30_days\n")}, {"notes/undated.md": note(None)})
    extraction = FakeExtraction()
    with opened(root, extraction) as workspace:
        workspace.run_once(agents=False)
    assert read(extraction) == {"notes/undated.md"}


def test_a_record_listed_behind_many_waits_until_a_line_reaches_it_and_its_row_and_retry_go_once_past_the_depth(
        tmp_path: Path) -> None:
    (tmp_path / "agents" / "things").mkdir(parents=True)
    (tmp_path / "settings.yaml").write_text("{}\n")
    (tmp_path / "agents" / "things" / "article.md").write_text(WRITER.format(line="facts: { about: this }"))
    clock = [NOW]
    many = [Record(id=f"r{n:04d}", source="notes", revision="1", at="2026-11-20", body="A note.") for n in range(2500)]
    keyed = Record(id="r9999", source="notes", revision="1", at="2026-09-01", body="The one.", keys={"topic": ["one"]})
    broken = Record(id="r9998", source="notes", revision="1", at="2026-11-20", body=None, keys={"topic": ["one"]})
    extraction = FakeExtraction()
    workspace = Cerebro(tmp_path, store=MemoryStore(), extraction=extraction, clock=lambda: clock[0],
                        connectors=[FakeConnector("notes", [*many, keyed, broken], ingest=("none",))])
    with workspace:
        workspace.run_once(agents=False)
        assert len(list(workspace.store.unread("notes"))) == 2502 and read(extraction) == set()
        workspace.store.create(Identity("things/one", "things", "One", {"topic": ["one"]}))
        workspace.run_once(agents=False)
        assert read(extraction) == {"r9999"} and len(list(workspace.store.unread("notes"))) == 2501
        assert workspace.store.state("failed:notes") == ["r9998"]  # its read failed: it has no text
        clock[0] = NOW + timedelta(days=90)  # each row is now older than the 90 days the source lists
        workspace.run_once(agents=False)
        assert list(workspace.store.unread("notes")) == [] and workspace.store.state("failed:notes") == []


def test_status_says_what_each_source_reads_and_its_json_gives_the_dates(tmp_path: Path,
                                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    import json

    from click.testing import CliRunner

    from cerebro import cli

    root = laid(tmp_path, {"calls": files("calls", "ingest: last_90_days\ndefault_window: last_90_days\n"),
                           "chat": files("chat", "ingest: none\ndefault_window: last_90_days\n"),
                           "mail": files("mail", "ingest: last_90_days\ndefault_window: last_30_days\n"),
                           "notes": files("notes")}, {},
                {"things/article": WRITER.format(line="facts: { source: calls, window: last_365_days }")})
    monkeypatch.setattr(cli, "open_workspace", lambda folder: opened(root, FakeExtraction()))
    shown = CliRunner().invoke(cli.main, ["status", "--workspace", str(root)]).output
    assert [line for line in shown.splitlines() if line.startswith("reads ")] == [
        "reads      calls: everything since 2026-09-01, and what agent evidence reaches since 2025-11-30",
        "reads      chat: what agent evidence reaches since 2026-09-01", "reads      mail: everything since 2026-09-01",
        "reads      notes: everything"], shown
    data = json.loads(CliRunner().invoke(cli.main, ["status", "--json", "--workspace", str(root)]).output)
    assert data["reads"]["calls"] == {"floor": "2026-09-01", "evidence": "2025-11-30"}
