"""Cerebro's store in a Postgres database: the workspace's data in the schema `cerebro`, and Factoid's beside it.

A workspace names it in `settings.yaml` as `store: { class: postgres }`, and keeps the connection string in its
secrets store as `postgres`, never in a file. Each write takes one transaction-level advisory lock first, so writes from
every process apply one at a time, as on SQLite, and each `seq` is drawn under that lock: a lower one always commits
first, which `changed_since` and the ledger rely on. Reads take no lock.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import secrets
import selectors
import threading
from collections.abc import Callable, Collection, Iterable, Iterator, Sequence
from contextlib import contextmanager, nullcontext, suppress
from dataclasses import asdict
from pathlib import Path
from typing import Any

import psycopg
from psycopg import errors, pq, sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.types.string import StrDumperUnknown

from cerebro.store import (
    OPEN_WAIT,
    Article,
    Compilation,
    DurableIndex,
    Identity,
    LogRow,
    Property,
    Record,
    SchemaError,
    Store,
    StoreBusy,
    StoreError,
    StoreLost,
    Where,
    busy_line,
    comparable,
    compares,
    compilation_from,
    error_line,
    identity_from,
    login,
    property_from,
    record_from,
    stands,
    utc_text,
)

from .schema import APPLICATION, LAYOUT, SCHEMAS, TABLES, copied

WAIT = 30.0  # seconds a write waits for another process's before it says the store is busy
CONNECTIONS = 4  # the most a store holds at once: it bounds what a hosted database or a session pooler sees
# A connection gives up on a server that does not answer, so one that died without a word fails in about a minute and
# never hangs: in seconds, but tcp_user_timeout in milliseconds, as libpq reads them. `lively` adds them.
LIVENESS = {"connect_timeout": 10, "keepalives": 1, "keepalives_idle": 30, "keepalives_interval": 10,
            "keepalives_count": 3, "tcp_user_timeout": 60_000}
# Each session's setup, in its first statement: the store's schema, and probes from the server, so one whose client
# went quiet mid-write, as a laptop asleep does, ends in about two minutes and lets go of the write lock.
SESSION = ("set search_path to cerebro; set tcp_keepalives_idle = 60; set tcp_keepalives_interval = 10; "
           "set tcp_keepalives_count = 6")
WRITE = int.from_bytes(hashlib.sha256(b"cerebro:write").digest()[:8], "big", signed=True)  # the write lock's key


class NoServer(StoreError):
    """No server answers at the connection string's host and port: one that is down needs starting, not another
    string."""


class Refused(StoreError):
    """A statement the server refused or ended on a sound connection, in the server's own words."""


def refused(error: psycopg.Error | Refused, dsn: str) -> StoreError:
    """What a person is told of a database that does not open, in one line with the connection string masked: the
    driver's common failures in plain words, which match only a server's English messages, and any other as the driver
    says its last try, less the statement it points into. One that does not read as a connection string, which the
    driver refuses with no state from a server, is not quoted, since the driver quotes a piece of it that may be a
    password's."""
    said = re.split(r"\n(?:Multiple connection attempts failed|LINE \d+:)", str(error))[0]
    if "password authentication failed" in said:
        return StoreError("PostgreSQL refused the user name or password in the connection string")
    if "Connection refused" in said or "failed to resolve host" in said:
        return NoServer("no PostgreSQL server answers at the host and port in the connection string")
    if re.search(r'database ".*" does not exist', said):
        return StoreError("the database in the connection string doesn't exist on the PostgreSQL server")
    unread = isinstance(error, psycopg.ProgrammingError) and error.sqlstate is None
    return StoreError("that isn't a PostgreSQL connection string: it starts with postgresql://" if unread else
                      f"the PostgreSQL database does not open ({error_line(Exception(said), dsn)})")


def owner_runs(said: str, command: str) -> SchemaError:
    """A refusal that says to run the SQL `command` as the database's owner or a superuser, shown as a command."""
    refused = SchemaError(f"{said}: connect as the database's owner or a superuser and run {command}")
    refused.commands = (command,)
    return refused


def ended(conn: psycopg.Connection[Any]) -> bool:
    """Whether the server ended an idle connection: it sends one nothing unasked, so anything to read is its last."""
    if conn.broken:
        return True
    with selectors.DefaultSelector() as waiting:  # not select(), which takes no descriptor past 1023
        waiting.register(conn, selectors.EVENT_READ)
        return bool(waiting.select(0))


def lively(dsn: str, **more: Any) -> str:
    """`dsn` with each of `LIVENESS` and `more` that neither it nor a variable libpq reads sets, or as it is when it or
    a variable names a service, whose file may set any of them: what the string, a variable or a service says wins."""
    given = conninfo_to_dict(dsn)
    unset = {o.keyword.decode() for o in pq.Conninfo.get_defaults() if o.envvar is None or
             o.envvar.decode() not in os.environ}
    if "service" in given or "service" not in unset:
        return dsn
    return make_conninfo(dsn, **{k: v for k, v in (LIVENESS | more).items() if k in unset and k not in given})


class _Text(StrDumperUnknown):
    """Text as the driver sends it, with U+FFFD in place of each NUL, which a PostgreSQL text holds none of."""

    def dump(self, obj: str) -> Any:
        return super().dump(obj.replace("\x00", "\ufffd"))


_NUL = re.compile(r"(?<!\\)((?:\\\\)*)\\u0000")  # a NUL's escape in JSON: after no backslash, or after pairs


def as_json(value: Any, **options: Any) -> str:
    """`value` as JSON for a body, with U+FFFD in place of each NUL, as `_Text` sends text."""
    return _NUL.sub(r"\1\\ufffd", json.dumps(value, **options))


def connected(dsn: str) -> psycopg.Connection[Any]:
    try:
        conn = psycopg.connect(lively(dsn, application_name=APPLICATION), autocommit=True, prepare_threshold=None)
    except psycopg.Error as error:
        raise refused(error, dsn) from None
    conn.adapters.register_dumper(str, _Text)
    return conn


class PostgresStore(Store):
    """The store of the workspace whose settings give it the id `workspace`, in one Postgres database. A thread takes
    a connection for each call, an idle one else a new one, so no call waits behind another thread's, and a connection
    is kept for the next call once its own ends."""

    contract = 2
    title, login_name = "PostgreSQL", "postgres"  # the secret the connection string is kept under: the store's name
    docs_url = "https://github.com/Endgame-Labs/cerebro/blob/main/docs/stores/postgres.md"

    def __init__(self, dsn: str, workspace: str):
        self.dsn, self.workspace, self._closed = dsn, workspace, False
        self._lock, self._waits, self._inside = threading.RLock(), threading.local(), threading.local()
        self._idle, self._slots = [connected(dsn)], threading.BoundedSemaphore(CONNECTIONS)
        try:
            self._stamp()
        except (psycopg.Error, Refused) as error:
            self.close()
            raise refused(error, dsn) from None
        except BaseException:
            self.close()
            raise

    @classmethod
    def from_settings(cls, root: Path) -> PostgresStore:
        workspace, dsn = login(root)
        return cls(dsn, workspace)

    @classmethod
    def exists(cls, root: Path) -> bool:
        with connected(login(root)[1]) as db:
            return db.execute("select to_regclass('cerebro.meta') is not null").fetchone()[0]

    def _stamp(self) -> None:
        """Make the tables in a new database, and refuse one that holds another program's, another layout or another
        workspace. A store made already is only read, so an open never waits behind another process's write."""
        made = {"application": APPLICATION, "layout": LAYOUT, "workspace": self.workspace}
        if (found := self._stamped()) == made:
            return
        if found is None:
            self._unshared()
        with self.brief_wait(OPEN_WAIT), self._tx() as db:
            db.execute("create schema if not exists cerebro")
            if (meta := self._meta()) is None:
                if db.execute("select 1 from information_schema.tables where table_schema = 'cerebro'").fetchone():
                    raise SchemaError("schema cerebro of the store's database holds another program's tables: give "
                                      "Cerebro a database of its own")
                self._vector()  # before any table: a database refused for want of it is left as it was
                for statement in TABLES.split(";"):
                    db.execute(statement)
                db.cursor().executemany("insert into meta values (%s, %s)", list(made.items()))
            elif {k: meta.get(k) for k in ("application", "layout")} != {"application": APPLICATION, "layout": LAYOUT}:
                raise SchemaError("schema cerebro of the store's database was made by another version of the "
                                  "postgres store, which this one cannot read: install the version that made it")
            elif meta.get("workspace") != self.workspace:
                raise SchemaError(f"the store's database holds the workspace {meta.get('workspace')}, not this one, "
                                  f"{self.workspace}: give each workspace a database of its own")

    def _unshared(self) -> None:
        """Refuse a pooler that hands this connection's session to another client, as one in transaction mode does:
        tables made in one session would not be found from the next. A pooler may not hand it on, so this can pass."""
        mark = secrets.token_hex(8)
        self._all("select set_config('cerebro.session', %s, false)", (mark,))
        with connected(self.dsn) as other:
            if other.execute("select current_setting('cerebro.session', true)").fetchone()[0] == mark:
                raise self._pooled()

    def _pooled(self) -> SchemaError:
        return SchemaError(f"the {self.title} store can't find its tables, likely because the connection string goes "
                           "through a pooler in transaction mode: use the database's direct address, see "
                           f"{self.docs_url}#connection-poolers")

    def _missing(self, error: psycopg.Error) -> SchemaError:
        """A table the store did not find: it stands in its schema, so the session lost its search path, or it is
        gone."""
        if self._stands(error):
            return self._pooled()
        return SchemaError(f"the {self.title} store is missing one of its tables ({str(error).partition(chr(10))[0]}): "
                           f"see {self.docs_url}#troubleshooting")

    def _stands(self, error: BaseException) -> bool:
        """Whether the table `error` says does not exist stands in the schema cerebro, read from a server's English
        message."""
        named = re.search(r'relation "([^"]+)" does not exist', str(error))
        return named is not None and bool(self._all(
            "select to_regclass('cerebro.' || quote_ident(%s)) is not null", (named[1],))[0][0])

    def _stamped(self) -> dict[str, str] | None:
        """The stamp, read as the session is set up, in one round trip: None where no table holds one."""
        with self._connection() as db:
            try:
                return db.execute("select set_config('search_path', 'cerebro', false), coalesce(json_object_agg(key, "
                                  f"value), '{{}}') from cerebro.meta; {SESSION}").fetchone()[1]
            except errors.UndefinedTable:  # one batch: the setup it ran was undone with it
                db.execute(SESSION)
                return None

    def _meta(self) -> dict[str, str] | None:
        if not self._all("select to_regclass('cerebro.meta') is not null")[0][0]:
            return None
        return dict(self._all("select key, value from meta"))

    def close(self) -> None:
        with self._lock:
            self._closed = True
            for conn in self._idle:
                conn.close()
            self._idle.clear()

    def search_index(self) -> DurableIndex:
        from .index import PostgresIndex

        return PostgresIndex(self)

    def facts_settings(self) -> dict[str, Any]:
        """Factoid's store and index in the schema `factoid`, the `vector` type its index needs made first."""
        from factoid.postgres import PostgresIndex as FactsIndex
        from factoid.stores import Postgres

        self._vector()
        live = lively(self.dsn)  # Factoid connects with the string it is given
        return {"store": Postgres(url=live, schema="factoid"), "search": FactsIndex(live, schema="factoid")}

    def _vector(self) -> None:
        """The `vector` type made in `public`, where Factoid's index looks: Factoid makes it on a path that starts with
        the role's own schema, which for a role named cerebro is this store's, and a restore drops that schema."""
        where = "select extnamespace::regnamespace::text from pg_extension where extname = 'vector'"
        with self._connection() as db:
            try:
                if (found := db.execute(where).fetchone()) is None:
                    db.execute("create extension if not exists vector schema public")
                    found = db.execute(where).fetchone()
            except psycopg.Error as error:
                if db.broken:
                    raise
                raise owner_runs(f"the {self.title} database has no vector extension, which search needs "
                                 f"({error_line(error, self.dsn)})", "create extension vector schema public") from None
        if (schema := found[0]) != "public":
            raise owner_runs(f"the vector extension is in the schema {schema}, where search can't find it",
                             "alter extension vector set schema public")

    # -- transactions: a write under the advisory lock, and the connection each call is on
    @contextmanager
    def brief_wait(self, seconds: float = OPEN_WAIT) -> Iterator[None]:
        before = getattr(self._waits, "seconds", WAIT)
        self._waits.seconds = min(seconds, before)
        try:
            yield
        finally:
            self._waits.seconds = before

    @contextmanager
    def _tx(self) -> Iterator[psycopg.Connection[Any]]:
        """One write under the store's lock; inside another, a savepoint of it. Reads sent ahead of it are asked
        again."""
        self._inside.answers = None
        with self._connection() as db:
            depth = self._inside.depth
            self._inside.depth += 1
            try:
                with self._locked(db) if not depth else nullcontext() if getattr(self._inside, "whole", False) \
                        else self._savepoint(db, depth):
                    yield db
            finally:
                self._inside.depth -= 1

    @contextmanager
    def _locked(self, db: psycopg.Connection[Any]) -> Iterator[None]:
        """A write's transaction in one pipeline: its statements go out together once the lock's answer is read, and
        only one whose answer is read, a nested write's end, or the commit, waits for the server. A write that fails
        is rolled back whole."""
        lost: BaseException | None = None
        try:
            with db.pipeline() as self._inside.pipeline:
                db.execute("begin")
                try:
                    self._take_lock(db)
                    yield
                except BaseException as error:
                    if not db.broken:
                        self._drain()
                        db.execute("rollback")
                        raise
                    lost = error  # raised once the pipeline ends: raised through its end, the driver logs a line
                else:
                    db.execute("commit")
        except psycopg.Error:  # a statement that failed with nothing read after it, said at the commit
            if lost is not None:
                raise lost from None
            if not db.broken and db.info.transaction_status != pq.TransactionStatus.IDLE:
                db.execute("rollback")
            raise
        if lost is not None:
            raise lost

    @contextmanager
    def _savepoint(self, db: psycopg.Connection[Any], depth: int) -> Iterator[None]:
        """A nested write, its results read at its end, so a statement of it that fails is raised there and undoes
        it alone."""
        db.execute(f"savepoint nested_{depth}")
        try:
            yield
            self._sync()
        except BaseException:
            if not db.broken:
                self._drain()
                db.execute(f"rollback to savepoint nested_{depth}")
                db.execute(f"release savepoint nested_{depth}")
            raise
        db.execute(f"release savepoint nested_{depth}")

    def _drain(self) -> None:
        """Once a statement failed, the server skips the rest of the pipeline until a sync: sync, so an undo that
        follows goes through. What the sync says is moot, since the write is undone."""
        if self._inside.pipeline.status == pq.PipelineStatus.ABORTED:
            with suppress(psycopg.Error):
                self._sync()

    def _sync(self) -> None:
        db = self._inside.conn
        # psycopg's sync may wait to read before the write is sent whole, with the server waiting for the rest
        with selectors.DefaultSelector() as waiting:
            waiting.register(db, selectors.EVENT_READ | selectors.EVENT_WRITE)
            while db.pgconn.flush():
                if any(events & selectors.EVENT_READ for _, events in waiting.select()):
                    db.pgconn.consume_input()
        self._inside.pipeline.sync()

    def _take_lock(self, db: psycopg.Connection[Any]) -> None:
        """Wait for the write lock as long as this thread's wait, then say the store is busy. Its answer is read before
        any other statement of the write is sent, and a wait holds for the lock alone."""
        wait, taken = getattr(self._waits, "seconds", WAIT), True
        try:
            if wait <= 0:
                taken = db.execute("select pg_try_advisory_xact_lock(%s)", (WRITE,)).fetchone()[0]
            else:
                db.execute(f"set local lock_timeout = {math.ceil(wait * 1000)}")
                db.execute("select pg_advisory_xact_lock(%s)", (WRITE,)).fetchone()
                db.execute("set local lock_timeout = 0")
        except errors.LockNotAvailable:
            taken = False
        if not taken:
            raise StoreBusy(busy_line(None))

    @contextmanager
    def exclusive(self) -> Iterator[None]:
        with self._tx():
            yield

    @contextmanager
    def ahead(self, *reads: Callable[[], object]) -> Iterator[None]:
        """Each read is run once with no rows, to learn its queries, which then go out in one pipeline: one round
        trip for them all. An answer is taken once, so a query made again in the block asks the server."""
        self._inside.planned = planned = []
        try:
            for read in reads:
                read()
        finally:
            self._inside.planned = None
        with self._connection() as db:
            with db.pipeline():  # its end reads every answer: a fetch inside it would wait once more
                sent = [((sql, repr(params)), db.execute(sql, params)) for sql, params in planned]
            answers: dict[tuple[str, str], list[Any]] = {}
            for key, cursor in sent:
                answers.setdefault(key, []).append(cursor.fetchall())
        self._inside.answers = answers
        try:
            yield
        finally:
            self._inside.answers = None

    @contextmanager
    def whole_write(self) -> Iterator[None]:
        """A nested write in the block takes no savepoint, so nothing waits for the server between the lock and the
        commit but a read."""
        before = getattr(self._inside, "whole", False)
        self._inside.whole = True
        try:
            with self._tx():
                yield
        finally:
            self._inside.whole = before

    def _all(self, sql: str, params: Sequence[Any] = ()) -> list[tuple[Any, ...]]:
        if (planned := getattr(self._inside, "planned", None)) is not None:
            planned.append((sql, params))
            return []
        if waiting := (getattr(self._inside, "answers", None) or {}).get((sql, repr(params))):
            return waiting.pop(0)
        with self._connection() as db:
            return db.execute(sql, params).fetchall()

    @contextmanager
    def _connection(self) -> Iterator[psycopg.Connection[Any]]:
        """The connection this thread's call is on: inside another call, that one's, else an idle one, else a new one,
        once fewer than `CONNECTIONS` are in calls: a call that waits its thread's wait for that says the store is busy.
        One the server ended while it was idle, as a restart or a hosted database's pause does, is closed and replaced
        before a call takes it. A drop under way is said in one line and nothing is tried again, so a write it cut off
        is never applied twice."""
        conn = getattr(self._inside, "conn", None)
        if (taken := conn is None) and not self._slots.acquire(timeout=getattr(self._waits, "seconds", WAIT)):
            raise StoreBusy(busy_line(None))
        try:
            if taken:
                with self._lock:
                    conn = self._idle.pop() if self._idle else None
                if conn is not None and ended(conn):
                    conn.close()
                    conn = None
                if conn is None:
                    conn = connected(self.dsn)
                    conn.execute(SESSION)
                self._inside.conn, self._inside.depth = conn, 0
            yield conn
        except errors.UndefinedTable as error:
            if self._inside.depth:  # said once the write is rolled back, where the session can be asked
                raise
            raise self._missing(error) from None
        except psycopg.Error as error:  # through a pooler, a drop can arrive as another error on a broken connection
            if not conn.broken:
                raise Refused(error_line(Exception(error.diag.message_primary or error), self.dsn)) from None
            raise StoreLost(f"lost the connection to the {self.title} database ({error_line(error, self.dsn)})",
                            self.docs_url) from None
        finally:
            if taken:
                self._inside.conn = None
                if conn is not None:
                    with self._lock:
                        # one a write left in its transaction, as one whose undo the server skipped, is never handed on
                        if self._closed or conn.broken or conn.info.transaction_status != pq.TransactionStatus.IDLE:
                            conn.close()
                        else:
                            self._idle.append(conn)
                self._slots.release()

    # -- articles
    @staticmethod
    def _collection(db: psycopg.Connection[Any], id: str) -> str:
        row = db.execute("select collection from articles where id = %s", (id,)).fetchone()
        if row is None:
            raise StoreError(f"article {id} does not exist: create its identity first")
        return str(row[0])

    @staticmethod
    def _changed(db: psycopg.Connection[Any], kind: str, id: str) -> psycopg.Cursor[Any]:
        """The change row, its `seq` read only by a caller that fetches it."""
        return db.execute("insert into changes (kind, id) values (%s, %s) returning seq", (kind, id))

    @staticmethod
    def _names(identity: Identity) -> list[str]:
        return sorted({identity.title.casefold(), *(alias.casefold() for alias in identity.aliases)})

    def _create(self, identity: Identity) -> None:
        with self._tx() as db:
            if db.execute("select 1 from articles where id = %s", (identity.id,)).fetchone():
                raise StoreError(f"article {identity.id} exists already: write its parts or set its fields")
            db.execute("insert into articles values (%s, %s, %s, %s, %s)", (
                identity.id, identity.collection, identity.title.casefold(), self._names(identity),
                as_json(asdict(identity))))
            self._index_keys(db, identity)
            self._changed(db, "article", identity.id)

    def _set_identity(self, identity: Identity) -> None:
        with self._tx() as db:
            collection = self._collection(db, identity.id)
            if collection != identity.collection:
                raise StoreError(f"article {identity.id} is in {collection}, and its collection cannot change: "
                                 "create an article in the other collection")
            db.execute("update articles set title = %s, names = %s, body = %s where id = %s", (
                identity.title.casefold(), self._names(identity), as_json(asdict(identity)), identity.id))
            self._index_keys(db, identity)
            self._changed(db, "article", identity.id)

    @staticmethod
    def _index_keys(db: psycopg.Connection[Any], identity: Identity) -> None:
        db.execute("delete from keys where article_id = %s", (identity.id,))
        rows = [(identity.id, key, str(v).lower()) for key, values in identity.keys.items() for v in values]
        if rows:
            db.cursor().executemany("insert into keys values (%s, %s, %s)", rows)

    def _write_compilation(self, compilation: Compilation) -> None:
        with self._tx() as db:
            self._collection(db, compilation.article)
            db.execute(
                "insert into compilations values (%s, %s, (select coalesce(max(position), -1) + 1 from compilations "
                "where article_id = %s), %s) on conflict (article_id, heading) do update set body = excluded.body",
                (compilation.article, compilation.heading, compilation.article, as_json(asdict(compilation))))
            self._changed(db, "article", compilation.article)

    def delete_compilation(self, article: str, heading: str) -> None:
        with self._tx() as db:
            if db.execute("delete from compilations where article_id = %s and heading = %s returning 1",
                          (article, heading)).fetchone():
                self._changed(db, "article", article)

    def _set_field(self, article: str, name: str, prop: Property) -> None:
        body = {"value": prop.value, "by": asdict(prop.by), "at": prop.at, "cites": prop.cites}
        with self._tx() as db:
            collection = self._collection(db, article)
            db.execute("insert into properties values (%s, %s, %s) on conflict (article_id, field) do update set "
                       "body = excluded.body", (article, name, as_json(body)))
            self._reindex(db, collection, article, name, body["value"])
            self._changed(db, "article", article)

    def drop_field(self, article: str, name: str) -> None:
        with self._tx() as db:
            collection = self._collection(db, article)
            if db.execute("delete from properties where article_id = %s and field = %s returning 1",
                          (article, name)).fetchone():
                self._reindex(db, collection, article, name, None)
                self._changed(db, "article", article)

    @staticmethod
    def _reindex(db: psycopg.Connection[Any], collection: str, article: str, field: str, value: Any) -> None:
        """Index a field's value, one row per item that compares. A protected field's written value never stands, as
        `article.stands` says, so it is not indexed."""
        db.execute("delete from property_values where article_id = %s and field = %s", (article, field))
        value, rows = value if stands(field) else None, []
        for item in value if isinstance(value, list) else [value]:
            if (scalar := comparable(item)) is not None:
                num, txt = (scalar[1], None) if scalar[0] == "n" else (None, scalar[1])
                rows.append((collection, article, field, num, txt))
        if rows:
            db.cursor().executemany("insert into property_values values (%s, %s, %s, %s, %s)", rows)

    # an article whole in one row: one statement reads one snapshot, so its parts and fields agree
    WHOLE = ("select a.body, (select coalesce(json_agg(c.body order by c.position), '[]') from compilations c where "
             "c.article_id = a.id), (select coalesce(json_object_agg(p.field, p.body order by p.field), '{}') from "
             "properties p where p.article_id = a.id) from articles a")

    @staticmethod
    def _whole(row: tuple[Any, ...]) -> Article:
        return Article(identity_from(row[0]), [compilation_from(body) for body in row[1]],
                       {name: property_from(body) for name, body in row[2].items()})

    def article(self, id: str) -> Article | None:
        return next((self._whole(row) for row in self._all(self.WHOLE + " where a.id = %s", (id,))), None)

    @staticmethod
    def _predicate(collection: str, where: Where) -> tuple[str, list[Any]]:
        """A predicate as a lookup on the number or the text of `property_values`, or on both for an `in` of both."""
        wants = where.value if where.op == "in" and isinstance(where.value, list) else [where.value]
        op = "=" if where.op == "in" else where.op
        by_column: dict[str, list[Any]] = {}
        for want in wants:
            if (scalar := comparable(want)) is not None:
                by_column.setdefault("num" if scalar[0] == "n" else "txt", []).append(scalar[1])
        if not by_column:
            return " and false", []
        lookups, params = [], []
        for column, values in by_column.items():
            test = f"{column} {op} %s" if len(values) == 1 else f"{column} = any(%s)"
            lookups.append(f"select article_id from property_values where collection = %s and field = %s and {test}")
            params += [collection, where.field, values[0] if len(values) == 1 else values]
        return f" and a.id in ({' union '.join(lookups)})", params

    def _query(self, collection: str, where: list[Where] | None = None, *, order_by: str | None = None,
               descending: bool = False, limit: int | None = None, offset: int = 0) -> list[Article]:
        sql, params = self.WHOLE, []
        if order_by is not None:  # a list orders by its least item, a number before any text
            sql += (" left join (select article_id, min(num) as n, min(txt) as t from property_values"
                    " where collection = %s and field = %s group by article_id) o on o.article_id = a.id")
            params += [collection, order_by]
        sql += " where a.collection = %s"
        params.append(collection)
        for predicate in where or []:
            clause, more = self._predicate(collection, predicate)
            sql += clause
            params += more
        if order_by is not None:
            way = " desc" if descending else ""
            sql += (f" order by (o.n is null and o.t is null), (o.n is null){way}, o.n{way},"
                    f" case when o.n is null then o.t end{way}, a.id")
        else:
            sql += " order by a.id"
        sql += " limit %s offset %s"
        params += [limit, offset]
        return [self._whole(row) for row in self._all(sql, params)]

    def named(self, name: str) -> list[str]:
        return [id for (id,) in self._all("select id from articles where names @> array[%s]::text[] order by id",
                                          (name.casefold(),))]

    def keyed(self, value: str) -> list[str]:
        return [id for (id,) in self._all(
            "select distinct article_id from keys where value = %s order by article_id", (str(value).lower(),))]

    def collections(self) -> list[str]:
        return [c for (c,) in self._all("select distinct collection from articles order by collection")]

    def linking_to(self, field: str, ids: list[str]) -> list[Identity]:
        wanted = sorted({str(id).lower() for id in ids})
        rows = self._all("select distinct a.id, a.body::text from property_values v join articles a on "
                         "a.id = v.article_id where v.field = %s and v.txt = any(%s) order by a.id",
                         (field, wanted)) if wanted else []
        return [identity_from(json.loads(body)) for _, body in rows]

    # -- first-party records
    def _keep(self, record: Record) -> None:
        with self._tx() as db:
            seq = self._changed(db, "record", record.id).fetchone()[0]
            db.execute("insert into records values (%s, %s, %s, %s) on conflict (id) do update set source = "
                       "excluded.source, seq = excluded.seq, body = excluded.body",
                       (record.id, record.source, seq, as_json(asdict(record), default=str)))

    def record(self, id: str) -> Record | None:
        row = self._all("select body from records where id = %s", (id,))
        return record_from(row[0][0]) if row else None

    def records(self, source: str) -> list[Record]:
        return [record_from(body) for (body,) in
                self._all("select body from records where source = %s order by seq", (source,))]

    # -- records a source listed and a pass has not read yet
    def _keep_unread(self, source: str, records: Sequence[Record], drop: Collection[str] = ()) -> None:
        rows = [(source, record.id, utc_text(record.at), as_json(asdict(record), default=str)) for record in records]
        with self._tx() as db:
            if drop:
                db.execute("delete from unread where source = %s and id = any(%s)", (source, list(drop)))
            if rows:
                db.cursor().executemany("insert into unread values (%s, %s, %s, %s) on conflict (source, id) do "
                                        "update set at = excluded.at, body = excluded.body", rows)

    def unread(self, source: str) -> Iterator[Record]:
        last = ("￿", "")  # past every time and id: the first page starts at the newest
        while page := self._all("select at, id, body from unread where source = %s and (at < %s or at = %s and "
                                "id < %s) order by at desc, id desc limit 500", (source, last[0], last[0], last[1])):
            yield from (record_from(body) for _, _, body in page)
            if len(page) < 500:
                return
            last = page[-1][:2]

    # -- logs and state
    def _append(self, log: str, data: dict[str, Any]) -> LogRow:
        with self._tx() as db:
            seq = db.execute("insert into logs (log, body) values (%s, %s) returning seq",
                             (log, as_json(data))).fetchone()[0]
            self._changed(db, "log", log)
        return LogRow(log, seq, data)

    def rows(self, log: str, where: dict[str, Any] | None = None, *, since: int = 0,
             limit: int | None = None, at_from: str = "") -> list[LogRow]:
        found: list[LogRow] = []
        if limit is not None and limit <= 0:
            return found
        sql, params = "select seq, body from logs where log = %s and seq > %s", [log, since]
        if at_from:
            sql += " and (body ->> 'at') collate \"C\" >= %s"
            params.append(at_from)
        for seq, data in self._all(sql + " order by seq", params):
            if all(compares(data.get(k), "=", v) for k, v in (where or {}).items()):
                found.append(LogRow(log, seq, data))
                if len(found) == limit:
                    break
        return found

    def latest(self, log: str, key: str = "id", where: dict[str, Any] | None = None) -> list[LogRow]:
        rows = self._all(
            "select seq, body from logs where seq in (select max(seq) from logs where log = %s and "
            "json_typeof(body -> %s) is distinct from 'null' and body -> %s is not null group by (body -> %s)::text) "
            "order by seq", (log, key, key, key))
        return [LogRow(log, seq, data) for seq, data in rows
                if all(compares(data.get(k), "=", v) for k, v in (where or {}).items())]

    def total(self, log: str, field: str, where: dict[str, Any] | None = None) -> float:
        sql, params = "select body -> %s, body from logs where log = %s", [field, log]
        for key, value in (where or {}).items():  # narrowed in SQL, then checked by the store's own rule
            if isinstance(value, str):
                sql += " and lower(body ->> %s) = %s"
                params += [key, value.lower()]
        total = 0.0
        for amount, body in self._all(sql, params):
            if isinstance(amount, (int, float)) and not isinstance(amount, bool) and \
                    all(compares(body.get(k), "=", v) for k, v in (where or {}).items()):
                total += amount
        return total

    def state(self, key: str) -> Any:
        row = self._all("select value from state where key = %s", (key,))
        return row[0][0] if row else None

    def states(self, keys: Iterable[str]) -> dict[str, Any]:
        keys = list(dict.fromkeys(keys))
        found = dict(self._all("select key, value from state where key = any(%s)", (keys,)))
        return {key: found.get(key) for key in keys}

    def states_ending(self, suffix: str) -> list[str]:
        return [row[0] for row in self._all("select key from state where right(key, %s) = %s", (len(suffix), suffix))]

    def _set_state(self, key: str, value: Any) -> None:
        with self._tx() as db:
            db.execute("insert into state values (%s, %s) on conflict (key) do update set value = excluded.value",
                       (key, as_json(value)))
            self._changed(db, "state", key)

    # -- what the facts layer dropped
    def keep_drops(self, document: str, drops: dict[str, Any] | None) -> None:
        with self._tx() as db:
            if drops is None:
                db.execute("delete from drops where document = %s", (document,))
            else:
                db.execute("insert into drops values (%s, %s) on conflict (document) do update set body = "
                           "excluded.body", (document, as_json(drops)))

    def drops(self) -> dict[str, dict[str, Any]]:
        return {document: body for document, body in self._all("select document, body from drops")}

    # -- history
    def cursor(self) -> int:
        return int(self._all("select coalesce(max(seq), 0) from changes")[0][0])

    def changed_since(self, cursor: int) -> tuple[list[tuple[str, str]], int]:
        found = self._all(  # one statement: the cursor it gives is the last change it read, never a later one
            "select coalesce(json_agg(json_build_array(kind, id) order by last), '[]'), (select coalesce(max(seq), 0) "
            "from changes) from (select kind, id, max(seq) as last from changes where seq > %s group by kind, id) c",
            (cursor,))
        rows, later = found[0] if found else ([], 0)  # no row only as `ahead` learns the query
        return [(kind, id) for kind, id in rows], int(later)

    # -- backing up, for cerebro upgrade: a copy of each schema in the same database, named for the label
    def backup(self, label: str) -> str:
        """A copy of Cerebro's tables and Factoid's, as one snapshot read them, each in a schema `<schema>@<label>`, in
        place of a copy an upgrade stopped before it named it."""
        with self._connection() as db, db.transaction():
            db.execute("set transaction isolation level repeatable read")
            self.drop_backup(label)
            for schema in self._held(SCHEMAS):
                copied(db, schema, f"{schema}@{label}")
        return label

    def drop_backup(self, label: str) -> None:
        with self._connection() as db:
            for schema in SCHEMAS:
                copy = sql.Identifier(f"{schema}@{label}")
                db.execute(sql.SQL("drop schema if exists {} cascade").format(copy))

    def restore(self, reference: str, check: Callable[[], None] = lambda: None) -> None:
        """In one write, `check` first: each schema dropped, and its copy named in its place."""
        copies = {schema: f"{schema}@{reference}" for schema in SCHEMAS}
        with self._tx() as db:
            held = self._held(copies.values())
            if copies["cerebro"] not in held:
                raise StoreError(f"schema {copies['cerebro']} is gone from the store's database, so the store was not "
                                 "restored")
            check()
            for schema, copy in copies.items():
                db.execute(sql.SQL("drop schema if exists {} cascade").format(sql.Identifier(schema)))
                if copy in held:
                    db.execute(sql.SQL("alter schema {} rename to {}").format(sql.Identifier(copy),
                                                                              sql.Identifier(schema)))

    def _held(self, schemas: Collection[str]) -> list[str]:
        return [s for (s,) in self._all("select schema_name from information_schema.schemata where schema_name = "
                                        "any(%s) order by schema_name", (list(schemas),))]

