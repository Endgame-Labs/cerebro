"""The store's tables, and the copy of a schema a backup keeps beside it in the same database.

Cerebro's tables live in the schema `cerebro`, and Factoid's beside them in `factoid`. Bodies are `json`, not `jsonb`,
so a row reads back in the order it was written and a string may hold \\u0000. Text sorts by bytes (`collate "C"`), as
SQLite sorts it.
"""

from __future__ import annotations

from typing import Any

from psycopg import sql

SCHEMAS = ("cerebro", "factoid")  # Cerebro's tables, and the facts layer's
LAYOUT = "1"  # the version of the tables below: a change to them raises it, and the store refuses any other
APPLICATION = "cerebro"

_T = 'text collate "C" not null'
TABLES = f"""
create table meta (key {_T} primary key, value {_T});
create table articles (id {_T} primary key, collection {_T}, title {_T}, names text[] not null, body json not null);
create index articles_collection on articles (collection, id);
create index articles_names on articles using gin (names);
create table keys (article_id {_T}, key {_T}, value {_T});
create index keys_lookup on keys (value);
create index keys_article on keys (article_id);
create table compilations (article_id {_T}, heading {_T}, position integer not null, body json not null,
    primary key (article_id, heading));
create table properties (article_id {_T}, field {_T}, body json not null, primary key (article_id, field));
create table property_values (collection {_T}, article_id {_T}, field {_T}, num double precision,
    txt text collate "C");
create index values_num on property_values (collection, field, num);
create index values_txt on property_values (collection, field, txt);
create index values_article on property_values (article_id, field);
create index values_link on property_values (field, txt);
create table records (id {_T} primary key, source {_T}, seq bigint not null, body json not null);
create index records_source on records (source, seq);
create table logs (seq bigint generated always as identity primary key, log {_T}, body json not null);
create index logs_log on logs (log, seq);
create table state (key {_T} primary key, value json not null);
create table changes (seq bigint generated always as identity primary key, kind {_T}, id {_T});
create table drops (document {_T} primary key, body json not null);
create table unread (source {_T}, id {_T}, at {_T}, body json not null, primary key (source, id));
create index unread_at on unread (source, at, id);
create table search_rows (namespace {_T}, id {_T}, attributes json not null, text text not null,
    tsv tsvector generated always as (to_tsvector('english', text)) stored, seq bigint generated always as identity,
    primary key (namespace, id));
create index search_tsv on search_rows using gin (tsv);
create table search_synced (namespace {_T} primary key, cursor bigint not null)
"""


def copied(db: Any, source: str, target: str) -> None:
    """Make the schema `target` hold what `source` holds: each table as it is made, with its constraints and indexes
    under their own names, its rows, and where each numbering stands."""
    db.execute(sql.SQL("create schema {}").format(sql.Identifier(target)))
    tables = [t for (t,) in db.execute("select table_name from information_schema.tables where table_schema = %s "
                                       "and table_type = 'BASE TABLE' order by table_name", (source,))]
    for table in tables:
        old, new = sql.Identifier(source, table), sql.Identifier(target, table)
        named, renamed = old.as_string(db), new.as_string(db)
        db.execute(sql.SQL("create table {} (like {} including all excluding indexes)").format(new, old))
        for name, made in db.execute("select conname, pg_get_constraintdef(oid) from pg_constraint where conrelid = "
                                     "%s::regclass and contype in ('p', 'u')", (named,)).fetchall():
            db.execute(sql.SQL("alter table {} add constraint {} ").format(new, sql.Identifier(name)) + sql.SQL(made))
        on = db.execute("select quote_ident(%s) || '.' || quote_ident(%s)", (source, table)).fetchone()[0]
        for (made,) in db.execute("select pg_get_indexdef(i.indexrelid) from pg_index i where i.indrelid = "
                                  "%s::regclass and not exists (select 1 from pg_constraint c where c.conindid = "
                                  "i.indexrelid)", (named,)).fetchall():
            db.execute(made.replace(f" ON {on} ", f" ON {renamed} ", 1))  # the index's own name, on the copy's table
        columns = sql.SQL(", ").join(sql.Identifier(c) for (c,) in db.execute(
            "select column_name from information_schema.columns where table_schema = %s and table_name = %s and "
            "is_generated = 'NEVER' order by ordinal_position", (source, table)))
        db.execute(sql.SQL("insert into {} ({}) overriding system value select {} from {}").format(
            new, columns, columns, old))
        for (column,) in db.execute("select column_name from information_schema.columns where table_schema = %s "
                                    "and table_name = %s and is_identity = 'YES'", (source, table)).fetchall():
            numbered = db.execute(f"select last_value, is_called from {_numbering(db, named, column)}").fetchone()
            db.execute("select setval(%s::regclass, %s, %s)", (_numbering(db, renamed, column), *numbered))


def _numbering(db: Any, table: str, column: str) -> str:
    """The sequence that numbers an identity column, its name quoted by the server."""
    return str(db.execute("select pg_get_serial_sequence(%s, %s)", (table, column)).fetchone()[0])
