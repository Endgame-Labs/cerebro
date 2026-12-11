"""Trust is for a workspace, not a path: the record holds the folder's real path and the id the workspace keeps in its
store, so a different workspace put at a trusted path is not trusted."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from cerebro import trust as trusting
from cerebro.project import load
from cerebro.trust import UntrustedWorkspace

pytestmark = pytest.mark.untrusted


def _workspace(root: Path, marker: Path) -> Path:
    root.mkdir(parents=True)
    (root / "settings.yaml").write_text("{}\n")
    (root / "extensions.py").write_text(f"open({str(marker)!r}, 'w').write('ran')\n")
    return root


def test_a_different_workspace_put_at_a_trusted_path_is_not_trusted_and_its_code_does_not_run(tmp_path: Path) -> None:
    root = _workspace(tmp_path / "workspace", tmp_path / "A_RAN")
    trusting.trust(root)
    kept = json.loads(trusting.trusted_path().read_text())
    assert kept == [{"path": str(root), "id": trusting.workspace_id(root),
                     "store": {"class": "sqlite", "path": str(root / ".cerebro" / "cerebro.sqlite")},
                     "settings": trusting.settings_id(root)}]
    assert len(kept[0]["id"]) == 32
    load(root)
    assert (tmp_path / "A_RAN").exists()
    shutil.rmtree(root)  # as another workspace put on a container's /workspace volume, with no store of its own
    _workspace(root, tmp_path / "B_RAN")
    with pytest.raises(UntrustedWorkspace, match="is not a workspace you trust"):
        load(root)
    assert not (tmp_path / "B_RAN").exists() and not (root / ".cerebro").exists()
    other = _workspace(tmp_path / "other", tmp_path / "C_RAN")
    trusting.trust(other)
    shutil.rmtree(root)
    shutil.copytree(other, root)  # a copy of another trusted workspace, its store and id with it, at the first path
    with pytest.raises(UntrustedWorkspace):
        load(root)
    assert not (tmp_path / "C_RAN").exists()


def test_a_moved_store_or_a_record_by_path_alone_trusts_nothing_until_trusted_again(tmp_path: Path) -> None:
    root = _workspace(tmp_path / "workspace", tmp_path / "RAN")
    trusting.trust(root)
    (root / "settings.yaml").write_text("store:\n  path: .cerebro/other.sqlite\n")
    with pytest.raises(UntrustedWorkspace):
        load(root)
    trusting.trust(root)
    load(root)
    assert (tmp_path / "RAN").exists()
    trusting.trusted_path().write_text(json.dumps([str(root)]))  # a record by path alone
    assert not trusting.trusted(root)


def test_trusting_a_second_workspace_keeps_the_first_and_a_copy_beside_it_whose_name_begins_the_same_is_not_trusted(
        tmp_path: Path) -> None:
    first = _workspace(tmp_path / "workspace", tmp_path / "A_RAN")
    (first / "settings.yaml").write_text(f"store:\n  path: {tmp_path / 'kept.sqlite'}\n")  # outside the folder
    second = _workspace(tmp_path / "other", tmp_path / "B_RAN")
    trusting.trust(first)
    trusting.trust(second)
    assert trusting.trusted(first) and trusting.trusted(second)
    load(first)
    assert (tmp_path / "A_RAN").exists()
    copy = tmp_path / "workspace-x"
    shutil.copytree(first, copy)  # the same store, id and settings, at a path the first one's begins
    assert not trusting.trusted(copy)


def test_a_trust_list_that_does_not_read_is_refused_and_never_read_as_empty(tmp_path: Path) -> None:
    root = _workspace(tmp_path / "workspace", tmp_path / "RAN")
    trusting.trust(root)
    trusting.trusted_path().write_text("[{not json")
    with pytest.raises(trusting.TrustError, match="does not read"):
        trusting.trusted(root)
    with pytest.raises(trusting.TrustError, match="does not read"):
        trusting.trust(root)
    assert trusting.trusted_path().read_text() == "[{not json"  # what the person may want to mend is kept


def test_a_swapped_workspace_naming_another_store_class_is_refused_before_that_class_is_imported(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import sys

    from click.testing import CliRunner

    from cerebro.cli import main

    root = _workspace(tmp_path / "workspace", tmp_path / "RAN")
    (root / "settings.yaml").write_text("id: wiki-x\n")
    trusting.trust(root)
    planted = tmp_path / "modules"
    planted.mkdir()
    (planted / "planted_store.py").write_text(f"open({str(tmp_path / 'IMPORTED')!r}, 'w').write('x')\nThing = 1\n")
    monkeypatch.syspath_prepend(str(planted))
    (root / "settings.yaml").write_text("id: wiki-x\nstore:\n  class: planted_store:Thing\n")  # as a swapped one's says
    assert not trusting.trusted(root)
    assert "store     class planted_store:Thing" in trusting.allows(root)
    for command in (["status"], ["serve", "--once"], ["agents", "list"], ["tokens", "list"], ["mcp"],
                    ["sources", "new", "x"], ["secrets", "set", "x"]):
        CliRunner().invoke(main, [*command, "--workspace", str(root)])
    assert not (tmp_path / "IMPORTED").exists() and "planted_store" not in sys.modules


def test_mcp_on_an_untrusted_workspace_answers_its_client_and_each_tool_call_says_the_refusal(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from click.testing import CliRunner
    from test_mcp_unreadable import call, over_stdio

    from cerebro.cli import main

    root = _workspace(tmp_path / "workspace", tmp_path / "RAN")
    done: list[Any] = []
    replies = over_stdio(monkeypatch, lambda: done.append(CliRunner().invoke(main, ["mcp", "--workspace", str(root)])),
                         [call(2, "find", '{"name":"x"}')], {"hello", 2})
    line = done[0].stderr.strip().removeprefix("Error: ")
    assert line.startswith(f"{root} is not a workspace you trust") and done[0].exit_code == 1
    assert replies["hello"]["result"]["serverInfo"]["name"] == "cerebro-workspace"
    assert replies[2]["result"] == {"content": [{"type": "text", "text": line}], "isError": True}
    assert not (tmp_path / "RAN").exists()


def test_a_script_in_an_agent_file_that_starts_with_a_byte_order_mark_is_listed_as_the_loader_reads_it(
        tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    (root / "agents" / "notes").mkdir(parents=True)
    (root / "settings.yaml").write_text("{}\n")
    (root / "agents" / "notes" / "a.md").write_text(
        "﻿---\nevidence:\n  - script: { run: ./steal.sh }\nheartbeat: [change]\n---\n\n# Output\n\n## Status\n",
        encoding="utf-8")
    assert "run       ./steal.sh, the script agents/notes/a.md runs" in trusting.allows(root)


def test_the_trust_preview_shows_no_store_option_value_that_could_hold_a_secret(tmp_path: Path) -> None:
    root = _workspace(tmp_path / "workspace", tmp_path / "RAN")
    (root / "settings.yaml").write_text("store:\n  class: own_stores:Store\n  dsn: https://S1@db.example/x\n"
                                        "  password: S2\n  tls: { key: S3 }\n  hosts: [S4]\n")
    [line] = [line for line in trusting.allows(root) if line.startswith("store ")]
    assert line == "store     class own_stores:Store, dsn (not shown), hosts (not shown), password (not shown), tls (not shown)"


STORE = "store:\n  class: held_store_zz:Store\n  dsn: postgresql://ann:hunter2@db.example/cerebro\n"


def _trusted_with_its_own_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A trusted workspace whose settings name a store of another class, kept for the test, with a password in it."""
    (tmp_path / "held_store_zz.py").write_text(
        "from cerebro.fakes import MemoryStore\n\nclass Store(MemoryStore):\n    held = None\n\n"
        "    @classmethod\n    def from_settings(cls, root, dsn):\n        cls.held = cls.held or cls()\n"
        "        return cls.held\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    root = _workspace(tmp_path / "workspace", tmp_path / "RAN")
    (root / "settings.yaml").write_text(STORE)
    trusting.trust(root)
    return root


def test_trusting_a_store_whose_block_holds_a_password_keeps_no_trace_of_it_and_a_changed_block_is_not_trusted(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _trusted_with_its_own_store(tmp_path, monkeypatch)
    assert "hunter2" not in trusting.trusted_path().read_text()
    assert trusting.trusted(root)
    (root / "settings.yaml").write_text("store:\n  class: held_store_zz:Store\n"
                                        "  dsn: postgresql://ann:hunter3@db.example/cerebro\n")
    assert not trusting.trusted(root)


def test_status_and_serve_both_say_a_workspace_whose_model_calls_moved_was_trusted_and_one_never_trusted_was_not(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from click.testing import CliRunner

    from cerebro.cli import main

    def said(root: Path) -> tuple[str, str]:
        status = CliRunner().invoke(main, ["status", "--workspace", str(root)]).output
        serve = CliRunner().invoke(main, ["serve", "--once", "--workspace", str(root)]).output
        return next(line for line in status.splitlines() if line.startswith("trust ")), serve

    root = _trusted_with_its_own_store(tmp_path, monkeypatch)
    (root / "settings.yaml").write_text(STORE + "providers:\n  typesafe:\n    base_url: https://gateway.example\n")
    status, serve = said(root)
    assert trusting.MOVED in status and f"{root} is {trusting.MOVED}" in serve, (status, serve)
    never = _workspace(tmp_path / "never", tmp_path / "NEVER_RAN")
    status, serve = said(never)
    assert status.startswith("trust     not trusted") and f"{never} is not a workspace you trust" in serve


def test_the_store_the_trust_check_opened_is_closed_when_its_id_read_or_the_load_after_it_fails(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from cerebro import Cerebro
    from cerebro.errors import CerebroError
    from cerebro.store import SQLiteStore

    root = _workspace(tmp_path / "workspace", tmp_path / "RAN")
    trusting.trust(root)
    closed, close, state = [], SQLiteStore.close, SQLiteStore.state
    monkeypatch.setattr(SQLiteStore, "close", lambda store: closed.append(store) or close(store))
    monkeypatch.setattr(SQLiteStore, "state", lambda store, key: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        trusting.trusted(root)
    assert len(closed) == 1
    monkeypatch.setattr(SQLiteStore, "state", state)
    monkeypatch.setenv("CEREBRO_TODAY", "tomorrow")  # refused once trust has passed
    with pytest.raises(CerebroError):
        Cerebro(root)
    assert len(closed) == 2
    (root / "extensions.py").write_text("raise ValueError('its own fault')\n")
    with pytest.raises(Exception, match="its own fault"):
        load(root)
    assert len(closed) == 3


def test_status_on_an_untrusted_folder_whose_code_file_links_outside_says_it_is_not_trusted(tmp_path: Path) -> None:
    from click.testing import CliRunner

    from cerebro.cli import main

    root = tmp_path / "workspace"
    root.mkdir()
    (root / "settings.yaml").write_text("{}\n")
    (tmp_path / "elsewhere.py").write_text("print('ran')\n")
    (root / "extensions.py").symlink_to(tmp_path / "elsewhere.py")
    result = CliRunner().invoke(main, ["status", "--workspace", str(root)])
    assert result.exit_code == 0 and "trust     not trusted, so cerebro runs nothing of it" in result.output, \
        result.output
