"""How long the facts layer takes to read one record's facts as the records it holds grow, on Factoid's store with
rows loaded in bulk rather than extracted. Not part of the test suite, and it calls no model.

    PYTHONPATH=src python checks/one_record_scale.py

It loads 1,000, 10,000 and 100,000 records, each with three facts that mention a thing under a key and a fields
document of one fact, and one record of another source, of fields alone, whose id is the middle one's. It times a read
of the middle record's facts by its source and id, as a pass reads a record it acts on, and exits 1 unless each takes
at most twice the 1,000-record one. It also prints, unchecked, a read by the id alone, which finds each source in the
workspace's store, where a pass keeps `saved:<source>/<id>` for each record whose text it took in, and the same with
`#fields` for one whose fields it took in, and gives both records' facts.
"""

from __future__ import annotations

import sqlite3
import sys
import tempfile
import time
from pathlib import Path

from factoid import Document

from cerebro.facts import FIELDS, SAVED, FactoidExtraction
from cerebro.fakes import MemoryStore
from cerebro.store import SQLiteStore

SIZES = (1_000, 10_000, 100_000)
FACTS = 3  # a record's facts
READS = 20
AT = "2026-11-01T09:00:00.000000Z"


def load(root: Path, n: int) -> None:
    """`n` records of the `notes` source, written straight to Factoid's store: each a text document with `FACTS`
    current facts, a quote of each and a mention of the record's thing, the thing under a key, and a fields document
    with one current fact, and a `crm` record of fields alone with the middle one's id. The workspace's store keeps
    what a pass that took each in keeps of it, its `saved:` row."""
    FactoidExtraction(root, store=MemoryStore(), client=object()).close()  # makes the store's tables
    SQLiteStore(root / "cerebro.sqlite").close()
    middle = f"r{n // 2:06d}"
    with sqlite3.connect(root / "cerebro.sqlite") as db:
        db.executemany("insert into state (key, value) values (?, ?)",
                       [*((f"{SAVED}notes/r{k:06d}", '{"revision": "1", "dated": "2026-11-01T09:00:00Z"}')
                          for k in range(n)), (f"{SAVED}crm/{middle}{FIELDS}", "{}")])
    documents, facts, quotes, mentions, entities, keys = [], [], [], [], [], []
    crm = Document("", uri=f"cerebro:crm/{middle}{FIELDS}").id
    documents.append((crm, "RecordFields", f"cerebro:crm/{middle}{FIELDS}", middle, AT, "{}", "x", AT))
    facts.append(("fact_crm0000000", "FieldValue", f"The owner of Thing {n // 2} is Ada.", crm, AT, AT, AT, AT))
    for k in range(n):
        uri = f"cerebro:notes/r{k:06d}"  # as the facts layer names a record's text document, and its fields'
        document, fields, thing = Document("", uri=uri).id, Document("", uri=uri + FIELDS).id, f"ent_{k:07d}"
        documents += [(document, "ProseDocument", uri, f"r{k:06d}", AT, "{}", "x", AT),
                      (fields, "RecordFields", uri + FIELDS, f"r{k:06d}", AT, "{}", "x", AT)]
        entities.append((thing, "Entity", "thing", f"Thing {k}", AT))
        keys.append(("code", f"r{k:06d}", thing))
        facts.append((f"fact_{k:07d}f", "FieldValue", f"The phase of Thing {k} is done.", fields, AT, AT, AT, AT))
        for j in range(FACTS):
            text = f"Thing {k} holds part {j}."
            facts.append((f"fact_{k:07d}{j}", "Fact", text, document, AT, AT, AT, AT))
            quotes.append((f"fact_{k:07d}{j}", document, j + 1, 0, len(text), text, AT))
            mentions.append((f"fact_{k:07d}{j}", f"Thing {k}", "thing", "subject", thing))
    with sqlite3.connect(root / ".cerebro" / "factoid" / "store.db") as db:
        db.executemany("insert into documents (id, class, uri, title, source_datetime, metadata, text, ingested_at) "
                       "values (?,?,?,?,?,?,?,?)", documents)
        db.executemany("insert into facts (id, class, text, document_id, source_datetime, extracted_at, created_at, "
                       "updated_at) values (?,?,?,?,?,?,?,?)", facts)
        db.executemany('insert into quotes (fact_id, document_id, passage_n, start, "end", text, said_at) '
                       "values (?,?,?,?,?,?,?)", quotes)
        db.executemany("insert into mentions (fact_id, text, kind, role, entity_id) values (?,?,?,?,?)", mentions)
        db.executemany("insert into entities (id, class, kind, name, created_at) values (?,?,?,?,?)", entities)
        db.executemany("insert into entity_keys (key, value, entity_id) values (?,?,?)", keys)


def read_time(root: Path, n: int) -> tuple[float, float]:
    """Seconds one read of a record's facts takes by its source and id, the best of `READS`, once each fact it gives is
    checked, and one read by its id alone."""
    handler = FactoidExtraction(root, store=SQLiteStore(root / "cerebro.sqlite"), client=object())
    record = f"r{n // 2:06d}"
    try:
        found = handler.facts(source="notes", record=record)
        if sorted(f.text for f in found) != sorted([f"The phase of Thing {n // 2} is done.",
                                                    *(f"Thing {n // 2} holds part {j}." for j in range(FACTS))]):
            raise SystemExit(f"FAIL: the read of {record} gave {[(f.record, f.text) for f in found]}")
        best = float("inf")
        for _ in range(READS):
            start = time.perf_counter()
            handler.facts(source="notes", record=record)
            best = min(best, time.perf_counter() - start)
        start = time.perf_counter()
        alone = handler.facts(record=record)
        took = time.perf_counter() - start
        if sorted(f.id for f in alone) != sorted([*(f.id for f in found), "fact_crm0000000"]):
            raise SystemExit(f"FAIL: the read of {record} by its id alone gave {[(f.source, f.text) for f in alone]}")
        return best, took
    finally:
        handler.close()
        handler.store.close()


def main() -> int:
    times = {}
    for n in SIZES:
        with tempfile.TemporaryDirectory() as folder:
            load(Path(folder), n)
            times[n], alone = read_time(Path(folder), n)
        print(f"{n:>7} records: {times[n] * 1000:.2f} ms, by id alone {alone * 1000:.0f} ms")
    slow = [n for n in SIZES if times[n] > 2 * times[SIZES[0]]]
    if slow:
        print(f"FAIL: a read at {', '.join(map(str, slow))} records took more than twice the {SIZES[0]}-record one")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
