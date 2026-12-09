"""The `Store` and `Index` suites Cerebro ships, on Postgres, then what only this store promises: a workspace opens it
by name with its connection string from the secrets store, says what is wrong with no secret in a line, waits a brief
wait for another writer, refuses a database it did not make for this workspace, and backs Factoid's tables up with its
own."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest
from cerebro_store_postgres import PostgresStore
from cerebro_store_postgres.store import WRITE
from factoid.stores import Postgres
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from cerebro.search import DurableIndex
from cerebro.secrets import open_secrets
from cerebro.store import SchemaError, Store, StoreBusy, StoreError, open_store, store_exists
from cerebro.suites.index import *
from cerebro.suites.store import *


@pytest.fixture
def store(dsn: str) -> Iterator[PostgresStore]:
    with PostgresStore(dsn, "wiki-1") as made:
        yield made


@pytest.fixture
def reopen(dsn: str, store: PostgresStore) -> Callable[[], Store]:
    return lambda: PostgresStore(dsn, "wiki-1")


@pytest.fixture
def index(store: PostgresStore) -> DurableIndex:
    return store.search_index()


def workspace(root: Path, monkeypatch: pytest.MonkeyPatch, dsn: str | None) -> dict[str, object]:
    """The settings of a workspace at `root` that names this store, its secrets in a file under `root`, holding `dsn`
    as the store's connection string when it is given."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(root.parent / "config"))
    monkeypatch.setenv("CEREBRO_SECRETS_STORE", "file")
    root.mkdir()
    (root / "settings.yaml").write_text("id: wiki-1\nstore:\n  class: postgres\n")
    if dsn is not None:
        open_secrets("wiki-1", root=root).set("postgres", dsn)
    return {"id": "wiki-1", "store": {"class": "postgres"}}


def test_a_workspace_opens_the_store_by_name_with_its_connection_string_from_the_secrets_store(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dsn: str) -> None:
    settings = workspace(tmp_path / "wiki", monkeypatch, dsn)
    assert not store_exists(tmp_path / "wiki", settings)
    with open_store(tmp_path / "wiki", settings) as store:
        assert isinstance(store, PostgresStore)
        store.set_state("n", 1)
    assert store_exists(tmp_path / "wiki", settings)


def test_a_workspace_whose_secrets_keep_no_connection_string_or_a_wrong_one_is_told_in_a_line_that_shows_no_password(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = workspace(tmp_path / "wiki", monkeypatch, None)
    with pytest.raises(StoreError) as refused:
        open_store(tmp_path / "wiki", settings)
    assert str(refused.value) == ("no login is kept for the store: take store: out of settings.yaml and run cerebro "
                                  "trust, run cerebro secrets set postgres, then put store: back and run cerebro trust "
                                  "again")
    (tmp_path / "wiki" / "settings.yaml").write_text("store:\n  class: postgres\n")
    with pytest.raises(StoreError) as refused:
        open_store(tmp_path / "wiki", {"store": {"class": "postgres"}})
    assert str(refused.value) == ("settings.yaml has no id, and the store finds its login by it: add a line such as "
                                  "id: team-wiki")
    (tmp_path / "wiki" / "settings.yaml").write_text("id: wiki-1\nstore:\n  class: postgres\n")
    for wrong in ("postgresql://cerebro:hunter2-k3y@127.0.0.1:1/wiki", "postgres//cerebro:hunter2-k3y@127.0.0.1/wiki",
                  "host=127.0.0.1 port=1 password=hunter2-k3y tailX-of-it"):  # a password with a space, unquoted
        open_secrets("wiki-1", root=tmp_path / "wiki").set("postgres", wrong)
        with pytest.raises(StoreError, match="does not open .* cerebro secrets set postgres, then put") as refused:
            open_store(tmp_path / "wiki", settings)
        said = str(refused.value)
        assert "hunter2" not in said and "tailX" not in said and "\n" not in said


def test_a_database_that_refuses_the_vector_extension_is_told_in_a_line_with_the_password_masked(
        store: PostgresStore, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object) -> None:  # as a server whose refusal quotes the password
        raise psycopg.errors.InsufficientPrivilege("permission denied for a role with password hunter2-k3y")

    monkeypatch.setattr(store, "dsn", make_conninfo(store.dsn, password="hunter2-k3y"))
    monkeypatch.setattr(store, "conn", SimpleNamespace(execute=refuse))
    with pytest.raises(StoreError, match="has no vector extension, which Factoid's search needs") as refused:
        store.facts_settings()
    assert "hunter2" not in str(refused.value) and "[secret]" in str(refused.value)


def test_a_write_in_a_brief_wait_says_the_store_is_busy_while_another_process_writes_and_goes_once_it_ends(
        store: PostgresStore, dsn: str) -> None:
    with psycopg.connect(dsn, autocommit=True) as other, other.transaction():
        other.execute("select pg_advisory_xact_lock(%s)", (WRITE,))
        with pytest.raises(StoreBusy, match="busy: another process"), store.brief_wait(0.2):
            store.set_state("n", 1)
        with pytest.raises(StoreBusy), store.brief_wait(0):
            store.set_state("n", 1)
    store.set_state("n", 2)
    assert store.state("n") == 2


def test_a_database_another_program_layout_or_workspace_made_or_a_role_may_not_read_is_refused(dsn: str) -> None:
    with psycopg.connect(dsn, autocommit=True) as db:
        db.execute("create schema cerebro; create table cerebro.notes (id text)")
    with pytest.raises(SchemaError, match="holds another program's tables"):
        PostgresStore(dsn, "wiki-1")
    with psycopg.connect(dsn, autocommit=True) as db:
        db.execute("drop schema cerebro cascade")
    PostgresStore(dsn, "wiki-1").close()
    with pytest.raises(SchemaError, match="holds the workspace wiki-1, not this one, wiki-2: give each workspace"):
        PostgresStore(dsn, "wiki-2")
    role = f"reader_{make_conninfo(dsn).rpartition('cerebro_test_')[2][:12]}"
    with psycopg.connect(dsn, autocommit=True) as db:
        db.execute(sql.SQL("create role {} login password {}").format(  # the server's password, if it asks one
            sql.Identifier(role), sql.Literal(conninfo_to_dict(dsn).get("password") or "unasked")))
    try:
        with pytest.raises(StoreError, match=r"does not open \(permission denied for schema cerebro\): check"):
            PostgresStore(make_conninfo(dsn, user=role), "wiki-1")
    finally:
        with psycopg.connect(dsn, autocommit=True) as db:
            db.execute(f"drop role {role}")
    with psycopg.connect(dsn, autocommit=True) as db:
        db.execute("update cerebro.meta set value = '0' where key = 'layout'")
    with pytest.raises(SchemaError, match="made by another version of the postgres store"):
        PostgresStore(dsn, "wiki-1")


def test_a_backup_holds_factoids_tables_and_a_restore_puts_them_back_as_they_were_made(store: PostgresStore) -> None:
    facts = Postgres(url=store.dsn).open()  # Factoid's own store, as the facts layer opens it beside this one
    with facts.tx() as db:
        db.execute("insert into events (at, type, subject) values ('t1', 'made', 'one')")
    made = store._all("select indexname, indexdef from pg_indexes where schemaname = 'factoid' order by 1")
    store.backup("0.1.0-20261209-090000")  # an upgrade stopped before it named its copy, then one in the same second
    copy = store.backup("0.1.0-20261209-090000")
    with facts.tx() as db:
        db.execute("insert into events (at, type, subject) values ('t2', 'made', 'two')")
    store.restore(copy)
    facts.close()
    assert store._all("select subject from factoid.events order by seq") == [("one",)]
    assert store._all("select indexname, indexdef from pg_indexes where schemaname = 'factoid' order by 1") == made
    again = Postgres(url=store.dsn).open()  # makes what it misses, so a copy that lost an index name gains one
    with again.tx() as db:
        db.execute("insert into events (at, type, subject) values ('t3', 'made', 'three')")
    assert store._all("select seq, subject from factoid.events order by seq") == [(1, "one"), (2, "three")]
    assert store._all("select indexname, indexdef from pg_indexes where schemaname = 'factoid' order by 1") == made
    again.close()



def test_a_backup_label_names_a_copy_and_is_never_read_as_sql(store: PostgresStore) -> None:
    hostile = 'x" cascade; drop schema cerebro cascade; --'
    store.set_state("kept", 1)
    store.drop_backup(hostile)
    store.restore(store.backup(hostile))
    assert store.state("kept") == 1 and store._held([f"cerebro@{hostile}"]) == []
