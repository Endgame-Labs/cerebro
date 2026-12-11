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
requires-python = ">=3.13"
```

Install the folder beside Cerebro, or Cerebro can't import the class. With `--with-editable`, an edit to `custom_store.py` takes effect at the next command.

```text
$ uv tool install 'cerebro-core>=0.1.13' --with-editable ~/wikis/custom-store
```

Pass the same `--with-editable` each time you run `uv tool install` for Cerebro, or the store stops importing.

Set the class as `module:Class` in the workspace's `settings.yaml`. Give each workspace its own `file:`, since two workspaces on one file would mix their data.

```yaml
store:
  class: custom_store:CustomStore
  file: ~/wikis/data/team-wiki.sqlite
```

Then trust the workspace again, since its store changed. Cerebro doesn't copy a workspace's data into a new store, so the workspace starts empty there.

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

Set the Cerebro releases it runs on in its requirement on `cerebro-core`, from the first release it runs on up to the first it doesn't. Cerebro refuses a named store whose package has no such requirement.

```toml
[project]
dependencies = ["cerebro-core>=0.1.13,<0.2"]
```

Set the store contract it implements, `cerebro.store.CONTRACT`, on the class:

```python
class CustomStore(SQLiteStore):
    contract = 2
```

Then `settings.yaml` can set `class: custom`. Cerebro checks the contract and the releases as it loads the class, and refuses a store built for another Cerebro with what to install. For a name no installed package gives, it lists the names that are installed, so you can check the spelling.

A person can then start a workspace on it with `cerebro init <folder> --store custom`. Set `title` on the class, such as `title = "PostgreSQL"`, for the name init shows. If your store needs a login, set `login_name` on the class, such as `login_name = "custom"`, and read the login with `login(root)`. Init then asks for it, or says to set it with `cerebro secrets set custom`, and Cerebro masks each password in it. Set `docs_url` to the web address of a page that says how to make your store ready, and init links to it. Without them, both are the store's name in `settings.yaml`. Give that page a `## Troubleshooting` heading, since a line that says to try again links to it.

## What a store must do

Subclass `cerebro.store.Store` and implement every method below. For each method's signature and docstring, and the fields of the data it takes, run `help(cerebro.store.Store)` and `help(cerebro.store.Identity)` and so on.

| What | Methods |
|---|---|
| Articles | `_create`, `_set_identity`, `_write_compilation`, `delete_compilation`, `_set_field`, `drop_field`, `article`, `_query`, `named`, `keyed`, `collections`, `linking_to` |
| Records | `_keep`, `record`, `records`, `_keep_unread`, `unread` |
| Logs and state | `_append`, `rows`, `latest`, `total`, `state`, `states_ending`, `_set_state`, `exclusive` |
| What the facts layer dropped | `keep_drops`, `drops` |
| History | `cursor`, `changed_since` |
| Backup | `backup`, `restore` |

Cerebro calls each method without its underscore, such as `append`, which checks and masks the data, then calls yours. Store what you're given as it is, and mask nothing. `_append` returns the `LogRow` it wrote. `_write_compilation` and `_keep` return nothing.

Don't define the names Cerebro calls, such as `append`, in your class. A class that defines one is refused as soon as it's defined, with a line that says what to rename it to, such as `_append`.

Every store must also follow these rules:

- **Raise `StoreError` for an article that isn't there** when `_write_compilation` or `_set_field` writes to it, and for a taken id in `_create`.
- **Make `exclusive()` block every other writer,** in this process and in every other process that uses the store. If the block raises, nothing in it is written. Blocks nest, and a nested block that raises is undone even when the outer block catches the error. A read inside a block must see the block's writes, since `keep(unique=...)` reads `records` and calls `_keep` inside one.
- **Share the state and `exclusive()` with every process that uses the store,** on this machine or another. `cerebro serve` and each run hold a lease in the state, and `cerebro upgrade` refuses while one is held.
- **Record every write for `changed_since`,** with the kind `article`, `record`, `log` or `state`. Return your own cursor with what changed, even when it is below the one passed, as after a restore.
- **Sort `_query` results by `order_key`:** a list by its least item, numbers before text, and an article with no value last.

Import only from `cerebro.store`. Its `__all__` is the store contract, numbered by `CONTRACT`. It holds `Store`, `SQLiteStore` to build on, the data your store keeps (`Article`, `Compilation`, `Identity`, `Property`, `Record`, `LogRow`, `Where`), `DurableIndex` and `Hit` for a search index of your own, and the errors Cerebro reads (`StoreError`, `SchemaError`, `StoreBusy`, `StoreLost`, `StoreUnwritable`). Raise `StoreLost` when your connection drops under a call, as `StoreLost("lost the connection to the database (reason)", self.docs_url)`, and Cerebro adds how to try again. It also holds these helpers:

| Helper | Use it to |
|---|---|
| `compares(value, op, want)` | Match a `_query` predicate, or a filter in `rows`, `latest` or `total`, as Cerebro compares |
| `comparable(value)` | Get the number or lower-case text a value compares as, to index it |
| `order_key(value)` | Get the key to sort `_query` results by a field |
| `stands(field)` | Check whether a field's value stands. A protected field's never does, so don't index it for `_query` |
| `utc_text(at)` | Turn a record's time into UTC text, to order `unread` |
| `identity_from`, `compilation_from`, `property_from`, `record_from` | Read back a value you stored as JSON from `asdict` |
| `login(root)` | Return the workspace's id and the login its secrets hold under your store's `login_name`, else its name in `settings.yaml`, such as a connection string |
| `error_line(error, login)` | Return an error's message on one line, with each part of the login masked |
| `busy_line(path)` | Return the line to raise `StoreBusy` with |
| `OPEN_WAIT` | Bound how long an open that must write waits for another writer. It's `brief_wait`'s default |

## Defaults you can override

Each of these has a default that works. Override one when your store can do better.

| Method | Default | Override it to |
|---|---|---|
| `exists(root, **keys)` | Returns True | Return False when the store doesn't exist yet, without creating it, so a check of whether a workspace is trusted creates nothing. `cerebro trust` itself creates the store |
| `brief_wait(seconds)` | Writes wait as long as they always do | Cap how long this thread's writes wait, then raise `StoreBusy`, so a read never waits behind a run |
| `states(keys)` | Reads each key with `state` | Read them all at once, such as in one query, since `cerebro status` reads many |
| `ahead(*reads)` | Each read asks the store itself | Send the queries the reads make together, such as in one pipeline, and answer each read in the block from them once, since `read` makes several. A read after a write in the block must see the write |
| `whole_write()` | Runs `exclusive()` | Skip each nested write's own undo point, so the block's writes go out together and only a read waits. A nested write that fails then undoes the whole block |
| `writer()` | Returns this store | Return a second connection, for the thread that logs requests after it answers them |
| `search_index()` | An index in memory, built again at each start | Return a `DurableIndex` your store keeps |
| `facts_settings()` | Factoid keeps its own files under `.cerebro/factoid/` | Return Factoid's `store` and `search` settings, so Factoid keeps its data beside yours |
| `drop_backup(label)` | Does nothing | Delete the copy `backup(label)` made, when an upgrade stops early. The default suits a copy kept in the upgrade's backup folder, which Cerebro deletes |
| `migrate_layout(dry_run)` | Returns no steps | Bring your tables up to date, and return a line for each step. With `dry_run`, return the lines and change nothing. While it returns a step, Cerebro refuses to run and says to run `cerebro upgrade` |

## Backup and restore

`cerebro upgrade` backs up the store before it changes anything, and `cerebro upgrade --revert` restores it. A store without both `backup` and `restore` can't be upgraded: the upgrade stops and changes nothing.

- `backup(label)` copies the whole store and returns a reference to the copy. Keep the copy wherever you like, such as in the same database. The label holds only letters, digits, dots and dashes.
- `restore(reference, check)` runs `check` and restores the copy in one locked step. Block every other writer, run `check` first, and let it raise to refuse. Then replace everything with the copy, layout included.
- After a restore succeeds, delete the copy.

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
$ PYTHONPATH=. uv run --with 'cerebro-core>=0.1.13' --with pytest pytest tests/test_custom_store.py
```

- If your store loses its data when it closes, such as a store in memory, `reopen` can return the same `store`.
- The backup test is skipped for a store without `backup`.
- If your store returns its own search index, run `cerebro.suites.index` too, with an `index` fixture that returns a new, empty index.
