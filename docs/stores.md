# Stores

A store keeps everything Cerebro makes for a workspace: articles, records, logs and state. By default it's one SQLite file under `.cerebro/`. You can write your own store class, such as one on a shared database, and name it in `settings.yaml`.

## Plug in a store

Write the class in a module, install the module beside Cerebro, and name the class as `module:Class` under `store:` in `settings.yaml`. Every other key under `store:` goes to the class.

This store keeps the SQLite store in one file outside the workspace. Put it in a folder of its own, such as `~/wikis/shared-store/`:

```python
# shared_store.py
from pathlib import Path

from cerebro.store import SQLiteStore


class SharedStore(SQLiteStore):
    """The SQLite store, in one file outside the workspace that `file:` names."""

    @classmethod
    def from_settings(cls, root: Path, *, file: str) -> "SharedStore":
        return cls(Path(file).expanduser())

    @classmethod
    def exists(cls, root: Path, *, file: str) -> bool:
        return Path(file).expanduser().is_file()
```

Add a `pyproject.toml` beside it:

```toml
# pyproject.toml
[project]
name = "shared-store"
version = "0.1.0"
```

Install the folder into Cerebro's own environment. Cerebro imports the class from there, so a module that only sits in a folder is refused with `does not import`. With `--with-editable`, an edit to `shared_store.py` takes effect at the next command.

```text
$ uv tool install cerebro-core --with-editable ~/wikis/shared-store
```

Give the same `--with-editable` each time you run `uv tool install` for Cerebro, or the store stops importing.

Name the class in the workspace's `settings.yaml`:

```yaml
store:
  class: shared_store:SharedStore
  file: ~/wikis/data/team-wiki.sqlite
```

Then trust the workspace again, since its store changed:

```text
$ cerebro trust ~/wikis/team-wiki
read      sources/local.yaml: kind files, files local/**/*.md
store     class shared_store:SharedStore, file (not shown)
agents    0 agent files, each instructions to a model
trusted   .../team-wiki
```

- `from_settings(root, **keys)` opens the store. `root` is the workspace folder. If you don't override it, the keys go to the constructor.
- A key the class doesn't take is refused with `settings.yaml store does not suit the ... store`.
- `cerebro trust` names each key under `store:` but never prints its value, since a value can hold a password. `cerebro status` does the same while the workspace is untrusted.

## What a store must do

Subclass `cerebro.store.Store` and write every method below. Each one's docstring in `cerebro/store.py` says what it must give.

| What | Methods |
|---|---|
| Articles | `create`, `set_identity`, `write_compilation`, `delete_compilation`, `set_field`, `drop_field`, `article`, `query`, `named`, `keyed`, `collections`, `linking_to` |
| Records | `keep`, `record`, `records`, `keep_unread`, `unread` |
| Logs and state | `append`, `rows`, `latest`, `total`, `state`, `states_ending`, `set_state`, `exclusive` |
| What the facts layer dropped | `keep_drops`, `drops` |
| History | `cursor`, `changed_since` |
| Backup | `backup`, `restore` |

A few rules hold for every store:

- **Mask every text before you keep it.** Pass an identity through `self.titled`, a part through `self.landed`, a field through `self.valued`, a record through `self.masked`, and a log row through `scrubbed(data, self.scrubbing())`. The shared suite checks each one.
- **`exclusive()` holds off every other writer,** in this process and in every other process that uses the store. A block that raises leaves nothing written, and blocks nest.
- **`changed_since` lists every write,** with kinds `article`, `record`, `log` and `state`.

These helpers in `cerebro.store` do the parts every store shares:

| Helper | Use it to |
|---|---|
| `check_id(id)` | Refuse an article id that could name a path outside its folder, in `create` |
| `check_value(where, name, value)` | Refuse a field or state value that isn't JSON data |
| `compares(value, op, want)` | Match a query's predicate, or a log filter with `=` |
| `order_key(value)` | Sort by a field: numbers before text, and no value last |
| `utc(at, article, field)` | Turn a time into UTC text that sorts as it should |
| `made_unique(record, unique, others)` | Free the values `keep(unique=...)` names, inside the write that keeps the record |
| `footnoted(quoted)` | Make the lines `write_compilation` gives for changed quotes |

## Defaults you can override

These five work as they are. Override one when your store can do better.

| Method | Default | Override it to |
|---|---|---|
| `exists(root, **keys)` | True | Say "no workspace yet" without making the store, so a trust check makes nothing |
| `brief_wait(seconds)` | Writes wait as they always do | Bound this thread's writes, then raise `StoreBusy`, so a read never waits behind a pass |
| `writer()` | This store | Give a second connection for the thread that logs requests after their answers |
| `search_index()` | An index in memory, built again at each start | Give a `DurableIndex` your store keeps |
| `migrate_layout(dry_run)` | No step | Bring your own tables up to date, unless `dry_run`, with a line for each step. Cerebro runs on no store that gives one, and says to run `cerebro upgrade` |

## Backup and restore

`cerebro upgrade` backs the store up before it changes anything, and `cerebro upgrade --revert` restores it. A store without both methods can't be upgraded: the upgrade stops and changes nothing.

- `backup(label)` copies the whole store and gives back a reference. Keep the copy wherever you like, such as inside the database. The label holds only letters, digits, dots and dashes.
- `restore(reference, check)` must run `check` and put the store back in one locked step. Hold off every other writer, run `check` first, and let it refuse by raising. Then replace everything with the copy, layout included.
- A restore that worked removes its own copy.

## Leases

While serve or a pass runs, it keeps a lease in the store's state. `cerebro upgrade` refuses while one is held, and holds them all while it runs.

You don't write anything for leases. Make sure every process that uses the store, on this machine or another, reads the same state and waits on the same `exclusive()`.

## Test your store

The shared suite, `tests/suites/store.py`, checks every required method and the masking. It's in Cerebro's repository, not in the package you install, so clone the repository to run it. Put your module at the clone's root. Add a file under `tests/` with two fixtures: `store` gives a new, empty store, and `reopen` opens it again as settings would.

```python
# tests/test_shared_store.py
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from shared_store import SharedStore
from suites.store import *

from cerebro.store import Store


@pytest.fixture
def store(tmp_path: Path) -> Iterator[Store]:
    with SharedStore.from_settings(tmp_path, file=str(tmp_path / "wiki.sqlite")) as made:
        yield made


@pytest.fixture
def reopen(tmp_path: Path) -> Callable[[], Store]:
    return lambda: SharedStore.from_settings(tmp_path, file=str(tmp_path / "wiki.sqlite"))
```

```text
$ uv sync
$ PYTHONPATH=. uv run pytest tests/test_shared_store.py
```

A store that keeps nothing past its process can give itself from `reopen`. The backup test is skipped for a store without `backup`.
