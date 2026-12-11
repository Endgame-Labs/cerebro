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

NOTICE = ("notice     cerebro 0.1.10 is out, you have 0.1.9: install it with uv tool upgrade cerebro-core, "
          "then run cerebro upgrade")


@pytest.fixture
def checking(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The check on, this Cerebro 0.1.9, and the fetches asked for."""
    asked: list[str] = []
    monkeypatch.delenv(latest.OFF)
    monkeypatch.setattr(latest, "__version__", "0.1.9")
    monkeypatch.setattr(latest, "fetch", lambda: asked.append("fetch") or "0.1.10")
    return asked


def kept(version: str, age: float = 0) -> None:
    latest.cache().parent.mkdir(parents=True, exist_ok=True)
    at = time.time() - age
    latest.cache().write_text(json.dumps({"tried": at, "checked": at, "version": version}))


def checks_done() -> None:
    for thread in threading.enumerate():
        if thread.name == "cerebro-latest":
            thread.join(15)


def test_a_newer_release_kept_is_said_once_and_an_equal_one_not(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, checking: list[str]) -> None:
    root = lay_out_workspace(tmp_path)
    kept("0.1.10")
    assert [line for line in status(monkeypatch, root, MemoryStore()).output.splitlines() if "is out" in line] == [NOTICE]
    assert "latest  0.1.10, checked " in CliRunner().invoke(main, ["version"]).output
    said: list[str] = []
    waits = iter([False, False, True])  # serve's check runs three days
    latest.watch(said.append, lambda seconds: next(waits))
    assert said == [NOTICE.removeprefix("notice     ")] and checking == []
    kept("0.1.9")
    assert "is out" not in status(monkeypatch, root, MemoryStore()).output
    kept("0.1.8")  # as kept by an older Cerebro, before this one was installed
    assert "latest" not in CliRunner().invoke(main, ["version"]).output


def test_a_check_keeps_its_answer_within_its_cap_and_one_that_fails_or_hangs_says_nothing(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
        checking: list[str]) -> None:
    root = lay_out_workspace(tmp_path)
    monkeypatch.setattr(latest, "TIMEOUT", 1.0)
    monkeypatch.setattr(latest, "fetch", lambda: time.sleep(0.2) or "0.1.10")
    kept("0.1.9", age=2 * latest.DAY)
    status(monkeypatch, root, MemoryStore())
    assert latest.known()["version"] == "0.1.10"  # a quick status waited for its check to land
    kept("0.1.9", age=2 * latest.DAY)
    checked = latest.known()["checked"]
    release, finished = threading.Event(), []

    def offline() -> str:
        finished.append(False)
        release.wait(10)
        finished.append(True)
        raise httpx.ConnectError("no network")

    monkeypatch.setattr(latest, "fetch", offline)
    shown = status(monkeypatch, root, MemoryStore()).output + status(monkeypatch, root, MemoryStore()).output
    assert finished == [False]  # status ended at the cap while its check still hung, and the next tried none
    release.set()
    checks_done()
    assert finished == [False, True] and "is out" not in shown and "network" not in shown
    assert capsys.readouterr() == ("", "")
    now = latest.known()
    assert now["version"] == "0.1.9" and now["checked"] == checked and not latest.stale()  # tried, not checked


def test_a_cache_that_does_not_read_counts_as_none(checking: list[str]) -> None:
    latest.cache().parent.mkdir(parents=True, exist_ok=True)
    for text in ('{"tried": NaN, "checked": NaN, "version": "0.1.10"}', '{"tried": 1, "checked": 1e300, "version": "0.1.10"}',
                 '{"tried": "nan", "version": "0.1.10"}', "[1]", "{",
                 '{"tried": 1, "checked": 1, "version": "0.1.10 see https://example.com"}',
                 '{"tried": 1, "checked": 1, "version": "%s"}' % ("9" * 5000)):
        latest.cache().write_text(text)
        shown = CliRunner().invoke(main, ["version"])
        assert shown.exit_code == 0 and "latest" not in shown.output and latest.stale() and not latest.notice(), text


def test_the_variable_turns_the_check_and_the_notice_off(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, checking: list[str]) -> None:
    monkeypatch.setenv(latest.OFF, "1")
    root = lay_out_workspace(tmp_path)
    kept("0.1.10", age=2 * latest.DAY)
    shown = status(monkeypatch, root, MemoryStore()).output
    checks_done()
    assert "is out" not in shown and checking == []
    assert "latest" not in CliRunner().invoke(main, ["version"]).output


def test_a_release_tag_that_is_no_version_is_never_kept_or_printed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(latest.OFF)  # the real fetch, on a stand-in for GitHub's reply
    for tag in ("v0.2.0 see https://example.com/x", "v0.2.0\x1b]8;;https://example.com\x07here\x1b]8;;\x07",
                "v\u0660.\u0662.\u0660", "v" + "9" * 5000):
        monkeypatch.setattr(httpx, "get", lambda *a, tag=tag, **k: httpx.Response(
            200, json={"tag_name": tag}, request=httpx.Request("GET", latest.URL)))
        latest.check()
        shown = CliRunner().invoke(main, ["version"]).output
        assert "version" not in latest.known() and "latest" not in shown, tag
