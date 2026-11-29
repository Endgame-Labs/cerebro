"""The first run's live check, on the stand-ins its `--fake` runs: it shows the late round's list as `--plain` does
and says what it decided there, on both of its runs."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

CHECKS = Path(__file__).resolve().parents[1] / "checks"


def test_the_fake_run_passes_and_shows_the_late_list_and_what_it_decided_on_both_runs(
        capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.syspath_prepend(str(CHECKS))
    monkeypatch.setattr(sys, "argv", ["live_first_run.py", "--fake"])
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    import live_first_run

    assert live_first_run.main() == 0
    out = capsys.readouterr().out
    assert out.count("[x] Brightwater Logistics  accounts") == 2  # the call sits under its account
    assert out.count(": late list: ") == 2
    assert "chosen    two declined: 2 ticked, 3 unticked under 2 lines" in out
    assert out.rstrip().endswith("PASS")
