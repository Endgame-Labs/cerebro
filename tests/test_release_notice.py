"""`status`, `serve` and `version` say when a newer release is out, from what a check at most once a day kept. No test
here reaches the network: each fetch is a stand-in."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import httpx
import pytest
from click.testing import CliRunner
from test_status_failing import lay_out_workspace, status

from cerebro import latest
from cerebro.cli import main
from cerebro.fakes import MemoryStore

NOTICE = ("notice     cerebro 0.1.11 is out, you have 0.1.10: see https://github.com/Endgame-Labs/cerebro/releases/latest, "
          "then run cerebro upgrade")


@pytest.fixture
def checking(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The check on, this Cerebro 0.1.10, and the fetches asked for."""
    asked: list[str] = []
    monkeypatch.delenv(latest.OFF)
    monkeypatch.setattr(latest, "__version__", "0.1.10")
    monkeypatch.setattr(latest, "fetch", lambda: asked.append("fetch") or "0.1.11")
    return asked


def kept(version: str, age: float = 0) -> None:
    latest.cache().parent.mkdir(parents=True, exist_ok=True)
    latest.cache().write_text(json.dumps({"checked": time.time() - age, "version": version}))


def checks_done() -> None:
    for thread in threading.enumerate():
        if thread.name == "cerebro-latest":
            thread.join(15)


def test_a_newer_release_kept_is_said_once_and_an_equal_one_not(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, checking: list[str]) -> None:
    root = lay_out_workspace(tmp_path)
    kept("0.1.11")
    assert [line for line in status(monkeypatch, root, MemoryStore()).output.splitlines() if "is out" in line] == [NOTICE]
    assert "latest  0.1.11, checked " in CliRunner().invoke(main, ["version"]).output
    said: list[str] = []
    waits = iter([False, False, True])  # serve's check runs three days
    latest.watch(said.append, lambda seconds: next(waits))
    assert said == [NOTICE.removeprefix("notice     ")] and checking == []
    kept("0.1.10")
    assert "is out" not in status(monkeypatch, root, MemoryStore()).output


def test_a_check_that_fails_or_hangs_says_nothing_and_status_never_waits_for_it(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
        checking: list[str]) -> None:
    root = lay_out_workspace(tmp_path)
    kept("0.1.10", age=2 * latest.DAY)
    release, finished = threading.Event(), []

    def offline() -> str:
        release.wait(10)
        finished.append(True)
        raise httpx.ConnectError("no network")

    monkeypatch.setattr(latest, "fetch", offline)
    shown = status(monkeypatch, root, MemoryStore()).output
    assert finished == []  # status ended while its check still hung
    release.set()
    checks_done()
    assert finished == [True] and "is out" not in shown and "network" not in shown
    assert capsys.readouterr() == ("", "")
    assert latest.known()["version"] == "0.1.10" and not latest.stale()  # the failed check counts as the day's


def test_the_variable_turns_the_check_and_the_notice_off(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, checking: list[str]) -> None:
    monkeypatch.setenv(latest.OFF, "1")
    root = lay_out_workspace(tmp_path)
    kept("0.1.11", age=2 * latest.DAY)
    shown = status(monkeypatch, root, MemoryStore()).output
    checks_done()
    assert "is out" not in shown and checking == []
    assert "latest" not in CliRunner().invoke(main, ["version"]).output
