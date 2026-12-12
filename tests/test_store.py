"""The `Store` suite against the in-memory fake, and against the SQLite store in memory and in a file. Then what only
the SQLite store promises: an index behind every query, two processes on one file, a schema version, durability, and
the settings that open it."""

from __future__ import annotations

import datetime
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import ClassVar

import pytest

from cerebro import Cerebro, __version__
from cerebro.article import Compilation, Identity, Property
from cerebro.caller import Caller
from cerebro.connector import Record
from cerebro.fakes import MemoryIndex, MemoryStore
from cerebro.search import ARTICLES
from cerebro.store import (
    CONTRACT,
    DEFAULT_PATH,
    OPEN_WAIT,
    LogRow,
    SchemaError,
    SQLiteStore,
    Store,
    StoreBusy,
    StoreError,
    StoreSettingsError,
    Where,
    append_later,
    landed,
    open_store,
    store_exists,
)
from cerebro.suites.store import *
from cerebro.tokens import Tokens
from cerebro.trust import trust, trusted, workspace_id

YOU = Caller("you", "person")
T1 = "2026-11-01T09:00:00Z"


@pytest.fixture(params=["memory", "sqlite", "sqlite file"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Store]:
    if request.param == "memory":
        made: Store = MemoryStore()
    elif request.param == "sqlite file":
        made = open_store(tmp_path, {"store": {"path": "data/cerebro.sqlite"}})
    else:
        made = SQLiteStore()
    with made:
        yield made


@pytest.fixture
def reopen(request: pytest.FixtureRequest, tmp_path: Path, store: Store) -> Callable[[], Store]:
    """The store as the workspace's settings open it again; a store with nothing on disk gives itself."""
    if isinstance(store, SQLiteStore) and store.path is not None:
        return lambda: open_store(tmp_path, {"store": {"path": "data/cerebro.sqlite"}})
    return lambda: store


def test_a_sqlite_file_keeps_everything_written_when_opened_again(tmp_path: Path) -> None:
    path = tmp_path / "cerebro.sqlite"
    with SQLiteStore(path) as store:
        store.create(Identity("projects/apollo", "projects", "Apollo", {"email": ["a@apollo.example"]}))
        store.write_compilation(Compilation("projects/apollo", "Summary", "It moved.", by="projects/article"))
        store.set_field("projects/apollo", "due", Property("2026-12-01", YOU, T1))
        store.keep(Record(id="r_1", source="item", revision="1", body="kept"))
        row = store.append("agent-runs", {"agent": "projects/article"})
        store.set_state("cursor:notes", {"page": 2})
        mark = store.cursor()
        before = store.article("projects/apollo")
    with SQLiteStore(path) as store:
        assert store.article("projects/apollo") == before
        assert [a.identity.id for a in store.query("projects", [Where("due", ">", "2026-11")])] == ["projects/apollo"]
        assert store.named("apollo") == ["projects/apollo"]
        assert store.record("r_1").body == "kept" and store.rows("agent-runs") == [row]
        assert store.state("cursor:notes") == {"page": 2}
        assert store.cursor() == mark and store.changed_since(mark) == ([], mark)
        store.set_field("projects/apollo", "due", Property("2026-12-15", YOU, "2026-11-02T09:00:00Z"))
        assert store.article("projects/apollo").properties["due"].value == "2026-12-15"
        assert store.append("agent-runs", {}).seq > row.seq
        assert store.changed_since(mark)[0] == [("article", "projects/apollo"), ("log", "agent-runs")]


def _plans(store: SQLiteStore, run: Callable[[], object]) -> list[str]:
    """The steps SQLite planned for each query `run` made."""
    said: list[str] = []
    store.db.set_trace_callback(said.append)
    try:
        run()
    finally:
        store.db.set_trace_callback(None)
    return [step for sql in said if sql.lstrip().lower().startswith("select")
            for (_, _, _, step) in store.db.execute("explain query plan " + sql).fetchall()]


def test_a_range_query_over_many_articles_is_an_index_lookup() -> None:
    with SQLiteStore() as store:
        dates = {f"notes/n{n}": f"2026-{1 + n % 12:02d}-{1 + n % 28:02d}" for n in range(600)}
        for id, date in dates.items():
            store.create(Identity(id, "notes"))
            store.set_field(id, "due", Property(date, YOU, T1))
        due = [Where("due", ">=", "2026-03-01"), Where("due", "<", "2026-03-08")]
        found = store.query("notes", due)
        assert [a.identity.id for a in found] == sorted(id for id, d in dates.items() if "2026-03-01" <= d < "2026-03-08")
        assert 10 < len(found) < 20
        for run in (lambda: store.query("notes", due), lambda: store.query("notes", [Where("due", "=", "x")]),
                    lambda: store.query("notes", [Where("due", "in", ["x", 1])]),
                    lambda: store.query("notes", order_by="due", descending=True, limit=10),
                    lambda: store.linking_to("due", ["2026-03-01", "notes/n1"])):
            steps = _plans(store, run)
            assert steps and not [s for s in steps if s.startswith("SCAN")], steps


def test_two_connections_writing_fields_at_once_all_land(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    path = tmp_path / "cerebro.sqlite"
    with SQLiteStore(path) as first, SQLiteStore(path) as second:
        first.create(Identity("projects/apollo", "projects"))

        def write(n: int) -> None:
            store = first if n % 2 else second
            store.set_field("projects/apollo", f"f{n}", Property(n, YOU, f"2026-11-01T09:00:{n:02d}Z"))

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(write, range(40)))
        assert {k: p.value for k, p in second.article("projects/apollo").properties.items()} == {
            f"f{n}": n for n in range(40)}


WRITER = """
import importlib.util, sys, time, types
from pathlib import Path
# The store's own modules alone, not the package's __init__, which loads the whole app: this test is about the file.
found = importlib.util.find_spec("cerebro")
package = types.ModuleType("cerebro")
package.__path__ = list(found.submodule_search_locations)
sys.modules["cerebro"] = package
from cerebro.article import Property, Compilation
from cerebro.caller import Caller
from cerebro.store import SQLiteStore

path, name, go = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
with SQLiteStore(path) as store:
    print("ready", flush=True)
    while not go.exists():
        time.sleep(0.002)
    for n in range(40):
        store.set_field("projects/apollo", f"{name} {n}", Property(n, Caller(name, "agent"), "2026-11-01T09:00:00Z"))
        store.write_compilation(Compilation("projects/apollo", f"{name} {n}", "text", by=name))
        store.append("agent-runs", {"by": name, "n": n})
"""


def test_two_processes_writing_fields_compilations_and_log_rows_to_one_file_lose_nothing(tmp_path: Path) -> None:
    path, go = tmp_path / "cerebro.sqlite", tmp_path / "go"
    with SQLiteStore(path) as store:
        store.create(Identity("projects/apollo", "projects"))
    writers = [subprocess.Popen([sys.executable, "-c", WRITER, str(path), name, str(go)], stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True) for name in ("cli", "serve")]
    try:
        assert [w.stdout.readline().strip() for w in writers] == ["ready", "ready"]
        go.touch()
        for writer in writers:
            assert writer.wait(timeout=30) == 0, writer.stderr.read()
    finally:
        for writer in writers:
            writer.kill()
            writer.stdout.close()
            writer.stderr.close()
    with SQLiteStore(path) as store:
        assert len(store.article("projects/apollo").properties) == 80
        assert len(store.article("projects/apollo").compilations) == 80
        assert sorted((r.data["by"], r.data["n"]) for r in store.rows("agent-runs")) == sorted(
            (name, n) for name in ("cli", "serve") for n in range(40))


CLOSER = """
import fcntl, os, sqlite3, sys
fd = os.open(sys.argv[1], os.O_RDWR)
try:  # the bytes a close takes before it deletes the WAL, which is all an older SQLite checks, such as 3.45
    fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB, 510, 0x40000002)
    print("taken")
except (BlockingIOError, PermissionError):
    print("held")
os.close(fd)
db = sqlite3.connect(sys.argv[1])
db.execute("select count(*) from sqlite_master")
db.close()
"""


def test_a_command_in_another_process_leaves_the_wal_of_a_store_held_open_here(tmp_path: Path) -> None:
    path = tmp_path / "cerebro.sqlite"
    with SQLiteStore(path) as store:
        store.set_state("seen", 1)
        append_later(store, "mcp-requests", {"tool": "read"})  # its thread opens a writer on the file, as mcp does
        landed(store)
        other = subprocess.run([sys.executable, "-c", CLOSER, str(path)], capture_output=True, text=True, check=True,
                               timeout=30)
        assert other.stdout == "held\n"
        assert path.with_name(path.name + "-wal").exists() and path.with_name(path.name + "-shm").exists()
        store.set_state("seen", 2)
        assert store.state("seen") == 2


def test_a_file_of_another_schema_version_or_program_is_refused_with_what_to_do(tmp_path: Path) -> None:
    old = tmp_path / "old.sqlite"
    SQLiteStore(old).close()
    with sqlite3.connect(old) as db:
        db.execute("pragma user_version = 99")
    with pytest.raises(SchemaError, match=r"made by a different version of Cerebro, which this one cannot read: move it "
                                          r"and \.cerebro/factoid/ aside"):
        SQLiteStore(old)
    other = tmp_path / "other.sqlite"
    with sqlite3.connect(other) as db:
        db.execute("create table things (x)")
    with pytest.raises(SchemaError, match=r"other.sqlite is not a cerebro store .*move this one aside"):
        SQLiteStore(other)
    text = tmp_path / "notes.txt"
    text.write_text("not a database at all\n" * 100)
    with pytest.raises(SchemaError, match="notes.txt is not a cerebro store"):
        SQLiteStore(text)
    with sqlite3.connect(other) as db:
        assert db.execute("select count(*) from sqlite_master").fetchone()[0] == 1  # left as it was


def test_a_workspace_with_no_store_settings_opens_sqlite_in_its_state_folder(tmp_path: Path) -> None:
    with open_store(tmp_path, {}) as store:
        assert isinstance(store, SQLiteStore) and store.path == tmp_path / DEFAULT_PATH
    with open_store(tmp_path, {"store": {"path": "data/deep/cerebro.db"}}) as store:
        assert store.path == tmp_path / "data" / "deep" / "cerebro.db"
        assert store.db.execute("pragma journal_mode").fetchone()[0] == "wal"
    absolute = tmp_path / "elsewhere" / "cerebro.db"
    with open_store(tmp_path / "workspace", {"store": {"class": "sqlite", "path": str(absolute)}}) as store:
        assert store.path == absolute and absolute.is_file()


def test_whether_a_store_exists_is_told_without_making_it(tmp_path: Path) -> None:
    settings = {"store": {"path": "data/cerebro.db"}}
    assert not store_exists(tmp_path, settings) and not (tmp_path / "data").exists()
    open_store(tmp_path, settings).close()
    assert store_exists(tmp_path, settings) and not store_exists(tmp_path, {})
    assert store_exists(tmp_path, {"store": {"class": "cerebro.fakes:MemoryStore"}})


class PluggedStore(MemoryStore):
    """A store a workspace names in its settings, which reads its own key and the workspace folder."""

    def __init__(self, root: Path, shards: int):
        super().__init__()
        self.root, self.shards = root, shards

    @classmethod
    def from_settings(cls, root: Path, *, shards: int = 1) -> PluggedStore:
        return cls(root, shards)


def test_a_workspace_plugs_in_its_own_store_by_naming_its_class(tmp_path: Path) -> None:
    with open_store(tmp_path, {"store": {"class": "cerebro.fakes:MemoryStore"}}) as store:
        assert type(store) is MemoryStore
    with open_store(tmp_path, {"store": {"class": f"{__name__}:PluggedStore", "shards": 4}}) as store:
        assert isinstance(store, PluggedStore) and (store.root, store.shards) == (tmp_path, 4)


class ShelfStore(MemoryStore):
    """A store a package installed beside Cerebro gives by name, made for this Cerebro's store contract."""

    contract = CONTRACT


class OlderShelfStore(ShelfStore):
    contract = 2  # its changed_since may give the cursor it was passed, not its own


class UnmarkedShelfStore(ShelfStore):
    contract = None


def installed(folder: Path, package: str, cerebro: str, stores: dict[str, str]) -> None:
    """A package beside Cerebro in `folder` that requires `cerebro`, as it names cerebro-core, and gives `stores`."""
    made = folder / f"{package}-0.1.0.dist-info"
    made.mkdir()
    (made / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {package}\nVersion: 0.1.0\n"
                                   f"Requires-Dist: {cerebro}\n")
    (made / "entry_points.txt").write_text("[cerebro.stores]\n" + "".join(
        f"{name} = {__name__}:{store}\n" for name, store in stores.items()))


def test_a_store_a_package_gives_by_name_opens_by_that_name_unless_it_was_made_for_another_cerebro(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    installed(tmp_path, "shelf", "cerebro-core<99,>=0.0.1", {"shelf": "ShelfStore", "older": "OlderShelfStore"})
    installed(tmp_path, "later", "cerebro-core>=98,<99", {"later": "ShelfStore"})
    installed(tmp_path, "bare", "httpx", {"bare": "UnmarkedShelfStore"})
    installed(tmp_path, "uncontracted", "cerebro-core<99,>=0.0.1", {"uncontracted": "UnmarkedShelfStore"})
    installed(tmp_path, "unranged", "cerebro-core", {"unranged": "ShelfStore"})
    spellings = ("cerebro_core>=0.0.1,<99", "Cerebro-Core~=0.1", "cerebro.core>0.0.1",
                 "cerebro-core[postgres] (>=0.0.1) ; python_version >= '3'", "cerebro-core==0.1.*")
    for n, spelt in enumerate(spellings):
        installed(tmp_path, f"spelt{n}", spelt, {f"spelt{n}": "ShelfStore"})
    monkeypatch.syspath_prepend(str(tmp_path))
    for name in ["shelf", *(f"spelt{n}" for n in range(len(spellings)))]:
        with open_store(tmp_path, {"store": {"class": name}}) as store:
            assert type(store) is ShelfStore
    named = f"{__name__}:ShelfStore"  # as module:Class, its package found once it says it holds this module
    for name, made, then in (
            ("older", "shelf 0.1.0, made for store contract 2 and cerebro-core<99,>=0.0.1", "shelf"),
            ("later", f"later 0.1.0, made for store contract {CONTRACT} and cerebro-core<99,>=98", "later"),
            (f"{__name__}:OlderShelfStore", "made for store contract 2", "version of it"),
            (named, f"later 0.1.0, made for store contract {CONTRACT} and cerebro-core<99,>=98", "later")):
        if name == named:
            (tmp_path / "later-0.1.0.dist-info" / "top_level.txt").write_text(f"{__name__}\n")
        with pytest.raises(StoreSettingsError, match=f"^settings.yaml store.class {name} is {made}, and this is "
                                                     f"Cerebro .* install a {then} made for it$"):
            open_store(tmp_path, {"store": {"class": name}})
    for name, unstated in (("bare", "store contract or cerebro-core version"), ("uncontracted", "store contract"),
                           ("unranged", "cerebro-core version")):
        with pytest.raises(StoreSettingsError) as refused:
            open_store(tmp_path, {"store": {"class": name}})
        assert str(refused.value) == (f"settings.yaml store.class {name} is {name} 0.1.0, which states no {unstated}: "
                                      f"install a {name} made for Cerebro {__version__}")
    with pytest.raises(StoreSettingsError, match="^settings.yaml store.class shlef is not a store installed beside "
                                                 "Cerebro: check its spelling, or install the package that gives it "
                                                 r"beside Cerebro, as uv tool install cerebro-core --with <package>\. "
                                                 "Stores installed: bare, later, older, .*shelf, spelt0, spelt1, "
                                                 "spelt2, spelt3, spelt4, uncontracted, unranged$"):
        open_store(tmp_path, {"store": {"class": "shlef"}})


def test_a_store_that_names_no_login_keeps_it_under_its_name_in_settings(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from cerebro.secrets import open_secrets
    from cerebro.store import login

    installed(tmp_path, "shelf", "cerebro-core<99,>=0.0.1", {"shelf": "ShelfStore"})
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setenv("CEREBRO_SECRETS_STORE", "file")
    (tmp_path / "settings.yaml").write_text("id: wiki-1\nstore:\n  class: shelf\n")
    with pytest.raises(StoreError, match="^the shelf connection string isn't set: run cerebro secrets set shelf "):
        login(tmp_path)
    open_secrets("wiki-1", root=tmp_path).set("shelf", "shelf://wiki")
    assert login(tmp_path) == ("wiki-1", "shelf://wiki")


@pytest.mark.parametrize(("block", "says"), [
    ("sqlite", "settings.yaml store is not a map"),
    ({"paht": "x.db"}, "does not suit the sqlite store .*paht"),
    ({"path": ""}, "settings.yaml store.path is ''"),
    ({"class": 3}, "settings.yaml store.class is 3"),
    ({"class": "no_such_module:Store"}, "store.class no_such_module:Store does not import"),
    ({"class": "json:dumps"}, "store.class json:dumps is not a Store class"),
    ({"class": "cerebro.store:"}, "store.class cerebro.store: is not a Store class"),
    ({"class": ":SQLiteStore"}, "store.class :SQLiteStore is not a Store class"),
    ({"class": "cerebro.store:SQLiteStore:x"}, "is not a Store class"),
    ({"class": "cerebro.store.NoSuchStore"}, "store.class cerebro.store.NoSuchStore is not a Store class"),
    ({"class": "cerebro.fakes.MemoryStore", "shards": 2}, "does not suit the .*MemoryStore store .*shards"),
])
def test_store_settings_no_store_can_open_are_refused_with_one_line(tmp_path: Path, block: object, says: str) -> None:
    with pytest.raises(StoreSettingsError, match=says) as refused:
        open_store(tmp_path, {"store": block})
    assert "\n" not in str(refused.value) and str(refused.value).startswith("settings.yaml store")
    assert not (tmp_path / ".cerebro").exists()


def test_a_store_that_defines_a_method_cerebro_masks_through_is_refused_as_it_is_defined(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(StoreError, match="^OwnAppend defines its own append, which skips Cerebro's masking, so secrets "
                                         "could be stored unmasked: rename it _append$"):
        class OwnAppend(SQLiteStore):
            def append(self, log: str, data: dict[str, object]) -> LogRow:
                return super().append(log, data)
    (tmp_path / "own_store.py").write_text("from cerebro.fakes import MemoryStore\n\n\nclass OwnStore(MemoryStore):\n"
                                           "    def create(self, identity): ...\n    def append(self, log, data): ...\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    with pytest.raises(StoreSettingsError) as refused:
        open_store(tmp_path, {"store": {"class": "own_store:OwnStore"}})
    assert str(refused.value) == ("settings.yaml store.class own_store:OwnStore: OwnStore defines its own create and "
                                  "append, which skip Cerebro's masking, so secrets could be stored unmasked: rename "
                                  "them _create and _append")


def test_an_exclusive_block_holds_against_a_writer_in_another_process(tmp_path: Path) -> None:
    import subprocess
    import sys

    bump = ("import sys, time\nfrom pathlib import Path\nfrom cerebro.store import open_store\n"
            "with open_store(Path(sys.argv[1]), {'store': {'path': 'cerebro.sqlite'}}) as store:\n"
            "    for _ in range(15):\n"
            "        with store.exclusive():\n"
            "            seen = store.state('n') or 0\n"
            "            time.sleep(0.002)\n"
            "            store.set_state('n', seen + 1)\n")
    with open_store(tmp_path, {"store": {"path": "cerebro.sqlite"}}) as store:
        store.set_state("n", 0)
    workers = [subprocess.Popen([sys.executable, "-c", bump, str(tmp_path)]) for _ in range(2)]
    assert [w.wait(timeout=60) for w in workers] == [0, 0]
    with open_store(tmp_path, {"store": {"path": "cerebro.sqlite"}}) as store:
        assert store.state("n") == 30  # no read and write of one process landed between the other's


class _Beside:
    """What an exclusive block that raises leaves as it was: the other writer's lock, each thread's brief wait, and the
    store's search index."""

    def __init__(self) -> None:
        self.other, self.waits, self.index = threading.Lock(), threading.local(), MemoryIndex()

    def __deepcopy__(self, memo: object) -> _Beside:
        return self


class HeldStore(MemoryStore):
    """A store that is not SQLite, kept across opens as a server's is. Its writes wait for `other`, a lock another
    writer such as a pass may hold, a brief wait's seconds at most, and it gives a search index of its own."""

    made: ClassVar[dict[Path, HeldStore]] = {}

    def __init__(self) -> None:
        super().__init__()
        self.beside = _Beside()

    @classmethod
    def from_settings(cls, root: Path) -> HeldStore:
        return cls.made.setdefault(root, cls())

    @classmethod
    def exists(cls, root: Path) -> bool:
        return root in cls.made

    @contextmanager
    def brief_wait(self, seconds: float = OPEN_WAIT) -> Iterator[None]:
        waits = self.beside.waits
        before = getattr(waits, "seconds", None)
        waits.seconds = seconds
        try:
            yield
        finally:
            waits.seconds = before

    def search_index(self) -> MemoryIndex:
        return self.beside.index

    def _wait(self) -> None:
        seconds = getattr(self.beside.waits, "seconds", None)
        if not self.beside.other.acquire(timeout=-1 if seconds is None else seconds):
            raise StoreBusy("another writer holds the store")
        self.beside.other.release()

    @contextmanager
    def exclusive(self) -> Iterator[None]:
        self._wait()
        with super().exclusive():
            yield

    def _set_state(self, key: str, value: object) -> None:
        self._wait()
        super()._set_state(key, value)

    def _append(self, log: str, data: dict[str, object]) -> LogRow:
        self._wait()
        return super()._append(log, data)


def _at_once(call: Callable[[], object]) -> None:
    """Run `call`, which must end within a second, as a read beside another writer must."""
    done = threading.Thread(target=call, daemon=True)
    done.start()
    done.join(1)
    assert not done.is_alive(), "waited behind the other writer"


@pytest.mark.untrusted
def test_a_workspace_on_a_store_that_is_not_sqlite_is_trusted_and_a_read_before_makes_no_store(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    (root / "settings.yaml").write_text(f"store:\n  class: {__name__}:HeldStore\n")
    assert workspace_id(root) is None and root not in HeldStore.made
    trust(root)
    assert trusted(root) and HeldStore.made[root].state("workspace-id") == workspace_id(root)


def test_a_token_check_beside_another_writer_of_a_store_that_is_not_sqlite_answers_at_once() -> None:
    store = HeldStore()
    made = Tokens(store, lambda: datetime.datetime(2026, 11, 1, tzinfo=datetime.UTC)).make("ci")
    with store.beside.other:
        _at_once(lambda: Tokens(store, lambda: datetime.datetime(2026, 11, 2, tzinfo=datetime.UTC)).check(f"Bearer {made.token}"))


def test_a_request_log_row_lands_masked_after_the_answer_even_on_a_free_store() -> None:
    store = HeldStore()
    store.scrub = lambda text: text.replace("sk-123456", "[secret]")
    written, free = store._append, threading.Event()
    store._append = lambda log, data: (free.wait(5), written(log, data))[1]  # type: ignore[method-assign]
    _at_once(lambda: append_later(store, "mcp-requests", {"tool": "find", "args": {"name": "sk-123456"}}))
    free.set()
    landed(store)
    assert [row.data for row in store.rows("mcp-requests")] == [{"tool": "find", "args": {"name": "[secret]"}}]


def test_a_request_log_row_still_being_written_lands_before_the_workspace_closes(tmp_path: Path) -> None:
    (tmp_path / "settings.yaml").write_text("{}\n")
    free = threading.Event()
    with Cerebro(tmp_path, trusted=True) as workspace:
        store = workspace.store
        store.writer = lambda: (free.wait(5), store)[1]  # type: ignore[method-assign]  # its write not begun
        append_later(store, "mcp-requests", {"tool": "find", "at": "2026-11-17T12:00:00Z"})
        threading.Timer(0.1, free.set).start()
    with Cerebro(tmp_path, trusted=True) as workspace:
        assert [row.data["tool"] for row in workspace.store.rows("mcp-requests")] == ["find"]


def test_a_query_of_the_request_log_sees_the_row_of_the_call_before_it(tmp_path: Path) -> None:
    store, free = HeldStore(), threading.Event()
    store.writer = lambda: (free.wait(5), store)[1]  # type: ignore[method-assign]  # its write not begun
    (tmp_path / "settings.yaml").write_text("{}\n")
    with Cerebro(tmp_path, store=store) as workspace:
        append_later(store, "mcp-requests", {"tool": "find", "at": "2026-11-17T12:00:00Z"})
        threading.Timer(0.1, free.set).start()  # the row is still being written as the query starts
        assert [row["tool"] for row in workspace.query(YOU, "mcp-requests").items] == ["find"]


def test_a_request_log_row_a_store_refuses_is_dropped_and_said_and_the_answer_goes_out(
        capsys: pytest.CaptureFixture[str]) -> None:
    class Refusing(MemoryStore):
        def _append(self, log: str, data: dict[str, object]) -> LogRow:
            raise StoreError("the connection to the store was lost: the next try connects again")

    append_later(Refusing(), "mcp-requests", {"tool": "find"})
    said = ""
    for _ in range(100):  # said by the thread that writes the rows, after the answer
        if "dropped" in (said := said + capsys.readouterr().err):
            break
        time.sleep(0.02)
    assert "1 request log row dropped so far: the connection to the store was lost" in said


def test_a_store_that_gives_its_own_search_index_is_searched_with_it(tmp_path: Path) -> None:
    store = HeldStore()
    store.create(Identity("things/alder", "things", "Alder"))
    store.write_compilation(Compilation("things/alder", "Overview", "Alder keeps the harbor ledger.", by="w"))
    (tmp_path / "settings.yaml").write_text("{}\n")
    with Cerebro(tmp_path, store=store) as cerebro:
        cerebro.query(YOU, "things", matching="harbor")
    assert [hit.id for hit in store.beside.index.search(ARTICLES, "harbor", 5)] == ["things/alder#0"]


def test_a_request_log_row_written_inside_another_threads_exclusive_block_holds_up_neither_thread() -> None:
    store = MemoryStore()

    def inside() -> None:
        with store.exclusive():
            time.sleep(0.2)  # the other thread is writing its own row meanwhile
            append_later(store, "mcp-requests", {"tool": "read"})

    first = threading.Thread(target=inside, daemon=True)
    first.start()
    time.sleep(0.05)
    _at_once(lambda: append_later(store, "mcp-requests", {"tool": "find"}))
    first.join(1)
    for _ in range(100):  # the rows land after the answers they log
        if len(store.rows("mcp-requests")) == 2:
            break
        time.sleep(0.02)
    assert not first.is_alive() and len(store.rows("mcp-requests")) == 2
