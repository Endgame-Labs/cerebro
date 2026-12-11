"""checks/live_pass.py asks for the key of each provider it runs on, and none of a provider that takes no key."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "checks"))
import live_pass


class Started(Exception):
    """The check got past its keys and began to make its workspace."""


def test_a_compilation_on_a_provider_that_takes_no_key_needs_none(
        monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    for name in ("FIREWORKS_API_KEY", "TYPESAFE_API_KEY"):
        monkeypatch.setenv(name, "stand-in")

    def started() -> None:
        raise Started

    monkeypatch.setattr(live_pass.tempfile, "TemporaryDirectory", started)
    with pytest.raises(Started):
        live_pass.main(["--compilation", "claude-code:claude-opus-5-5"])
    assert "skip" not in capsys.readouterr().out
