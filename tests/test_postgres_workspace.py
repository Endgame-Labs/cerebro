"""A workspace on the Postgres store, end to end on the stand-ins: made, trusted, a pass, a compile, a read over MCP,
and an upgrade with its dry run and its revert, with Factoid's facts in the same database. Skipped unless
`CEREBRO_TEST_POSTGRES` names a server the test may make a database on."""

from __future__ import annotations

import functools
import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner, Result
from conftest import keyed
from test_cli import NOTE, WEEKLY_AGENT, EachHeading
from test_facts import ScriptedModels
from test_mcp import over_mcp

from cerebro import Cerebro, cli
from cerebro.cli import main
from cerebro.facts import FactoidExtraction
from cerebro.fakes import FakeDecider

psycopg = pytest.importorskip("psycopg")
pytest.importorskip("cerebro_store_postgres")
SERVER = os.environ.get("CEREBRO_TEST_POSTGRES", "")


@pytest.fixture
def database() -> Iterator[str]:
    if not SERVER:
        pytest.skip("CEREBRO_TEST_POSTGRES names no Postgres server to test on")
    name = f"cerebro_test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(SERVER, autocommit=True) as db:
        db.execute(f'create database "{name}"')
    yield psycopg.conninfo.make_conninfo(SERVER, dbname=name)
    with psycopg.connect(SERVER, autocommit=True) as db:
        db.execute(f'drop database "{name}" with (force)')


def run(*args: str, input: str | None = None) -> Result:
    return CliRunner().invoke(main, list(args), input=input)


def tables(dsn: str, sql: str) -> list[tuple[Any, ...]]:
    with psycopg.connect(dsn) as db:
        return db.execute(sql).fetchall()


@pytest.mark.untrusted
def test_a_workspace_on_postgres_runs_end_to_end_and_upgrades_and_reverts_with_its_facts_in_the_same_database(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, database: str) -> None:
    root, now = tmp_path / "wiki", lambda: datetime(2026, 11, 18, 9, tzinfo=UTC)
    monkeypatch.setattr("cerebro.app.FactoidExtraction", functools.partial(FactoidExtraction, client=ScriptedModels()))
    monkeypatch.setattr(cli, "open_workspace", lambda at: Cerebro(at, agent_run=EachHeading(), clock=now,
                                                                  decider=FakeDecider()))
    for variable in ("FIREWORKS_API_KEY", "TYPESAFE_API_KEY"):  # stand-ins: the scripted models read neither
        monkeypatch.setenv(variable, "stand-in-key")
    assert run("init", str(root), "--extraction-daily-usd", "5", "--timezone", "UTC").exit_code == 0
    assert run("secrets", "set", "postgres", "--workspace", str(root), input=database).exit_code == 0
    with (root / "settings.yaml").open("a") as settings:
        settings.write("store:\n  class: postgres\n")
    trusted = run("trust", str(root))
    assert trusted.exit_code == 0 and "store     class postgres\n" in trusted.output, trusted.output
    assert database not in trusted.output

    (root / "local" / "kickoff.md").write_text("Project: Atlas\n" + NOTE)
    keyed(root, "projects/atlas", {"project": ["Atlas"]})
    assert run("agents", "new", "reports/weekly", "--workspace", str(root)).exit_code == 0
    (root / "agents" / "reports" / "weekly.md").write_text(WEEKLY_AGENT)
    served = run("serve", "--once", "--workspace", str(root))
    assert served.exit_code == 0, run("status", "--workspace", str(root)).output
    assert run("compile", "--article", "reports/weekly", "--workspace", str(root)).output.startswith(
        "wrote    reports/weekly")
    with Cerebro(root, clock=now) as workspace:
        read = over_mcp(workspace, lambda client: client.call_tool("read", {"ids": ["reports/weekly"]}))
    assert "The launch review moved to March 3." in str(read) and "[^fact_" in str(read)
    assert tables(database, "select count(*) from factoid.facts")[0][0] > 0

    with psycopg.connect(database) as db:  # as a workspace an older Cerebro made
        db.execute("""insert into cerebro.state values ('cerebro:release', '"0.1.0"') on conflict (key) do update set
                      value = excluded.value""")
    dry = run("upgrade", "--dry-run", "--workspace", str(root))
    assert "dry run   nothing was changed" in dry.output, dry.output
    assert run("upgrade", "--workspace", str(root)).exit_code == 0
    copies = "select schema_name from information_schema.schemata where schema_name like '%@%' order by 1"
    assert [name.partition("@")[0] for (name,) in tables(database, copies)] == ["cerebro", "factoid"]
    reverted = run("upgrade", "--revert", "--workspace", str(root))
    assert reverted.output.startswith("revert    upgrade from 0.1.0 to"), reverted.output
    assert tables(database, copies) == []
    assert tables(database, "select value from cerebro.state where key = 'cerebro:release'") == [("0.1.0",)]


def test_a_record_whose_body_holds_a_nul_lands_on_postgres_with_its_facts(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, database: str) -> None:
    from cerebro_store_postgres import PostgresStore

    from cerebro import Record
    from cerebro.fakes import FakeConnector

    monkeypatch.setattr("cerebro.app.FactoidExtraction", functools.partial(FactoidExtraction, client=ScriptedModels()))
    for variable in ("FIREWORKS_API_KEY", "TYPESAFE_API_KEY"):  # stand-ins: the scripted models read neither
        monkeypatch.setenv(variable, "stand-in-key")
    (tmp_path / "settings.yaml").write_text("{}\n")
    note = Record(id="n1", source="notes", revision="1", at="2026-11-10T09:00:00Z", body="Birch closes\x00 the gate.")
    with Cerebro(tmp_path, store=PostgresStore(database, "wiki-1"), connectors=[FakeConnector("notes", [note])],
                 clock=lambda: datetime(2026, 11, 18, 9, tzinfo=UTC)) as workspace:
        passed = workspace.run_once()
    assert (passed.failed, passed.extracted > 0) == ({}, True)
