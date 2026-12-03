"""Search on a service that speaks turbopuffer's API: blowfish, its self-hostable twin, or turbopuffer itself.

`search.base_url` in settings.yaml names the service. Articles and facts are then both indexed there, each workspace in
namespaces of its own, named for its id. With no `base_url`, articles are indexed in the store's own file and facts in
Factoid's, as `SQLiteIndex` and Factoid's own index keep them. `init` writes blowfish's address on this machine.

The key is kept under `turbopuffer` in the secrets store, or given in `TURBOPUFFER_API_KEY`. blowfish run on this machine
needs none: a request with no key carries no `Authorization` header.

`TurbopufferIndex` keeps the cursor `sync` reached in one more namespace beside the rows, so a service that loses its
rows also loses the cursor, and the next search indexes every article again.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import urlsplit

import httpx

from .errors import CerebroError
from .search import DurableIndex, Hit

__all__ = ["BLOWFISH", "KEY", "SEARCHES", "SETTINGS_KEYS", "TURBOPUFFER", "VARIABLE", "SearchHostError", "TurbopufferIndex",
           "failed", "read_base_url"]

BLOWFISH = "http://127.0.0.1:8000"  # blowfish's own default address, as its docker compose serves it
TURBOPUFFER = "https://gcp-us-central1.turbopuffer.com"  # one region of turbopuffer's: each region has its own address
SEARCHES = {"blowfish": BLOWFISH, "turbopuffer": TURBOPUFFER, "sqlite": None}  # what init --search names
KEY, VARIABLE = "turbopuffer", "TURBOPUFFER_API_KEY"
KEYS_URL = "https://turbopuffer.com/dashboard"
SETTINGS_KEYS = {"search": {"base_url": None}}
PAGE = 1_000  # the most ids one query lists, as `ids` pages through a namespace
TIMEOUT = 30.0
CURSORS = "cursors"  # the namespace the cursors `sync` reached are kept in, one row per namespace
# Stems words as the store's own index does, so `moved` finds `moves` whichever index ranks.
TEXT = {"text": {"type": "string", "full_text_search": {"language": "english", "stemming": True}}}


class SearchHostError(CerebroError):
    """The search service did not answer, refused the key, or refused a request. The message says what to do."""


def read_base_url(settings: Mapping[str, Any]) -> str | None:
    """`search.base_url` of settings, without a trailing slash, or None when it is not set."""
    block = settings.get("search")
    url = block.get("base_url") if isinstance(block, dict) else None
    if url is None:
        return None
    parts = urlsplit(url) if isinstance(url, str) else None
    if parts is None or parts.scheme not in ("http", "https") or not parts.netloc:
        raise SearchHostError(f"settings.yaml search.base_url is {url!r}: write an address such as {BLOWFISH}, for "
                              f"blowfish on this machine, or {TURBOPUFFER}, or leave it out to search in the store")
    return url.rstrip("/")


def failed(base_url: str, error: Exception | httpx.Response) -> SearchHostError:
    """What a person reads when the service failed a request: how to start blowfish, or how to keep a key."""
    if isinstance(error, Exception):
        start = (" start blowfish (docker compose up -d blowfish in its folder), or" if base_url == BLOWFISH else "")
        return SearchHostError(f"search at {base_url} did not answer ({type(error).__name__}):{start} set "
                               f"search.base_url in settings.yaml to a search service that runs")
    if error.status_code in (401, 403):
        return SearchHostError(f"search at {base_url} refused the key (HTTP {error.status_code}): run cerebro secrets "
                               f"set {KEY}, with a key from {KEYS_URL}, or export {VARIABLE}")
    return SearchHostError(f"search at {base_url} refused a request (HTTP {error.status_code}): "
                           f"{error.text[:200]}")


class TurbopufferIndex(DurableIndex):
    """Cerebro's index on a turbopuffer-compatible service, ranked by BM25 on each row's `text`, with each namespace
    named `<prefix>-<namespace>`. A filter matches an attribute that equals its value exactly, case and all."""

    def __init__(self, base_url: str, prefix: str, key: Callable[[], str], http: httpx.Client | None = None):
        self.base_url, self.prefix, self.key = base_url, prefix, key
        self.http = http or httpx.Client(timeout=TIMEOUT)

    def _headers(self) -> dict[str, str]:
        return {"authorization": f"Bearer {key}"} if (key := self.key()) else {}

    def answers(self) -> str:
        """Empty when the service answers and takes the key, as a list of its namespaces needs, else the line that
        says what to do."""
        try:
            reply = self.http.get(f"{self.base_url}/v1/namespaces", params={"page_size": 1}, headers=self._headers())
        except httpx.HTTPError as error:
            return str(failed(self.base_url, error))
        return str(failed(self.base_url, reply)) if reply.status_code >= 400 else ""

    def _post(self, namespace: str, path: str, body: dict[str, Any]) -> dict[str, Any]:
        try:
            reply = self.http.post(f"{self.base_url}/v2/namespaces/{self.prefix}-{namespace}{path}", json=body,
                                   headers=self._headers())
        except httpx.HTTPError as error:
            raise failed(self.base_url, error) from None
        if reply.status_code == 404 and path == "/query":  # a namespace nothing was written to yet
            return {"rows": []}
        if reply.status_code >= 400:
            raise failed(self.base_url, reply)
        return reply.json()

    def _query(self, namespace: str, body: dict[str, Any], filters: Mapping[str, Any] | None) -> list[dict[str, Any]]:
        clauses = [[key, "Eq", want] for key, want in (filters or {}).items()]
        if clauses:
            body["filters"] = clauses[0] if len(clauses) == 1 else ["And", clauses]
        return self._post(namespace, "/query", body)["rows"]

    def upsert(self, namespace: str, rows: list[dict[str, Any]]) -> None:
        for start in range(0, len(rows), PAGE):
            batch = rows[start:start + PAGE]
            near = {"distance_metric": "cosine_distance"} if any("vector" in row for row in batch) else {}
            self._post(namespace, "", {"upsert_rows": batch, "schema": TEXT, **near})

    def delete(self, namespace: str, ids: list[str]) -> None:
        if ids:
            self._post(namespace, "", {"deletes": ids})

    def search(self, namespace: str, text: str, top_k: int, filters: dict[str, Any] | None = None) -> list[Hit]:
        if not text.strip() or top_k <= 0:
            return []
        rows = self._query(namespace, {"rank_by": ["text", "BM25", text], "top_k": top_k,
                                       "include_attributes": True}, filters)
        return [Hit(str(row["id"]), float(row.get("$dist") or 0.0),
                    {k: v for k, v in row.items() if k not in ("id", "text", "vector", "$dist")}) for row in rows]

    def nearest(self, namespace: str, vector: list[float], top_k: int,
                filters: dict[str, Any] | None = None) -> list[Hit]:
        if top_k <= 0:
            return []
        rows = self._query(namespace, {"rank_by": ["vector", "ANN", vector], "top_k": top_k,
                                       "include_attributes": True}, filters)
        return [Hit(str(row["id"]), 1.0 - float(row.get("$dist") or 0.0),
                    {k: v for k, v in row.items() if k not in ("id", "text", "vector", "$dist")}) for row in rows]

    def ids(self, namespace: str, filters: dict[str, Any]) -> list[str]:
        out: list[str] = []
        while True:
            after = [["id", "Gt", out[-1]]] if out else []
            clauses = [[key, "Eq", want] for key, want in filters.items()] + after
            body: dict[str, Any] = {"rank_by": ["id", "asc"], "top_k": PAGE}
            if clauses:
                body["filters"] = clauses[0] if len(clauses) == 1 else ["And", clauses]
            rows = self._post(namespace, "/query", body)["rows"]
            out += [str(row["id"]) for row in rows]
            if len(rows) < PAGE:
                return out

    def synced(self, namespace: str) -> int:
        rows = self._query(CURSORS, {"rank_by": ["id", "asc"], "top_k": 1, "include_attributes": ["cursor"]},
                           {"id": namespace})
        return int(rows[0].get("cursor") or 0) if rows else 0

    def forget(self, namespace: str) -> None:
        try:
            reply = self.http.delete(f"{self.base_url}/v2/namespaces/{self.prefix}-{namespace}",
                                     headers=self._headers())
        except httpx.HTTPError as error:
            raise failed(self.base_url, error) from None
        if reply.status_code >= 400 and reply.status_code != 404:  # one never written is gone already
            raise failed(self.base_url, reply)
        if self.synced(namespace):  # a delete may not be the first write to a namespace
            self.delete(CURSORS, [namespace])

    def mark(self, namespace: str, cursor: int) -> None:  # `sync` holds the store's lock, so no other sync races it
        if cursor > self.synced(namespace):
            self._post(CURSORS, "", {"upsert_rows": [{"id": namespace, "cursor": cursor}]})

