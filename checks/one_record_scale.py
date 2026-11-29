"""How long the facts layer takes to read one record's facts as the records it holds grow, on Factoid's store with
rows loaded in bulk rather than extracted. Not part of the test suite, and it calls no model.

    PYTHONPATH=src python checks/one_record_scale.py

It loads 1,000, 10,000 and 100,000 records of three facts each, times a read of one record's facts by its source, as
a pass reads a record it acts on, and prints each time. It exits 1 unless each read takes at most twice the
1,000-record one.
"""

from __future__ import annotations

import sqlite3
import sys
import tempfile
import time
from pathlib import Path

from factoid import Document

from cerebro.facts import FactoidExtraction

SIZES = (1_000, 10_000, 100_000)
FACTS = 3  # a record's facts
READS = 20
AT = "2026-11-01T09:00:00.000000Z"


def load(root: Path, n: int) -> None:
    """`n` records of the `notes` source, each a text document with `FACTS` current facts and a quote of each,
    written straight to Factoid's store."""
    FactoidExtraction(root, client=object()).close()  # makes the store's tables
    documents, facts, quotes = [], [], []
    for k in range(n):
        uri = f"cerebro:notes/r{k:06d}"  # as the facts layer names a record's text document
        document = Document("", uri=uri).id
        documents.append((document, "ProseDocument", uri, f"r{k:06d}", AT, "{}", "x", AT))
        for j in range(FACTS):
            text = f"Thing {k} holds part {j}."
            facts.append((f"fact_{k:07d}{j}", "Fact", text, document, AT, AT, AT, AT))
            quotes.append((f"fact_{k:07d}{j}", document, j + 1, 0, len(text), text, AT))
    with sqlite3.connect(root / ".cerebro" / "factoid" / "store.db") as db:
        db.executemany("insert into documents (id, class, uri, title, source_datetime, metadata, text, ingested_at) "
                       "values (?,?,?,?,?,?,?,?)", documents)
        db.executemany("insert into facts (id, class, text, document_id, source_datetime, extracted_at, created_at, "
                       "updated_at) values (?,?,?,?,?,?,?,?)", facts)
        db.executemany('insert into quotes (fact_id, document_id, passage_n, start, "end", text, said_at) '
                       "values (?,?,?,?,?,?,?)", quotes)


def read_time(root: Path, n: int) -> float:
    """Seconds one read of a record's facts takes, the best of `READS`, once each fact it gives is checked."""
    handler = FactoidExtraction(root, client=object())
    record = f"r{n // 2:06d}"
    try:
        found = handler.facts(source="notes", record=record)
        if sorted(f.text for f in found) != [f"Thing {n // 2} holds part {j}." for j in range(FACTS)]:
            raise SystemExit(f"FAIL: the read of {record} gave {[(f.record, f.text) for f in found]}")
        best = float("inf")
        for _ in range(READS):
            start = time.perf_counter()
            handler.facts(source="notes", record=record)
            best = min(best, time.perf_counter() - start)
        return best
    finally:
        handler.close()


def main() -> int:
    times = {}
    for n in SIZES:
        with tempfile.TemporaryDirectory() as folder:
            load(Path(folder), n)
            times[n] = read_time(Path(folder), n)
        print(f"{n:>7} records: {times[n] * 1000:.2f} ms")
    slow = [n for n in SIZES if times[n] > 2 * times[SIZES[0]]]
    if slow:
        print(f"FAIL: a read at {', '.join(map(str, slow))} records took more than twice the {SIZES[0]}-record one")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
