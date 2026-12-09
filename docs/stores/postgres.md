# Postgres

Keep a workspace in one Postgres database instead of SQLite files: its articles, records and logs, and Factoid's facts too. You back it up as you back up any other database. The Postgres store is early, so expect changes before 1.0. Run one `cerebro serve` for each workspace, as with SQLite.

## Install

Install the store beside Cerebro:

```text
$ uv tool install cerebro-core --with cerebro-store-postgres
```

Pass the same `--with` each time you run `uv tool install` for Cerebro, or Cerebro can't find the store.

## Run Postgres on your machine

Each workspace needs a database of its own, with the `vector` extension from pgvector, which Factoid's search needs. Each way below creates a database `team_wiki` owned by a role `cerebro`.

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

The last one reads the string from 1Password. Each ends with this line:

```text
store     PostgreSQL connection verified, connection string added to secrets store
```

If you press Escape at the prompt, or give init no string, it ends with this line instead. Nothing runs until you set the string:

```text
store     add a PostgreSQL connection string to secrets: run cerebro secrets set postgres --workspace /Users/you/wikis/team-wiki and provide the connection string when prompted
```

The first command after that creates the workspace's tables.

## Set the connection string

Each way above gives this connection string:

```text
postgresql://cerebro:a-long-password@localhost:5432/team_wiki
```

Use the server's direct address, not a connection pooler such as PgBouncer. Use a password of 6 characters or more, so Cerebro can mask it. Save the string in the workspace's secrets as `postgres`. `secrets set` asks for the value at a hidden prompt:

```text
$ cerebro secrets set postgres --workspace ~/wikis/team-wiki
Value of postgres:
kept     postgres in the workspace's secrets store
```

Off a terminal, it reads the value from standard input instead.

## Move a workspace you already have

Run `cerebro upgrade` on the workspace first, if it says an upgrade is due. Once it's on Postgres, Cerebro takes its data as this release's and won't say an upgrade is due.

Then save the connection string, as above, and set the store in the workspace's `settings.yaml`:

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

Cerebro doesn't copy a workspace's SQLite data into Postgres. A workspace you already have starts empty there.

## What's in the database

Cerebro creates its tables in the schema `cerebro`, and Factoid creates its own in the schema `factoid`.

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

Nothing half-written is kept: each write lands whole or not at all. Try the call again, and Cerebro connects anew. `cerebro serve` says `failed    the pass: lost the connection to the PostgreSQL database (...): the next pass tries again, or see https://github.com/Endgame-Labs/cerebro/blob/main/docs/stores/postgres.md#troubleshooting`, and the next pass does. A line that starts `a facts call failed` means the same for a call to the facts, and you try it again the same way.

### The server is down

A command that opens the workspace stops with this line:

```text
Error: no PostgreSQL server answers at the host and port in the connection string: run cerebro secrets set postgres --workspace /Users/you/wikis/team-wiki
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

### The `vector` extension is missing

```text
Error: the PostgreSQL database has no vector extension, which search needs (permission denied to create extension "vector" HINT: Must be superuser to create this extension.): connect as a superuser and run create extension vector schema public
```

Cerebro adds the extension itself only when its role is a superuser. Otherwise have a superuser run this in the workspace's database:

```text
$ psql team_wiki -c "create extension vector schema public"
```

Keep `schema public`, since search looks for the extension there. In any other schema, a search fails with `type "vector" does not exist`.
