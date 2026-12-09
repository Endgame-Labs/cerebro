"""`cerebro init --store <name>`: a new workspace kept in an installed store from the start, trusted before the store's
login is set, which the first command after it creates with the id init made."""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar

import pytest
from click.testing import CliRunner

from cerebro import __version__
from cerebro.cli import FIRST_WAITS, STORE_LOGIN, main
from cerebro.fakes import MemoryStore
from cerebro.shown import shell_path
from cerebro.store import CONTRACT, RELEASE, login
from cerebro.trust import ID_KEY, pending, records

pytestmark = pytest.mark.untrusted  # each workspace here is trusted as init trusts it, and no other way

ANSWERS = ["--extraction-daily-usd", "1", "--compilation-daily-usd", "1", "--timezone", "UTC"]


class ShelfStore(MemoryStore):
    """A store a package gives as `shelf`, which opens only once its login is kept, under its own name, and keeps its
    data across opens, as a server's database does."""

    contract, title = CONTRACT, "Shelf DB"
    held: ClassVar[dict[Path, ShelfStore]] = {}

    @classmethod
    def from_settings(cls, root: Path) -> ShelfStore:
        login(root, "shelf")
        return cls.held.setdefault(root.resolve(), cls())

    @classmethod
    def exists(cls, root: Path) -> bool:
        login(root, "shelf")
        return root.resolve() in cls.held


def shelf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The folder of a new workspace, with the `shelf` store installed beside Cerebro."""
    made = tmp_path / "packages" / "shelf-0.1.0.dist-info"
    made.mkdir(parents=True)
    (made / "METADATA").write_text("Metadata-Version: 2.1\nName: shelf\nVersion: 0.1.0\n"
                                   "Requires-Dist: cerebro-core<99,>=0.0.1\n")
    (made / "entry_points.txt").write_text(f"[cerebro.stores]\nshelf = {__name__}:ShelfStore\n")
    monkeypatch.syspath_prepend(str(made.parent))
    monkeypatch.setenv("CEREBRO_SECRETS_STORE", "file")
    return tmp_path / "team-wiki"


def made(root: Path) -> None:
    done = CliRunner().invoke(main, ["init", str(root), "--store", "shelf", *ANSWERS])
    assert done.exit_code == 0, done.output
    assert done.output.splitlines()[-1] == STORE_LOGIN.format("Shelf DB", "shelf", shell_path(root.resolve()))


def test_init_with_a_store_names_it_and_trusts_the_workspace_before_its_login_is_set(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = shelf(tmp_path, monkeypatch)
    made(root)
    assert "store: { class: shelf }" in (root / "settings.yaml").read_text()
    assert pending(root) and not ShelfStore.held.get(root.resolve())
    assert CliRunner().invoke(main, ["status", "--workspace", str(root)]).exit_code == 1  # it waits for its login


def test_init_with_a_store_no_installed_package_gives_is_refused_and_writes_nothing(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = shelf(tmp_path, monkeypatch)
    done = CliRunner().invoke(main, ["init", str(root), "--store", "shlef", *ANSWERS])
    assert done.exit_code == 1 and "settings.yaml store.class shlef is not a store installed beside Cerebro" in \
        done.output and "shelf" in done.output.rpartition("Installed: ")[2], done.output
    assert not root.exists()


def test_the_walk_on_a_workspace_whose_store_waits_for_its_login_says_how_to_set_it_and_runs_no_first_run(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = shelf(tmp_path, monkeypatch)
    made(root)
    (root / "local" / "kickoff.md").write_text("The launch moved to March 3.\n")
    done = CliRunner().invoke(main, ["init", str(root)])  # the walk, shown with nothing asked
    assert done.exit_code == 0, done.output
    assert FIRST_WAITS.format("Shelf DB", "shelf", shell_path(root.resolve())) in done.output.splitlines()
    assert not ShelfStore.held.get(root.resolve()) and not (root / ".cerebro" / "cerebro.sqlite").exists()


def test_once_its_login_is_set_the_first_command_creates_the_store_with_inits_id_and_status_asks_no_upgrade(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = shelf(tmp_path, monkeypatch)
    made(root)
    id = pending(root)
    kept = CliRunner().invoke(main, ["secrets", "set", "shelf", "--workspace", str(root)], input="shelf://wiki\n")
    assert kept.exit_code == 0, kept.output
    status = CliRunner().invoke(main, ["status", "--workspace", str(root)])
    assert status.exit_code == 0 and "ready for this workspace" not in status.output, status.output
    store = ShelfStore.held[root.resolve()]
    assert (store.state(ID_KEY), store.state(RELEASE)) == (id, __version__) and pending(root) is None
    assert [entry["id"] for entry in records() if entry["path"] == str(root.resolve())] == [id]


def test_a_store_that_holds_another_workspaces_id_is_refused_though_init_trusted_the_folder_before_its_login(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = shelf(tmp_path, monkeypatch)
    made(root)
    ShelfStore.held[root.resolve()] = other = ShelfStore()
    other.set_state(ID_KEY, "another-workspace")
    assert CliRunner().invoke(main, ["secrets", "set", "shelf", "--workspace", str(root)],
                              input="shelf://wiki\n").exit_code == 0
    status = CliRunner().invoke(main, ["serve", "--once", "--workspace", str(root)])
    assert status.exit_code == 1 and "is not a workspace you trust" in status.output, status.output
    assert other.state(RELEASE) is None
