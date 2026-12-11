"""The `Store` and `Index` suites Cerebro ships, on Postgres, then what only this store promises: a workspace opens it
by name with its connection string from the secrets store, says what is wrong with no secret in a line, waits a brief
wait for another writer, refuses a database it did not make for this workspace, and backs Factoid's tables up with its
own, and an open MCP session gets over a dropped connection."""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, Self

import anyio
import psycopg
import pytest
from cerebro_store_postgres import PostgresStore
from cerebro_store_postgres.schema import APPLICATION
from cerebro_store_postgres.store import WRITE, refused
from click.testing import CliRunner
from factoid.stores import Postgres
from mcp import Client
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from cerebro import Cerebro, Record
from cerebro.article import Identity
from cerebro.cli import main
from cerebro.search import DurableIndex
from cerebro.secrets import open_secrets
from cerebro.store import SchemaError, Store, StoreBusy, StoreError, busy_line, open_store, store_exists
from cerebro.suites.index import *
from cerebro.suites.store import *


@pytest.fixture
def store(dsn: str) -> Iterator[PostgresStore]:
    with PostgresStore(dsn, "wiki-1") as made:
        yield made


class Wire:
    """A connection the store opened, passed through, with any attribute a test sets in place of its own: as a server
    that refuses each statement, its `execute`."""

    def __init__(self, conn: psycopg.Connection[Any]):
        self.conn = conn

    def __getattr__(self, name: str) -> Any:
        return getattr(self.conn, name)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.conn.close()


@pytest.fixture
def wires(monkeypatch: pytest.MonkeyPatch) -> list[Wire]:
    """Each connection a store opens from here on, as a `Wire`."""
    from cerebro_store_postgres import store as module

    made, connect = [], module.connected
    monkeypatch.setattr(module, "connected", lambda dsn: made.append(Wire(connect(dsn))) or made[-1])
    return made


@pytest.fixture
def wired(dsn: str, wires: list[Wire]) -> Iterator[PostgresStore]:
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
    assert str(refused.value) == ("the PostgreSQL connection string isn't set: run cerebro secrets set postgres "
                                  "--workspace "
                                  f"{(tmp_path / 'wiki').resolve()}")
    (tmp_path / "wiki" / "settings.yaml").write_text("store:\n  class: postgres\n")
    with pytest.raises(StoreError) as refused:
        open_store(tmp_path / "wiki", {"store": {"class": "postgres"}})
    assert str(refused.value) == ("settings.yaml has no id, and the store finds its login by it: add a line such as "
                                  "id: team-wiki")
    (tmp_path / "wiki" / "settings.yaml").write_text("id: wiki-1\nstore:\n  class: postgres\n")
    unread = "that isn't a PostgreSQL connection string: it starts with postgresql://"
    for wrong, said in (("postgresql://cerebro:hunter2-k3y@127.0.0.1:1/wiki", ("no PostgreSQL server answers at the "
                         "host and port in the connection string")),
                        ("postgres//cerebro:hunter2-k3y@127.0.0.1/wiki", unread),
                        ("host=127.0.0.1 port=1 password=hunter2-k3y tailX-of-it", unread)):  # a password with a space
        open_secrets("wiki-1", root=tmp_path / "wiki").set("postgres", wrong)
        with pytest.raises(StoreError) as refused:
            open_store(tmp_path / "wiki", settings)
        fix = f": run cerebro secrets set postgres --workspace {(tmp_path / 'wiki').resolve()}"
        assert str(refused.value) == said + ("" if "no PostgreSQL server" in said else fix)  # a server down: start it


def test_the_drivers_common_failures_each_read_as_one_plain_line_and_any_other_as_its_last_try_masked() -> None:
    dsn = "postgresql://cerebro:hunter2-k3y@db.example:5432/wiki"
    tried = "\nMultiple connection attempts failed. All failures were:\n- host: 'db.example': connection failed: {}"
    for driver, said in (
            ('FATAL:  password authentication failed for user "cerebro"',
             "PostgreSQL refused the user name or password in the connection string"),
            ('FATAL:  database "wiki" does not exist',
             "the database in the connection string doesn't exist on the PostgreSQL server"),
            ("server does not support SSL, but SSL was required for hunter2-k3y",
             ("the PostgreSQL database does not open (connection failed: server does not support SSL, but SSL was "
              "required for [secret])"))):
        error = psycopg.OperationalError(f"connection failed: {driver}" + tried.format(driver))
        assert str(refused(error, dsn)) == said


def test_a_statement_the_server_ends_on_a_sound_connection_is_said_in_a_line_with_the_password_masked(
        wired: PostgresStore, wires: list[Wire], monkeypatch: pytest.MonkeyPatch) -> None:
    def cancel(*args: object) -> None:  # as a role's statement_timeout ends a call, quoting the password
        raise psycopg.errors.QueryCanceled("canceling statement due to statement timeout for hunter2-k3y")

    monkeypatch.setattr(wired, "dsn", make_conninfo(wired.dsn, password="hunter2-k3y"))
    for wire in wires:
        wire.execute = cancel
    with pytest.raises(StoreError, match=r"^canceling statement due to statement timeout for \[secret\]$"):
        wired.state("n")


def test_a_nul_which_postgres_text_cannot_hold_lands_as_the_replacement_character(store: PostgresStore) -> None:
    from cerebro.article import Identity

    store.create(Identity("things/alder", "things", "Alder\x00 Gate"))
    assert store.article("things/alder").identity.title == "Alder\ufffd Gate"


def test_a_write_to_a_read_only_database_is_refused_in_a_plain_line(dsn: str) -> None:
    PostgresStore(dsn, "wiki-1").close()
    with psycopg.connect(dsn, autocommit=True) as db:  # as a hosted database whose disk is full turns read-only
        db.execute(sql.SQL("alter database {} set default_transaction_read_only = on").format(
            sql.Identifier(conninfo_to_dict(dsn)["dbname"])))
    with PostgresStore(dsn, "wiki-1") as store, pytest.raises(
            StoreError, match="^cannot execute [A-Z]+ in a read-only transaction$"):
        store.set_state("n", 1)


def test_a_database_that_refuses_the_vector_extension_is_told_in_a_line_with_the_password_masked(
        wired: PostgresStore, wires: list[Wire], monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object) -> None:  # as a server whose refusal quotes the password
        raise psycopg.errors.InsufficientPrivilege("permission denied for a role with password hunter2-k3y")

    store = wired
    monkeypatch.setattr(store, "dsn", make_conninfo(store.dsn, password="hunter2-k3y"))
    wires[0].execute = refuse
    with pytest.raises(StoreError, match="^the PostgreSQL database has no vector extension, which search needs") \
            as refused:
        store.facts_settings()
    assert "hunter2" not in str(refused.value) and "[secret]" in str(refused.value)
    assert str(refused.value).endswith(": connect as the database's owner or a superuser and run create extension "
                                       "vector schema public")
    assert refused.value.commands == ("create extension vector schema public",)


def test_a_database_that_keeps_the_vector_extension_in_another_schema_is_refused_with_the_fix(dsn: str) -> None:
    with psycopg.connect(dsn, autocommit=True) as db:  # as Supabase's dashboard adds it
        db.execute("create schema extensions; create extension vector schema extensions")
    with pytest.raises(SchemaError) as refused:
        PostgresStore(dsn, "wiki-1")
    assert str(refused.value) == ("the vector extension is in the schema extensions, where search can't find it: "
                                  "connect as the database's owner or a superuser and run alter extension "
                                  "vector set schema public")
    with psycopg.connect(dsn, autocommit=True) as db:
        db.execute("alter extension vector set schema public")
    PostgresStore(dsn, "wiki-1").close()


def test_a_database_with_no_vector_extension_is_refused_before_any_table_is_made_in_it(dsn: str) -> None:
    role = f"maker_{make_conninfo(dsn).rpartition('cerebro_test_')[2][:12]}"
    name = conninfo_to_dict(dsn)["dbname"]
    with psycopg.connect(dsn, autocommit=True) as db:  # a role that owns the database and cannot add the extension
        db.execute(sql.SQL("create role {} login password {}").format(
            sql.Identifier(role), sql.Literal(conninfo_to_dict(dsn).get("password") or "unasked")))
        db.execute(sql.SQL("alter database {} owner to {}").format(sql.Identifier(name), sql.Identifier(role)))
    try:
        with pytest.raises(SchemaError, match="^the PostgreSQL database has no vector extension, which search needs"):
            PostgresStore(make_conninfo(dsn, user=role), "wiki-1")
        with psycopg.connect(dsn, autocommit=True) as db:
            assert db.execute("select to_regnamespace('cerebro')").fetchone() == (None,)
            db.execute(sql.SQL("alter database {} owner to current_user").format(sql.Identifier(name)))
    finally:
        with psycopg.connect(dsn, autocommit=True) as db:
            db.execute(sql.SQL("drop role {}").format(sql.Identifier(role)))
    PostgresStore(dsn, "wiki-2").close()  # another workspace, once it can be made, takes the database


def test_a_store_that_cannot_find_a_table_says_whether_its_session_lost_the_schema_or_the_table_is_gone(
        wired: PostgresStore, wires: list[Wire]) -> None:
    store, docs = wired, "https://github.com/Endgame-Labs/cerebro/blob/main/docs/stores/postgres.md"
    wires[0].execute("set search_path to public")  # as a pooler in transaction mode hands over another connection
    with pytest.raises(SchemaError) as refused, store.exclusive():  # said once the write around it is rolled back
        store.state("n")
    assert str(refused.value) == (
        "the PostgreSQL store can't find its tables, likely because the connection string goes through a pooler in "
        f"transaction mode: use the database's direct address, see {docs}#connection-poolers")
    wires[0].execute("set search_path to cerebro; drop table state")
    with pytest.raises(SchemaError) as refused, store.exclusive():  # its last statement fails: all of it is undone
        store.append("proposals", {"id": "p_1"})
        store.set_state("n", 1)
    assert store.rows("proposals") == []
    assert str(refused.value) == ('the PostgreSQL store is missing one of its tables (relation "state" does not '
                                  f"exist): see {docs}#troubleshooting")


def test_a_new_database_behind_a_pooler_that_shares_its_session_is_refused_before_any_table_is_made(
        dsn: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from contextlib import nullcontext

    from cerebro_store_postgres import store as module

    first: list[psycopg.Connection[Any]] = []

    def sharing(dsn: str) -> Any:  # as a pooler in transaction mode hands the next client the session one left
        if first:
            return nullcontext(first[0])
        first.append(module.psycopg.connect(dsn, autocommit=True))
        return first[0]

    monkeypatch.setattr(module, "connected", sharing)
    with pytest.raises(SchemaError, match="^the PostgreSQL store can't find its tables, likely because"):
        PostgresStore(dsn, "wiki-1")
    with psycopg.connect(dsn, autocommit=True) as db:
        assert db.execute("select to_regnamespace('cerebro')").fetchone() == (None,)


@pytest.fixture
def traced(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[tuple[list[Any], Callable[[], int]]]:
    """The connections stores open from here on, and the times they waited for the server: each query, sync or flush
    one sent, a flush right after a sync in the same wait."""
    from cerebro_store_postgres import store as module

    if sys.platform != "linux":
        pytest.skip("the driver traces a connection on Linux alone")
    opened, connect, log = [], module.connected, tmp_path / "sent"

    def traced(dsn: str) -> psycopg.Connection[Any]:
        conn = connect(dsn)
        conn.pgconn.trace(out.fileno())
        opened.append(conn)
        return conn

    def waits() -> int:
        for conn in opened:
            conn.pgconn.untrace()  # writes out what it traced
            conn.pgconn.trace(out.fileno())
        sent = re.findall(r"\tF\t\d+\t(\w+)", log.read_text())
        return sum(m in ("Query", "Sync") or m == "Flush" and sent[i - 1] != "Sync" for i, m in enumerate(sent))

    monkeypatch.setattr(module, "connected", traced)
    with log.open("w") as out:
        yield opened, waits


def test_an_open_is_one_connection_and_one_round_trip_each_read_one_and_a_write_one_and_one_for_each_read_in_it(
        dsn: str, traced: tuple[list[Any], Callable[[], int]]) -> None:
    opened, waits = traced

    def cost(call: Callable[[], object]) -> int:
        before = waits()
        call()
        return waits() - before

    PostgresStore(dsn, "wiki-1").close()  # made: the open below finds its tables
    made, before = len(opened), waits()
    store = PostgresStore(dsn, "wiki-1")
    assert (len(opened) - made, waits() - before) == (1, 1)
    make(store, "things/a", stage="open")
    store.write_compilation(Compilation("things/a", "Summary", "It moved.", by="things/article"))
    store.keep(Record(id="r_1", source="notes", revision="1", fields={}))
    store.keep_unread("notes", [Record(id="n_1", source="notes", revision="1", fields={})])
    index = store.search_index()
    reads = {"article": lambda: store.article("things/a"), "named": lambda: store.named("things/a"),
             "query": lambda: store.query("things", [Where("stage", "=", "open")], order_by="stage"),
             "keyed": lambda: store.keyed("a"), "collections": store.collections,
             "linking_to": lambda: store.linking_to("stage", ["open"]), "record": lambda: store.record("r_1"),
             "records": lambda: store.records("notes"), "unread": lambda: list(store.unread("notes")),
             "rows": lambda: store.rows("spend"), "latest": lambda: store.latest("spend"),
             "total": lambda: store.total("spend", "usd"), "state": lambda: store.state("n"),
             "states": lambda: store.states(["n", "m"]), "states_ending": lambda: store.states_ending("n"),
             "drops": store.drops, "cursor": store.cursor, "changed_since": lambda: store.changed_since(0),
             "search": lambda: index.search("articles", "moved", 5), "ids": lambda: index.ids("articles", {}),
             "synced": lambda: index.synced("articles"), "facts_settings": store.facts_settings}
    assert {name: cost(read) for name, read in reads.items()} == dict.fromkeys(reads, 1)
    ahead = [reads[name] for name in ("article", "linking_to", "records", "latest", "state")]
    alone = [read() for read in ahead]

    def together() -> list[object]:
        with store.ahead(*ahead):
            return [read() for read in ahead]

    assert cost(together) == 1
    assert together() == alone
    assert cost(lambda: store.set_state("n", 1)) == 2  # begin and the lock; the row, its change and the commit
    assert store.states(key for key in ("n", "n", "m")) == {"n": 1, "m": None}

    def nested() -> None:
        with store.exclusive():
            store.set_state("a", 1)
            store.state("a")
            store.append("proposals", {"id": "p_1"})

    assert cost(nested) == 6  # the lock, each nested write's end, the read, the row's seq, the commit

    def whole() -> None:
        with store.whole_write():
            store.set_state("a", 2)
            store.state("a")
            store.append("proposals", {"id": "p_2"})

    assert cost(whole) == 4  # the lock, the read, the row's seq, the commit
    assert len(opened) == made + 1


def test_a_read_sent_ahead_is_asked_again_once_a_write_in_the_block_lands(store: PostgresStore) -> None:
    store.set_state("n", 1)
    with store.ahead(lambda: store.state("n")):
        store.set_state("n", 2)
        assert store.state("n") == 2


def test_a_thread_reads_on_a_connection_of_its_own_while_another_thread_writes(store: PostgresStore) -> None:
    import threading

    read = threading.Event()
    with store.exclusive():
        store.set_state("n", 1)
        thread = threading.Thread(target=lambda: store.state("n") is None and read.set())
        thread.start()
        assert read.wait(10)
    thread.join(10)


def test_a_writes_wait_holds_for_the_lock_alone_and_never_for_a_row_its_statements_wait_on(
        store: PostgresStore, dsn: str) -> None:
    import threading
    import time

    def write() -> None:
        with store.brief_wait(0.05):
            store.set_state("n", 1)

    store.set_state("n", 0)
    with psycopg.connect(dsn, autocommit=True) as other, other.transaction():
        other.execute("select 1 from cerebro.state where key = 'n' for update")  # as another program might
        writer = threading.Thread(target=write)
        writer.start()
        time.sleep(0.5)  # ten times the write's wait for the lock
    writer.join(10)
    assert store.state("n") == 1


def test_a_close_while_another_thread_is_in_a_call_closes_its_connection_once_the_call_ends(
        store: PostgresStore, dsn: str) -> None:
    import threading

    inside, ended = threading.Event(), threading.Event()

    def write() -> None:
        with store.exclusive():
            store.set_state("a", 1)
            inside.set()
            ended.wait(10)

    writer = threading.Thread(target=write)
    writer.start()
    assert inside.wait(10)
    store.close()
    ended.set()
    writer.join(10)
    assert served(dsn) == 0


def test_a_connection_the_server_ended_while_it_was_idle_is_replaced_before_a_call_takes_it(
        store: PostgresStore, dsn: str) -> None:
    import threading
    import time

    def together(call: Callable[[], object]) -> list[str]:
        gate, failed = threading.Barrier(4), []

        def one() -> None:
            gate.wait(10)
            try:
                call()
            except StoreError as error:
                failed.append(str(error))

        threads = [threading.Thread(target=one) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
        return failed

    def write() -> None:
        with store.brief_wait(10):
            store.set_state("n", 1)

    with psycopg.connect(dsn, autocommit=True) as other, other.transaction():
        other.execute("select pg_advisory_xact_lock(%s)", (WRITE,))
        writers = [threading.Thread(target=write) for _ in range(4)]
        for writer in writers:  # each waits for the lock on a connection of its own
            writer.start()
        for _ in range(100):  # until each waits for the lock on a connection of its own
            if read(dsn, "select count(*) from pg_stat_activity where application_name = 'cerebro' and "
                         "wait_event_type = 'Lock'") == [(4,)]:
                break
            time.sleep(0.05)
    for writer in writers:
        writer.join(10)
    dropped(dsn)  # as a restart of the server, or a hosted database's pause
    assert served(dsn) == 0
    assert together(lambda: store.state("n")) == []


def test_a_burst_of_calls_holds_four_connections_at_most_and_each_call_waits_its_turn_and_lands(
        wired: PostgresStore, wires: list[Wire], dsn: str) -> None:
    import threading

    def write(n: int) -> None:
        with wired.brief_wait(10):
            wired.set_state(f"n{n}", n)

    with psycopg.connect(dsn, autocommit=True) as other, other.transaction():
        other.execute("select pg_advisory_xact_lock(%s)", (WRITE,))  # each call holds its connection while it waits
        writers = [threading.Thread(target=write, args=(n,)) for n in range(12)]
        for writer in writers:
            writer.start()
        assert served(dsn, more_than=3) == 4
    for writer in writers:
        writer.join(10)
    assert sum(not wire.closed for wire in wires) == 4  # the one a new database's open checks its session on is closed
    assert wired.states(f"n{n}" for n in range(12)) == {f"n{n}": n for n in range(12)}


def test_a_call_that_waits_its_threads_wait_for_a_connection_says_the_store_is_busy(
        dsn: str, monkeypatch: pytest.MonkeyPatch) -> None:
    import threading

    from cerebro_store_postgres import store as module

    monkeypatch.setattr(module, "CONNECTIONS", 1)
    said: list[str] = []

    def read() -> None:
        try:
            with store.brief_wait(0):
                store.state("n")
        except StoreBusy as busy:
            said.append(str(busy))

    with PostgresStore(dsn, "wiki-1") as store, store.exclusive():  # the one connection is in a call
        reader = threading.Thread(target=read)
        reader.start()
        reader.join(2)
    assert said == [busy_line(None)]


def test_a_store_whose_connections_are_past_the_first_1024_files_of_its_process_reads_as_any_other(dsn: str) -> None:
    resource = pytest.importorskip("resource")
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    if 0 <= hard < 1200:
        pytest.skip("the process may not hold 1200 files")
    resource.setrlimit(resource.RLIMIT_NOFILE, (max(soft, 1200) if hard < 0 else min(max(soft, 1200), hard), hard))
    held = [os.open(os.devnull, os.O_RDONLY) for _ in range(1100)]  # as a busy server holds many sockets
    try:
        with PostgresStore(dsn, "wiki-1") as store:
            assert (store.state("n"), store.state("n")) == (None, None)
    finally:
        for fd in held:
            os.close(fd)
        resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))


def test_a_write_in_a_brief_wait_says_the_store_is_busy_while_another_process_writes_and_goes_once_it_ends(
        store: PostgresStore, dsn: str) -> None:
    with psycopg.connect(dsn, autocommit=True) as other, other.transaction():
        other.execute("select pg_advisory_xact_lock(%s)", (WRITE,))
        with pytest.raises(StoreBusy, match="busy: another process"), store.brief_wait(0.2):
            store.set_state("n", 1)
        with pytest.raises(StoreBusy), store.brief_wait(0):
            store.set_state("n", 1)
        drawn = other.execute("select last_value from pg_sequences where sequencename = 'changes_seq_seq'").fetchone()
    assert drawn == (None,)  # nothing of the write was sent before the lock's answer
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
        with pytest.raises(StoreError, match=r"^the PostgreSQL database does not open \(permission denied for schema "
                                             r"cerebro\)$"):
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
    made = read(store.dsn, "select indexname, indexdef from pg_indexes where schemaname = 'factoid' order by 1")
    store.backup("0.1.0-20261209-090000")  # an upgrade stopped before it named its copy, then one in the same second
    copy = store.backup("0.1.0-20261209-090000")
    with facts.tx() as db:
        db.execute("insert into events (at, type, subject) values ('t2', 'made', 'two')")
    store.restore(copy)
    facts.close()
    assert read(store.dsn, "select subject from factoid.events order by seq") == [("one",)]
    assert read(store.dsn, "select indexname, indexdef from pg_indexes where schemaname = 'factoid' order by 1") == made
    again = Postgres(url=store.dsn).open()  # makes what it misses, so a copy that lost an index name gains one
    with again.tx() as db:
        db.execute("insert into events (at, type, subject) values ('t3', 'made', 'three')")
    assert read(store.dsn, "select seq, subject from factoid.events order by seq") == [(1, "one"), (2, "three")]
    assert read(store.dsn, "select indexname, indexdef from pg_indexes where schemaname = 'factoid' order by 1") == made
    again.close()



def test_a_backup_label_names_a_copy_and_is_never_read_as_sql(store: PostgresStore) -> None:
    hostile = 'x" cascade; drop schema cerebro cascade; --'
    store.set_state("kept", 1)
    store.drop_backup(hostile)
    store.restore(store.backup(hostile))
    assert store.state("kept") == 1 and read(store.dsn, "select 1 from information_schema.schemata where "
                                            f"schema_name = 'cerebro@{hostile}'") == []


def read(dsn: str, query: str) -> list[tuple[Any, ...]]:
    with psycopg.connect(dsn, autocommit=True) as db:
        return db.execute(query).fetchall()


def served(dsn: str, more_than: int = -1) -> int:
    """How many connections of the store the server serves: once those it is ending have ended, or once there are
    more than `more_than`, waiting a while for either."""
    import time

    with psycopg.connect(dsn, autocommit=True) as db:
        for _ in range(50):
            count = db.execute("select count(*) from pg_stat_activity where datname = current_database() and "
                               "application_name = %s", (APPLICATION,)).fetchone()[0]
            if count == 0 if more_than < 0 else count > more_than:
                break
            time.sleep(0.1)
    return count


def dropped(dsn: str, *programs: str) -> None:
    """Each connection the named programs hold to the database cut, as a restart of its server cuts them."""
    with psycopg.connect(dsn, autocommit=True) as db:
        db.execute("select pg_terminate_backend(pid) from pg_stat_activity where datname = current_database() and "
                   "application_name = any(%s)", (list(programs or [APPLICATION]),))


@pytest.mark.parametrize("way", ["write", "read", "facts_settings", "backup"])
def test_each_way_into_the_store_says_a_dropped_connection_in_its_line_and_the_next_call_connects_again(
        store: PostgresStore, dsn: str, way: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from cerebro_store_postgres import store as module

    call = {"write": lambda: store.set_state("n", 1), "read": lambda: store.state("n"),
            "facts_settings": store.facts_settings, "backup": lambda: store.backup("0.1.11-20261209-100000")}[way]
    monkeypatch.setattr(module, "ended", lambda conn: False)  # as a drop the client has not heard of yet
    dropped(dsn)
    with pytest.raises(StoreError, match="^lost the connection to the PostgreSQL database"):
        call()
    call()


def test_a_drop_a_pooler_passes_on_as_another_driver_error_is_said_as_a_drop_and_the_next_call_connects_again(
        wired: PostgresStore, wires: list[Wire]) -> None:
    store, cut = wired, wires[0]

    def execute(*args: object) -> None:  # as PgBouncer in session mode leaves the connection once the server restarts
        cut.broken = True
        raise psycopg.InternalError("received 2 results from command 'BEGIN'")

    cut.execute = execute
    with pytest.raises(StoreError, match=r"^lost the connection to the PostgreSQL database \(received 2 results"):
        store.state("n")
    assert store.state("n") is None


def test_a_server_that_never_answers_is_given_up_on_and_a_quiet_connection_checks_its_server_is_there(
        dsn: str, wires: list[Wire], monkeypatch: pytest.MonkeyPatch) -> None:
    from cerebro_store_postgres import store as module

    monkeypatch.setitem(module.LIVENESS, "connect_timeout", 2)  # the least the driver waits
    with (socket.create_server(("127.0.0.1", 0)) as silent,  # takes the connection and never says a word
          pytest.raises(StoreError, match="^the PostgreSQL database does not open")):
        PostgresStore(make_conninfo(dsn, host="127.0.0.1", port=silent.getsockname()[1]), "wiki-1")
    with PostgresStore(dsn, "wiki-1") as store:
        wanted = {k: str(v) for k, v in module.LIVENESS.items()}.items()
        assert wanted <= wires[0].info.get_parameters().items()
        facts = store.facts_settings()  # Factoid's own connections too
        assert all(wanted <= conninfo_to_dict(url).items() for url in (facts["store"].url, facts["search"].url))


def test_what_a_connection_string_or_a_variable_libpq_reads_sets_wins_over_the_stores_own_settings(
        dsn: str, wires: list[Wire], monkeypatch: pytest.MonkeyPatch) -> None:
    with PostgresStore(make_conninfo(dsn, application_name="mine", connect_timeout=3), "wiki-1"):
        said = wires[0].info.get_parameters()
    assert (said["application_name"], said["connect_timeout"], said["keepalives_idle"]) == ("mine", "3", "30")
    monkeypatch.setenv("PGCONNECT_TIMEOUT", "4")
    opened = len(wires)
    with PostgresStore(dsn, "wiki-1"):
        assert wires[opened].info.get_parameters()["connect_timeout"] == "4"


def test_a_write_a_dropped_connection_cut_off_is_never_carried_on_over_a_new_connection(
        store: PostgresStore, dsn: str, caplog: pytest.LogCaptureFixture) -> None:
    lost = "^lost the connection to the PostgreSQL database"
    with pytest.raises(StoreError, match=lost), store.exclusive():
        store.set_state("a", 1)
        dropped(dsn)
        assert served(dsn) == 0  # the drop has landed
        with pytest.raises(StoreError, match=lost + r" \((?!the connection is)"):  # the server's own reason
            store.set_state("b", 1)
        store.set_state("c", 1)
    assert (store.state("a"), store.state("c")) == (None, None)
    assert not caplog.records  # nothing the driver says reaches a person


def test_a_nested_write_the_server_refuses_is_undone_alone_and_the_write_around_it_goes_on(
        store: PostgresStore, dsn: str) -> None:
    with psycopg.connect(dsn, autocommit=True) as db:  # as a rule another program added to the table would
        db.execute("create function cerebro.refuse() returns trigger language plpgsql as $$ begin raise exception "
                   "'refused'; end $$; create trigger refuse before insert on cerebro.drops for each row execute "
                   "function cerebro.refuse()")
    with store.exclusive():
        store.set_state("a", 1)
        with pytest.raises(StoreError, match="^refused$"):
            store.keep_drops("doc", {"dropped": 1})
        store.set_state("c", 1)
    assert (store.state("a"), store.state("c"), store.drops()) == (1, 1, {})


def test_a_nested_write_the_server_refuses_in_a_whole_write_undoes_all_of_it(store: PostgresStore, dsn: str) -> None:
    with psycopg.connect(dsn, autocommit=True) as db:
        db.execute("create function cerebro.refuse() returns trigger language plpgsql as $$ begin raise exception "
                   "'refused'; end $$; create trigger refuse before insert on cerebro.drops for each row execute "
                   "function cerebro.refuse()")
    with pytest.raises(StoreError, match="^refused$"), store.whole_write():
        store.set_state("a", 1)
        store.keep_drops("doc", {"dropped": 1})
        store.set_state("c", 1)
    assert (store.state("a"), store.state("c"), store.drops()) == (None, None, {})


def test_a_write_that_stops_with_a_refused_statement_unread_hands_the_next_call_a_sound_connection(
        wired: PostgresStore, wires: list[Wire]) -> None:
    with pytest.raises(RuntimeError), wired.exclusive():
        next(wire for wire in wires if not wire.closed).execute(  # refused after the write stops, so never read
            "do $$ begin perform pg_sleep(0.5); raise exception 'refused'; end $$")
        raise RuntimeError("the write stops")
    assert wired.state("n") is None


@pytest.mark.timeout(10)  # a statement left part sent waits forever
def test_a_nested_write_larger_than_the_sockets_buffer_lands(wired: PostgresStore, wires: list[Wire]) -> None:
    for wire in (wire for wire in wires if not wire.closed):  # as over a cold network link: a little at a time
        with socket.socket(fileno=os.dup(wire.pgconn.socket)) as sent:
            sent.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 16_384)
    with wired.exclusive():
        wired.set_state("cursor:things", "x" * 1_000_000)
    assert wired.state("cursor:things") == "x" * 1_000_000


def test_after_a_failed_facts_call_the_next_opens_factoids_store_and_index_afresh_and_each_close_closes_them(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dsn: str) -> None:
    from cerebro import Cerebro
    from cerebro.errors import CerebroError

    def held() -> int:
        with psycopg.connect(dsn, autocommit=True) as db:
            return db.execute("select count(*) from pg_stat_activity where datname = current_database() and "
                              "application_name = 'factoid'").fetchone()[0]

    def broken(*args: Any) -> Any:
        raise RuntimeError("not a connection")

    def refused(*args: Any) -> Any:  # as a model call that failed inside a facts call is said
        raise CerebroError("a model call failed")

    workspace(tmp_path / "wiki", monkeypatch, dsn)
    with Cerebro(tmp_path / "wiki", trusted=True) as cerebro:
        facts = cerebro.extraction
        facts.counts(), facts.app.index.bm25("facts", "alder", 1)
        before = held()
        dropped(dsn, "factoid")
        with pytest.raises(CerebroError, match=r"^a facts call failed \(terminating connection due to administrator "
                                                 r"command\): try again, or see https://.*#troubleshooting$"):
            facts.counts()  # the failed call, never tried again
        facts.counts(), facts.app.index.bm25("facts", "alder", 1)
        monkeypatch.setattr(facts.app.store, "query", broken)
        with pytest.raises(CerebroError, match="not a connection"):
            facts.counts()
        facts.counts(), facts.app.index.bm25("facts", "alder", 1)
        assert held() == before
        dropped(dsn, "factoid")
        monkeypatch.setattr(facts.app.store, "query", refused)
        with pytest.raises(CerebroError, match="^a model call failed$"):
            facts.counts()
        facts.counts()
    assert held() == 0


def test_reads_of_facts_on_a_role_capped_below_what_a_process_holds_fail_in_a_line_and_answer_once_the_load_ends(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dsn: str) -> None:
    import threading
    import uuid

    from cerebro.caller import Caller
    from cerebro.errors import CerebroError

    you, role = Caller("you", "person"), f"capped_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(dsn, autocommit=True) as db:  # as a hosted plan or a session pooler caps a client
        db.execute(f'create role "{role}" login connection limit 6')
        db.execute(f'grant all on database "{conninfo_to_dict(dsn)["dbname"]}" to "{role}"; '
                   f'grant create on schema public to "{role}"; create extension if not exists vector schema public')
    workspace(tmp_path / "wiki", monkeypatch, make_conninfo(dsn, user=role))
    failed: list[BaseException] = []
    try:
        with Cerebro(tmp_path / "wiki", trusted=True) as cerebro:
            cerebro.store.create(Identity("things/a", "things", "A", {"code": ["C1"]}))

            def reads() -> None:
                for _ in range(4):
                    try:
                        cerebro.query(you, "facts", {"about": "things/a"}), cerebro.read(you, ["things/a"])
                    except BaseException as error:  # noqa: BLE001 - each is kept, to check how it is said
                        failed.append(error)

            threads = [threading.Thread(target=reads) for _ in range(12)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            assert all(cerebro.query(you, "facts", {"about": "things/a"}) for _ in range(3))
    finally:
        with psycopg.connect(dsn, autocommit=True) as db:
            db.execute("select pg_terminate_backend(pid) from pg_stat_activity where usename = %s", (role,))
            db.execute(f'drop owned by "{role}"; drop role "{role}"')
    assert all(isinstance(error, CerebroError) for error in failed), {type(e).__name__ for e in failed}


def test_a_failed_facts_call_leaves_each_call_under_way_its_store_until_it_ends_and_then_closes_it(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dsn: str) -> None:
    import threading

    from cerebro import Cerebro
    from cerebro.facts import FactNotFound

    def held() -> int:
        with psycopg.connect(dsn, autocommit=True) as db:
            return db.execute("select count(*) from pg_stat_activity where datname = current_database() and "
                              "application_name = 'factoid'").fetchone()[0]

    workspace(tmp_path / "wiki", monkeypatch, dsn)
    with Cerebro(tmp_path / "wiki", trusted=True) as cerebro:
        facts = cerebro.extraction
        facts.counts()
        before, old, inside, go, read = held(), facts.app.store, threading.Event(), threading.Event(), []
        query = old.query

        def waits(*args: Any) -> Any:  # a read under way on the store, sent once the next call has begun
            inside.set()
            go.wait(10)
            return query(*args)

        monkeypatch.setattr(old, "query", waits)
        reader = threading.Thread(target=lambda: read.append(facts.counts()))
        reader.start()
        inside.wait(10)
        with pytest.raises(FactNotFound):
            facts.retract("fact_none")  # a caller's bad id fails its call
        facts.counts()  # the next call, on a store opened afresh
        go.set()
        reader.join()
        assert read and held() == before  # the read under way ended on its store, which then closed


def test_a_read_a_query_of_facts_and_an_admit_over_mcp_each_wait_on_the_server_no_more_than_their_budget(
        tmp_path: Path, dsn: str, traced: tuple[list[Any], Callable[[], int]]) -> None:
    from cerebro.fakes import FakeConnector, FakeExtraction
    from cerebro.mcp import server

    _, waits = traced
    note = Record(id="n1", source="notes", revision="1", at="2026-11-10T09:00:00Z", body="Birch closes the gate.",
                  keys={"code": ["A"]})
    (tmp_path / "settings.yaml").write_text("{}\n")
    calls = {"read": {"ids": ["things/a"]}, "query": {"from": "facts", "about": "things/a"},
             "admit": {"article": "things/b", "frontmatter": {"title": "B"}, "reason": "x"}}
    with Cerebro(tmp_path, store=PostgresStore(dsn, "wiki-1"), extraction=FakeExtraction(), trusted=True,
                 connectors=[FakeConnector("notes", [note])]) as workspace:
        workspace.run_once()
        workspace.store.create(Identity("things/a", "things", "A", {"code": ["A"]}))

        async def each() -> dict[str, int]:
            spent = {}
            async with Client(server(workspace, log=False)) as client:
                for tool, args in calls.items():
                    before = waits()
                    assert not (await client.call_tool(tool, args)).is_error
                    spent[tool] = waits() - before
            return spent

        # read and query send their reads ahead together, as the count after each call does, and admit's nested writes
        # take no savepoint
        assert anyio.run(each) == {"read": 2, "query": 7, "admit": 15}


def test_an_open_mcp_session_says_dropped_connections_in_one_line_and_its_next_call_connects_again(
        tmp_path: Path, dsn: str) -> None:
    env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")} | {
        "XDG_CONFIG_HOME": str(tmp_path / "config"), "CEREBRO_SECRETS_STORE": "file",
        "PYTHON_KEYRING_BACKEND": "keyring.backends.fail.Keyring"}
    root = tmp_path / "wiki"
    for args, given in ((["init", str(root), "--store", "postgres", "--timezone", "UTC", "--no-cap"], None),
                        (["secrets", "set", "postgres", "--workspace", str(root)], dsn)):
        assert CliRunner().invoke(main, args, input=given, env=env).exit_code == 0
    server = subprocess.Popen([sys.executable, "-c", "from cerebro.cli import main; main()", "mcp", "--workspace",
                               str(root)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, env=env)
    assert server.stdin is not None and server.stdout is not None

    def ask(id: int, method: str, params: dict[str, Any]) -> dict[str, Any]:
        server.stdin.write(json.dumps({"jsonrpc": "2.0", "id": id, "method": method, "params": params}) + "\n")
        server.stdin.flush()
        return json.loads(server.stdout.readline())

    query = {"name": "query", "arguments": {"from": "facts"}}  # Factoid's store and Cerebro's
    try:
        ask(1, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                              "clientInfo": {"name": "probe", "version": "0"}})
        replies = [ask(2, "tools/call", query)]
        with psycopg.connect(dsn, autocommit=True) as db:  # as a restart of the server drops them
            db.execute("select pg_terminate_backend(pid) from pg_stat_activity where datname = current_database() "
                       "and application_name = any(%s)", ([APPLICATION, "factoid"],))
        replies += [ask(3, "tools/call", query), ask(4, "tools/call", query)]
    finally:
        _, err = server.communicate(timeout=30)
    assert [reply["result"].get("isError", False) for reply in replies] == [False, True, False]
    assert re.fullmatch(  # Factoid's connection, or Cerebro's if it has not heard of the drop by the call
        r"Error executing tool query: (a facts call failed|lost the connection to the PostgreSQL database) \("
        r"terminating connection due to administrator command\): try again, or see "
        r"https://github\.com/Endgame-Labs/cerebro/blob/main/docs/stores/postgres\.md#troubleshooting",
        replies[1]["result"]["content"][0]["text"])
    assert "Traceback" not in err, err
