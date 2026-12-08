# Stores

A store keeps everything Cerebro makes for a workspace: articles, records, logs and state. By default it's one SQLite file under `.cerebro/`. You can write your own store class, such as one on a shared database, and name it in `settings.yaml`.

## Plug in a store

Name the class as `module:Class` under `store:` in `settings.yaml`. Every other key goes to the class, and the module must import from where Cerebro runs.

This store keeps the SQLite store in one file outside the workspace:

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

```yaml
store:
  class: shared_store:SharedStore
  file: ~/wikis/data/team-wiki.sqlite
```

Then trust the workspace again, since its store changed:

```text
$ cerebro trust ~/wikis/team-wiki
read      sources/local.yaml: kind files, files local/**/*.md
store     class shared_store:SharedStore, {"file": "~/wikis/data/team-wiki.sqlite"}
agents    0 agent files, each instructions to a model
trusted   .../team-wiki
```

- `from_settings(root, **keys)` opens the store. `root` is the workspace folder. If you don't override it, the keys go to the constructor.
- A key the class doesn't take is refused with `settings.yaml store does not suit the ... store`.
- A password in an address, such as `postgresql://ann:pw@db/wiki`, shows as `[secret]` in what `cerebro trust` and `cerebro status` print.

## What a store must do

Subclass `cerebro.store.Store` and write every method below. Each one's docstring in `src/cerebro/store.py` says what it must give.

| What | Methods |
|---|---|
| Articles | `create`, `set_identity`, `write_compilation`, `delete_compilation`, `set_field`, `drop_field`, `article`, `query`, `named`, `keyed`, `collections`, `linking_to` |
| Records | `keep`, `record`, `records`, `keep_unread`, `unread` |
| Logs and state | `append`, `rows`, `latest`, `total`, `state`, `states_ending`, `set_state`, `exclusive` |
| What the facts layer dropped | `keep_drops`, `drops` |
| History | `cursor`, `changed_since` |
| Upgrades | `migrate_layout`, `backup`, `restore` |

A few rules hold for every store:

- **Mask before you write.** Pass an identity through `self.titled`, a part through `self.landed`, a field through `self.valued`, a record through `self.masked`, and a log row through `scrubbed(data, self.scrubbing())`. Cerebro never sees a secret in what you keep that way.
- **`exclusive()` holds off every other writer,** in this process and in every other process that uses the store. A block that raises leaves nothing written, and blocks nest.
- **`changed_since` sees every write,** with kinds `article`, `record`, `log` and `state`. The search index and `cerebro upgrade --undo` read it.
- **`migrate_layout(dry_run=True)` gives a line for each step your tables need.** Cerebro runs on no store that gives one, and says to run `cerebro upgrade`. A store with no layout of its own gives none, which is the default.

## Defaults you can override

These four work as they are. Override one when your store can do better.

| Method | Default | Override it to |
|---|---|---|
| `exists(root, **keys)` | True | Say "no workspace yet" without making the store, so a trust check makes nothing |
| `brief_wait(seconds)` | Writes wait as they always do | Bound this thread's writes, then raise `StoreBusy`, so a read never waits behind a pass |
| `writer()` | This store | Give a second connection for the thread that logs requests after their answers |
| `search_index()` | An index in memory, built again at each start | Give a `DurableIndex` your store keeps |

## Backup and restore

`cerebro upgrade` backs the store up before it changes anything, and `cerebro upgrade --undo` restores it. A store without both methods can't be upgraded: the upgrade stops and changes nothing.

- `backup(label)` copies the whole store and gives back a reference. Keep the copy wherever you like, such as inside the database. The label holds only letters, digits, dots and dashes.
- `restore(reference, check)` must run `check` and put the store back in one locked step. Hold off every other writer, run `check` first, and let it refuse by raising. Then replace everything with the copy, layout included.
- A restore that worked removes its own copy.

## Leases

Serve holds the lease `lease:#serve`, and a pass holds one for each agent it runs. They're state keys, taken with `set_state` inside `exclusive()`. `cerebro upgrade` takes every lease in one exclusive block, so no serve or pass starts while it runs.

Every process that uses the store must share its state and its `exclusive()`, on this machine or another. A store that keeps state per process lets a pass run under an upgrade.

## Test your store

The shared suite, `tests/suites/store.py`, checks every required method. Run it from a clone of Cerebro, with your module at the clone's root. Add a file under `tests/` with two fixtures: `store` gives a new, empty store, and `reopen` opens it again as settings would.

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
