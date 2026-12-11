# Postgres

Keep a workspace in one Postgres database instead of SQLite files: its articles, records and logs, and Factoid's facts too. You back it up as you back up any other database. The Postgres store is early, so expect changes before 1.0. Run one `cerebro serve` for each workspace, as with SQLite.

## Contents

- [Install](#install)
- [Run Postgres](#run-postgres)
- [Start a new workspace on Postgres](#start-a-new-workspace-on-postgres)
- [Set the connection string](#set-the-connection-string)
- [Connection poolers](#connection-poolers)
- [Move a workspace you already have](#move-a-workspace-you-already-have)
- [What's in the database](#whats-in-the-database)
- [Change the connection string](#change-the-connection-string)
- [Delete the old SQLite files](#delete-the-old-sqlite-files)
- [Troubleshooting](#troubleshooting)

## Install

Install the store beside Cerebro:

```text
$ uv tool install cerebro-core --with cerebro-store-postgres
```

Pass the same `--with` each time you run `uv tool install` for Cerebro, or Cerebro can't find the store.

## Run Postgres

Each workspace needs a database of its own, with the `vector` extension from pgvector, which Factoid's search needs. Run Postgres on your machine with Docker, Homebrew or Ubuntu, or use a hosted one such as Neon or Supabase. Each way on your machine creates a database `team_wiki` owned by a role `cerebro`.

### Docker

Start the container, give Postgres a few seconds to start, then add the extension:

```text
$ docker run -d --name cerebro-db -p 127.0.0.1:5432:5432 \
    -e POSTGRES_USER=cerebro -e POSTGRES_PASSWORD=a-long-password -e POSTGRES_DB=team_wiki \
    -v cerebro-db:/var/lib/postgresql/data \
    pgvector/pgvector:pg17
$ docker exec cerebro-db psql -U cerebro -d team_wiki -c "create extension vector schema public"
```

### Homebrew on a Mac

Use Postgres 18, since Homebrew's pgvector is built for Postgres 18 and 19:

```text
$ brew install postgresql@18 pgvector
$ brew services start postgresql@18
$ export PATH="$(brew --prefix postgresql@18)/bin:$PATH"
$ psql postgres -c "create role cerebro login password 'a-long-password'" -c "create database team_wiki owner cerebro"
$ psql team_wiki -c "create extension vector schema public"
```

### Ubuntu 24.04

Use Ubuntu's own Postgres 16 and pgvector packages:

```text
$ sudo apt install postgresql postgresql-16-pgvector
$ sudo service postgresql start
$ sudo -u postgres psql -c "create role cerebro login password 'a-long-password'" -c "create database team_wiki owner cerebro"
$ sudo -u postgres psql -d team_wiki -c "create extension vector schema public"
```

### Other systems

On Debian or another Ubuntu release, add the [PostgreSQL APT repository](https://wiki.postgresql.org/wiki/Apt) first, then install `postgresql-17` and `postgresql-17-pgvector` instead. On a server you already run, create the role and the database the same way, and have a superuser run `create extension vector schema public` in the database.

### Neon

In your Neon project, click **Connect**. Turn off **Connection pooling**, so the host has no `-pooler` in it, and turn on **Show password**, since the string shows `********` in place of the password until you do. Copy that string.

Then add the extension as the database's owner, `neondb_owner`, the role the string connects as. Run this in Neon's **SQL Editor**, or with `psql` and the string:

```sql
create extension vector schema public;
```

### Supabase

In your Supabase project, click **Connect**. Copy one of these strings:

- **Session pooler**, on port 5432, with a host that ends in `pooler.supabase.com`. It works over IPv4 too, as [Supabase's IPv4 page](https://supabase.com/docs/guides/platform/ipv4-address) says.
- **Direct connection**, with the host `db.<project>.supabase.co`. It works only from a network with IPv6, unless you buy the IPv4 add-on, as [Supabase's IPv4 page](https://supabase.com/docs/guides/platform/ipv4-address) says.

Don't use the **Transaction pooler** on port 6543: see [Connection poolers](#connection-poolers).

Then add the extension as the database's owner, `postgres`. Run this in Supabase's **SQL Editor**, or with `psql` and the string:

```sql
create extension vector schema public;
```

If you turned on `vector` on the dashboard's **Extensions** page instead, Supabase put it in the schema `extensions`, where search can't find it. Move it as `postgres`, in the SQL Editor or over the session pooler:

```sql
alter extension vector set schema public;
```

Cerebro doesn't use Supabase's Data API, so you can turn it off in your project's settings.

## Start a new workspace on Postgres

Make the database first, as above. Then name the store when you create the workspace:

```text
$ cerebro init ~/wikis/team-wiki --store postgres
```

At a terminal, init asks for the connection string at a hidden prompt once it writes the workspace. It checks that the string connects, and if it doesn't, it says why and asks again. Then it walks you through models, keys and sources as usual.

To give init the string in the same command, read it from a file or pipe it in. Init asks nothing, takes the default budgets and your machine's time zone, and checks that the string connects:

```text
$ cerebro init ~/wikis/team-wiki --store postgres < pg-url.txt
$ printf '%s' "$DATABASE_URL" | cerebro init ~/wikis/team-wiki --store postgres
$ op read "op://Private/team-wiki-db/connection string" | cerebro init ~/wikis/team-wiki --store postgres
```

The last one reads the string from 1Password. Each prints this line first, then the workspace's own lines:

```text
store     PostgreSQL connection verified, connection string added to secrets store
```

If you press Escape at the prompt, or give init no string, it ends with this line. Nothing runs until you set the string:

```text
store     add a PostgreSQL connection string to secrets: run cerebro secrets set postgres --workspace /Users/you/wikis/team-wiki and provide the connection string when prompted
```

The first command after that creates the workspace's tables.

## Set the connection string

Each way on your machine gives this connection string:

```text
postgresql://cerebro:a-long-password@localhost:5432/team_wiki
```

Use the database's direct address, or a pooler in session mode, as [Connection poolers](#connection-poolers) says. Use a password of 6 characters or more, so Cerebro can mask it. Save the string in the workspace's secrets as `postgres`. `secrets set` asks for the value at a hidden prompt:

```text
$ cerebro secrets set postgres --workspace ~/wikis/team-wiki
Value of postgres:
kept     postgres in the workspace's secrets store
```

Off a terminal, it reads the value from standard input instead.

## Connection poolers

A connection pooler sits between Cerebro and Postgres, and shares a few connections to the database among many clients. PgBouncer is one, and Neon and Supabase each run one.

A pooler in session mode keeps one connection to the database for Cerebro while Cerebro stays connected. Cerebro works through it, such as PgBouncer in session mode or Supabase's session pooler on port 5432.

One `cerebro serve` or `cerebro mcp` holds up to 9 connections to the database, 4 of Cerebro's and 5 of the facts layer's. Each command holds its own while it runs, so check that your plan's or your pooler's connection limit allows 9 for each process.

A pooler in transaction mode can swap the connection between one step and the next. Cerebro loses what it set on the connection, and stops with this line:

```text
Error: the PostgreSQL store can't find its tables, likely because the connection string goes through a pooler in transaction mode: use the database's direct address, see https://github.com/Endgame-Labs/cerebro/blob/main/docs/stores/postgres.md#connection-poolers
```

Neon's pooled address, whose host has `-pooler` in it, and Supabase's transaction pooler on port 6543 are both in transaction mode. Save the direct address, or a pooler in session mode, with `cerebro secrets set postgres`. Support for poolers in transaction mode is planned.

## Move a workspace you already have

Run `cerebro upgrade` on the workspace first, if it says an upgrade is due. Once it's on Postgres, Cerebro takes its data as this release's and won't say an upgrade is due.

Then set the store in the workspace's `settings.yaml`:

```yaml
store:
  class: postgres
```

Then trust the workspace again, since its store changed:

```text
$ cerebro trust ~/wikis/team-wiki
read      sources/local.yaml: kind files, files local/**/*.md
store     class postgres
agents    0 agent files, each instructions to a model
trusted   .../team-wiki
```

Then save the connection string, as above.

Cerebro doesn't copy a workspace's SQLite data into Postgres. A workspace you already have starts empty there.

## What's in the database

Cerebro creates its tables in the schema `cerebro`, and Factoid creates its own in the schema `factoid`.

Postgres can't store the NUL character, so Cerebro stores "�" in its place.

`cerebro upgrade` backs up both schemas in the same database, named for the upgrade's backup folder, such as `cerebro@0.1.11-20261209-120000` and `factoid@0.1.11-20261209-120000`. `cerebro upgrade --revert` puts them back.

## Change the connection string

Run `cerebro secrets set postgres` again with the new string. It works even when the old string no longer connects.

## Delete the old SQLite files

Once a workspace runs on Postgres, you can delete these files under `.cerebro/`:

- `cerebro.sqlite`
- `factoid/store.db`
- `factoid/index.db`

Keep `factoid/calls.db`. It's Factoid's log of model calls, and Cerebro still uses it.

## Troubleshooting

### The connection dropped

A server restart or a network fault cuts off the call under way. Over MCP you see:

```text
Error executing tool query: lost the connection to the PostgreSQL database (terminating connection due to administrator command): try again, or see https://github.com/Endgame-Labs/cerebro/blob/main/docs/stores/postgres.md#troubleshooting
```

Nothing half-written is kept: each write lands whole or not at all. Try the call again, and Cerebro connects anew. `cerebro serve` says `failed    the pass: lost the connection to the PostgreSQL database (...): the next pass tries again, or see https://github.com/Endgame-Labs/cerebro/blob/main/docs/stores/postgres.md#troubleshooting`, and the next pass does. A line that starts `a facts call failed` or `a facts search failed` means the same for a call to the facts, and you try it again the same way.

### Too many connections

A call to the facts fails with a line like this one:

```text
Error executing tool query: a facts call failed (connection failed: connection to server at "127.0.0.1", port 5432 failed: FATAL: too many connections for role "cerebro"): try again, or see https://github.com/Endgame-Labs/cerebro/blob/main/docs/stores/postgres.md#troubleshooting
```

Each `cerebro serve` and each `cerebro mcp` holds up to 9 connections: 4 of Cerebro's and 5 of the facts layer's. Raise the limit to 9 for each process on the workspace. A `serve` and two MCP clients need 27, for example.

| Limit | How to check it | How to raise it |
|---|---|---|
| A role's limit | `select rolconnlimit from pg_roles where rolname = 'cerebro';` | `alter role cerebro connection limit 30;` |
| The server's limit | `show max_connections;` | Set `max_connections = 100` in `postgresql.conf`, then restart Postgres |
| A pooler in session mode | Its pool size, such as `default_pool_size` in PgBouncer | Raise the pool size to 9 for each process |
| A hosted plan | The plan's page, such as Neon's or Supabase's | Move to a plan with more connections, or run fewer processes |

### The server is down

A command that opens the workspace stops with this line:

```text
Error: no PostgreSQL server answers at the host and port in the connection string
```

Start the server, such as with `docker start cerebro-db`, then run the command again. If the server is up, the host or port in the string is wrong: save the right string as below.

### The password is wrong

A command that opens the workspace stops with this line:

```text
Error: PostgreSQL refused the user name or password in the connection string: run cerebro secrets set postgres --workspace /Users/you/wikis/team-wiki
```

Save the right string with one command, and the next command uses it:

```text
$ cerebro secrets set postgres --workspace ~/wikis/team-wiki
```

### The store can't find its tables

```text
Error: the PostgreSQL store can't find its tables, likely because the connection string goes through a pooler in transaction mode: use the database's direct address, see https://github.com/Endgame-Labs/cerebro/blob/main/docs/stores/postgres.md#connection-poolers
```

Save the database's direct address, or a pooler in session mode, as [Connection poolers](#connection-poolers) says.

### A table is missing

```text
Error: the PostgreSQL store is missing one of its tables (relation "state" does not exist): see https://github.com/Endgame-Labs/cerebro/blob/main/docs/stores/postgres.md#troubleshooting
```

Check these before you restore anything:

- The connection string goes to the database's direct address, or to a pooler in session mode, as [Connection poolers](#connection-poolers) says.
- The table is there: run `psql team_wiki -c "\dt cerebro.*"` and look for the name in the line.

If the table is gone, something other than Cerebro dropped it. Restore the database from a backup.

### The `vector` extension is missing

```text
Error: the PostgreSQL database has no vector extension, which search needs (permission denied to create extension "vector" HINT: Must be superuser to create this extension.): connect as the database's owner or a superuser and run create extension vector schema public
```

Cerebro adds the extension itself when its role may. Otherwise run this in the workspace's database as its owner, as on Neon and Supabase, or as a superuser on a server you run yourself:

```text
$ psql team_wiki -c "create extension vector schema public"
```

### The `vector` extension is in another schema

```text
Error: the vector extension is in the schema extensions, where search can't find it: connect as the database's owner or a superuser and run alter extension vector set schema public
```

Search looks for the extension in the schema `public`. Move it there as its owner or a superuser:

```text
$ psql team_wiki -c "alter extension vector set schema public"
```
