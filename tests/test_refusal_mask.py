"""A refusal any command prints is masked with every value the workspace's secrets store holds, read for the purpose
when the workspace did not open, and is printed as it is when no store can be read: the refusal never fails for want
of one."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path

import click
import pytest
from click.testing import CliRunner
from test_masked_at_rest import LOGINS

from cerebro import Cerebro, cli, mcp
from cerebro import review as reviewing
from cerebro.cli import main
from cerebro.errors import CerebroError
from cerebro.fakes import FakeExtraction, FakeSecrets
from cerebro.mcp import Refusal

VALUE = "made-up-key-QZ7xV2pL9wK4"


def made(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CEREBRO_SECRETS_STORE", "file")
    assert CliRunner().invoke(main, ["init", str(root), "--extraction-daily-usd", "1"]).exit_code == 0
    kept = CliRunner().invoke(main, ["secrets", "set", "vault", "--workspace", str(root)], input=VALUE + "\n")
    assert kept.exit_code == 0, kept.output
    (root / "profile.md").write_text(f"---\nidentity:\n  email: [sam@quillmoor.example]\n  {VALUE}: [a]\n  {VALUE}: [b]\n"
                                     "---\n")


def test_a_refusal_that_quotes_a_stored_value_is_printed_masked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "ws"
    made(root, monkeypatch)
    done = CliRunner().invoke(main, ["status", "--workspace", str(root)])
    assert done.exit_code == 1, done.output
    assert "duplicate key" in done.output and VALUE not in done.output, done.output


def test_mcp_on_a_profile_that_gives_a_key_twice_starts_and_serves_with_no_part_of_a_stored_value_shown(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    root = tmp_path / "ws"
    made(root, monkeypatch)
    hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}
    done = CliRunner().invoke(main, ["mcp", "--workspace", str(root)], input=json.dumps(hello) + "\n")
    replies = [json.loads(line) for line in done.stdout.splitlines() if line.startswith("{")]
    assert done.exit_code == 0 and [reply["id"] for reply in replies if "result" in reply] == [1], done.output
    seen = done.output + caplog.text
    assert not any(window in seen for window in windows(VALUE)), seen


def test_a_refused_mcp_session_whose_reopen_fails_answers_its_line_masked_and_keeps_nothing_open(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "ws"
    made(root, monkeypatch)
    said = f"could not connect with {VALUE} \x1b]8;;https://example.com\x07here"
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "settings.yaml").write_text("timezone: UTC\n")
    served, closed = Cerebro(tmp_path / "other", trusted=True, extraction=FakeExtraction(), secrets=FakeSecrets()), []
    monkeypatch.setattr(served, "close", lambda: closed.append(Cerebro.close(served)))
    opens = iter([CerebroError("cerebro upgrade is running on this workspace"), RuntimeError(said), served])

    def opening(at: Path | None) -> Cerebro:
        if isinstance(opened := next(opens), Exception):
            raise opened
        return opened

    def serving_fails(workspace: Cerebro) -> object:
        raise RuntimeError(said)

    monkeypatch.setattr(cli, "open_workspace", opening)
    monkeypatch.setattr(mcp, "server", serving_fails)
    answered: list[str] = []
    left: list[object] = []  # what serving left open, seen while the session runs

    def serving(at: Path, line: str, reopen: Callable[[], object]) -> bool:  # two calls: it fails to open, then to serve
        for _ in range(2):
            with pytest.raises(Refusal) as refused:
                reopen()
            answered.append(str(refused.value))
        left.extend([bool(closed), served.reader])
        return False

    monkeypatch.setattr(mcp, "serve_refused", serving)
    CliRunner().invoke(main, ["mcp", "--workspace", str(root)])
    assert len(answered) == 2 and all("[secret]" in a and VALUE not in a and "\x1b" not in a for a in answered), answered
    assert left == [True, None]


def test_a_refused_mcp_session_reopened_while_its_facts_layer_does_not_open_stays_refused(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class Broken(FakeExtraction):
        def open(self) -> None:
            raise CerebroError("the facts layer does not open (its index is not a database)")

    root = tmp_path / "ws"
    made(root, monkeypatch)
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "settings.yaml").write_text("timezone: UTC\n")
    opens = iter([CerebroError("cerebro upgrade is running on this workspace"),
                  Cerebro(tmp_path / "other", trusted=True, extraction=Broken(), secrets=FakeSecrets())])

    def opening(at: Path | None) -> Cerebro:
        if isinstance(opened := next(opens), Exception):
            raise opened
        return opened

    answered: list[str] = []

    def serving(at: Path, line: str, reopen: Callable[[], object]) -> bool:
        try:
            reopen()
        except Refusal as refused:
            answered.append(str(refused))
        return False

    monkeypatch.setattr(cli, "open_workspace", opening)
    monkeypatch.setattr(mcp, "serve_refused", serving)
    CliRunner().invoke(main, ["mcp", "--workspace", str(root)])
    assert answered == ["the facts layer does not open (its index is not a database)"], answered


@pytest.mark.parametrize(("file", "name", "login", "secret"), LOGINS)
def test_a_refusal_that_quotes_a_secret_part_of_a_stored_login_is_printed_masked(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, file: str, name: str, login: str, secret: list[str]) -> None:
    root = tmp_path / "ws"
    monkeypatch.setenv("CEREBRO_SECRETS_STORE", "file")
    assert CliRunner().invoke(main, ["init", str(root), "--extraction-daily-usd", "1"]).exit_code == 0
    kept = CliRunner().invoke(main, ["secrets", "set", name, "--workspace", str(root)], input=login + "\n")
    assert kept.exit_code == 0, kept.output
    (root / "sources" / "notes.yaml").write_text(file)
    settings = root / "settings.yaml"
    if name == "postgres":  # the store the settings name, whose own login is kept under its name
        settings.write_text(settings.read_text() + "store:\n  class: postgres\n")
    for said in secret:  # a timezone that is no zone, which the refusal quotes
        settings.write_text(re.sub(r"(?m)^timezone:.*\n", "", settings.read_text()) + f"timezone: {json.dumps(said)}\n")
        done = CliRunner().invoke(main, ["status", "--workspace", str(root)])
        assert done.exit_code == 1 and "[secret]" in done.output and said not in done.output, done.output


def test_a_refusal_with_no_store_to_read_is_printed_as_it_is(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "ws"
    made(root, monkeypatch)
    (root / "settings.yaml").write_text("id: [not, an, id]\n" + (root / "settings.yaml").read_text())
    done = CliRunner().invoke(main, ["status", "--workspace", str(root)])
    assert done.exit_code != 0 and "Traceback" not in done.output, done.output


SPACED = ["two  spaces9x", "tab\tvalue77", "line\nbreak77", "  edge-spaces77  "]  # each as the store holds it


def windows(value: str) -> set[str]:
    """Every 6-character run of a value, as kept and with its whitespace folded as a line folds it."""
    out = set()
    for form in (value.strip(), " ".join(value.split())):
        out |= {form[n:n + 6] for n in range(len(form) - 5)}
    return out


def kept_spaced(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CEREBRO_SECRETS_STORE", "file")
    assert CliRunner().invoke(main, ["init", str(root), "--extraction-daily-usd", "1"]).exit_code == 0
    store = Cerebro(root, trusted=True).secrets
    assert store is not None
    for n, value in enumerate(SPACED):
        store.set(f"spaced{n}", value)


REFUSALS = {
    "a refusal of the app": lambda said: CerebroError(said),
    "what waits on a person": lambda said: reviewing.NotATerminal(said),
    "what is not built": lambda said: NotImplementedError(said),
    "a refusal of the command line": lambda said: click.ClickException(said),
    "a refusal that names a folder": lambda said: cli._Whole(said),
}


@pytest.mark.parametrize("kind", list(REFUSALS))
@pytest.mark.parametrize("value", SPACED)
def test_a_stored_value_with_runs_of_whitespace_is_masked_in_every_refusal(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str, value: str) -> None:
    root = tmp_path / "ws"
    kept_spaced(root, monkeypatch)

    @click.command()
    @click.option("--workspace", "root", type=click.Path(path_type=Path), default=None)
    @cli._refusing
    def refuse(root: Path | None) -> None:
        raise REFUSALS[kind](f"the key {value} is given twice")

    done = CliRunner().invoke(refuse, ["--workspace", str(root)])
    assert done.exit_code in (1, 2) and "is given twice" in done.output, done.output
    assert not any(window in done.output for window in windows(value)), done.output


@pytest.mark.parametrize("value", SPACED)
def test_a_duplicated_key_in_profile_md_that_is_a_stored_value_with_whitespace_is_masked(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    root = tmp_path / "ws"
    kept_spaced(root, monkeypatch)
    key = json.dumps(value)  # a quoted key holds the value's whitespace as it is
    (root / "profile.md").write_text(f"---\nidentity:\n  email: [sam@quillmoor.example]\n  {key}: [a]\n  {key}: [b]\n"
                                     "---\n")
    done = CliRunner().invoke(main, ["status", "--workspace", str(root)])
    assert done.exit_code == 1 and "duplicate key" in done.output, done.output
    assert not any(window in done.output for window in windows(value)), done.output
