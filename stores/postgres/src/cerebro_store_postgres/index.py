"""Cerebro's search index in the store's own tables: Postgres full text search with English stems, ranked by
`ts_rank_cd`, which is not SQLite's BM25, so the two may rank alike rows in another order."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from cerebro.search import DurableIndex, Hit
from cerebro.store import check_value, compares

if TYPE_CHECKING:
    from .store import PostgresStore


class PostgresIndex(DurableIndex):
    """A search matches any of its words, a word by its stem, so `moved` finds `moves`. The cursor `sync` last reached
    is kept beside the rows, so the two never disagree."""

    def __init__(self, store: PostgresStore):
        self.store = store

    def upsert(self, namespace: str, rows: list[dict[str, Any]]) -> None:
        for row in rows:
            check_value(f"index {namespace}", str(row.get("id")), row)
        with self.store._tx() as db:
            for row in rows:
                attributes = {k: v for k, v in row.items() if k not in ("id", "text")}
                db.execute("delete from search_rows where namespace = %s and id = %s", (namespace, str(row["id"])))
                db.execute("insert into search_rows (namespace, id, attributes, text) values (%s, %s, %s, %s)",
                           (namespace, str(row["id"]), json.dumps(attributes), str(row.get("text", ""))))

    def delete(self, namespace: str, ids: list[str]) -> None:
        with self.store._tx() as db:
            db.execute("delete from search_rows where namespace = %s and id = any(%s)", (namespace, list(ids)))

    def search(self, namespace: str, text: str, top_k: int, filters: dict[str, Any] | None = None) -> list[Hit]:
        words = list(dict.fromkeys("".join(c if c.isalnum() else " " for c in text.lower()).split()))
        if not words or top_k <= 0:
            return []
        found: list[Hit] = []
        query = " | ".join(f"'{w}'" for w in words)  # any of the words, each a lexeme alone
        for id, attributes, score in self.store._all(
                "select id, attributes, ts_rank_cd(tsv, q) from search_rows, to_tsquery('english', %s) q "
                "where namespace = %s and tsv @@ q order by 3 desc, id", (query, namespace)):
            if all(compares(attributes.get(key), "=", want) for key, want in (filters or {}).items()):
                found.append(Hit(id, float(score), attributes))
                if len(found) == top_k:
                    break
        return found

    def ids(self, namespace: str, filters: dict[str, Any]) -> list[str]:
        rows = self.store._all("select id, attributes from search_rows where namespace = %s order by seq", (namespace,))
        return [id for id, attributes in rows if all(compares(attributes.get(k), "=", v) for k, v in filters.items())]

    def synced(self, namespace: str) -> int:
        row = self.store._all("select cursor from search_synced where namespace = %s", (namespace,))
        return int(row[0][0]) if row else 0

    def mark(self, namespace: str, cursor: int) -> None:
        with self.store._tx() as db:  # never back: a slower sync that read less does not undo a faster one
            db.execute("insert into search_synced values (%s, %s) on conflict (namespace) do update set "
                       "cursor = greatest(search_synced.cursor, excluded.cursor)", (namespace, cursor))
