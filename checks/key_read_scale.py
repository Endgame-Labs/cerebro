"""How long an article's read by key takes as the facts layer grows: Factoid on scripted models, which call no model
and cost nothing, filled to 1,000, 10,000 and 100,000 records. Three records carry one key, and every record carries
another. Not part of the test suite: the fill takes minutes.

    PYTHONPATH=src:tests uv run python checks/key_read_scale.py [--sizes 1000,10000,100000]

At each size it times the read of the key three records carry, and of the key every record carries, each the best
of five tries, and prints both. It passes when the read of the three records' key at each size takes at most twice
what it took at the first size; the read of the key on every record grows with the records, and is reported alone.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from pathlib import Path

from test_facts import on_factoid

from cerebro.connector import Record

THREE, EVERY = {"thing": ["shared"]}, {"desk": ["all"]}


def record(n: int) -> Record:
    keys = {"thing": ["shared" if n < 3 else f"thing-{n}"], **EVERY}
    return Record(id=f"r{n}", source="notes", revision="1", at="2026-11-10T09:00:00Z", keys=keys,
                  body=f"Thing {n} moved to bay {n % 97}.")


def best(read: object, tries: int = 5) -> tuple[float, int]:
    """The fastest of `tries` reads, in milliseconds, and how many facts it gave."""
    times, found = [], 0
    for _ in range(tries):
        began = time.perf_counter()
        found = len(read())  # type: ignore[operator]
        times.append((time.perf_counter() - began) * 1000)
    return min(times), found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--sizes", default="1000,10000,100000")
    sizes = [int(n) for n in parser.parse_args().sizes.split(",")]
    with tempfile.TemporaryDirectory() as folder:
        handler, _ = on_factoid(Path(folder))
        try:
            made, first, reasons = 0, 0.0, []
            for size in sizes:
                began = time.monotonic()
                for n in range(made, size):
                    handler.extract(record(n))
                made = size
                three, got = best(lambda: handler.facts(keys=THREE))
                every, all_got = best(lambda: handler.facts(keys=EVERY), tries=1)
                first = first or three
                print(f"{size:>7} records, filled in {time.monotonic() - began:.0f}s: three records' key {three:.2f} ms "
                      f"({got} facts), every record's key {every:.0f} ms ({all_got} facts)")
                if got != 3:
                    reasons.append(f"at {size} records the three records' key read {got} facts, not 3")
                if three > 2 * first:
                    reasons.append(f"at {size} records the three records' key took {three:.2f} ms, over twice "
                                   f"the {first:.2f} ms at {sizes[0]}")
        finally:
            handler.close()
    print("PASS" if not reasons else "FAIL\n" + "\n".join(f"- {r}" for r in reasons))
    return 1 if reasons else 0


if __name__ == "__main__":
    sys.exit(main())
