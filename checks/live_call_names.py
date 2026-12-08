"""One live check of the gtm calls curator's paths on real models: a Gong stand-in holds eight calls of the last two
weeks with six made-up companies, the person on five, and four of the companies have an account article. Two are one
weekly meeting, two share a title, and two have none. Each call the curator admits should sit at a path a person can
read, its day and its title or company, while its Gong id stays its key. Not part of the test suite: it calls real
models and costs some cents a trial.

    FIREWORKS_API_KEY=your-key TYPESAFE_API_KEY=your-key uv run python checks/live_call_names.py [--trials 2]

Each trial makes a workspace with `cerebro init --template gtm` past its first run, keeps the calls curator alone,
with no writer and no source on disk, hands it the Gong stand-in, and runs passes until one runs nothing. It prints
each act the curator filed and counts its paths: of day and name, of a name alone, and holding the call's number. It
ends PASS, or FAIL with every reason: a path that holds the call's number, or a call admitted without its
gong_call_id key.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from cerebro.app import Cerebro

YOU, NAME, OWN = "ann@ourco.example", "Ann Lee", "ourco.example"
NOW = datetime.now(UTC).replace(microsecond=0)
CALLS = [  # domain, title, whether the person took part, whether its account has an article
    ("cobaltmill.example", "Cobalt Mill weekly sync", True, False),
    ("harrowgate.example", "Intro call", True, True),
    ("mossbank.example", "Intro call", False, True),
    ("tinlark.example", "", False, True),
    ("fernwick.example", "Quarterly business review", False, True),
    ("pellmark.example", "", True, False),
    ("harrowgate.example", "Harrowgate / Ourco pricing review", True, True),
    ("cobaltmill.example", "Cobalt Mill weekly sync", True, False)]
SAID = ["We want to roll the pilot out to two more teams by the end of next month.",
        "Our budget for next year is set in January, so the quote has to land before then.",
        "Single sign-on is a must for us before security signs off."]


def calls() -> list[dict[str, Any]]:
    """The calls a day apart, both sides speaking, a colleague on each and the person on some."""
    return [{"metaData": {"id": f"{7104412203568810000 + n}", "title": title, "duration": 1800,
                          "started": (NOW - timedelta(days=1 + n, hours=3)).isoformat().replace("+00:00", "Z")},
             "parties": [{"name": f"{domain.split('.')[0].title()} Lead", "emailAddress": f"lead@{domain}",
                          "speakerId": f"{n}1"},
                         {"name": "Bo Park", "emailAddress": f"bo@{OWN}", "speakerId": f"{n}2"},
                         *([{"name": NAME, "emailAddress": YOU, "speakerId": f"{n}3"}] if you else [])]}
            for n, (domain, title, you, _) in enumerate(CALLS)]


def transcript(call: dict[str, Any]) -> dict[str, Any]:
    n = int(call["metaData"]["id"]) % 10
    return {"callId": call["metaData"]["id"], "transcript": [
        {"speakerId": f"{n}1", "sentences": [{"start": 60000, "text": SAID[n % 3]}]},
        {"speakerId": f"{n}2", "sentences": [{"start": 90000, "text": "I will send a written proposal by Friday."}]}]}


def gong() -> Any:
    """A Gong source over the calls and their transcripts, read through Gong's own reply shapes, its key a dummy."""
    from cerebro.connector import Ours
    from cerebro.connectors.gong import GongConnector, GongKey
    from cerebro.source import SourceFile

    held = calls()

    def handle(request: httpx.Request) -> httpx.Response:
        wanted = (json.loads(request.content) if request.content else {}).get("filter", {})
        found = [c for c in held if (not wanted.get("callIds") or c["metaData"]["id"] in wanted["callIds"])
                 and c["metaData"]["started"] >= wanted.get("fromDateTime", "")]
        if request.url.path == "/v2/calls/transcript":
            return httpx.Response(200, json={"callTranscripts": [transcript(c) for c in found]})
        if request.url.path != "/v2/calls/extensive" or not found:
            return httpx.Response(404, json={"errors": ["No calls found corresponding to the provided filters"]})
        return httpx.Response(200, json={"records": {"totalRecords": len(found)}, "calls": found})

    source = SourceFile(name="gong", kind="gong", auth="api_key", ingest=("last_90_days",),
                        default_window=("last_90_days",))
    return GongConnector(source, http=httpx.Client(transport=httpx.MockTransport(handle)),
                         credentials=lambda: GongKey("key", "secret"), ours=Ours(addresses=(YOU,), domains=(OWN,)))


def trial(root: Path) -> dict[str, Any]:
    from cerebro import cli
    from cerebro.article import Identity
    from cerebro.caller import Caller
    from cerebro.held import pass_first_run
    from cerebro.records import proposals

    cli.main(["init", str(root), "--email", YOU, "--name", NAME, "--template", "gtm", "--timezone", "UTC", "--org",
              "Ourco", "--extraction-daily-usd", "3", "--compilation-daily-usd", "3"], standalone_mode=False)
    for folder in (root / "agents").iterdir():
        if folder.is_dir() and folder.name != "calls":
            shutil.rmtree(folder)
    (root / "agents" / "calls" / "article.md").unlink()  # what the curator does is measured, not what a writer writes
    for source in (root / "sources").glob("*.yaml"):
        source.unlink()
    with Cerebro(root, trusted=True, connectors=[gong()]) as workspace:
        at = NOW.strftime("%Y-%m-%dT%H:%M:%SZ")
        pass_first_run(workspace.store, at)
        for domain, _, _, kept in CALLS:
            if kept and not workspace.store.article(f"accounts/{domain.split('.')[0]}"):
                name = domain.split(".")[0]
                workspace.store.create(Identity(f"accounts/{name}", "accounts", name.title(), {"domain": [domain]},
                                                "active", Caller("you", "person"), at, "a made-up account"))
        for n in range(1, 4):
            result = workspace.run_once()
            print(f"pass {n}: runs {len(result.runs)}, facts {result.extracted}")
            if n > 1 and not result.runs:
                break
        filed = [p for p in proposals(workspace.store) if p.by.name == "calls/curator"]
        spent = workspace.ledger.spent(workspace.clock())
    return {"rows": [{"kind": p.kind, "target": p.target, "front": p.payload.get("frontmatter") or {},
                      "reason": p.reason} for p in filed], "spent": spent}


def main() -> int:
    trials = int(sys.argv[sys.argv.index("--trials") + 1]) if "--trials" in sys.argv else 1
    if not os.environ.get("FIREWORKS_API_KEY") or not os.environ.get("TYPESAFE_API_KEY"):
        print("skip: set FIREWORKS_API_KEY and TYPESAFE_API_KEY")
        return 0
    logging.getLogger("httpx").setLevel(logging.WARNING)
    runs = []
    with tempfile.TemporaryDirectory() as folder:
        os.environ.setdefault("XDG_CONFIG_HOME", str(Path(folder) / "config"))
        os.environ.setdefault("CEREBRO_SECRETS_STORE", "file")
        for n in range(trials):
            print(f"\n=== trial {n + 1} of {trials}")
            runs.append(trial(Path(folder) / f"wiki{n}"))
    reasons, dated, named, numbered = [], 0, 0, 0
    for n, run in enumerate(runs, 1):
        print(f"trial {n}: spent ${run['spent']:.4f}")
        for row in run["rows"]:
            print(f"  {row['kind']} {row['target']}: {json.dumps(row['front'])} ({row['reason']})")
        admits = [row for row in run["rows"] if row["kind"] == "article.admit" and row["target"].startswith("calls/")]
        for row in admits:
            name = row["target"].removeprefix("calls/")
            if re.search(r"\d{10}", name):
                numbered += 1
                reasons.append(f"trial {n}: {row['target']} is named by its number")
            elif re.match(r"\d{4}-\d{2}-\d{2}-", name):
                dated += 1
            else:
                named += 1
            if not (row["front"].get("identity") or {}).get("gong_call_id"):
                reasons.append(f"trial {n}: {row['target']} has no gong_call_id key")
    print(f"calls admitted at a path of day and name: {dated}, of a name alone: {named}, holding its number: "
          f"{numbered}")
    if not dated + named + numbered:
        reasons.append("no call was admitted")
    if reasons:
        print("FAIL")
        for reason in reasons:
            print(f"- {reason}")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    from spend import watch

    watch()
    sys.exit(main())
