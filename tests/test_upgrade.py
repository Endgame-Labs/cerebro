"""`cerebro upgrade`: a workspace an older Cerebro made is backed up, moved forward and undone, and never while
another process holds it."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

import cerebro
from cerebro import scaffold, upgrade
from cerebro.agent import retired_dropped
from cerebro.app import Cerebro
from cerebro.cli import main
from cerebro.connector import Record
from cerebro.fakes import FakeExtraction, FakeSecrets
from cerebro.private import tighten
from cerebro.project import load
from cerebro.runner import _holder
from cerebro.store import DEFAULT_PATH, SCHEMA_VERSION, SchemaError, SQLiteStore, release
from cerebro.trust import trust
from cerebro.upgrade import UpgradeError


def _older(root: Path) -> None:
    """Give the workspace's store the layout of the release before, which recorded no version."""
    with sqlite3.connect(root / DEFAULT_PATH) as db:
        db.execute("drop table cerebro_version")
        db.execute(f"pragma user_version = {SCHEMA_VERSION - 1}")


def _dump(root: Path) -> list[str]:
    with sqlite3.connect(root / DEFAULT_PATH) as db:
        return list(db.iterdump())


def _opens(root: Path) -> None:
    Cerebro(root, extraction=FakeExtraction(), secrets=FakeSecrets()).close()


def test_an_upgrade_refuses_while_another_process_holds_the_workspace_or_its_data_is_newer(tmp_path: Path) -> None:
    root = scaffold.init(tmp_path / "ws", environ={}).root
    _older(root)
    before = _dump(root)
    _holder(SimpleNamespace(root=root))  # as serve holds it from its start
    with pytest.raises(UpgradeError, match="a cerebro process, such as serve, is running on this workspace"):
        upgrade.upgrade(root)
    assert _dump(root) == before
    other = scaffold.init(tmp_path / "other", environ={}).root
    with SQLiteStore(other / DEFAULT_PATH) as store:
        store.record_version("99.0.0")
    with pytest.raises(UpgradeError, match="holds the data of Cerebro 99.0.0, newer than this one"):
        upgrade.upgrade(other)


def test_a_data_step_runs_on_a_store_that_recorded_an_earlier_release_or_none(tmp_path: Path,
                                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[str] = []
    monkeypatch.setattr(upgrade, "DATA_STEPS", [("0.1.10", "move a thing", lambda store: ran.append("moved"))])
    root = scaffold.init(tmp_path / "ws", environ={}).root
    with SQLiteStore(root / DEFAULT_PATH) as store:
        store.record_version("0.1.10")
    monkeypatch.setattr(upgrade, "_ours", lambda: "0.1.11")
    assert "data      move a thing" not in upgrade.upgrade(root) and ran == []
    _older(root)
    assert "data      move a thing" in upgrade.upgrade(root) and ran == ["moved"]


def test_the_upgrade_command_upgrades_and_refuses_dry_run_with_undo(tmp_path: Path) -> None:
    root = scaffold.init(tmp_path / "ws", environ={}).root
    _older(root)
    done = CliRunner().invoke(main, ["upgrade", "--workspace", str(root)], prog_name="cerebro")
    assert done.exit_code == 0 and f"upgraded  to {cerebro.__version__}\n" in done.output
    refused = CliRunner().invoke(main, ["upgrade", "--dry-run", "--undo", "--workspace", str(root)],
                                 prog_name="cerebro")
    assert refused.exit_code == 1 and "--dry-run and --undo do not go together" in refused.output


AGENT = """---
# how this one reads
rendered:   # code wrote these
  contents: { show: [count] }
evidence:
  - facts: { about: this, latest: false }   # the article's own
  - facts: { latest: false, about: this }   # said twice
  - facts: { matching: "latest: x", latest: true }
  - facts:
      source: [local]
      latest: true
heartbeat: [change]
---

# Instructions

Write it.
"""
RETIRED = """---
# how this one reads
evidence:
  - facts: { about: this }   # the article's own
  # said twice
  - facts: { matching: "latest: x" }
  - facts:
      source: [local]
heartbeat: [change]
---

# Instructions

Write it.
"""


def test_an_upgrade_deletes_the_keys_this_cerebro_no_longer_reads_and_keeps_every_other_line(tmp_path: Path) -> None:
    root = scaffold.init(tmp_path / "ws", environ={}).root
    (root / "agents" / "things").mkdir()
    (root / "agents" / "things" / "writer.md").write_text(AGENT)
    settings = (root / "settings.yaml").read_text()
    (root / "settings.yaml").write_text(settings + "# the old index\ncollections:\n  things: { description: x }\n# kept\n")
    assert len(load(root).notices) == 6
    lines = upgrade.upgrade(root)
    assert "keys      settings.yaml: deleted collections:, which this Cerebro no longer reads" in lines
    assert "keys      agents/things/writer.md: deleted rendered:, latest:, which this Cerebro no longer reads" in lines
    assert (root / "agents" / "things" / "writer.md").read_text() == RETIRED
    assert (root / "settings.yaml").read_text() == settings + "# the old index\n# kept\n"
    assert load(root).notices == []  # and the workspace is still trusted: trust's providers: is never touched
    (root / "agents" / "things" / "writer.md").write_text(RETIRED + "Mine.\n")
    with pytest.raises(UpgradeError, match="agents/things/writer.md changed since the upgrade, so nothing was undone"):
        upgrade.undo(root)
    (root / "agents" / "things" / "writer.md").write_text(RETIRED)
    upgrade.undo(root)
    assert (root / "agents" / "things" / "writer.md").read_text() == AGENT and len(load(root).notices) == 6



FIXTURES = Path(__file__).parent / "data" / "upgrade"  # made by checks/make_upgrade_fixture.py
DUMPS = {"cerebro.sql": DEFAULT_PATH, "factoid-store.sql": ".cerebro/factoid/store.db",
         "factoid-index.sql": ".cerebro/factoid/index.db"}
EDITED = "agents/calls/curator.md"


def _made_by(made: str, root: Path) -> None:
    """The workspace `made` made: its template files from the history, the rest of its files, and its stores."""
    history = json.loads((scaffold.TEMPLATES / "history.json").read_text())
    for files in history["releases"][made].values():
        for path, sha in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(history["texts"][sha])
    shutil.copytree(FIXTURES / made / "files", root, dirs_exist_ok=True)
    for name, path in DUMPS.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(root / path) as db:
            db.executescript((FIXTURES / made / "dump" / name).read_text())
    trust(root)


def _held(root: Path) -> tuple[dict[str, bytes], dict[str, list[str]]]:
    files = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
             if p.is_file() and ".cerebro" not in p.parts}
    dumps = {}
    for path in DUMPS.values():
        with sqlite3.connect(root / path) as db:
            dumps[path] = list(db.iterdump())
    return files, dumps


def _counts(root: Path) -> tuple[object, ...]:
    with sqlite3.connect(root / DEFAULT_PATH) as db, sqlite3.connect(root / DUMPS["factoid-store.sql"]) as facts:
        return (db.execute("select id, source, seq, body from records order by id").fetchall(),
                db.execute("select count(*) from records where source = 'tell'").fetchone(),
                db.execute("select body from logs where log = 'proposals' order by seq").fetchall(),
                facts.execute("select count(*) from facts").fetchone())


@pytest.mark.parametrize("made", [min(os.listdir(FIXTURES), key=release), max(os.listdir(FIXTURES), key=release)])
def test_a_workspace_an_older_release_made_upgrades_and_undoes_byte_for_byte(made: str, tmp_path: Path) -> None:
    root = tmp_path / "ws"
    _made_by(made, root)
    before, counts = _held(root), _counts(root)
    edited = (root / EDITED).read_bytes()
    with pytest.raises(SchemaError, match="run cerebro upgrade"):
        _opens(root)
    said = upgrade.upgrade(root, dry_run=True)
    assert _held(root) == before and not (root / upgrade.BACKUPS).exists()
    lines = upgrade.upgrade(root)
    assert lines[1:-2] == said[1:-1] and lines[1].startswith("from      the store records no release, so each file you changed")
    _opens(root)
    assert _counts(root) == counts and load(root).notices == [] and tighten([root / ".cerebro"], root) == []
    template = {path: text.read_text() for path, text in scaffold._bundled_files("gtm").items()}
    assert {path for path, text in template.items() if (root / path).read_text() != text} == {EDITED}
    assert (root / EDITED).read_text() == retired_dropped(edited.decode())[0]
    copies = root / upgrade.UPGRADE / cerebro.__version__
    changed = any(line.startswith(f"edited    {EDITED}: you changed it") for line in lines)
    assert changed == (made != max(os.listdir(FIXTURES), key=release))  # the newest left it as this release has it
    assert not changed or (copies / "new" / EDITED).read_text() == template[EDITED]
    current = f"current   this workspace holds Cerebro {cerebro.__version__}'s data already: nothing to upgrade"
    assert upgrade.upgrade(root) == [current]
    shutil.rmtree(copies, ignore_errors=True)  # as a person does once their coding agent merged
    upgrade.undo(root)
    assert _held(root) == before
    with pytest.raises(UpgradeError, match="there is no upgrade to undo"):
        upgrade.undo(root)


def test_a_store_older_than_the_oldest_release_an_upgrade_reaches_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    _made_by(min(os.listdir(FIXTURES), key=release), root)
    with sqlite3.connect(root / DEFAULT_PATH) as db:
        db.execute("pragma user_version = 1")  # the layout of 0.1.4 and before
    with pytest.raises(SchemaError, match="made by a different version of Cerebro, which this one cannot read"):
        upgrade.upgrade(root)


def test_undo_refuses_once_something_came_into_the_store_since_the_upgrade(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    _made_by(max(os.listdir(FIXTURES), key=release), root)
    upgrade.upgrade(root)
    with SQLiteStore(root / DEFAULT_PATH) as store:
        store.keep(Record(id="r_later", source="tell", revision="1", body="Lyra joined the Zeta trial."))
        store.append("proposals", {"id": "p_later"})
    with pytest.raises(UpgradeError, match="the store holds what came in since the upgrade.*nothing was undone"):
        upgrade.undo(root)
    with SQLiteStore(root / DEFAULT_PATH) as store:
        assert store.record("r_later") is not None and store.latest("proposals", where={"id": "p_later"})


def test_an_upgrade_a_kill_stopped_is_finished_or_undone_from_its_first_backup(tmp_path: Path,
                                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "ws"
    _made_by(min(os.listdir(FIXTURES), key=release), root)
    before = _held(root)
    real, written = upgrade._rewrite, []

    def killed(path: Path, text: str) -> None:
        if len(written) == 2:
            raise KeyboardInterrupt  # as a kill part way through the files
        written.append(path)
        real(path, text)

    monkeypatch.setattr(upgrade, "_rewrite", killed)
    with pytest.raises(KeyboardInterrupt):
        upgrade.upgrade(root)
    monkeypatch.setattr(upgrade, "_rewrite", real)
    upgrade.undo(root)
    assert _held(root) == before
    with pytest.raises(KeyboardInterrupt):
        monkeypatch.setattr(upgrade, "_rewrite", killed)
        written.clear()
        upgrade.upgrade(root)
    monkeypatch.setattr(upgrade, "_rewrite", real)
    assert upgrade.upgrade(root, dry_run=True)[0].startswith("stopped   the upgrade backed up in .cerebro/backups/")
    upgrade.upgrade(root)
    assert len(list((root / upgrade.BACKUPS).iterdir())) == 1 and load(root).notices == []
    upgrade.undo(root)
    assert _held(root) == before


def test_an_untouched_file_saved_with_other_line_endings_is_replaced_and_each_edited_one_the_release_changed_is_listed(
        tmp_path: Path) -> None:
    root = tmp_path / "ws"
    _made_by(max(os.listdir(FIXTURES), key=release), root)
    history = json.loads((scaffold.TEMPLATES / "history.json").read_text())
    for files in history["releases"]["0.1.9"].values():  # a workspace 0.1.9 made, whose store records no release
        for path, sha in files.items():
            (root / path).write_text(history["texts"][sha])
    guide = root / "AGENTS.md"
    guide.write_bytes(guide.read_bytes().replace(b"\n", b"\r\n") + b"\r\n\r\n")
    changed = ("agents/calls/curator.md", "agents/digests/index.md", "agents/knowledge/article.md")  # by 0.1.10
    for path in changed:
        (root / path).write_text((root / path).read_text() + "Mine.\n")
    lines = upgrade.upgrade(root, dry_run=True)
    assert [path for path in changed if any(line.startswith(f"edited    {path}: ") for line in lines)] == list(changed)
    assert "template  AGENTS.md: replaced with this release's, since you had not changed it" in lines
