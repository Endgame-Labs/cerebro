# cerebro-store-postgres

Stores a Cerebro workspace in Postgres, with Factoid's facts included.

It's early: expect changes before 1.0.

Install it alongside Cerebro:

```sh
uv tool install cerebro-core --with cerebro-store-postgres
```

Then name it in the workspace's `settings.yaml`:

```yaml
store:
  class: postgres
```

Learn about setting up the database, including where to store its connection string, in [docs/stores.md](https://github.com/Endgame-Labs/cerebro/blob/main/docs/stores.md#keep-a-workspace-in-postgres).
