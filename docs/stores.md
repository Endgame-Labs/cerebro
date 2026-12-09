# Stores

A store keeps everything Cerebro makes for a workspace: articles, records, logs and state. By default it's one SQLite file under `.cerebro/`. You can keep a workspace in Postgres instead, or write your own store class and name it in `settings.yaml`.

## Keep a workspace in Postgres

The Postgres store keeps the workspace and the facts Factoid reads from it in one Postgres database, which you back up as you back up any other. It's early. Run one `cerebro serve` for each workspace, as with SQLite.

A workspace you already have keeps its data in its SQLite file. Named for it, the Postgres store starts empty. Once you've switched, you can delete `.cerebro/cerebro.sqlite`, `.cerebro/factoid/store.db` and `.cerebro/factoid/index.db`. Keep `.cerebro/factoid/calls.db`, Factoid's log of model calls, which Cerebro still uses.

Install it beside Cerebro. Give the same `--with` each time you run `uv tool install` for Cerebro.

```text
$ uv tool install cerebro-core --with cerebro-store-postgres
```

### Run Postgres on your machine

Give each workspace a database of its own, with the `vector` extension from pgvector, which Factoid's search needs. Each way below makes one.

With Docker, run the image Cerebro's own tests use. Give it a few seconds to start, then make the extension:

```text
$ docker run -d --name cerebro-db -p 127.0.0.1:5432:5432 \
    -e POSTGRES_USER=cerebro -e POSTGRES_PASSWORD=a-long-password -e POSTGRES_DB=team_wiki \
    -v cerebro-db:/var/lib/postgresql/data \
    pgvector/pgvector:0.8.0-pg17@sha256:40b404964359299eefdd5f8518facf1886c562848cf4de13b6eaf91cb70c2b87
$ docker exec cerebro-db psql -U cerebro -d team_wiki -c "create extension vector"
```

With Homebrew on a Mac, use Postgres 18, since Homebrew's pgvector is built for Postgres 18 and 19:

```text
$ brew install postgresql@18 pgvector
$ brew services start postgresql@18
$ export PATH="$(brew --prefix postgresql@18)/bin:$PATH"
$ psql postgres -c "create role cerebro login password 'a-long-password'" -c "create database team_wiki owner cerebro"
$ psql team_wiki -c "create extension vector"
```

On Ubuntu 24.04, use its own Postgres 16 and pgvector packages:

```text
$ sudo apt install postgresql postgresql-16-pgvector
$ sudo service postgresql start
$ sudo -u postgres psql -c "create role cerebro login password 'a-long-password'" -c "create database team_wiki owner cerebro"
$ sudo -u postgres psql -d team_wiki -c "create extension vector"
```

On Debian or another Ubuntu release, add the [PostgreSQL APT repository](https://wiki.postgresql.org/wiki/Apt) first, then install `postgresql-17` and `postgresql-17-pgvector` in place of the two packages above. On a server you run already, make the role and the database the same way, and have a superuser run `create extension vector` in it.

Each way gives the same connection string. Use a password of 6 characters or more, so Cerebro can mask it. Put the connection string in a file, such as `url.txt`:

```text
postgresql://cerebro:a-long-password@localhost:5432/team_wiki
```

Keep it in the workspace's secrets store as `store`. Do this before `settings.yaml` names the store, since Cerebro opens the store to run any command on the workspace:

```text
$ cerebro secrets set store --workspace ~/wikis/team-wiki < url.txt
kept     store in the workspace's secrets store
```

Then name the store in `settings.yaml`, and trust the workspace again:

```yaml
store:
  class: postgres
```

```text
$ cerebro trust ~/wikis/team-wiki
read      sources/local.yaml: kind files, files local/**/*.md
store     class postgres
agents    0 agent files, each instructions to a model
trusted   .../team-wiki
```

Cerebro makes its tables in the schema `cerebro` and Factoid's in `factoid`. `cerebro upgrade` backs both up inside the database, as `cerebro@<backup>` and `factoid@<backup>`, named for its backup folder, and `cerebro upgrade --revert` puts them back.

To change the connection string, keep the new one while the one kept still opens the database. If the one kept doesn't open, take `store:` out of `settings.yaml` and run `cerebro trust`, keep the right one, then put `store:` back and run `cerebro trust` again.

## Plug in a store

Write the class in a module, install the module beside Cerebro, and name the class as `module:Class` under `store:` in `settings.yaml`. Every other key under `store:` goes to the class.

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

Install the folder into Cerebro's own environment. Cerebro imports the class from there, so a module that only sits in a folder is refused with `does not import`. With `--with-editable`, an edit to `custom_store.py` takes effect at the next command.

```text
$ uv tool install cerebro-core --with-editable ~/wikis/custom-store
```

Give the same `--with-editable` each time you run `uv tool install` for Cerebro, or the store stops importing.

Name the class in the workspace's `settings.yaml`:

```yaml
store:
  class: custom_store:CustomStore
  file: ~/wikis/data/team-wiki.sqlite
```

Give each workspace a `file:` of its own, since two workspaces on one file would mix their data.

Then trust the workspace again, since its store changed:

```text
$ cerebro trust ~/wikis/team-wiki
read      sources/local.yaml: kind files, files local/**/*.md
store     class custom_store:CustomStore, file (not shown)
agents    0 agent files, each instructions to a model
trusted   .../team-wiki
```

- `from_settings(root, **keys)` opens the store. `root` is the workspace folder. If you don't override it, the keys go to the constructor.
- A key the class doesn't take is refused with `settings.yaml store does not suit the ... store`.
- `cerebro trust` names each key under `store:` but never prints its value, since a value can hold a password. `cerebro status` does the same while the workspace is untrusted.

## Give your store a name

A package can give its store a short name, as `cerebro-store-postgres` gives `postgres`. List the class under the `cerebro.stores` entry points in the package's `pyproject.toml`:

```toml
[project.entry-points."cerebro.stores"]
custom = "custom_store:CustomStore"
```

Say which Cerebro releases it runs on in the package's requirement on `cerebro-core`, from the first up to the one it doesn't run on:

```toml
[project]
dependencies = ["cerebro-core>=0.1.11,<0.2"]
```

On the class, say which store contract it keeps, `cerebro.store.CONTRACT`:

```python
class CustomStore(SQLiteStore):
    contract = 1
```

Then `settings.yaml` names it as `class: custom`. Cerebro checks both as it loads the class, and refuses a store made for another Cerebro with what to install. A name no installed package gives is refused with the names that are installed, so you can check its spelling.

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

Import what your store needs from `cerebro.store`. What it lists in `__all__` is the store contract, which `CONTRACT` numbers. These helpers there do the parts every store shares:

| Helper | Use it to |
|---|---|
| `check_id(id)` | Refuse an article id that could name a path outside its folder, in `create` |
| `check_value(where, name, value)` | Refuse a field or state value that isn't JSON data |
| `compares(value, op, want)` | Match a query's predicate, or a log filter with `=` |
| `comparable(value)` | Turn a value into what a query compares: a number, lower-case text, or None |
| `order_key(value)` | Sort by a field: numbers before text, and no value last |
| `utc(at, article, field)` | Turn a time into UTC text that sorts as it should |
| `made_unique(record, unique, others)` | Free the values `keep(unique=...)` names, inside the write that keeps the record |
| `footnoted(quoted)` | Make the lines `write_compilation` gives for changed quotes |
| `login(root)` | Read the workspace's id and the login its secrets store keeps for its store as `store`, such as a connection string |
| `error_line(error, login)` | Say an error on one line, with each part of the login masked |

## Defaults you can override

These seven work as they are. Override one when your store can do better.

| Method | Default | Override it to |
|---|---|---|
| `exists(root, **keys)` | True | Say "no workspace yet" without making the store, so a trust check makes nothing |
| `brief_wait(seconds)` | Writes wait as they always do | Bound this thread's writes, then raise `StoreBusy`, so a read never waits behind a pass |
| `writer()` | This store | Give a second connection for the thread that logs requests after their answers |
| `search_index()` | An index in memory, built again at each start | Give a `DurableIndex` your store keeps |
| `facts_settings()` | Factoid keeps its own files under `.cerebro/factoid/` | Give Factoid's `store` and `search` settings, to keep its data beside yours |
| `drop_backup(label)` | No step | Remove the copy `backup(label)` made, which an upgrade that changed nothing leaves, when you keep it outside the upgrade's backup folder |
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

The shared suites ship with Cerebro, in `cerebro.suites`. `cerebro.suites.store` checks every required method and the masking. Add a file under `tests/` beside your module with two fixtures: `store` gives a new, empty store, and `reopen` opens it again as settings would.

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

A store that keeps nothing past its process can give itself from `reopen`. The backup test is skipped for a store without `backup`. A store that gives its own search index runs `cerebro.suites.index` too, with an `index` fixture that gives a new, empty one.
