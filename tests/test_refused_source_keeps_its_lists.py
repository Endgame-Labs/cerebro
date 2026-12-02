"""A source whose file is refused keeps the records whose read failed and those left unread, and after the person
mends the file the record that failed is tried again. Each pass loads the workspace anew from its files, as a pass
does."""

from __future__ import annotations

from pathlib import Path

from conftest import desk

from cerebro import Cerebro
from cerebro.facts import ExtractionFailed
from cerebro.fakes import FakeExtraction, MemoryStore
from cerebro.runner import PassResult, _extract_all, _forget_gone, _list

READER = "---\nevidence:\n  - facts: { about: this }\n---\n\n# Output\n\n## Summary\n"  # the notes of its desk
SOURCE = ('kind: files\ningest: none\nselect:\n  - glob: "notes/*.md"\n    extract: facts\n'
          '  - glob: "held/*.md"\n    extract: facts\n')


class Failing(FakeExtraction):
    def extract(self, record):  # type: ignore[no-untyped-def]
        if "FAILME" in (record.body or ""):
            raise ExtractionFailed(f"stand-in: FAILME in {record.id}")
        return super().extract(record)


def one_pass(root: Path, store: MemoryStore, extraction: FakeExtraction) -> tuple[Cerebro, PassResult]:
    workspace = Cerebro(root, store=store, extraction=extraction, trusted=True)
    result = PassResult(refused=list(workspace.refused))
    _forget_gone(workspace)
    _extract_all(workspace, _list(workspace, result), result, compiles=False)
    return workspace, result


def test_a_refused_source_keeps_what_failed_and_what_is_unread_until_its_file_loads_again(tmp_path: Path) -> None:
    (tmp_path / "settings.yaml").write_text("{}\n")
    (tmp_path / "agents" / "desks").mkdir(parents=True)
    (tmp_path / "agents" / "desks" / "all.md").write_text(READER)
    (tmp_path / "sources").mkdir()
    (tmp_path / "sources/notes.yaml").write_text(SOURCE)
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes/n1.md").write_text("Date: 2026-11-01\nDesk: all\n\nThing one went well.\n")
    (tmp_path / "notes/n2.md").write_text("Date: 2026-11-02\nDesk: all\n\nFAILME this one waits.\n")
    (tmp_path / "held").mkdir()
    (tmp_path / "held/h1.md").write_text("Date: 2026-11-03\n\nA thing no article holds yet.\n")
    store, extraction = desk(), Failing()  # an article that reads the notes, and none the held one
    one_pass(tmp_path, store, extraction)
    failed, unread = store.state("failed:notes"), [record.id for record in store.unread("notes")]
    assert failed == ["notes/n2.md"] and unread == ["held/h1.md", "notes/n2.md"]
    (tmp_path / "sources/notes.yaml").write_text(SOURCE + "scope: private\n")
    _, refused = one_pass(tmp_path, store, extraction)
    assert any(line.startswith("sources/notes.yaml line 8: scope is not a key") for line in refused.refused)
    assert store.state("failed:notes") == failed and [record.id for record in store.unread("notes")] == unread
    (tmp_path / "sources/notes.yaml").write_text(SOURCE)
    (tmp_path / "notes/n2.md").write_text("Date: 2026-11-02\nDesk: all\n\nThis one waited and reads now.\n")
    one_pass(tmp_path, store, FakeExtraction())
    assert store.state("failed:notes") == [] and [record.id for record in store.unread("notes")] == ["held/h1.md"]
    (tmp_path / "sources/notes.yaml").unlink()
    one_pass(tmp_path, store, FakeExtraction())
    assert list(store.unread("notes")) == []
