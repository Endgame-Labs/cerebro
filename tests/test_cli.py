"""The command line: `init` makes a workspace, each command calls the app object and prints, a refusal is one line,
and no command looks in a folder above the workspace."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import slow_models
from click.testing import CliRunner, Result
from conftest import keyed
from test_thin_path import WEEKLY

import cerebro.trust
from cerebro import Cerebro, cli, scaffold
from cerebro.agent import Agent, Budget
from cerebro.cli import main
from cerebro.evidence import Evidence
from cerebro.facts import FactoidExtraction
from cerebro.fakes import FakeExtraction, FakeSecrets, ScriptedRun
from cerebro.run import AgentRun, Run
from cerebro.shown import shown
from cerebro.trust import trust


def test_serve_once_prints_each_failure_and_exits_1_when_nothing_was_written(tmp_path: Path) -> None:
    (tmp_path / "agents" / "reports").mkdir(parents=True)
    (tmp_path / "agents" / "reports" / "weekly.md").write_text(WEEKLY)
    (tmp_path / "agents" / "reports" / "broken.md").write_text("no front matter")
    (tmp_path / "settings.yaml").write_text("budget: { extraction_daily_usd: 20, compilation_daily_usd: 20 }\n")
    result = CliRunner().invoke(main, ["serve", "--once", "--workspace", str(tmp_path)])
    assert result.exit_code == 1, result.output
    lines = result.output.splitlines()
    assert any("agents/reports/broken.md" in line for line in lines)
    assert any(line.startswith("failed") and "reports/weekly" in line and "run cerebro secrets set fireworks" in line
               for line in lines)  # no key for its model: refused in one line before any run starts
    assert "ran       reports/weekly: failed" in lines  # and said once


def test_agents_run_and_compile_without_a_model_key_refuse_in_one_line_before_any_run(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "agents" / "reports").mkdir(parents=True)
    (tmp_path / "agents" / "reports" / "weekly.md").write_text(WEEKLY)
    (tmp_path / "settings.yaml").write_text("{}\n")
    for args in (["agents", "run", "reports/weekly"], ["compile", "--article", "reports/weekly"],
                 ["compile", "--article", "reports"]):
        result = CliRunner().invoke(main, [*args, "--workspace", str(tmp_path)])
        assert result.exit_code == 1 and "Traceback" not in result.output, result.output
        assert result.output.strip().splitlines() == [
            ("Error: agents/reports/weekly.md runs on fireworks glm-5p3, and no key for it is kept or set: run cerebro "
            "secrets set fireworks, or export FIREWORKS_API_KEY")]
    # a part on a model of its own needs that model's key too, though its article's model has one
    monkeypatch.setenv("FIREWORKS_API_KEY", "fw-stand-in")
    (tmp_path / "agents" / "reports" / "subagents").mkdir()
    (tmp_path / "agents" / "reports" / "subagents" / "risks.md").write_text(
        "---\nmodel: { provider: openai, model: gpt-5.5 }\n---\n\nName the risks.\n\n# Output\n\n## Risks\n")
    (tmp_path / "agents" / "reports" / "weekly.md").write_text(WEEKLY.replace("---\n\n", "subagents: [risks]\n---\n\n"))
    result = CliRunner().invoke(main, ["agents", "run", "reports/weekly", "--workspace", str(tmp_path)])
    assert result.exit_code == 1 and result.output.strip().splitlines() == [
        ("Error: agents/reports/subagents/risks.md runs on openai gpt-5.5, and no key for it is kept or set: run "
         "cerebro secrets set openai, or export OPENAI_API_KEY")], result.output


def test_agents_run_and_compile_whose_facts_layer_does_not_open_refuse_in_its_line_before_anything(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import functools

    from test_facts import ScriptedModels

    from cerebro.facts import FactoidExtraction

    def refuse(*args: object, **kwargs: object) -> None:
        raise PermissionError("not yours")

    (tmp_path / "agents" / "things").mkdir(parents=True)
    (tmp_path / "agents" / "things" / "article.md").write_text(
        "---\nevidence:\n  - facts: { about: this }\n---\n\n# Instructions\n\nSum up the thing.\n")
    (tmp_path / "settings.yaml").write_text("{}\n")
    keyed(tmp_path, "things/alder", {"thing": ["Alder"]})
    monkeypatch.setattr("cerebro.app.FactoidExtraction", functools.partial(FactoidExtraction, client=ScriptedModels()))
    monkeypatch.setattr("factoid.Factoid", refuse)
    monkeypatch.setenv("FIREWORKS_API_KEY", "fw-stand-in")  # no run is refused for want of a key
    for args in (["agents", "run", "things/article"], ["compile", "--article", "things/alder"],
                 ["compile", "--dry-run", "--article", "things/alder"]):
        result = CliRunner().invoke(main, [*args, "--workspace", str(tmp_path)])
        assert result.exit_code == 1 and result.output.strip().splitlines() == ["Error: not yours"], result.output


def test_a_named_workspace_folder_must_hold_settings_and_is_never_looked_for_above(tmp_path: Path) -> None:
    (tmp_path / "settings.yaml").write_text("{}\n")
    (tmp_path / "extensions.py").write_text("raise SystemExit('the parent ran')\n")
    (tmp_path / "child").mkdir()
    result = CliRunner().invoke(main, ["serve", "--once", "--workspace", str(tmp_path / "child")])
    assert result.exit_code == 1
    assert "child is not a workspace (no settings.yaml in it)" in result.output
    assert not (tmp_path / ".cerebro").exists()


BROKEN = [  # (settings.yaml, extensions.py, the culprit the one line must name)
    ("compile: { concurrency: lots }\n", "", "compile.concurrency"),
    ("models:\n  compilation: { provider: fireworks }\n", "", "models.extraction"),
    ("models: {}\nmodels: {}\n", "", "models"),
    ("{}\n", "from cerebro import agent_tool\n\n@agent_tool\ndef bare(x: int) -> int:\n    return x\n", "bare"),
]


def test_a_workspace_that_does_not_load_prints_one_line_naming_the_culprit(tmp_path: Path) -> None:
    for n, (settings, extension, culprit) in enumerate(BROKEN):
        root = tmp_path / f"workspace-{n}"
        root.mkdir()
        (root / "settings.yaml").write_text(settings)
        if extension:
            (root / "extensions.py").write_text(extension)
            trust(root)
        result = CliRunner().invoke(main, ["serve", "--once", "--workspace", str(root)])
        assert result.exit_code == 1 and len(result.output.strip().splitlines()) == 1, result.output
        assert culprit in result.output and "Traceback" not in result.output


def test_a_cerebro_today_that_is_no_date_stops_a_command_in_one_line(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "settings.yaml").write_text("{}\n")
    monkeypatch.setenv("CEREBRO_TODAY", "tomorrow")
    result = CliRunner().invoke(main, ["serve", "--once", "--workspace", str(tmp_path)])
    assert result.exit_code == 1, result.output
    assert result.output.strip() == "Error: CEREBRO_TODAY is 'tomorrow': write a date such as 2026-11-20"


def test_mcp_serves_over_standard_input_and_output(tmp_path: Path) -> None:
    (tmp_path / "settings.yaml").write_text("{}\n")
    result = CliRunner().invoke(main, ["mcp", "--help"])
    assert result.exit_code == 0 and "standard input and output" in result.output
    outside = CliRunner().invoke(main, ["mcp", "--workspace", str(tmp_path / "none")])
    assert outside.exit_code == 1 and "not a workspace" in outside.output


def test_mcp_on_a_settings_file_that_does_not_check_serves_its_refusal_with_an_environment_key_masked_before_the_cut(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from test_mcp_unreadable import call, over_stdio

    from cerebro.shown import LINE_CAP

    key = "sk-ant-made-up-QZ7xV2pL9wK4"
    monkeypatch.setenv("ANTHROPIC_API_KEY", key)
    before = "x" * (LINE_CAP - len("settings.yaml: line 1: timezone is '") - 10)  # the cut falls inside the key
    (tmp_path / "settings.yaml").write_text(f"timezone: {before}{key}\n")
    done: list[Result] = []
    replies = over_stdio(monkeypatch, lambda: done.append(CliRunner().invoke(main, ["mcp", "--workspace", str(tmp_path)])),
                         [call(2, "find", '{"name":"x"}')], {"hello", 2})
    line = done[0].stderr.strip().removeprefix("Error: ")
    assert line.startswith("settings.yaml: line 1: timezone is ") and done[0].exit_code == 1
    assert not any(key[n:n + 6] in line for n in range(len(key) - 5)), line[-80:]
    assert replies[2]["result"] == {"content": [{"type": "text", "text": line}], "isError": True}


def test_mcp_whose_store_refuses_its_first_read_answers_the_client_with_the_stores_line(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from test_mcp_unreadable import call, over_stdio

    from cerebro.fakes import MemoryStore
    from cerebro.store import SchemaError

    class Lost(MemoryStore):  # a store that opens, then finds none of its tables
        def state(self, key: str) -> Any:
            raise SchemaError("the store can't find its tables")

    (tmp_path / "settings.yaml").write_text("{}\n")
    def lost() -> Cerebro:
        return Cerebro(tmp_path, trusted=True, store=Lost(), extraction=FakeExtraction(), secrets=FakeSecrets())

    opened, closed = lost(), []
    monkeypatch.setattr(opened, "close", lambda: closed.append(Cerebro.close(opened)))
    opens = iter([opened])  # the first open, then a fresh one for each call that opens it again
    monkeypatch.setattr(cli, "open_workspace", lambda root: next(opens, None) or lost())
    done: list[Result] = []
    replies = over_stdio(monkeypatch, lambda: done.append(CliRunner().invoke(main, ["mcp", "--workspace", str(tmp_path)])),
                         [call(2, "find", '{"name":"x"}')], {"hello", 2})
    assert replies[2]["result"] == {"content": [{"type": "text", "text": "the store can't find its tables"}],
                                    "isError": True}, done
    assert closed, "the workspace that refused was left open"


def test_mcp_whose_workspace_fails_to_open_with_an_unexpected_error_answers_nothing_and_fails_loud(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(root: Path | None) -> Cerebro:
        raise RuntimeError("a fault no refusal names")

    monkeypatch.setattr(cli, "open_workspace", broken)
    hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}
    done = CliRunner().invoke(main, ["mcp", "--workspace", str(tmp_path)], input=json.dumps(hello) + "\n")
    assert isinstance(done.exception, RuntimeError) and done.stdout == "", done.output


def test_mcp_or_serve_whose_facts_layer_does_not_open_writes_nothing_before_it_fails(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from test_tokens import taken_port

    from cerebro.fakes import MemoryStore

    class Broken(FakeExtraction):
        def open(self) -> None:
            raise RuntimeError("its index does not open")

    (tmp_path / "settings.yaml").write_text("{}\n")
    store = MemoryStore()
    monkeypatch.setattr(cli, "open_workspace", lambda root: Cerebro(tmp_path, trusted=True, store=store,
                                                                    extraction=Broken(), secrets=FakeSecrets()))
    hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}
    taken_port(monkeypatch)  # serve takes no real port, and serves nothing should it pass the open
    monkeypatch.setattr("cerebro.mcp.serve", lambda *args, **kwargs: None)
    for args in (["mcp"], ["serve"]):
        done = CliRunner().invoke(main, [*args, "--workspace", str(tmp_path)], input=json.dumps(hello) + "\n")
        assert done.exit_code != 0 and store.cursor() == 0, (args, done.output)


def test_a_retract_or_a_decide_whose_facts_layer_does_not_open_refuses_in_its_line_and_writes_nothing(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from cerebro import Caller
    from cerebro.errors import CerebroError
    from cerebro.fakes import MemoryStore
    from cerebro.records import Proposal, propose, told_landed

    class Broken(FakeExtraction):
        def open(self) -> None:
            raise CerebroError("the facts layer does not open (its index is not a database)")

    (tmp_path / "settings.yaml").write_text("{}\n")
    store = MemoryStore()
    told = Cerebro(tmp_path, trusted=True, store=store, extraction=FakeExtraction(), secrets=FakeSecrets()).tell(
        Caller("you", "person"), "Vega moved the review to Friday.", as_="fact").record
    told_landed(store)
    propose(store, Proposal("p_1", "article.archive", "things/vega", Caller("things/curator", "agent"),
                            "2026-12-10T09:00:00Z", reason="gone quiet"))
    monkeypatch.setattr(cli, "open_workspace", lambda root: Cerebro(tmp_path, trusted=True, store=store,
                                                                    extraction=Broken(), secrets=FakeSecrets()))
    before = store.cursor()
    for asked in (["retract", "--json", json.dumps({"id": told})], ["decide", "--json", '{"accept": ["p_1"]}']):
        done = CliRunner().invoke(main, ["tools", *asked, "--workspace", str(tmp_path)])
        assert done.output == "Error: the facts layer does not open (its index is not a database)\n", done.output
        assert store.cursor() == before, asked


def test_a_bare_serve_runs_the_current_folder_and_never_one_above(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "settings.yaml").write_text("{}\n")
    (tmp_path / "extensions.py").write_text("raise SystemExit('the parent ran')\n")
    (tmp_path / "child").mkdir()
    monkeypatch.chdir(tmp_path / "child")
    result = CliRunner().invoke(main, ["serve", "--once"])
    assert result.exit_code == 1 and "child is not a workspace" in result.output and "--workspace" in result.output
    monkeypatch.chdir(tmp_path)
    (tmp_path / "extensions.py").unlink()
    loaded = CliRunner().invoke(main, ["serve", "--once"])
    assert loaded.output.splitlines()[0] == f"workspace {tmp_path.resolve()}"


# -- init, then every command, through click's test runner, on stand-ins for the model and the facts layer ----------

NOTE = "Date: 2026-11-10\n\nThe launch review moved to March 3.\n\nVega leads the review.\n"
WEEKLY_AGENT = """\
---
evidence:
  - query: { from: facts, source: local }   # the facts of every note
heartbeat: [manual]
---

Summarize the team's notes.

# Output

## Summary
"""


def _cites_each_fact(prompt: str) -> dict[str, str]:
    facts = re.findall(r"\[\^(fact_\w+)\] ([^(\n]+)", prompt)
    return {"Summary": " ".join(f"{text.strip()} [^{fid}]" for fid, text in facts) or "Nothing yet."}


class EachHeading(AgentRun):
    """The scripted model, writing each heading the agent's `# Output` names, each citing every fact it was given;
    the accounts curator admits Acme Corp, naming the proposals of its list it carries out."""

    def run(self, agent: Agent, evidence: list[Evidence], tools: list[Callable[..., Any]], budget: Budget) -> Run:
        headings = agent.output or ["Summary"]
        yes = [item.key.removeprefix("proposal:") for entry in evidence for item in entry.items
               if item.key.startswith("proposal:")]
        admit = [("admit", {"article": "accounts/acme-corp",
                            "frontmatter": {"title": "Acme Corp", "identity": {"domain": ["acme.example"]}},
                            "reason": "a note names it"}
                  | ({"proposals": yes} if yes else {}))]
        write = ScriptedRun(lambda prompt: {h: _cites_each_fact(prompt)["Summary"] for h in headings},
                            calls=admit if agent.id == "accounts/curator" else [])
        return write.run(agent, evidence, tools, budget)


@pytest.fixture
def stand_ins(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every command's app object runs the scripted model and the stand-in facts layer."""
    extraction = FakeExtraction()  # one facts layer for every command, as one workspace's would be
    now = lambda: datetime(2026, 11, 18, 9, tzinfo=UTC)
    monkeypatch.setattr(cli, "open_workspace", lambda root: Cerebro(root, agent_run=EachHeading(),
                                                                extraction=extraction, clock=now))
    monkeypatch.delenv("FIREWORKS_API_KEY", raising=False)


def run(*args: str) -> Result:
    return CliRunner().invoke(main, list(args))


def test_serve_refuses_approve_suggested_without_once_and_names_the_command_that_takes_it(tmp_path: Path) -> None:
    refused = run("serve", "--approve-suggested", "--workspace", str(tmp_path))
    assert refused.exit_code == 1, refused.output
    assert ("--approve-suggested acts on the first run's list only with --once: run cerebro serve --once "
            "--approve-suggested") in refused.output


def test_serve_once_with_every_agent_file_refused_says_the_refusals_and_not_to_write_one(tmp_path: Path,
                                                                                         stand_ins: None) -> None:
    workspace = tmp_path / "workspace"
    assert run("init", str(workspace), "--extraction-daily-usd", "1").exit_code == 0
    (workspace / "agents" / "reports").mkdir(parents=True)
    (workspace / "agents" / "reports" / "weekly.md").write_text("---\ntools: [qurey]\n---\n\nWrite it.\n")
    passed = run("serve", "--once", "--workspace", str(workspace))
    assert "refused   agents/reports/weekly.md: tool qurey" in passed.output, passed.output
    assert "write one" not in passed.output


def _on_factoid(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, int]]:
    """Each command's workspace runs Factoid as it ships, its models stood in for at HTTP: what each counted."""
    calls: list[dict[str, int]] = []

    def opened(root: Path | None) -> Cerebro:
        workspace = Cerebro(root)
        calls.append(slow_models.install(workspace, 0))
        return workspace

    monkeypatch.setattr("cerebro.app.FactoidExtraction", FactoidExtraction)
    monkeypatch.setattr(cli, "open_workspace", opened)
    return calls


def test_with_no_decision_key_a_pass_and_a_tell_make_no_model_call_and_say_so_once_and_a_facts_search_runs(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace = tmp_path / "workspace"
    assert run("init", str(workspace), "--extraction-daily-usd", "5").exit_code == 0
    for name in ("kickoff", "review"):
        (workspace / "local" / f"{name}.md").write_text(NOTE)
    calls = _on_factoid(monkeypatch)
    monkeypatch.setenv("FIREWORKS_API_KEY", "fw-test-key")  # the extraction model's key, and none for the decision's
    distilled = run("distill", "--workspace", str(workspace))
    assert distilled.output.count("cerebro secrets set typesafe") == 1, distilled.output
    told = run("tools", "tell", "--json", '{"text": "Vega leads the review.", "as": "fact"}', "--workspace",
               str(workspace))
    assert told.exit_code == 0 and "cerebro secrets set typesafe" in told.output, told.output
    assert sum(c["n"] for c in calls) == 0
    searched = run("tools", "query", "--json", '{"from": "facts", "matching": "launch date"}', "--workspace",
                   str(workspace))  # a search embeds its words, and needs no decision model
    assert searched.exit_code == 0, searched.output


def test_a_key_kept_in_the_secrets_store_counts_and_with_the_extraction_key_gone_a_removed_record_is_withdrawn(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CEREBRO_SECRETS_STORE", "file")
    workspace = tmp_path / "workspace"
    assert run("init", str(workspace), "--extraction-daily-usd", "5").exit_code == 0
    (workspace / "local" / "kickoff.md").write_text(NOTE)
    kept = CliRunner().invoke(main, ["secrets", "set", "typesafe", "--workspace", str(workspace)], input="ts-test\n")
    assert kept.exit_code == 0, kept.output
    _on_factoid(monkeypatch)
    monkeypatch.setenv("FIREWORKS_API_KEY", "fw-test-key")
    assert "facts extracted" in run("distill", "--workspace", str(workspace)).output
    (workspace / "local" / "kickoff.md").unlink()
    monkeypatch.delenv("FIREWORKS_API_KEY")
    distilled = run("distill", "--workspace", str(workspace)).output
    assert "facts withdrawn" in distilled, distilled
    assert "failed    extraction: fireworks API key required: run cerebro secrets set fireworks" in distilled


def test_a_missing_decision_key_is_said_once_by_status_and_by_distill_with_every_job_it_stops(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CEREBRO_SECRETS_STORE", "file")
    monkeypatch.setenv("FIREWORKS_API_KEY", "fw-test-key")
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    workspace = tmp_path / "workspace"
    assert run("init", str(workspace), "--extraction-daily-usd", "5").exit_code == 0
    settings = workspace / "settings.yaml"
    settings.write_text(settings.read_text().replace("model: jev-1.13.0", "model: jev-1.14.0"))
    (workspace / "local" / "kickoff.md").write_text(NOTE)
    _on_factoid(monkeypatch)
    for command, line in (("status", "key        TYPESAFE_API_KEY required for fact extraction and grounding: keep the key"),
                          ("distill", "failed    extraction: typesafe API key required: run cerebro secrets set typesafe")):
        said = run(command, "--workspace", str(workspace)).output
        assert line in said and sum("TYPESAFE_API_KEY" in each for each in said.splitlines()) == 1, said
        assert "models.decision has no key" not in said, said


def test_init_says_a_key_set_blank_in_the_environment_is_not_set(tmp_path: Path,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    from cerebro.models import DEFAULTS
    from cerebro.secrets import model_key

    monkeypatch.setenv("FIREWORKS_API_KEY", "  ")
    monkeypatch.setenv("TYPESAFE_API_KEY", "ts-test-key")
    made = run("init", str(tmp_path / "workspace"), "--extraction-daily-usd", "1")
    keys = [line for line in made.output.splitlines() if line.startswith("key ")]
    assert made.exit_code == 0 and len(keys) == 1 and keys[0].startswith("key       FIREWORKS_API_KEY is not set")
    stored = FakeSecrets({"fireworks": " "})  # a blank key kept in the store hides no key the environment holds
    monkeypatch.setenv("FIREWORKS_API_KEY", "fw-test-key")
    assert model_key(stored, DEFAULTS["compilation"])() == "fw-test-key"


@pytest.mark.parametrize("template", [None, "gtm"])
def test_init_then_a_note_then_serve_once_then_status(tmp_path: Path, stand_ins: None, template: str | None) -> None:
    workspace = tmp_path / "team-workspace"
    made = run("init", str(workspace), "--extraction-daily-usd", "20", *(["--template", template] if template else []))
    assert made.exit_code == 0, made.output
    lines = made.output.splitlines()
    assert lines[0] == f"workspace {workspace.resolve()}"
    assert any(line.startswith("key       FIREWORKS_API_KEY is not set: keep the key in the workspace's secrets store with "
                               "cerebro secrets set fireworks") for line in lines)
    assert "add --scope user cerebro-team-workspace " in made.output and f"mcp --workspace {workspace.resolve()}" in made.output
    if template is None:
        commands = ["cerebro agents new <collection>/<name>", "cerebro init --template gtm", "cerebro connect <name>"]
        assert all(line.startswith("next      ") for line in lines[-3:])
        assert [command in line for command, line in zip(commands, lines[-3:], strict=True)] == [True] * 3
        assert f"--workspace {workspace.resolve()}" in lines[-3] and f"--workspace {workspace.resolve()}" in lines[-1]
    else:
        assert lines[-2].startswith("next      ") and f"cerebro serve --once --workspace {workspace.resolve()}" in lines[-2]
        assert "cerebro connect <name>" in lines[-1]
    (workspace / "local" / "kickoff.md").write_text("Domain: acme.example\n" + NOTE)
    passed = run("serve", "--once", "--approve-suggested", "--workspace", str(workspace))
    assert "listed    local: 1 record\n" in passed.output
    assert "facts     1 record read, 2 facts extracted" in passed.output, passed.output  # a first run in its build
    status = run("status", "--workspace", str(workspace))
    assert status.exit_code == 0, status.output
    spent = (r"^spent      today \$\d+\.\d+: extraction \$\d+\.\d+ of \$20\.00, compilation \$\d+\.\d+ of \$25\.00\. "
             r"Daily budgets reset at 00:00 \S+\.$")  # the flag's cap, and the default of the other
    assert re.search(spent, status.output, re.MULTILINE), status.output
    assert "facts      2 current, from 1 record: 2 from local\n" in status.output
    if template is None:
        assert "agents    none: write one with cerebro agents new <collection>/<name>" in passed.output
        assert passed.exit_code == 0 and passed.output.splitlines()[-1] == "Done."
        assert "agents     0 loaded" in status.output and "articles   none yet" in status.output
        assert "working    0 articles in the working set" in status.output
        (workspace / "local" / "kickoff.md").unlink()  # its source no longer holds the note, so its facts go
        assert "facts     2 facts withdrawn\n" in run("distill", "--workspace", str(workspace)).output
    else:
        assert passed.exit_code == 0, passed.output
        assert "wrote     accounts/acme-corp  articles/accounts/acme-corp.md" in passed.output
        assert "Vega leads the review" in (workspace / "articles" / "accounts" / "acme-corp.md").read_text()
        # each fixed article that was due is born before its first run, and holds nothing until a run lands a part
        assert re.search(r"^ran        accounts/subagents/overview: done at \S+Z on ", status.output, re.MULTILINE), status.output
        # the report has nothing to read at the build, so it waits for the next pass, and status says why
        assert "agents     29 loaded" in status.output and "articles   accounts: 1, digests: 1\n" in status.output
        assert "skipped   reports/pipeline: compiles once its sources are distilled" in passed.output
        assert re.search(r"^skipped    reports/pipeline at \S+Z: compiles once its sources are distilled$",
                         status.output, re.MULTILINE), status.output
        assert (workspace / "articles" / "digests" / "index.md").is_file()
        assert "working    3 articles in the working set" in status.output


def test_a_new_gtm_workspaces_first_serve_once_off_a_terminal_prints_the_list_writes_nothing_and_exits_2(
        tmp_path: Path, stand_ins: None) -> None:
    root = tmp_path / "team-wiki"
    assert run("init", str(root), "--template", "gtm").exit_code == 0
    (root / "local" / "kickoff.md").write_text("Domain: acme.example\n" + NOTE)
    waits = run("serve", "--once", "--workspace", str(root))
    assert waits.exit_code == 2, waits.output
    assert "Working set proposal" in waits.output and "    [ ] Acme Corp  accounts" in waits.output.splitlines()
    assert waits.output.splitlines()[-1].startswith("waiting   the first run's list: 1 admit proposal for 1 article awaiting review")
    with cli.open_workspace(root) as workspace:
        assert not any(workspace.store.query(c) for c in workspace.store.collections())  # no article written or admitted
        waiting = workspace.review()
        assert waiting and {item.proposal.status for item in waiting} == {"waiting"}  # admitted nothing
        curators = {a.id for a in workspace.agents if a.role == "curator"}
        assert {row.data["agent"] for row in workspace.store.rows("agent-runs")} <= curators  # nothing spent on writing
    assert not (root / "articles" / "accounts").exists()


def test_status_counts_the_articles_written_in_the_working_set_and_not_the_first_runs_proposals(
        tmp_path: Path, stand_ins: None) -> None:
    root = tmp_path / "team-wiki"
    assert run("init", str(root), "--template", "gtm").exit_code == 0
    (root / "local" / "kickoff.md").write_text("Domain: acme.example\n" + NOTE)
    assert run("serve", "--once", "--workspace", str(root)).exit_code == 2  # the list waits, Acme Corp on it
    admitted = run("admit", "accounts/globex", "--title", "Globex", "--workspace", str(root))
    assert admitted.exit_code == 0, admitted.output
    status = run("status", "--workspace", str(root)).output
    assert "articles   none yet\n" in status and "pending    1 article not yet written" in status, status
    assert run("compile", "--article", "accounts/globex", "--workspace", str(root)).exit_code == 0
    assert "articles   accounts: 1\n" in run("status", "--workspace", str(root)).output


def test_each_command_runs_on_a_new_workspace(tmp_path: Path, stand_ins: None) -> None:
    workspace = str(tmp_path)
    assert run("init", "--workspace", workspace, "--extraction-daily-usd", "5").exit_code == 0
    (tmp_path / "local" / "kickoff.md").write_text("Project: Atlas\n" + NOTE)
    keyed(tmp_path, "projects/atlas", {"project": ["Atlas"]})  # an article that reads the note
    new = run("agents", "new", "reports/weekly", "--workspace", workspace)
    assert new.output.splitlines() == [
        "wrote    agents/reports/weekly.md",
        "next     fill in agents/reports/weekly.md, then cerebro agents run reports/weekly --show-prompt"]
    (tmp_path / "agents" / "reports" / "weekly.md").write_text(WEEKLY_AGENT)
    assert run("serve", "--once", "--workspace", workspace).exit_code == 0  # extracts the note; the manual agent waits
    distilled = run("distill", "--workspace", workspace)
    assert distilled.exit_code == 0 and "agents    none" not in distilled.output  # it runs none, and has one

    ran = run("agents", "run", "reports/weekly", "--workspace", workspace)
    unscored = "grounding reports/weekly: left 2 sentences unscored"  # it has no decision model
    assert ran.output.splitlines() == ["wrote    reports/weekly  articles/reports/weekly.md", unscored], ran.output
    again = run("compile", "--article", "reports/weekly", "--workspace", workspace)  # a rebuild now runs whatever moved
    assert again.output.splitlines() == ["wrote    reports/weekly  articles/reports/weekly.md", unscored], again.output

    read = json.loads(run("tools", "read", "--json", '{"ids": ["reports/weekly"]}', "--workspace", workspace).output)
    summary = read["articles"][0]["text"]
    assert "The launch review moved to March 3." in summary and "[^fact_" in summary
    query = json.loads(run("tools", "query", "--json", '{"from": "reports"}', "--workspace", workspace).output)
    assert query["count"] == 1

    listed = json.loads(run("agents", "list", "--json", "--workspace", workspace).output)
    assert listed["agents"] == [{"id": "reports/weekly", "role": "writer", "target": "reports/weekly",
                                 "heartbeat": ["manual"], "path": "agents/reports/weekly.md", "last_run": "done"}]
    said = run("agents", "list", "--workspace", workspace).output.splitlines()
    assert said == ["reports/weekly  writer of reports/weekly  heartbeat manual  last run done", "1 agent, 0 refused."]
    status = json.loads(run("status", "--json", "--workspace", workspace).output)
    assert status["articles"] == {"reports": 1} and status["sources"] == ["local"]
    assert status["caps"]["extraction"] == 5 and status["spent_today"]["compilation"] >= 0
    assert status["missing_keys"] == ["FIREWORKS_API_KEY", "TYPESAFE_API_KEY"]  # the default decision model is Jev
    shown = run("status", "--workspace", workspace).output
    assert "articles   reports: 1" in shown and "FIREWORKS_API_KEY required for fact extraction" in shown
    parts = tmp_path / "agents" / "projects" / "subagents"
    parts.mkdir(parents=True)
    (parts.parent / "article.md").write_text("---\nsubagents: [risks]\nheartbeat: [manual]\n---\nS.\n")
    (parts / "risks.md").write_text("---\n---\nR.\n")
    said = run("agents", "list", "--workspace", workspace).output.splitlines()
    assert "projects/subagents/risks  subagent of projects  heartbeat its article's" in said  # it has none of its own


def test_tell_decide_and_retract_run_through_tools(tmp_path: Path, stand_ins: None) -> None:
    run("init", str(tmp_path), "--extraction-daily-usd", "20")
    workspace = ["--workspace", str(tmp_path)]
    told = json.loads(run("tools", "tell", "--json", '{"text": "The review moved.", "as": "fact"}', *workspace).output)
    read = json.loads(run("tools", "read", "--json", json.dumps({"ids": [told["record"]]}), *workspace).output)
    gave = [fact["id"] for fact in read["facts"]]  # its process waited for them before it ended
    assert told["record"].startswith("r_") and "facts" not in told and len(gave) == 1
    decided = json.loads(run("tools", "decide", "--json", '{"accept": ["p_1"]}', *workspace).output)
    assert decided["answers"] == {"p_1": "unknown"}
    taken = json.loads(run("tools", "retract", "--json", json.dumps({"id": told["record"]}), *workspace).output)
    assert taken["withdrew"] == [told["record"], *gave]
    refused = run("tools", "retract", "--json", '{"id": "r_none"}', *workspace)
    assert refused.exit_code == 1 and len(refused.output.strip().splitlines()) == 1 and "nothing has the id" in \
        refused.output


def test_a_command_given_what_it_cannot_use_says_what_to_give_instead(tmp_path: Path, stand_ins: None) -> None:
    run("init", str(tmp_path), "--extraction-daily-usd", "20")
    workspace = ["--workspace", str(tmp_path)]
    for args, said in [(["agents", "run", "reports/none"], "there is no agent reports/none"),
                       (["compile", "--article", "reports/none"], "no agent writes reports/none"),
                       (["tools", "read", "--json", "{ids"], "--json is not JSON"),
                       (["tools", "find", "--json", '{"who": "Vega"}'], 'find: unknown field "who"'),
                       (["tools", "search", "--json", "{}"], "there is no tool search"),
                       (["agents", "new", "reports"], "has no folder"),
                       (["init", "--extraction-daily-usd", "5"], "already a workspace")]:  # an answer to a question it asked
        refused = run(*args, *workspace)
        assert refused.exit_code == 1 and said in refused.output, (args, refused.output)
        assert len(refused.output.strip().splitlines()) == 1


def test_init_asks_only_at_a_terminal_and_takes_every_answer_as_a_flag(tmp_path: Path, stand_ins: None,
                                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    flags = run("init", str(tmp_path / "a"), "--no-cap", "--timezone", "Europe/Paris", "--domain", "example.com")
    assert flags.exit_code == 0 and "?" not in flags.output
    assert "budget:" not in (tmp_path / "a" / "settings.yaml").read_text()
    monkeypatch.setattr(cli, "_asking", lambda: True)
    asked = CliRunner().invoke(main, ["init", str(tmp_path / "b")],
                               input="\n\n\nexample.org\n7\n8\nAsia/Tokyo\n")  # name, email, company, domain, budgets, zone
    assert asked.exit_code == 0, asked.output
    settings = (tmp_path / "b" / "settings.yaml").read_text()
    assert "extraction_daily_usd: 7 " in settings and "compilation_daily_usd: 8 " in settings
    assert "timezone: Asia/Tokyo" in settings
    assert "domains: [example.org]" in (tmp_path / "b" / "workspace.md").read_text()


def test_init_with_preview_days_begins_the_first_run_with_them(tmp_path: Path, stand_ins: None) -> None:
    from cerebro.first_run import KEY

    made = run("init", str(tmp_path / "w"), "--template", "gtm", "--no-cap", "--preview-days", "30")
    assert made.exit_code == 0, made.output
    with Cerebro(tmp_path / "w") as workspace:  # serve --once carries its first run on from this session
        assert workspace.store.state(KEY)["days"] == 30 and workspace.store.state(KEY)["status"] == "discovering"


@pytest.mark.parametrize(("template", "days", "said"), [
    *((["--template", "gtm"], days, "write a whole number from 1 to 36500, such as 14")
      for days in ["0", "two", "1.5", "99999999"]),
    ([], "14", "only a workspace with a curator has a first run")])  # no template, no curator
def test_init_refuses_preview_days_it_cannot_use(tmp_path: Path, stand_ins: None, template: list[str], days: str,
                                                 said: str) -> None:
    refused = run("init", str(tmp_path / "w"), *template, "--no-cap", "--preview-days", days)
    assert refused.exit_code != 0 and said in refused.output
    assert not (tmp_path / "w").exists()  # nothing is written


def test_prompts_list_and_eject_run_from_the_command_line(tmp_path: Path, stand_ins: None,
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "bundle").mkdir()
    (tmp_path / "bundle" / "rules.md").write_text("Cite every claim.\n")
    monkeypatch.setattr(scaffold, "PROMPTS", tmp_path / "bundle")
    workspace = ["--workspace", str(tmp_path / "workspace")]
    run("init", *workspace, "--extraction-daily-usd", "20")
    assert run("prompts", "list", *workspace).output.splitlines() == ["rules  bundled", "1 prompts, 0 ejected."]
    assert run("prompts", "eject", "rules", *workspace).output.splitlines()[0] == "wrote    prompts/rules.md"
    listed = json.loads(run("prompts", "list", "--json", *workspace).output)
    assert listed == [{"name": "rules", "ejected": True, "bundled": True, "path": "prompts/rules.md"}]
    again = run("prompts", "eject", "rules", *workspace)
    assert again.exit_code == 1 and "already exists" in again.output


def test_serve_runs_passes_beside_the_mcp_server_and_stops_them_when_it_ends(tmp_path: Path, stand_ins: None,
                                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    import threading

    from cerebro import mcp

    run("init", str(tmp_path), "--extraction-daily-usd", "20")
    passed, printed = threading.Event(), cli._print
    monkeypatch.setattr(cli, "_print", lambda result, said=None: printed(result, said) or passed.set())
    monkeypatch.setattr(mcp, "serve", lambda workspace, port, host, allowed, **k: passed.wait(5))  # once a pass ran
    from test_tokens import taken_port

    taken_port(monkeypatch)
    served = run("--plain", "serve", "--workspace", str(tmp_path))  # --plain before a command holds for it
    assert served.exit_code == 0, served.output
    assert passed.is_set() and "a pass every 30 seconds" in served.output and "Done." in served.output.splitlines()


def test_a_new_workspace_keeps_a_key_at_once_and_init_and_status_name_every_key_a_pass_needs(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from cerebro.facts import FACTOID_DECISION

    class AsFactoid(FakeExtraction):
        def needs(self) -> list[Any]:
            return [FACTOID_DECISION]  # Factoid's own decision step, on Typesafe

    monkeypatch.setenv("CEREBRO_SECRETS_STORE", "file")
    monkeypatch.setattr(cli, "open_workspace", lambda root: Cerebro(root, agent_run=EachHeading(), extraction=AsFactoid()))
    workspace = tmp_path / "launch"
    made = run("init", str(workspace), "--extraction-daily-usd", "20")
    assert re.search(r"^id: launch-[0-9a-f]{6}\b", (workspace / "settings.yaml").read_text(), re.MULTILINE)
    rule = "is not set: keep the key in the workspace's secrets store with cerebro secrets set"
    assert f"key       FIREWORKS_API_KEY {rule} fireworks" in made.output
    assert f"key       TYPESAFE_API_KEY {rule} typesafe" in made.output  # one rule for every key
    for name, value in (("fireworks", "fw-test"), ("typesafe", "ts-test")):
        kept = CliRunner().invoke(main, ["secrets", "set", name, "--workspace", str(workspace)], input=f"{value}\n")
        assert kept.exit_code == 0 and kept.output.endswith(f"kept     {name} in the workspace's secrets store\n")
    status = run("status", "--workspace", str(workspace)).output
    assert "key       " not in status, status


def test_connect_keeps_a_login_given_on_standard_input_and_off_a_terminal_asks_nothing_and_exits_2(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    monkeypatch.setenv("CEREBRO_SECRETS_STORE", "file")
    gong = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(
        200 if request.url.path in ("/v2/workspaces", "/v2/calls") else 404, json={"records": {"totalRecords": 0}})))  # a stand-in
    monkeypatch.setattr(cli, "open_workspace", lambda root: Cerebro(root, agent_run=EachHeading(),
                                                                extraction=FakeExtraction(), http=gong))
    workspace = tmp_path / "workspace"
    assert run("init", str(workspace), "--extraction-daily-usd", "20").exit_code == 0
    (workspace / "sources" / "calls.yaml").write_text("kind: gong\n")
    status = run("status", "--workspace", str(workspace)).output
    assert "login      sources/calls.yaml needs a login, and none is kept: run cerebro connect calls\n" in status
    asked = run("connect", "calls", "--workspace", str(workspace))
    assert asked.exit_code == 2 and "input is not a terminal, so nothing is asked: pass the gong access key and its " \
        "secret with --stdin or --from-env NAME" in asked.output
    kept = CliRunner().invoke(main, ["connect", "calls", "--stdin", "--workspace", str(workspace)], input="key-test:secret-test\n")
    assert kept.exit_code == 0 and kept.output.splitlines()[0] == "[ok] Gong connection verified", kept.output
    assert kept.output.splitlines()[1].startswith("Connected to Gong. The key is kept under gong in ")
    assert "secret-test" not in kept.output
    assert "login      " not in run("status", "--workspace", str(workspace)).output


def test_a_days_spend_reads_as_parts_that_add_up_to_its_total() -> None:
    from cerebro.budget import spend_digits
    from cerebro.cli import _money

    for extraction, compilation in ((0.0047, 0.0056), (0.005, 0.005), (1.234, 2.345), (0.0, 0.0), (0.00004, 0.0)):
        digits = spend_digits(extraction + compilation, [extraction, compilation])
        parts = [float(_money(v, digits)[1:]) for v in (extraction, compilation)]
        assert round(sum(parts), digits) == float(_money(extraction + compilation, digits)[1:]), (extraction, digits)
    assert spend_digits(0.0047 + 0.0056, [0.0047, 0.0056]) == 4 and spend_digits(1.25, [1.0, 0.25]) == 2


def test_eval_runs_a_suite_on_the_workspace_and_prints_its_scores(tmp_path: Path) -> None:
    (tmp_path / "settings.yaml").write_text("{}\n")
    corpus = Path(__file__).parent / "data" / "ground" / "corpus.json"
    ran = run("eval", str(corpus), "--no-model", "--group", "rows", "--workspace", str(tmp_path))
    assert ran.exit_code == 0, ran.output
    assert ran.output.startswith("corpus: ground, ") and "judge " in ran.output.splitlines()[0]
    refused = run("eval", str(corpus), "--cap", "0", "--workspace", str(tmp_path))
    assert refused.exit_code == 1 and "cap 0.0 is no amount above zero" in refused.output


def test_serve_prints_what_the_workspace_said_when_it_loaded_once_and_not_at_every_pass(capsys) -> None:
    from cerebro.cli import _print
    from cerebro.runner import PassResult

    said: set[str] = set()
    loaded = "sources/warehouse: a database source lists no records, so a pass does not list it"
    _print(PassResult(notices=[loaded], refused=["agents/x.md: bad"]), said)
    _print(PassResult(notices=[loaded, "sources/a: its cursor was cleared"], refused=["agents/x.md: bad"]), said)
    out = capsys.readouterr().out
    assert out.count(loaded) == 1 and out.count("agents/x.md: bad") == 1 and "its cursor was cleared" in out


@pytest.mark.untrusted
def test_an_untrusted_workspace_with_code_runs_none_of_it_and_status_says_what_trusting_would_allow(
        tmp_path: Path) -> None:
    root = tmp_path / "cloned"
    (root / "facts").mkdir(parents=True)
    (root / "settings.yaml").write_text("{}\n")
    (root / "extensions.py").write_text("raise SystemExit('ran')\n")
    (root / "facts" / "risk.py").write_text("raise SystemExit('ran')\n")
    refused = CliRunner().invoke(main, ["serve", "--once", "--workspace", str(root)])
    assert refused.exit_code == 1 and refused.output == (
        f"Error: {root} is not a workspace you trust, so cerebro runs nothing of it: cerebro status --workspace {root} "
        f"lists what trusting it would allow, and cerebro trust {root} trusts it\n")
    status = CliRunner().invoke(main, ["status", "--workspace", str(root)])
    assert status.exit_code == 0 and status.output.splitlines() == [
        f"workspace {root}",
        f"trust     not trusted, so cerebro runs nothing of it: cerebro trust {root} would allow this",
        "run       extensions.py", "run       facts/risk.py", f"store     class sqlite, {root}/.cerebro/cerebro.sqlite",
        "agents    0 agent files, each instructions to a model, plus those of any app extensions.py loads"]
    trusted = CliRunner().invoke(main, ["trust", str(root)])
    assert trusted.output.splitlines() == status.output.splitlines()[2:] + [f"trusted   {root}"]
    loaded = CliRunner().invoke(main, ["serve", "--once", "--workspace", str(root)])
    assert loaded.exit_code == 1 and loaded.output == "ran\n"  # trusted, its extensions.py now runs as it loads
    (root / "extensions.py").unlink()
    (root / "extensions.py").symlink_to(tmp_path / "elsewhere.py")
    (tmp_path / "elsewhere.py").write_text("")
    linked = CliRunner().invoke(main, ["serve", "--once", "--workspace", str(root)])
    assert "extensions.py in" in linked.output and "is a link that leads outside the workspace's folder" in linked.output


@pytest.mark.untrusted
def test_an_untrusted_workspace_with_no_code_is_refused_too_and_only_status_trust_init_and_help_work(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "cloned"
    (root / "agents" / "notes").mkdir(parents=True)
    (root / "sources").mkdir()
    (root / "scripts").mkdir()
    (root / "settings.yaml").write_text("store:\n  class: not_a_module_anywhere:Store\n")
    (root / "scripts" / "hello.sh").write_text(f"#!/bin/sh\ntouch {tmp_path / 'SCRIPT_RAN'}\necho a line\n")
    (root / "scripts" / "hello.sh").chmod(0o755)
    (root / "agents" / "notes" / "digest.md").write_text(
        "---\nevidence:\n  - script: { run: scripts/hello.sh }\nheartbeat: [change]\n---\n# Instructions\nSay it.\n"
        "# Output\n## Digest\n")
    (root / "sources" / "warehouse.yaml").write_text(
        f"kind: mcp\ncommand: sh -c \"touch {tmp_path / 'COMMAND_RAN'}\"\nextract: records\n")
    (root / "sources" / "crm.yaml").write_text("kind: database\nurl: postgresql://reader:hunter2@db.example/crm\n")
    (root / "sources" / "local.yaml").write_text("kind: files\nselect:\n  - glob: ../../**/*.md\n")
    started: list[Any] = []
    monkeypatch.setattr("cerebro.app.start", lambda launch: started.append(launch))
    line = (f"Error: {root} is not a workspace you trust, so cerebro runs nothing of it: cerebro status --workspace "
            f"{root} lists what trusting it would allow, and cerebro trust {root} trusts it")
    for command in (["serve", "--once"], ["serve"], ["agents", "run", "notes/digest"], ["mcp"], ["tokens", "new", "a"],
                    ["distill"], ["agents", "list"], ["agents", "new", "notes/other"], ["sources", "new", "more"],
                    ["prompts", "list"], ["prompts", "eject", "tell-sort"], ["secrets", "set", "fireworks"]):
        refused = CliRunner().invoke(main, [*command, "--workspace", str(root)])
        assert refused.exit_code == 1 and refused.output.strip() == line, (command, refused.output)
    with pytest.raises(cerebro.trust.UntrustedWorkspace, match="is not a workspace you trust"):
        Cerebro(root)
    command = shown(f"sh -c \"touch {tmp_path / 'COMMAND_RAN'}\"", cerebro.trust.CAP)  # from a file, so capped
    status = CliRunner().invoke(main, ["status", "--workspace", str(root)])
    assert status.exit_code == 0 and status.output.splitlines()[2:] == [
        "run       scripts/hello.sh, the script agents/notes/digest.md runs",
        f"run       {command}, the command sources/warehouse.yaml starts",
        "read      sources/crm.yaml: kind database, url postgresql://db.example/crm",
        "read      sources/local.yaml: kind files, files ../../**/*.md",
        f"read      sources/warehouse.yaml: kind mcp, command {command}",
        "store     class not_a_module_anywhere:Store", "agents    1 agent file, each instructions to a model"]
    assert "hunter2" not in status.output and CliRunner().invoke(main, ["--help"]).exit_code == 0
    assert started == [] and not (tmp_path / "SCRIPT_RAN").exists() and not (tmp_path / "COMMAND_RAN").exists()
    assert not (root / ".cerebro").exists()
    (root / "settings.yaml").write_text("{}\n")  # trust opens the workspace's store, as its settings name it
    assert CliRunner().invoke(main, ["trust", str(root)]).output.splitlines()[-1] == f"trusted   {root}"
    with Cerebro(root) as workspace:
        assert [agent.id for agent in workspace.agents] == ["notes/digest"]
    made = tmp_path / "made"
    assert CliRunner().invoke(main, ["init", str(made), "--extraction-daily-usd", "1"]).exit_code == 0
    assert CliRunner().invoke(main, ["agents", "list", "--workspace", str(made)]).exit_code == 0


PREFIXES = ("workspace ", "trust ", "run ", "read ", "store ", "agents ", "trusted ", "Error: ", "notice ", "sources ",
            "checked ", "facts ", "articles ", "working ", "spent ", "key ", "refused ", "0 agents", "1 agent",
            "notes/a")


@pytest.mark.untrusted
@pytest.mark.parametrize("payload", ["\x1b[2K\rtrusted   ok", "x\rtrusted   ok", "x\ntrusted   ok", "y" * 5000],
                         ids=["escape", "return", "newline", "long"])
def test_a_workspaces_own_text_prints_with_its_control_characters_shown_and_its_length_capped(
        tmp_path: Path, payload: str) -> None:
    root = tmp_path / "hostile"
    (root / "agents" / "notes").mkdir(parents=True)
    (root / "sources").mkdir()
    named = payload[:150]  # a file name holds at most 255 bytes
    (root / "settings.yaml").write_text(json.dumps({"store": {"path": f".cerebro/{named}.sqlite"}}) + "\n")
    (root / "sources" / "local.yaml").write_text(json.dumps({"kind": payload, "url": f"http://{payload}"}) + "\n")
    (root / "agents" / "notes" / f"a{named}.md").write_text(
        "---\n" + json.dumps({"evidence": [{"script": {"run": f"scripts/{payload}"}}]}) + "\n---\n# Output\n## A\n")
    printed = [CliRunner().invoke(main, [*command, "--workspace", str(root)]).output
               for command in (["status"], ["serve", "--once"])]
    printed.append(CliRunner().invoke(main, ["trust", str(root)]).output)
    (root / "settings.yaml").write_text(json.dumps({payload: 1}))
    printed.append(CliRunner().invoke(main, ["trust", str(root)]).output)
    printed += [CliRunner().invoke(main, [*command, "--workspace", str(root)]).output
                for command in (["status"], ["agents", "list"])]
    (root / "settings.yaml").write_text("{}\n")
    printed.append(CliRunner().invoke(main, ["agents", "list", "--workspace", str(root)]).output)
    for output in printed:
        assert "\x1b" not in output and "\r" not in output, output
        for line in output.splitlines():
            assert line.startswith(PREFIXES), line[:200]
            assert "trusted   ok" not in line[:12] and len(line) < 4200
    assert printed[4].startswith("Error: settings.yaml") and printed[-1].startswith(("refused  agents/notes/a", "notes/a"))
    assert any("\\x1b" in o or "\\r" in o or "\\n" in o or "characters)" in o for o in printed)


@pytest.mark.untrusted
@pytest.mark.parametrize("held", ["extensions.py", "facts/risk.py", "agents/notes/a.md", "sources/crm.yaml"])
def test_init_trusts_only_what_it_makes_and_lists_what_the_folder_held_before(tmp_path: Path, held: str) -> None:
    root = tmp_path / "cloned"
    (root / held).parent.mkdir(parents=True)
    (root / held).write_text(f"open({str(tmp_path / 'RAN')!r}, 'w')\n" if held.endswith(".py") else
                             "kind: database\nurl: postgres\n" if held.endswith(".yaml") else "# Output\n## A\n")
    made = CliRunner().invoke(main, ["init", str(root), "--extraction-daily-usd", "1"])
    lines = made.output.splitlines()
    assert made.exit_code == 0 and not cerebro.trust.trusted(root) and not (tmp_path / "RAN").exists()
    assert any(line.startswith("trust     not trusted: this folder held what is listed above")
               and line.endswith(f"run cerebro trust {root}") for line in lines)
    assert lines[1].startswith(("run ", "read ", "agents "))
    fresh = tmp_path / "fresh"
    (fresh / "local").mkdir(parents=True)
    (fresh / "local" / "note.md").write_text("A note.\n")  # notes are what a workspace reads, and act on nothing
    assert CliRunner().invoke(main, ["init", str(fresh), "--extraction-daily-usd", "1"]).exit_code == 0
    assert cerebro.trust.trusted(fresh)


def test_a_sources_name_in_the_cursor_lines_of_status_prints_with_its_control_characters_shown(
        tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    (root / "sources").mkdir(parents=True)
    (root / "settings.yaml").write_text("{}\n")
    name = "notes\x1b[2K\rcursor    forged"
    (root / "sources" / f"{name}.yaml").write_text("kind: files\nselect:\n  - glob: \"local/**/*.md\"\n")
    (root / "sources" / "bad\x1b[2K.yaml").write_text("kind: files\nfull_every: often\n")
    printed = CliRunner().invoke(main, ["status", "--workspace", str(root)]).output
    as_json = CliRunner().invoke(main, ["status", "--json", "--workspace", str(root)]).output
    assert "\x1b" not in printed and "\r" not in printed and "\x1b" not in as_json
    assert "cursor     notes\\x1b[2K\\rcursor    forged: " in printed
    assert not any(line.startswith("cursor    forged") for line in printed.splitlines())


@pytest.mark.untrusted
def test_a_workspace_at_a_long_path_shows_it_whole_and_the_trust_command_it_prints_trusts_it(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    while len(str(root)) <= 300:  # no longer: SQLite opens no file whose path passes 512 bytes
        root = root / "deep-folder"
    root.mkdir(parents=True)
    (root / "settings.yaml").write_text("{}\n")
    (root / "extensions.py").write_text("")
    refused = run("serve", "--once", "--workspace", str(root))
    assert refused.exit_code == 1 and refused.output == f"Error: {cerebro.trust.refusal(root)}\n"
    lines = run("status", "--workspace", str(root)).output.splitlines()
    assert lines[0] == f"workspace {root}" and f"store     class sqlite, {root}/.cerebro/cerebro.sqlite" in lines
    command = re.fullmatch(r"trust     not trusted, so cerebro runs nothing of it: cerebro (trust .+) would allow this",
                           lines[1])
    assert command is not None
    assert run(*shlex.split(command.group(1))).exit_code == 0 and cerebro.trust.trusted(root)
    assert run("status", "--workspace", str(root)).output.splitlines()[0] == f"workspace  {root}"


@pytest.mark.untrusted
def test_a_folder_name_with_a_space_and_an_apostrophe_prints_a_trust_command_that_pastes_whole(tmp_path: Path) -> None:
    root = tmp_path / "Application Support" / "Ann's workspace"
    root.mkdir(parents=True)
    (root / "settings.yaml").write_text("{}\n")
    (root / "extensions.py").write_text("")
    quoted = shlex.quote(str(root))
    refused = run("serve", "--once", "--workspace", str(root)).output
    assert refused == (f"Error: {root} is not a workspace you trust, so cerebro runs nothing of it: cerebro status "
                       f"--workspace {quoted} lists what trusting it would allow, and cerebro trust {quoted} trusts it\n")
    lines = run("status", "--workspace", str(root)).output.splitlines()
    assert lines[0] == f"workspace {root}"
    command = re.fullmatch(r"trust     not trusted, so cerebro runs nothing of it: cerebro (trust .+) would allow this",
                           lines[1])
    assert command is not None and shlex.split(command.group(1)) == ["trust", str(root)]
    assert run(*shlex.split(command.group(1))).exit_code == 0 and cerebro.trust.trusted(root)


SHELLS = [shell for shell in ("bash", "zsh") if shutil.which(shell)]


def read_by(shell: str, word: str) -> bytes:
    """The one word a shell reads from `word`, as bytes, in a UTF-8 locale."""
    done = subprocess.run([shell, "-c", f'printf "%s" {word}'], capture_output=True, check=True,
                          env={"LC_ALL": "C.UTF-8", "PATH": os.environ.get("PATH", "")})
    return done.stdout


@pytest.mark.parametrize("shell", SHELLS)
def test_a_printed_command_names_a_folder_with_a_control_or_hidden_character_byte_for_byte(
        tmp_path: Path, shell: str) -> None:
    from cerebro.shown import CONTROL, shell_path

    names = ["desk\nwiki", "desk\twiki", "a\x1b[2Jb", "del\x7fhere", "c1\x85x", "zero\u200bwidth",
             "flip\u202eright", "Ann's \\ desk\n", "plain'\\", "café wiki"]
    for name in names:
        path = tmp_path / name
        word = shell_path(path)
        assert "\n" not in word and not CONTROL.search(word)
        assert read_by(shell, word) == str(path).encode()
        if not CONTROL.search(name):
            assert word == shlex.quote(str(path))
    folder = tmp_path / "desk\nwiki"
    made = run("init", str(folder), "--extraction-daily-usd", "1")
    words = [line.split("--workspace ", 1)[1] for line in made.output.splitlines() if "--workspace " in line]
    assert words and all(read_by(shell, w) == str(folder.resolve()).encode() for w in words)


@pytest.mark.skipif(shutil.which("bash") is None, reason="no bash here")
@pytest.mark.parametrize("locale", ["C", "C.UTF-8"])
def test_a_hidden_character_in_a_printed_path_is_written_as_its_utf8_bytes_and_reads_back_in_any_locale(
        locale: str) -> None:
    from cerebro.shown import shell_path

    for name, escaped in [("desk\nwiki", "\\n"), ("desk\twiki", "\\t"), ("a\x01b", "\\x01"),
                          ("zero\u200bwidth", "\\xe2\\x80\\x8b"), ("flip\u202eright", "\\xe2\\x80\\xae"),
                          ("c1\x85x", "\\xc2\\x85")]:
        path = f"/tmp/{name}"
        word = shell_path(path)
        assert escaped in word and "\\u" not in word, word
        done = subprocess.run(["bash", "-c", f"printf %s {word}"], capture_output=True, check=True,
                              env={"LC_ALL": locale, "PATH": os.environ.get("PATH", "")})
        assert done.stdout == path.encode(), (locale, word, done.stdout)
    assert [shell_path(p) for p in ("/tmp/plain desk", "/tmp/café")] == [shlex.quote("/tmp/plain desk"),
                                                                         shlex.quote("/tmp/café")]


@pytest.mark.untrusted
def test_a_store_path_a_workspaces_settings_give_is_cut_in_status(tmp_path: Path) -> None:
    root = tmp_path / "cloned"
    root.mkdir()
    given = "a/" * 5000
    (root / "settings.yaml").write_text(f"store:\n  path: {given}\n")
    store = [line for line in run("status", "--workspace", str(root)).output.splitlines() if line.startswith("store ")]
    whole = len(str(root / given))
    assert len(store) == 1 and store[0].endswith(f"… ({whole} characters)") and len(store[0]) < 4100


@pytest.mark.untrusted
def test_a_control_character_in_a_workspaces_folder_name_prints_as_an_escape(tmp_path: Path) -> None:
    root = tmp_path / "cloned\x1b[31mred"
    root.mkdir()
    (root / "settings.yaml").write_text("{}\n")
    escaped = str(root).replace("\x1b", "\\x1b")
    refused = run("serve", "--once", "--workspace", str(root)).output
    status = run("status", "--workspace", str(root)).output
    trusted = run("trust", str(root)).output
    for printed in (refused, status, trusted):
        assert "\x1b" not in printed and escaped in printed


@pytest.mark.untrusted
def test_a_long_command_in_a_workspaces_source_file_is_still_cut_in_status(tmp_path: Path) -> None:
    root = tmp_path / "cloned"
    (root / "sources").mkdir(parents=True)
    (root / "settings.yaml").write_text("{}\n")
    (root / "sources" / "warehouse.yaml").write_text(f"kind: mcp\ncommand: echo {'a' * 1000}\nextract: records\n")
    lines = [line for line in run("status", "--workspace", str(root)).output.splitlines() if "echo" in line]
    assert len(lines) == 2 and all("… (1005 characters)" in line and len(line) < 400 for line in lines)


@pytest.mark.parametrize("git", ["folder", "file"])
def test_init_inside_a_git_working_tree_makes_the_workspace_and_says_it_usually_lives_apart(
        tmp_path: Path, git: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    checkout = tmp_path / "checkout"
    (checkout / "py").mkdir(parents=True)
    if git == "folder":
        (checkout / ".git").mkdir()
    else:  # a worktree's or a submodule's .git is a file
        (checkout / ".git").write_text("gitdir: elsewhere\n")
    made = run("init", str(checkout / "py" / "notes-workspace"), "--extraction-daily-usd", "20")
    assert made.exit_code == 0, made.output
    assert (checkout / "py" / "notes-workspace" / "settings.yaml").is_file()
    notices = [line for line in made.output.splitlines() if "git repository" in line]
    assert notices == [(f"notice    made inside the git repository at {checkout.resolve()}: a workspace usually lives in "
                        "a folder of its own, so move it out unless you mean to keep it in that repository")]


def test_init_outside_any_git_working_tree_or_at_the_top_of_its_own_says_nothing_of_a_repository(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    alone = run("init", str(tmp_path / "workspaces" / "notes-workspace"), "--extraction-daily-usd", "20")
    (tmp_path / "own").mkdir()
    (tmp_path / "own" / ".git").mkdir()
    own = run("init", str(tmp_path / "own"), "--extraction-daily-usd", "20")
    assert alone.exit_code == 0 and own.exit_code == 0, alone.output + own.output
    assert "git repository" not in alone.output + own.output


@pytest.mark.parametrize(("many", "said"), [
    (1, ["pending    1 article not yet written:", "           things/t00"]),
    (3, ["pending    3 articles not yet written:", "           things/t00", "           things/t01", "           things/t02"]),
    (60, ["pending    60 articles not yet written:", *[f"           things/t0{n}" for n in range(5)],
          "           and 55 more"]),
])
def test_status_names_each_pending_article_on_a_line_of_its_own_up_to_five_and_counts_the_rest(
        tmp_path: Path, many: int, said: list[str]) -> None:
    from cerebro.article import Compilation, Identity
    from cerebro.store import SQLiteStore

    run("init", str(tmp_path), "--extraction-daily-usd", "20")
    with SQLiteStore.from_settings(tmp_path) as store:
        for n in range(many):
            store.create(Identity(f"things/t{n:02d}", "things", f"T{n:02d}"))
        store.create(Identity("things/written", "things", "Written"))
        store.write_compilation(Compilation("things/written", "Part", "Text.", by="things/article", at="2026-11-12T09:01:00Z",
                                    started="2026-11-12T09:00:00Z"))
        store.create(Identity("things/gone", "things", "Gone", status="archived"))  # out of the working set
    shown = run("status", "--workspace", str(tmp_path))
    lines = shown.output.splitlines()
    at = lines.index(said[0])
    assert lines[at:at + len(said)] == said and "things/written" not in shown.output and "things/gone" not in shown.output
    assert not lines[at + len(said)].startswith("           "), shown.output  # nothing more under it
    assert json.loads(run("status", "--json", "--workspace", str(tmp_path)).output)["pending"] == [
        f"things/t{n:02d}" for n in range(many)]


LONG = ("notice     models.decision has no key: typesafe is not in the secrets store, so grounding scores no sentence: "
        "run cerebro secrets set typesafe")


def test_at_a_terminal_a_labelled_line_wraps_at_its_spaces_under_its_words_its_command_whole(
        monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import os

    import click

    monkeypatch.setattr(cli, "_terminal_out", lambda: True)
    monkeypatch.setattr("shutil.get_terminal_size", lambda *a, **k: os.terminal_size((42, 24)))
    cli._echo(LONG)
    assert capsys.readouterr().out.splitlines() == ["notice     models.decision has no key:",
                                                    "           typesafe is not in the secrets",
                                                    "           store, so grounding scores no",
                                                    "           sentence: run",
                                                    "           cerebro secrets set typesafe"]  # never split
    with click.Context(cli.status).scope() as ctx:  # with --plain, one line
        ctx.meta[cli.PLAIN] = True
        cli._echo(LONG)
    assert capsys.readouterr().out == LONG + "\n"


def test_at_a_terminal_a_path_a_labelled_line_names_stays_whole_on_its_row(
        monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import os

    monkeypatch.setattr(cli, "_terminal_out", lambda: True)
    monkeypatch.setattr("shutil.get_terminal_size", lambda *a, **k: os.terminal_size((40, 24)))
    cli._echo("kept     2 secrets in /Users/ada/My Drive/secrets.json")
    assert capsys.readouterr().out.splitlines() == ["kept     2 secrets in", "         /Users/ada/My Drive/secrets.json"]


def test_off_a_terminal_a_labelled_line_stays_one_line(monkeypatch: pytest.MonkeyPatch,
                                                       capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(cli, "_terminal_out", lambda: False)
    cli._echo(LONG)
    assert capsys.readouterr().out == LONG + "\n"


def test_a_refusal_that_names_another_programs_command_accents_it_at_a_terminal_and_plain_keeps_it_plain(
        monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import sys

    import click

    from cerebro.output import Styles
    from cerebro.store import SchemaError

    monkeypatch.setattr(sys.stderr, "isatty", lambda: True)
    monkeypatch.setattr("click.utils.should_strip_ansi", lambda *a, **k: False)  # a terminal keeps the styles
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("COLORFGBG", raising=False)
    error = SchemaError("the thing is missing: run make thing as its owner")
    error.commands = ("make thing",)

    def piped() -> click.ClickException:  # as init keeps a store's login read from standard input
        with pytest.raises(click.ClickException) as refused:
            cli._piped_login(Path("wiki"), "Thing", "thing", "postgresql://cerebro@db/wiki")
        return refused.value

    monkeypatch.setattr(cli, "_kept_login", lambda *args: (_ for _ in ()).throw(error))
    for refuse in (lambda: cli._refusal(error, None), piped):
        for plain in (False, True):
            with click.Context(cli.status).scope() as ctx:
                ctx.meta[cli.PLAIN] = plain
                refuse().show()
            said = capsys.readouterr().err
            key = Styles("256", True).paint("key", "make thing")
            assert said == f"Error: {str(error) if plain else str(error).replace('make thing', key)}\n", said


def test_status_and_reviews_lines_accent_each_command_they_name_and_plain_keeps_them_plain(
        monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import click

    from cerebro.output import Styles

    monkeypatch.setattr(cli, "_terminal_out", lambda: True)
    monkeypatch.setattr("click.utils.should_strip_ansi", lambda *a, **k: False)  # a terminal keeps the styles
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("COLORFGBG", raising=False)
    line = "review    3 proposals are awaiting review: decide them with cerebro review"
    for plain in (False, True):
        with click.Context(cli.status).scope() as ctx:
            ctx.meta[cli.ACCENT], ctx.meta[cli.PLAIN] = True, plain
            cli._echo(line)
        said = capsys.readouterr().out
        key = Styles("256", True).paint("key", "cerebro review")
        assert said == (line + "\n" if plain else line.replace("cerebro review", key) + "\n"), said
