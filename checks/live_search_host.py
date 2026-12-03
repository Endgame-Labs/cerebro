"""How a search service ranks against the store's own index: Cerebro's docs, cut at their headings, indexed in both,
and for each query the overlap of their best five.

    uv run python checks/live_search_host.py http://127.0.0.1:8000     # blowfish on this machine
    TURBOPUFFER_API_KEY=... uv run python checks/live_search_host.py https://gcp-us-central1.turbopuffer.com

It writes to namespaces named `cerebro-check-<random>` and deletes them at the end.
"""

from __future__ import annotations

import os
import re
import secrets
import sys
from pathlib import Path

import httpx

from cerebro.search_host import TurbopufferIndex
from cerebro.store import SQLiteIndex

DOCS = Path(__file__).resolve().parent.parent / "docs"
QUERIES = ["keep a key in the secrets store", "daily budget for compilation", "connect an agent over MCP",
           "run a pass on a schedule", "what to back up", "trust a workspace", "a fact and its quote",
           "archive an article", "time zone of the workspace", "search every article and fact",
           "tell the wiki a fact", "first run preview", "sources that need a login", "gateway headers"]
TOP = 5


def passages() -> list[dict[str, str]]:
    rows = []
    for page in sorted(DOCS.glob("*.md")):
        for n, part in enumerate(re.split(r"\n(?=#{2,3} )", page.read_text())):
            heading = part.splitlines()[0].lstrip("# ") if part.startswith("#") else ""
            rows.append({"id": f"{page.stem}#{n}", "text": part, "page": page.stem, "heading": heading})
    return rows


def main(base_url: str) -> None:
    prefix = f"cerebro-check-{secrets.token_hex(3)}"
    service = TurbopufferIndex(base_url.rstrip("/"), prefix, lambda: os.environ.get("TURBOPUFFER_API_KEY", ""))
    local = SQLiteIndex()
    rows = passages()
    try:
        service.upsert("docs", rows)
        local.upsert("docs", rows)
        overlaps = []
        for query in QUERIES:
            theirs = [h.id for h in service.search("docs", query, TOP)]
            ours = [h.id for h in local.search("docs", query, TOP)]
            overlaps.append(len(set(theirs) & set(ours)) / TOP)
            same = "same first" if theirs[:1] == ours[:1] else f"first: {theirs[:1]} vs {ours[:1]}"
            print(f"{overlaps[-1]:.1f}  {query!r}  {same}")
        print(f"{len(rows)} passages, {len(QUERIES)} queries: mean overlap@{TOP} {sum(overlaps) / len(overlaps):.2f}")
    finally:
        for namespace in ("docs", "cursors"):
            httpx.delete(f"{service.base_url}/v2/namespaces/{prefix}-{namespace}", timeout=30,
                         headers={"authorization": f"Bearer {key}"} if (key := service.key()) else {})


if __name__ == "__main__":
    main(sys.argv[1])
