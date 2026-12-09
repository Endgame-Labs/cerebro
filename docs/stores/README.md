# Stores

A store holds everything Cerebro makes for a workspace: articles, records, logs and state. By default it's one SQLite file under `.cerebro/`. To keep a workspace in Postgres, see [Postgres](postgres.md).

You can also write a store of your own: a class you install beside Cerebro and set in a workspace's `settings.yaml`.

## Write a store

This store keeps the SQLite store in one file outside the workspace. Put it in a folder of its own, such as `~/wikis/custom-store/`:

```python
# custom_store.py
from pathlib import Path

from cerebro.store import SQLiteStore


class CustomStore(SQLiteStore):
    """The SQLite store, in one file outside the workspace that `file:` names."""

    @classmethod
    def from_settings(cls, root: Path, *, file: str) -> "CustomStore":
        return cls(Path(file).expanduser())

    @classmethod
    def exists(cls, root: Path, *, file: str) -> bool:
        return Path(file).expanduser().is_file()
```

Add a `pyproject.toml` beside it:

```toml
# pyproject.toml
[project]
name = "custom-store"
version = "0.1.0"
```

Install the folder into Cerebro's own environment. Cerebro imports the class from there, so a module that's only in a folder fails with `does not import`. With `--with-editable`, an edit to `custom_store.py` takes effect at the next command.

```text
$ uv tool install cerebro-core --with-editable ~/wikis/custom-store
```

Pass the same `--with-editable` each time you run `uv tool install` for Cerebro, or the store stops importing.

Set the class as `module:Class` in the workspace's `settings.yaml`. Give each workspace its own `file:`, since two workspaces on one file would mix their data.

```yaml
store:
  class: custom_store:CustomStore
  file: ~/wikis/data/team-wiki.sqlite
```

Then trust the workspace again, since its store changed:

```text
$ cerebro trust ~/wikis/team-wiki
read      sources/local.yaml: kind files, files local/**/*.md
store     class custom_store:CustomStore, file (not shown)
agents    0 agent files, each instructions to a model
trusted   .../team-wiki
```

- Cerebro calls `from_settings(root, **keys)` to open the store. `root` is the workspace folder, and `keys` are the other keys under `store:`. If you don't override it, it passes the keys to your constructor.
- Cerebro refuses a key your class doesn't take, with `settings.yaml store does not suit the ... store`.
- `cerebro trust` names each key under `store:` but never prints its value, since a value can hold a password. `cerebro status` does the same while the workspace is untrusted.

## Give your store a name

A package can give its store a short name, as `cerebro-store-postgres` gives `postgres`. List the class under the `cerebro.stores` entry points in the package's `pyproject.toml`:

```toml
[project.entry-points."cerebro.stores"]
custom = "custom_store:CustomStore"
```

Set the Cerebro releases it runs on in its requirement on `cerebro-core`, from the first release it runs on up to the first it doesn't:

```toml
[project]
dependencies = ["cerebro-core>=0.1.12,<0.2"]
```

Set the store contract it implements, `cerebro.store.CONTRACT`, on the class:

```python
class CustomStore(SQLiteStore):
    contract = 2
```

Then `settings.yaml` can set `class: custom`. Cerebro checks the contract and the releases as it loads the class, and refuses a store built for another Cerebro with what to install. For a name no installed package gives, it lists the names that are installed, so you can check the spelling.

## What a store must do

Subclass `cerebro.store.Store` and implement every method below. Each method's docstring in `cerebro/store.py` says what it must return or raise.

| What | Methods |
|---|---|
| Articles | `_create`, `_set_identity`, `_write_compilation`, `delete_compilation`, `_set_field`, `drop_field`, `article`, `_query`, `named`, `keyed`, `collections`, `linking_to` |
| Records | `_keep`, `record`, `records`, `_keep_unread`, `unread` |
| Logs and state | `_append`, `rows`, `latest`, `total`, `state`, `states_ending`, `_set_state`, `exclusive` |
| What the facts layer dropped | `keep_drops`, `drops` |
| History | `cursor`, `changed_since` |
| Backup | `backup`, `restore` |

Cerebro calls each method without its underscore, such as `append`. That method checks and masks what it's given, then calls yours. So your store stores what it gets, as it gets it, and never masks anything itself.

| You write | What Cerebro does before it calls it |
|---|---|
| `_create(identity)` | Refuses an id that could name a path outside its folder, and masks the title, keys and aliases |
| `_set_identity(identity)` | Masks the title, keys and aliases |
| `_write_compilation(compilation)` | Masks and cleans the text, the heading and each quote. Return nothing: Cerebro returns the lines cleaning gave |
| `_set_field(article, name, prop)` | Refuses a value that isn't JSON data, masks the name and every text in the value, and turns `prop.at` into UTC text that sorts in time order |
| `_query(collection, where, *, order_by, descending, limit, offset)` | Refuses an operator it doesn't know |
| `_keep(record)` | Masks the text and fields. For `keep(record, unique=...)`, it also frees the unique values inside `exclusive()`. Return nothing |
| `_keep_unread(source, records, drop)` | Drops each body and masks the fields |
| `_append(log, data)` | Refuses data that isn't JSON, and masks every string. Return the `LogRow` |
| `_set_state(key, value)` | Refuses data that isn't JSON. State isn't masked |

Every store must also follow these rules:

- **Make `exclusive()` block every other writer,** in this process and in every other process that uses the store. If the block raises, nothing in it is written. Blocks nest. A read inside a block must see the block's writes, since `keep(unique=...)` reads `records` and calls `_keep` inside one.
- **Record every write for `changed_since`,** with the kind `article`, `record`, `log` or `state`.
- **Sort `_query` results as Cerebro compares:** a list by its least item, numbers before text, and an article with no value last.

Import what your store needs from `cerebro.store`. Its `__all__` is the store contract, and `CONTRACT` is that contract's version. It holds the base class `Store`, the `SQLiteStore` to build on, the data your store keeps (`Article`, `Compilation`, `Identity`, `Property`, `Record`, `LogRow`, `Where`), `DurableIndex` and `Hit` for a search index of your own, and the errors Cerebro reads (`StoreError`, `SchemaError`, `StoreBusy`, `StoreUnwritable`). It also holds these helpers:

| Helper | Use it to |
|---|---|
| `compares(value, op, want)` | Match a `_query` predicate, or a filter in `rows`, `latest` or `total`, as Cerebro compares |
| `comparable(value)` | Get the number or lower-case text a value compares as, to index it |
| `stands(field)` | Check whether a field's value stands. A protected field's never does, so don't index it for `_query` |
| `utc_text(at)` | Turn a record's time into UTC text, to order `unread` |
| `identity_from`, `compilation_from`, `property_from`, `record_from` | Read back a value you stored as JSON from `asdict` |
| `login(root)` | Return the workspace's id and the login its secrets hold as `store`, such as a connection string |
| `error_line(error, login)` | Return an error's message on one line, with each part of the login masked |
| `busy_line(path)` | Return the line to raise `StoreBusy` with |
| `MEND` | Tell a person how to set the store's login, in an error that says it's missing or wrong |
| `OPEN_WAIT` | Bound how long an open that must write waits for another writer. It's `brief_wait`'s default |

## Defaults you can override

Each of these has a default that works. Override one when your store can do better.

| Method | Default | Override it to |
|---|---|---|
| `exists(root, **keys)` | Returns True | Return False when the store doesn't exist yet, without creating it, so `cerebro trust` creates nothing |
| `brief_wait(seconds)` | Writes wait as long as they always do | Cap how long this thread's writes wait, then raise `StoreBusy`, so a read never waits behind a run |
| `writer()` | Returns this store | Return a second connection, for the thread that logs requests after it answers them |
| `search_index()` | An index in memory, built again at each start | Return a `DurableIndex` your store keeps |
| `facts_settings()` | Factoid keeps its own files under `.cerebro/factoid/` | Return Factoid's `store` and `search` settings, so Factoid keeps its data beside yours |
| `drop_backup(label)` | Does nothing | Delete the copy `backup(label)` made. Cerebro calls it when an upgrade stops before it changes anything. The default suits a store that keeps its copy in the upgrade's backup folder, which Cerebro deletes itself |
| `migrate_layout(dry_run)` | Returns no steps | Bring your tables up to date, and return a line for each step. With `dry_run`, return the lines and change nothing. While it returns a step, Cerebro refuses to run and says to run `cerebro upgrade` |

## Backup and restore

`cerebro upgrade` backs up the store before it changes anything, and `cerebro upgrade --revert` restores it. A store without both `backup` and `restore` can't be upgraded: the upgrade stops and changes nothing.

- `backup(label)` copies the whole store and returns a reference to the copy. Keep the copy wherever you like, such as in the same database. The label holds only letters, digits, dots and dashes.
- `restore(reference, check)` runs `check` and restores the copy in one locked step. Block every other writer, run `check` first, and let it raise to refuse. Then replace everything with the copy, layout included.
- After a restore succeeds, delete the copy.

## Leases

While `cerebro serve` or a run is going, it holds a lease in the store's state. `cerebro upgrade` refuses while a lease is held, and holds every lease while it runs.

You don't write anything for leases. Make sure every process that uses the store, on this machine or another, reads the same state and waits on the same `exclusive()`.

## Test your store

The shared test suites ship with Cerebro, in `cerebro.suites`. `cerebro.suites.store` checks every required method, and that what your store keeps comes back masked. Add a test file under `tests/` beside your module, with two fixtures: `store` returns a new, empty store, and `reopen` opens the same store again from its settings.

```python
# tests/test_custom_store.py
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from custom_store import CustomStore

from cerebro.store import Store
from cerebro.suites.store import *


@pytest.fixture
def store(tmp_path: Path) -> Iterator[Store]:
    with CustomStore.from_settings(tmp_path, file=str(tmp_path / "wiki.sqlite")) as made:
        yield made


@pytest.fixture
def reopen(tmp_path: Path) -> Callable[[], Store]:
    return lambda: CustomStore.from_settings(tmp_path, file=str(tmp_path / "wiki.sqlite"))
```

Run it from your store's folder:

```text
$ PYTHONPATH=. uv run --with cerebro-core --with pytest pytest tests/test_custom_store.py
```

- If your store loses its data when it closes, such as a store in memory, `reopen` can return the same `store`.
- The backup test is skipped for a store without `backup`.
- If your store returns its own search index, run `cerebro.suites.index` too, with an `index` fixture that returns a new, empty index.
