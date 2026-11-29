"""The live check of the curators carrying out what a caller accepted, on the stand-ins its `--fake` runs: each of
its seven asks is read as carried out as asked, and an id a curator names on another article is read as named
wrongly."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

CHECKS = Path(__file__).resolve().parents[1] / "checks"


def test_the_fake_run_reads_each_proposal_carried_out_and_a_wrong_id_as_wrong(
        capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.syspath_prepend(str(CHECKS))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    import live_applies

    from cerebro import fakes

    real = fakes.ScriptedRun

    def archive_named_elsewhere(reply: object, calls: list) -> object:
        wrong = [("archive", {"article": "accounts/kestrel-foods", "reason": "x", "proposals": c[1]["proposals"]})
                 for c in calls if c[0] == "archive"]
        scripted = real(reply, wrong + calls)
        made = scripted.run

        def in_one_turn(*args: object, **kwargs: object) -> object:  # every call first, then the replies, in order
            done = made(*args, **kwargs)
            return replace(done, transcript=[e for e in done.transcript if e.role != "tool"]
                           + [e for e in done.transcript if e.role == "tool"])

        scripted.run = in_one_turn  # type: ignore[method-assign]
        return scripted

    monkeypatch.setattr(fakes, "ScriptedRun", archive_named_elsewhere)
    assert live_applies.main(["--fake", "--runs", "1"]) == 0
    out = capsys.readouterr().out
    assert out.count("carried out 1/1, as asked 1/1") == 6, out  # all but the ask of an account that had one
    assert "ids named wrongly: 1" in out
    assert "no second article for the account that had one: 1/1" in out
    assert "after the split, the learned key on the right article: 1/1" in out
    assert out.rstrip().endswith("PASS")
