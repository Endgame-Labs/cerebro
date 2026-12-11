"""`cerebro upgrade`: a workspace an older Cerebro made is backed up, moved forward and reverted, offered the
release's newer agent definitions with none of its files changed, and never while another process holds it."""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from click.testing import CliRunner

import cerebro
from cerebro import evals, scaffold, upgrade
from cerebro import store as store_module
from cerebro.app import Cerebro
from cerebro.cli import main
from cerebro.connector import Record
from cerebro.facts import Extracted
from cerebro.fakes import FakeDecider, FakeExtraction, FakeSecrets
from cerebro.private import UPGRADE_LOCK, tighten
from cerebro.project import load
from cerebro.runner import held_open, let_go, run_forever
from cerebro.secrets import open_secrets
from cerebro.store import DEFAULT_PATH, RELEASE, SchemaError, SQLiteStore, release
from cerebro.tokens import Tokens
from cerebro.trust import trust
from cerebro.upgrade import UpgradeError


def _opens(root: Path) -> Cerebro:
    return Cerebro(root, extraction=FakeExtraction(), secrets=FakeSecrets())


def test_an_upgrade_refuses_while_serve_or_an_mcp_session_holds_the_workspace_or_a_later_cerebro_upgraded_it(
        tmp_path: Path) -> None:
    root = scaffold.init(tmp_path / "ws", environ={}).root
    with SQLiteStore(root / DEFAULT_PATH) as store:
        store.set_state(RELEASE, None)  # as a workspace an older Cerebro made
    stops, refused = iter([False, False, True]), []

    def waiting(_: float) -> None:  # while serve waits between passes
        with pytest.raises(UpgradeError, match=RUNNING):
            upgrade.upgrade(root)
        refused.append(True)

    with _opens(root) as workspace:
        run_forever(workspace, interval=0, stop=lambda: next(stops), sleep=waiting)
        let_go(workspace)  # as serve's clean stop does
    assert refused
    upgrade.upgrade(root)
    with _opens(root) as workspace, held_open(workspace):  # as cerebro mcp holds it while a client is connected
        for run in (upgrade.upgrade, upgrade.revert):
            with pytest.raises(UpgradeError, match=RUNNING):
                run(root)
    upgrade.revert(root)
    other = scaffold.init(tmp_path / "other", environ={}).root
    with SQLiteStore(other / DEFAULT_PATH) as store:
        store.set_state(RELEASE, "99.0.0")
    with pytest.raises(UpgradeError, match="holds the data of Cerebro 99.0.0, newer than this one"):
        upgrade.upgrade(other)


@pytest.mark.untrusted
def test_upgrade_and_its_revert_refuse_a_folder_its_owner_has_not_trusted_alike_and_nothing_writes_in_it_or_through_it(
        tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    (root / "settings.yaml").write_text("{}\n")
    said = [CliRunner().invoke(main, ["upgrade", *flags, "--workspace", str(root)], prog_name="cerebro")
            for flags in ([], ["--revert"])]
    assert said[0].exit_code == 1 and "is not a workspace you trust" in said[0].output, said[0].output
    assert (said[1].exit_code, said[1].output) == (1, said[0].output)
    assert os.listdir(root) == ["settings.yaml"]
    made = scaffold.init(tmp_path / "made", environ={}).root  # its id claimed once it keeps a secret
    open_secrets(str(load(made).settings["id"]), root=made).set("crm", "v")
    victim = tmp_path / "victim"
    victim.mkdir()
    shutil.copy(made / "settings.yaml", root / "settings.yaml")  # a copy, which trust refuses for the claimed id
    (root / ".cerebro").symlink_to(victim)
    assert CliRunner().invoke(main, ["trust", str(root)], prog_name="cerebro").exit_code == 1
    assert os.listdir(victim) == []


def test_a_link_put_where_the_upgrade_lock_goes_is_never_followed(tmp_path: Path) -> None:
    root = scaffold.init(tmp_path / "ws", environ={}).root
    (root / UPGRADE_LOCK).unlink(missing_ok=True)
    (root / UPGRADE_LOCK).symlink_to(tmp_path / "elsewhere")
    _opens(root).close()
    for run in (upgrade.upgrade, upgrade.revert):
        with pytest.raises(UpgradeError):
            run(root)
    assert not (tmp_path / "elsewhere").exists()


def test_the_upgrade_command_says_what_it_offers_linked_at_a_terminal_reverts_and_refuses_dry_run_with_revert(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from cerebro import cli

    root = tmp_path / "ws"
    _made_by(max(os.listdir(FIXTURES), key=release), root)
    _as_in("0.1.9", root, "agents/digests/index.md")  # the one file this release has a newer definition of
    with SQLiteStore(root / DEFAULT_PATH) as store:
        store.set_state(RELEASE, "0.1.10")
    ours, guide = cerebro.__version__, f".cerebro/upgrade/{cerebro.__version__}/AGENTS.md"
    said = [f"upgraded  to {ours}. cerebro upgrade --revert restores the previous store and facts",
            (f"notice    {ours} has 1 new or updated file: point your coding agent at {guide} for instructions on how "
            "to bring it in")]

    def run(*flags: str) -> str:
        done = CliRunner().invoke(main, ["upgrade", *flags, "--workspace", str(root)], prog_name="cerebro")
        assert done.exit_code == (1 if "--dry-run" in flags else 0), done.output
        return done.output

    assert run().endswith("\n".join(said) + "\n")
    assert "--dry-run and --revert do not go together" in run("--dry-run", "--revert")
    assert run("--revert") == (f"revert    upgrade from 0.1.10 to {ours} reverted: previous store and facts have been "
                               "restored\n")
    monkeypatch.setattr(cli, "_terminal_out", lambda: True)
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm-256color")
    styled = run()
    assert f"\x1b]8;;file://{quote(str(root.resolve() / guide))}\x1b\\" in styled, styled
    assert re.sub(r"\x1b\]8;;[^\x1b]*\x1b\\|\x1b\[[0-9;]*m", "", styled).endswith(said[1] + "\n"), styled
    run("--revert")
    with SQLiteStore(root / DEFAULT_PATH) as store:
        store.set_state(RELEASE, None)  # as a workspace an older Cerebro made, which records no release
    assert run("--plain").endswith("\n".join(said) + "\n")
    assert run("--revert") == f"revert    upgrade to {ours} reverted: previous store and facts have been restored\n"


def test_what_the_upgrade_command_prints_is_masked_of_every_secret_the_workspace_keeps_or_the_environment_holds(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from cerebro import cli

    secret, key = "zqvellum7drifted93kx4tw", "fwquaymarlin48tidesrk2v"  # lower case, as an agent file is named
    root = scaffold.init(tmp_path / key, template="gtm", environ={}).root  # a folder named for one, as a link names it
    open_secrets(str(load(root).settings["id"]), root=root).set("crm", secret)
    (root / "agents" / "things").mkdir()  # a file named for each, with a key this release no longer reads
    for name in (secret, key):
        (root / "agents" / "things" / f"{name}.md").write_text(
            "---\nevidence:\n  - facts: { about: this, latest: false }\n---\n\n# Instructions\n\nWrite it.\n")
    _as_in("0.1.9", root, "agents/digests/index.md")  # so the upgrade offers a definition, and links its guide
    with SQLiteStore(root / DEFAULT_PATH) as store:
        store.set_state(RELEASE, None)  # as a workspace an older Cerebro made, so it moves the store and says so
    monkeypatch.setattr(cli, "_terminal_out", lambda: True)
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm-256color")
    for flags in (["--dry-run"], []):
        said = CliRunner().invoke(main, ["upgrade", *flags, "--workspace", str(root)], prog_name="cerebro",
                                  env={"FIREWORKS_API_KEY": key})
        assert said.exit_code == 0 and "things/" in said.output, said.output
        assert secret[:12] not in said.output and key[:12] not in said.output, said.output
    assert "\x1b]8;;file://" in said.output


def test_serve_keeps_its_lease_through_a_wait_longer_than_the_lease(tmp_path: Path) -> None:
    root = scaffold.init(tmp_path / "ws", environ={}).root
    now = [datetime(2026, 12, 1, tzinfo=UTC)]
    waited: list[float] = []

    def sleep(seconds: float) -> None:  # the day passes, and the lease must hold at every wake
        waited.append(seconds)
        now[0] += timedelta(seconds=seconds)
        held = workspace.store.state("lease:#serve")
        assert datetime.fromisoformat(held["until"]) > now[0], sum(waited)

    with Cerebro(root, extraction=FakeExtraction(), secrets=FakeSecrets(), clock=lambda: now[0]) as workspace:
        run_forever(workspace, interval=86400, stop=lambda: sum(waited) >= 86400, sleep=sleep)
    assert sum(waited) == 86400


FIXTURES = Path(__file__).parent / "data" / "upgrade"  # made by checks/make_upgrade_fixture.py
DUMPS = {"cerebro.sql": DEFAULT_PATH, "factoid-store.sql": ".cerebro/factoid/store.db",
         "factoid-index.sql": ".cerebro/factoid/index.db"}
EDITED = "agents/calls/curator.md"
RUNNING = "a cerebro process, such as serve, is running on this workspace"
UPGRADE_DUE = f"Cerebro {cerebro.__version__} is ready for this workspace: run cerebro upgrade"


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


def _as_in(made: str, root: Path, *paths: str) -> None:
    """Each of `paths` as the release `made` laid it down."""
    history = json.loads((scaffold.TEMPLATES / "history.json").read_text())
    for path in paths:
        (root / path).write_text(history["texts"][history["releases"][made]["gtm"][path]])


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


def test_a_workspace_the_newest_release_made_runs_on_this_one_with_no_upgrade_and_status_says_one_is_due(
        tmp_path: Path) -> None:
    root = tmp_path / "ws"
    _made_by(max(os.listdir(FIXTURES), key=release), root)
    with _opens(root) as workspace:
        assert UPGRADE_DUE in workspace.status()["notices"]
    upgrade.upgrade(root)
    with _opens(root) as workspace:
        assert UPGRADE_DUE not in workspace.status()["notices"]


@pytest.mark.parametrize("made", [min(os.listdir(FIXTURES), key=release), max(os.listdir(FIXTURES), key=release)])
def test_a_workspace_an_older_release_made_upgrades_and_reverts_its_data_byte_for_byte_and_no_file_of_it_is_written(
        made: str, tmp_path: Path) -> None:
    root = tmp_path / "ws"
    _made_by(made, root)
    tighten([root / ".cerebro"], root)  # as the fixture's first open would
    before, counts = _held(root), _counts(root)
    assert not [line for line in upgrade.upgrade(root, dry_run=True) if line.startswith("backup")]
    assert _held(root) == before and not (root / upgrade.BACKUPS).exists()
    upgrade.upgrade(root)
    assert tighten([root / ".cerebro"], root) == []
    _opens(root).close()
    assert _counts(root) == counts and _held(root)[0] == before[0]
    (root / EDITED).write_text("Brought in.\n")  # as a coding agent brings a definition in, which revert leaves
    upgrade.revert(root)
    assert _held(root) == ({**before[0], EDITED: b"Brought in.\n"}, before[1])
    assert tighten([root / ".cerebro"], root) == [] and not (root / upgrade.UPGRADE / cerebro.__version__).exists()
    with pytest.raises(UpgradeError, match="there is no upgrade to revert"):
        upgrade.revert(root)


def test_a_store_older_than_the_oldest_release_an_upgrade_reaches_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    _made_by(min(os.listdir(FIXTURES), key=release), root)
    with sqlite3.connect(root / DEFAULT_PATH) as db:
        db.execute("pragma user_version = 1")  # the layout of 0.1.4 and before
    with pytest.raises(SchemaError, match="made by a different version of Cerebro, which this one cannot read"):
        upgrade.upgrade(root)


def test_revert_goes_through_after_read_only_calls_and_refuses_once_something_came_into_the_store_since_the_upgrade(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from test_evals import GROUND, Priced
    from test_mcp_unreadable import call, over_stdio

    class Embeds(FakeExtraction):  # a search that spends, as Factoid's embedding of its words does
        def search_spent(self, text: str, top_k: int = 10, **options: Any) -> tuple[list[Any], Extracted]:
            return self.search(text, top_k, **options), Extracted([], input_tokens=1_000)

    root = tmp_path / "ws"
    _made_by(max(os.listdir(FIXTURES), key=release), root)
    with (root / "settings.yaml").open("a") as settings:
        settings.write("search: { rerank: true }\n")
    with _opens(root) as workspace:
        token = workspace.make_token("app").token
    before = _held(root)
    upgrade.upgrade(root)
    monkeypatch.setattr("cerebro.cli.open_workspace", lambda root: Cerebro(
        root, extraction=Embeds(), secrets=FakeSecrets(), decider=FakeDecider()))
    replies = over_stdio(monkeypatch, lambda: CliRunner().invoke(main, ["mcp", "--workspace", str(root)]),
                         [call(2, "find", '{"name":"apollo"}'), call(3, "query", '{"matching":"apollo"}')],
                         {"hello", 2, 3})
    assert not any(replies[id]["result"].get("isError") for id in (2, 3)), replies
    with _opens(root) as workspace:  # a request over HTTP stamps its token's use
        assert Tokens(workspace.store, workspace.clock).check(f"Bearer {token}") is not None
    upgrade.revert(root)
    assert _held(root) == before
    upgrade.upgrade(root)
    with _opens(root) as workspace:  # an eval's spend is no search's: revert would hand back what it spent
        evals.run(workspace, evals.load(GROUND), decider=Priced(), model=workspace.models["decision"],
                  ledger=workspace.ledger, cap_usd=1.0, clock=workspace.clock)
    with pytest.raises(UpgradeError, match="the store holds what came in since the upgrade.*nothing was reverted"):
        upgrade.revert(root)
    with _opens(root) as workspace:
        assert workspace.ledger.spent(workspace.clock(), "evaluation") > 0


def test_revert_from_a_backup_whose_manifest_marks_no_spend_refuses_once_a_search_spent(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    _made_by(max(os.listdir(FIXTURES), key=release), root)
    upgrade.upgrade(root)
    kept = next((root / upgrade.BACKUPS).glob("*/manifest.json"))
    kept.write_text(json.dumps({k: v for k, v in json.loads(kept.read_text()).items() if k != "spend"}))
    with _opens(root) as workspace:
        workspace.ledger.keep("extraction", workspace.clock(), workspace.models["extraction"], 0.001, "search")
    with pytest.raises(UpgradeError, match="the store holds what came in since the upgrade.*nothing was reverted"):
        upgrade.revert(root)


def test_an_upgrade_a_kill_stopped_is_finished_or_reverted_from_its_first_backup(tmp_path: Path,
                                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "ws"
    _made_by(min(os.listdir(FIXTURES), key=release), root)
    before = _held(root)
    real, written = upgrade.write_file, []

    def killed(path: Path, text: str) -> None:
        if len(written) == 2:
            raise KeyboardInterrupt  # as a kill part way through laying out what it offers
        written.append(path)
        real(path, text)

    def stopped(source: Path, target: Path) -> None:
        raise KeyboardInterrupt  # as a kill part way through the backup, before anything changed

    copy = upgrade._copy
    monkeypatch.setattr(upgrade, "_copy", stopped)
    with pytest.raises(KeyboardInterrupt):
        upgrade.upgrade(root, now=lambda: datetime(2026, 1, 1))
    monkeypatch.setattr(upgrade, "_copy", copy)
    monkeypatch.setattr(upgrade, "write_file", killed)
    with pytest.raises(KeyboardInterrupt):
        upgrade.upgrade(root)
    monkeypatch.setattr(upgrade, "write_file", real)
    upgrade.revert(root)
    assert _held(root) == before and not any((root / upgrade.BACKUPS).iterdir())
    with pytest.raises(KeyboardInterrupt):
        monkeypatch.setattr(upgrade, "write_file", killed)
        written.clear()
        upgrade.upgrade(root)
    monkeypatch.setattr(upgrade, "write_file", real)
    assert upgrade.upgrade(root, dry_run=True)[0].startswith("stopped   the upgrade backed up in .cerebro/backups/")
    upgrade.upgrade(root)
    assert len(list((root / upgrade.BACKUPS).iterdir())) == 1
    upgrade.revert(root)
    assert _held(root) == before
    keep = upgrade.write_file

    def emptied(path: Path, text: str) -> None:
        if '"done": true' in text:
            path.write_text("")  # a kill after the manifest's file was emptied, before its new text was written
            raise KeyboardInterrupt
        keep(path, text)

    monkeypatch.setattr(upgrade, "write_file", emptied)
    with pytest.raises(KeyboardInterrupt):
        upgrade.upgrade(root)
    monkeypatch.setattr(upgrade, "write_file", keep)
    upgrade.revert(root)
    assert _held(root) == before


def test_an_upgrade_that_changed_nothing_has_its_store_drop_the_backup_it_made(tmp_path: Path,
                                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "ws"
    _made_by(min(os.listdir(FIXTURES), key=release), root)
    dropped: list[str] = []
    monkeypatch.setattr(SQLiteStore, "drop_backup", lambda store, label: dropped.append(label))

    def killed(*args: object) -> str:
        raise KeyboardInterrupt  # as a kill at that step, before the upgrade changed anything

    def beaten(*args: object) -> str:
        raise UpgradeError(RUNNING)  # as another process that took the workspace while this one backed it up

    def stopped_at(owner: object, step: str, day: int, then: Any = killed) -> None:
        with monkeypatch.context() as patch:
            patch.setattr(owner, step, then)
            with pytest.raises((KeyboardInterrupt, UpgradeError)):
                upgrade.upgrade(root, now=lambda: datetime(2026, 1, day))

    stopped_at(SQLiteStore, "backup", 1)  # as a store that keeps its copy outside the backup's folder
    stopped_at(upgrade, "_copy", 2)  # once the store is backed up, before the manifest is written
    assert upgrade.revert(root) == [(f"removed   .cerebro/backups/{dropped[-1]}/, the part-made backup of an upgrade "
                                     "that stopped before it changed anything, so it had nothing to revert")]
    assert [label.rpartition("-2026")[2] for label in dropped] == ["0101-000000", "0102-000000"]
    stopped_at(upgrade, "_take", 3)  # once the manifest is written, before the upgrade took the workspace
    (root / upgrade.BACKUPS / "part").mkdir()  # beside it, as a later upgrade a kill stopped sooner
    assert upgrade.revert(root)[0].startswith("removed   .cerebro/backups/part/, the part-made backup")
    stopped_at(upgrade, "_take", 4, beaten)
    assert [label.rpartition("-2026")[2] for label in dropped] == ["0101-000000", "0102-000000", "part", "0103-000000",
                                                                    "0104-000000"]
    assert not any((root / upgrade.BACKUPS).iterdir())


def test_revert_of_a_store_kept_outside_the_state_folder_leaves_no_copy_of_it(tmp_path: Path) -> None:
    root = scaffold.init(tmp_path / "ws", environ={}).root
    (root / DEFAULT_PATH).unlink()
    (root / "settings.yaml").write_text((root / "settings.yaml").read_text() + "store:\n  path: data/cerebro.sqlite\n")
    trust(root)
    with SQLiteStore(root / "data" / "cerebro.sqlite") as store:
        store.set_state(RELEASE, None)  # as a store an older Cerebro made
    upgrade.upgrade(root)
    assert list((root / "data").rglob("backups/*/*"))
    upgrade.revert(root)
    assert not list((root / "data").rglob("backups/*/*"))


def _told(root: Path, id: str) -> None:
    """A tell another process keeps."""
    with SQLiteStore(root / DEFAULT_PATH) as other:
        other.keep(Record(id=id, source="tell", revision="1", body="told while the upgrade or its revert ran"))


def test_a_tell_that_lands_while_the_upgrade_backs_up_makes_revert_refuse(tmp_path: Path,
                                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "ws"
    _made_by(max(os.listdir(FIXTURES), key=release), root)
    real = SQLiteStore.backup

    def backing_up(self: SQLiteStore, label: str) -> str:
        reference = real(self, label)
        _told(root, "told-in-the-backup")
        return reference

    monkeypatch.setattr(SQLiteStore, "backup", backing_up)
    upgrade.upgrade(root)
    with pytest.raises(UpgradeError, match="the store holds what came in since the upgrade"):
        upgrade.revert(root)
    with SQLiteStore(root / DEFAULT_PATH) as store:
        assert store.record("told-in-the-backup") is not None


def test_a_tell_that_lands_while_revert_takes_its_leases_makes_revert_refuse_and_changes_nothing(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "ws"
    _made_by(min(os.listdir(FIXTURES), key=release), root)
    upgrade.upgrade(root)
    upgraded, real = _held(root), upgrade._take

    def taking(*args: object) -> str:
        token = real(*args)  # type: ignore[arg-type]
        _told(root, "told-in-the-revert")
        return token

    monkeypatch.setattr(upgrade, "_take", taking)
    with pytest.raises(UpgradeError, match="the store holds what came in since the upgrade"):
        upgrade.revert(root)
    assert _held(root)[0] == upgraded[0]
    with SQLiteStore(root / DEFAULT_PATH) as store:
        assert store.record("told-in-the-revert") is not None


def test_nothing_opens_the_workspace_while_revert_runs_and_revert_still_ends_exact(tmp_path: Path,
                                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "ws"
    _made_by(min(os.listdir(FIXTURES), key=release), root)
    before = _held(root)
    upgrade.upgrade(root)
    real, said = upgrade._factoid_back, []

    def opened_meanwhile(*args: object) -> None:  # each command that opens or writes it, as Factoid's files go back
        for command in (["status"], ["mcp"], ["agents", "new", "things/curator"], ["sources", "new", "papers"],
                        ["prompts", "eject", "rules"], ["trust"], ["init"], ["secrets", "set", "typesafe"]):
            said.append(CliRunner().invoke(main, [*command, "--workspace", str(root)], prog_name="cerebro"))
        real(*args)  # type: ignore[arg-type]

    monkeypatch.setattr(upgrade, "_factoid_back", opened_meanwhile)
    upgrade.revert(root)
    assert [(r.exit_code, r.output) for r in said] == [
        (1, "Error: cerebro upgrade is running on this workspace: try again once it ends\n")] * 8
    assert _held(root) == before


LATER = {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientCapabilities": {},
         "io.modelcontextprotocol/clientInfo": {"name": "pipe", "version": "1"}}  # what each request of that era carries


@pytest.mark.parametrize("meta", [{}, LATER], ids=["handshake", "listen"])
def test_an_mcp_session_started_while_an_upgrade_runs_answers_once_the_upgrade_ends_with_an_open_sessions_tools(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, meta: dict[str, Any]) -> None:
    import fcntl

    import anyio
    from mcp.server.stdio import stdio_server
    from test_mcp_unreadable import Pipe

    import cerebro.mcp

    root = scaffold.init(tmp_path / "ws", environ={}).root
    notes = Path(__file__).resolve().parents[1] / "apps" / "notes"
    (root / "extensions.py").write_text(f"from cerebro import load_app\n\nnotes = load_app({str(notes)!r})\n")
    lock = os.open(root / ".cerebro" / "upgrade.lock", os.O_RDWR | os.O_CREAT)
    fcntl.flock(lock, fcntl.LOCK_EX)  # as an upgrade holds it, from its start to its end
    pipe = Pipe()
    monkeypatch.setattr(cerebro.mcp, "stdio_server", lambda *_: stdio_server(pipe, pipe))
    monkeypatch.setattr("cerebro.cli.open_workspace", _opens)
    served = threading.Thread(target=CliRunner().invoke, args=(main, ["mcp", "--workspace", str(root)]), daemon=True)
    served.start()

    def asked(id: int, method: str, **params: Any) -> list[dict[str, Any]]:
        """What the session sends once asked, up to its reply."""
        params = {**params, "_meta": meta} if meta else params
        pipe.lines.put(json.dumps({"jsonrpc": "2.0", "id": id, "method": method, "params": params}) + "\n")
        sent = [pipe.replies.get(timeout=10)]
        while sent[-1].get("id") != id and method != "subscriptions/listen":  # which answers with a notice alone
            sent.append(pipe.replies.get(timeout=10))
        return sent

    if meta:
        hello = asked(1, "subscriptions/listen", notifications={"toolsListChanged": True})
    else:
        hello = asked(1, "initialize", protocolVersion="2025-06-18", capabilities={},
                      clientInfo={"name": "pipe", "version": "1"})
        pipe.lines.put('{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
    refused = asked(2, "tools/call", name="query", arguments={"from": "agent-runs"}) + asked(3, "tools/list")
    os.close(lock)  # the upgrade ends
    opened = asked(4, "tools/call", name="query", arguments={"from": "agent-runs"}) + asked(5, "tools/list")
    pipe.lines.put(None)
    served.join(10)
    with _opens(root) as workspace:
        normal = [tool.model_dump(by_alias=True, mode="json", exclude_none=True)
                  for tool in anyio.run(workspace.mcp_server().list_tools)]
    assert meta or hello[0]["result"]["capabilities"]["tools"] == {"listChanged": True}
    assert refused[0]["result"]["content"][0]["text"] == "cerebro upgrade is running on this workspace: try again once it ends"
    assert "note" not in [tool["name"] for tool in refused[1]["result"]["tools"]]
    assert [said.get("method") or said["id"] for said in opened] == ["notifications/tools/list_changed", 4, 5], opened
    assert not opened[1]["result"].get("isError") and opened[2]["result"]["tools"] == normal, opened
    assert "note" in [tool["name"] for tool in normal]


def test_revert_puts_factoid_back_while_it_still_holds_every_lease(tmp_path: Path,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "ws"
    _made_by(min(os.listdir(FIXTURES), key=release), root)
    upgrade.upgrade(root)
    real, held = shutil.copyfile, []

    def copying(source: Path, target: Path) -> object:  # what a pass starting now would find, as another process
        if "factoid" in Path(target).parts:
            with SQLiteStore(root / DEFAULT_PATH) as other:
                lease = other.state("lease:#sources")
            held.append(bool(lease) and datetime.fromisoformat(lease["until"]) > datetime.now(UTC))
        return real(source, target)

    monkeypatch.setattr(shutil, "copyfile", copying)
    upgrade.revert(root)
    assert held and all(held)


def test_a_layout_step_runs_only_in_the_upgrade_and_revert_gives_the_old_build_its_store_back_and_says_it_needs_that_build(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "ws"
    _made_by(max(os.listdir(FIXTURES), key=release), root)
    before = _held(root)
    monkeypatch.setattr(store_module, "SCHEMA_VERSION", 6)  # a release whose layout adds a column and a table
    step = "alter table records add column extra text; create table newer (x text)"
    monkeypatch.setattr(store_module, "LAYOUT_STEPS", {5: ("add a column and a table", step)})
    with pytest.raises(SchemaError, match="run cerebro upgrade, which backs it up first"):
        _opens(root)
    assert "store     add a column and a table" in upgrade.upgrade(root)
    _opens(root).close()
    assert upgrade.revert(root)[1:] == [("next      this workspace needs the Cerebro that made it: install that release "
                                       "again, or run cerebro upgrade once more")]
    assert _held(root) == before
    monkeypatch.setattr(store_module, "SCHEMA_VERSION", 5)  # the build before, which opens it as it was
    monkeypatch.setattr(store_module, "LAYOUT_STEPS", {})
    _opens(root).close()


def test_an_upgrade_a_full_disk_stops_says_what_to_do_in_one_line(tmp_path: Path,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "ws"
    _made_by(min(os.listdir(FIXTURES), key=release), root)

    def full(self: SQLiteStore, label: str) -> str:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(SQLiteStore, "backup", full)
    said = CliRunner().invoke(main, ["upgrade", "--workspace", str(root)], prog_name="cerebro")
    assert said.exit_code == 1 and said.output == ("Error: the upgrade stopped part way (No space left on device): free "
                                                   "some disk or fix the folder's permissions, then run cerebro upgrade "
                                                   "again\n")


def test_revert_whose_copy_fails_partway_leaves_no_torn_file_and_says_to_run_it_again(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "ws"
    _made_by(min(os.listdir(FIXTURES), key=release), root)
    before = _held(root)
    upgrade.upgrade(root)
    index, real = root / DUMPS["factoid-index.sql"], shutil.copyfile
    upgraded = index.read_bytes()

    def full(source: Path, target: Path) -> object:  # the disk fills while the index is copied back
        if "index.db" in Path(target).name:
            Path(target).write_bytes(Path(source).read_bytes()[:4096])
            raise OSError(28, "No space left on device")
        return real(source, target)

    monkeypatch.setattr(shutil, "copyfile", full)
    said = CliRunner().invoke(main, ["upgrade", "--revert", "--workspace", str(root)], prog_name="cerebro")
    assert said.exit_code == 1 and "the revert stopped part way (No space left on device): free some disk or fix the " \
        "folder's permissions, then run cerebro upgrade --revert again" in said.output
    assert index.read_bytes() == upgraded and not list(index.parent.glob("*.partial"))
    monkeypatch.setattr(shutil, "copyfile", real)
    upgrade.revert(root)
    assert _held(root) == before


@pytest.mark.parametrize("kill_at", [1, 2])  # the first folder revert removes, then the next
def test_revert_a_kill_stopped_after_the_store_came_back_finishes_when_run_again(
        kill_at: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "ws"
    _made_by(min(os.listdir(FIXTURES), key=release), root)
    before = _held(root)
    upgrade.upgrade(root)
    real, removed = shutil.rmtree, []

    def killed(path: Path, *args: object, **kwargs: object) -> None:
        removed.append(path)
        if len(removed) == kill_at:  # a kill once the store is restored, part way through clearing up after it
            (Path(path) / "manifest.json").unlink(missing_ok=True)  # as rmtree may take the manifest first
            raise KeyboardInterrupt
        real(path, *args, **kwargs)

    monkeypatch.setattr(shutil, "rmtree", killed)
    with pytest.raises(KeyboardInterrupt):
        upgrade.revert(root)
    monkeypatch.setattr(shutil, "rmtree", real)
    upgrade.revert(root)
    assert _held(root) == before
    assert not any((root / upgrade.BACKUPS).iterdir()) and not (root / upgrade.UPGRADE / cerebro.__version__).exists()


def test_revert_in_a_moved_workspace_restores_its_own_store(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    _made_by(max(os.listdir(FIXTURES), key=release), root)
    before = _held(root)
    upgrade.upgrade(root)
    moved = shutil.move(root, tmp_path / "moved")
    trust(Path(moved))
    upgrade.revert(Path(moved))
    assert _held(Path(moved)) == before


def test_a_second_upgrade_beside_a_running_one_refuses_and_revert_of_the_first_gives_back_the_first_state(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "ws"
    _made_by(min(os.listdir(FIXTURES), key=release), root)
    before, real, copy, beside = _held(root), upgrade._lay_out, upgrade._copy, []

    def second(step: str, *args: object) -> None:  # another upgrade, and a revert, started part way through this step
        if step not in beside:
            beside.append(step)
            for other in (upgrade.upgrade, upgrade.revert):
                with pytest.raises(UpgradeError, match="a cerebro process, such as serve, is running on this "):
                    other(root)
        (real if step == "write" else copy)(*args)  # type: ignore[operator]

    monkeypatch.setattr(upgrade, "_copy", lambda *args: second("backup", *args))
    monkeypatch.setattr(upgrade, "_lay_out", lambda *args: second("write", *args))
    upgrade.upgrade(root)
    assert beside == ["backup", "write"] and len(list((root / upgrade.BACKUPS).iterdir())) == 1
    upgrade.revert(root)
    assert _held(root) == before


def test_a_cloned_workspace_is_ready_once_its_upgrade_offers_each_newer_definition_and_a_skipped_one_leaves_status_quiet(
        tmp_path: Path) -> None:
    root, ours = scaffold.init(tmp_path / "ws", template="gtm", environ={}).root, cerebro.__version__
    with SQLiteStore(root / DEFAULT_PATH) as store:
        assert store.state(RELEASE) == ours  # init laid down this release's files
    changed = ("agents/calls/curator.md", "agents/digests/index.md", "agents/knowledge/article.md")  # by 0.1.10
    _as_in("0.1.9", root, *changed)
    (root / changed[0]).write_text((root / changed[0]).read_text() + "Mine.\n")  # one the person edited
    shutil.rmtree(root / ".cerebro")  # cloned without it, so trust makes a fresh store for files already there
    trust(root)

    def files() -> dict[Path, bytes]:
        return {p: p.read_bytes() for p in root.rglob("*") if p.is_file() and ".cerebro" not in p.parts}

    def quiet() -> bool:
        with _opens(root) as workspace:
            return not [line for line in workspace.status()["notices"] if "upgrade" in line or "definition" in line]

    before, current = files(), f"current   this workspace holds Cerebro {ours}'s data already: nothing to upgrade"
    with _opens(root) as workspace:
        assert UPGRADE_DUE in workspace.status()["notices"]
    assert [line for line in upgrade.upgrade(root, dry_run=True) if line.startswith("offer")] == [
        f"offer     {path}: updated in {ours}" for path in changed]
    notice = (f"notice    {ours} has 3 new or updated files: point your coding agent at .cerebro/upgrade/{ours}/"
              "AGENTS.md for instructions on how to bring them in")
    assert upgrade.upgrade(root)[-1] == notice
    assert files() == before and quiet()
    into, template = root / upgrade.UPGRADE / ours, scaffold._bundled_files("gtm")
    history = json.loads((scaffold.TEMPLATES / "history.json").read_text())
    for path in changed:
        assert (into / "new" / path).read_text() == template[path].read_text()
        assert (into / "base" / path).read_text() == history["texts"][history["releases"]["0.1.9"]["gtm"][path]]
    assert all(f"`{path}`" in (into / "AGENTS.md").read_text() for path in changed)
    assert upgrade.upgrade(root) == [current, notice]
    for path in changed[1:]:
        (root / path).write_text(template[path].read_text())
    shutil.rmtree(into)  # as the coding agent does once it brought in what it would, and skipped the rest
    assert quiet()
    assert upgrade.upgrade(root) == [current, notice.replace("3 new or updated files", "1 new or updated file").replace(
        "bring them in", "bring it in")]
    assert upgrade.revert(root) == [f"revert    upgrade to {ours} reverted: previous store and facts have been restored"]


def test_status_and_the_upgrade_of_a_workspace_with_a_file_not_in_utf_8_say_what_they_say_and_do_not_crash(
        tmp_path: Path) -> None:
    root = scaffold.init(tmp_path / "ws", template="gtm", environ={}).root
    (root / EDITED).write_bytes((root / EDITED).read_bytes() + b"\n\xe9\n")
    said = CliRunner().invoke(main, ["status", "--workspace", str(root)], prog_name="cerebro")
    assert said.exit_code == 0 and f"{EDITED}: cannot be read as UTF-8 text" in said.output, said.output
    assert not [line for line in upgrade.upgrade(root, dry_run=True) if EDITED in line]
    upgrade.upgrade(root)


def test_a_template_file_the_person_deleted_is_not_offered_and_one_the_release_added_is(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = scaffold.init(tmp_path / "ws", template="gtm", environ={}).root
    history, added = json.loads((scaffold.TEMPLATES / "history.json").read_text()), "agents/people/curator.md"
    for files in history["releases"].values():  # as a release that adds it, which no release before had
        del files["gtm"][added]
    (tmp_path / "history.json").write_text(json.dumps(history))
    monkeypatch.setattr(upgrade, "TEMPLATES", tmp_path)
    for path in ("agents/calls/curator.md", added):  # the first deleted by the person
        (root / path).unlink()
    assert [line for line in upgrade.upgrade(root, dry_run=True) if line.startswith("offer")] == [
        f"offer     {added}: new in {cerebro.__version__}"]


@pytest.mark.parametrize("lacks", ["backup", "restore"])
def test_an_upgrade_or_its_dry_run_of_a_store_without_backup_or_restore_refuses_alike_and_leaves_nothing(
        lacks: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = scaffold.init(tmp_path / "ws", environ={}).root
    with SQLiteStore(root / DEFAULT_PATH) as store:
        store.set_state(RELEASE, None)  # as a workspace an older Cerebro made
    monkeypatch.setattr(SQLiteStore, lacks, getattr(store_module.Store, lacks))
    for dry_run in (True, False):
        with pytest.raises(NotImplementedError, match="cannot back itself up, so cerebro upgrade changed nothing"):
            upgrade.upgrade(root, dry_run=dry_run)
    assert not list((root / upgrade.BACKUPS).glob("*"))
    with SQLiteStore(root / DEFAULT_PATH) as store:
        assert store.state(RELEASE) is None
