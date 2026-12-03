"""One gtm first run with `--approve-suggested` on real models, over a made-up Salesforce stand-in org, and what it
built. Not part of the test suite: it calls real models, and spends at most `--max-usd`, $1.20 unless given: a sixth
on extraction and the rest on compilation, where the first run's discovery counts too, held to half of it.

    FIREWORKS_API_KEY=your-key TYPESAFE_API_KEY=your-key uv run python checks/live_org_first_run.py [--max-usd 1.2]

To measure a change to the first run before and after, run it once on each tree, on the same day:

    PYTHONPATH=<base tree>/src uv run python checks/live_org_first_run.py

The org is invented: four accounts, eight open deals the login owns, half last changed before the first run's
preview, and calls and emails logged on those older deals, all before the preview too. The org stands in for the
Salesforce API through the connector's own test fake, with `sources/salesforce.yaml` as docs/templates/gtm.md gives it.
It prints the first run's lines, what the build's pass stopped for, then each approved article with whether anything was written for it and, for each
record of its own, whether it was read, is held unread, or was never listed. Then the records read, those older than the
preview that no approved article names and what reading them cost, the older records still held unread, and what it
spent. It fails only when the run ends with nothing approved or a source failed. It never prints a key.
"""

from __future__ import annotations

import argparse
import logging
import os
import re
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

import httpx
from _no_sf import refuse_sf
from _paths import ran_lines
from test_connector_salesforce import INSTANCE, ME, TOKEN, FakeOrg, sf_id

from cerebro import cli, scaffold
from cerebro.app import Cerebro
from cerebro.first_run import run
from cerebro.held import PREVIEW_DAYS
from cerebro.records import proposals

DOCS = Path(__file__).resolve().parents[1] / "docs" / "templates" / "gtm.md"
NOW = datetime.now(UTC)
ACCOUNTS = [("Zorvane Mills", "zorvane.example", "Manufacturing"), ("Quelbrook Foods", "quelbrook.example", "Food"),
            ("Tarnwick Freight", "tarnwick.example", "Logistics"), ("Vossenhal Clinics", "vossenhal.example", "Healthcare")]
# account, name, stage, amount, close in days, changed days ago, next step, description
DEALS = [
    (0, "Zorvane Mills renewal", "Negotiation/Review", 84000, 25, 40, "Send the three-year terms",
     "Zorvane Mills wants a three-year renewal with a 6 percent cap on price rises. Their CFO Petra Quillane signs."),
    (0, "Zorvane Mills expansion", "Proposal/Price Quote", 36000, 60, 5, "Price the second plant",
     "Zorvane Mills plans to add its Dover plant, about 140 more seats, in the second quarter."),
    (1, "Quelbrook Foods pilot", "Value Proposition", 18000, 35, 25, "Agree the pilot success criteria",
     "Quelbrook Foods runs an eight-week pilot in its Fresno kitchen. Success means cutting waste logging time by half."),
    (1, "Quelbrook Foods platform", "Qualification", 120000, 80, 3, "Book the security review",
     "Quelbrook Foods would roll out to all 22 kitchens if the pilot succeeds. IT wants SSO first."),
    (2, "Tarnwick Freight renewal", "Perception Analysis", 52000, 40, 60, "Confirm the new budget owner",
     "Tarnwick Freight's renewal moved to a new budget owner after a reorganisation in September."),
    (2, "Tarnwick Freight add-on", "Proposal/Price Quote", 14500, 30, 8, "Send the route analytics quote",
     "Tarnwick Freight asked for the route analytics add-on for its 40 dispatchers."),
    (3, "Vossenhal Clinics pilot", "Id. Decision Makers", 22000, 45, 30, "Meet the clinical lead",
     "Vossenhal Clinics wants a pilot at two clinics. Dr. Ysolde Marrick must approve any patient-facing change."),
    (3, "Vossenhal Clinics rollout", "Needs Analysis", 95000, 75, 2, "Map the twelve clinic sites",
     "Vossenhal Clinics would roll out to twelve clinics in the spring if the pilot works."),
]
CONTACTS = [("Petra Quillane", "petra@zorvane.example", "CFO"), ("Ivo Brendarik", "ivo@quelbrook.example", "Head of Kitchens"),
            ("Selka Thornquist", "selka@tarnwick.example", "VP Operations"),
            ("Ysolde Marrick", "ysolde@vossenhal.example", "Clinical Lead")]
# deal, contact, subject, days ago, what was said: each on an older deal, before the preview
CALLS = [(0, 0, "Renewal terms call", 38, "Petra Quillane said a 6 percent cap on price rises is the most the board accepts."),
         (2, 1, "Pilot kickoff", 24, "Ivo Brendarik said the Fresno kitchen starts the pilot on the first Monday of next month."),
         (4, 2, "Budget owner intro", 55, "Selka Thornquist now owns the renewal budget and wants a usage report first."),
         (6, 3, "Clinical lead meeting", 28, "Ysolde Marrick asked for the data retention policy before the pilot.")]
EMAILS = [(0, 0, "Re: three-year terms", 33, "We can sign in December if the cap stays at 6 percent."),
          (4, 2, "Usage report", 50, "Please send last quarter's usage by dispatcher before we talk numbers.")]


def ago(days: int) -> str:
    return (NOW - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S.000+0000")


def day(days: int) -> str:
    return (NOW + timedelta(days=days)).date().isoformat()


def org_rows() -> dict[str, list[dict[str, Any]]]:
    """The org's rows, by object, every name and address made up."""
    accounts = [sf_id("001", n + 1) for n in range(len(ACCOUNTS))]
    deals = [sf_id("006", n + 1) for n in range(len(DEALS))]
    contacts = [sf_id("003", n + 1) for n in range(len(CONTACTS))]
    rows: dict[str, list[dict[str, Any]]] = {
        "User": [{"Id": ME, "Name": "Odile Varnock", "Email": "odile@ourco.example", "Username": "odile@ourco.example",
                  "Title": "Account Executive", "SystemModstamp": ago(300)}],
        "Account": [{"Id": id, "Name": name, "OwnerId": ME, "Industry": industry, "Website": f"https://www.{domain}/",
                     "LastActivityDate": day(-3), "LastModifiedDate": ago(50), "SystemModstamp": ago(50)}
                    for id, (name, domain, industry) in zip(accounts, ACCOUNTS, strict=True)],
        "Opportunity": [{"Id": id, "Name": name, "AccountId": accounts[a], "OwnerId": ME, "CurrencyIsoCode": "USD",
                         "StageName": stage, "Amount": amount, "CloseDate": day(close), "IsClosed": False,
                         "IsWon": False, "Probability": 40, "Type": "Existing Business", "NextStep": step,
                         "Description": text, "CreatedDate": ago(changed + 30), "LastModifiedDate": ago(changed),
                         "SystemModstamp": ago(changed)}
                        for id, (a, name, stage, amount, close, changed, step, text) in zip(deals, DEALS, strict=True)],
        "Contact": [{"Id": id, "Name": name, "Email": email, "Title": title, "AccountId": accounts[n],
                     "LastModifiedDate": ago(45), "LastActivityDate": day(-20), "SystemModstamp": ago(45)}
                    for n, (id, (name, email, title)) in enumerate(zip(contacts, CONTACTS, strict=True))],
        "Task": [{"Id": sf_id("00T", n + 1), "Subject": subject, "Status": "Completed", "AccountId": accounts[DEALS[d][0]],
                  "WhoId": contacts[c], "WhatId": deals[d], "OwnerId": ME, "ActivityDate": day(-days),
                  "Description": text, "CreatedDate": ago(days), "SystemModstamp": ago(days)}
                 for n, (d, c, subject, days, text) in enumerate(CALLS)],
        "EmailMessage": [{"Id": sf_id("02s", n + 1), "Subject": subject, "FromName": CONTACTS[c][0],
                          "FromAddress": CONTACTS[c][1], "ToAddress": "odile@ourco.example", "MessageDate": ago(days),
                          "TextBody": text, "RelatedToId": deals[d], "SystemModstamp": ago(days)}
                         for n, (d, c, subject, days, text) in enumerate(EMAILS)],
        "Event": [],
    }
    return rows


def dated(rows: dict[str, list[dict[str, Any]]]) -> dict[str, str]:
    """The day each deal last changed and each call or email happened, by id."""
    return {r["Id"]: str(r.get("LastModifiedDate") or r.get("ActivityDate") or r.get("MessageDate"))[:10]
            for obj in ("Opportunity", "Task", "EmailMessage") for r in rows[obj]}


def source_file() -> str:
    """`sources/salesforce.yaml` as docs/templates/gtm.md gives it whole."""
    blocks = re.findall(r"```yaml\n(.*?)```", DOCS.read_text(encoding="utf-8"), re.DOTALL)
    return next(b for b in blocks if re.search(r"^kind: salesforce$", b, re.MULTILINE) and "objects:" in b)


def said_of(result: Any, id: str) -> list[str]:
    """What the build's pass said of one article: each line keyed by it or its collection's agents, or that it waits."""
    if result is None:
        return ["no pass ran"]
    collection = id.split("/")[0]
    keyed = [f"{name} {key}: {why}" for name in ("failed", "skipped", "held", "ran", "stopped")
             for key, why in getattr(result, name).items() if id in key or key.split("/")[0] == collection]
    return [*keyed, *(["left for the next pass"] if id in result.unread_yet else []),
            *([f"its run waits: {run}" for run in result.waiting_runs if id in run])] or ["the pass said nothing of it"]


def report(workspace: Cerebro, out: Any, at: dict[str, str]) -> list[str]:
    """What the build did with the approved articles and the org's older records, and why any FAIL."""
    store, spend = workspace.store, [row.data for row in workspace.store.rows("spend")]
    cut = (NOW - timedelta(days=PREVIEW_DAYS)).date().isoformat()
    read = {row["run"] for row in spend if row.get("layer") == "extraction" and row.get("run") in at}
    held = {record.id for record in store.unread("salesforce")}
    older = {id for id, when in at.items() if when < cut}
    approved = sorted({str(p.applied["article"]) for p in proposals(store, "accepted") if p.kind == "article.admit"
                       and p.decided_by is not None and p.decided_by.kind == "person" and p.applied.get("article")})
    print(f"\n=== the preview is the last {PREVIEW_DAYS} days: records dated before {cut} are older")
    for line in out.lines if out is not None else []:
        print(f"line      {line}")
    result = out.result if out is not None else None
    for key, why in (result.skipped.items() if result is not None else []):
        print(f"skipped   {key}: {why}")
    for line in ran_lines(result, "") if result is not None else []:
        print(line)
    for key, why in (result.stopped.items() if result is not None else []):
        print(f"stopped   {key}: {why}")
    for line in out.ending if out is not None else []:
        print(f"ending    {line}")
    named, empty = set(), []
    for id in approved:
        found = store.article(id)
        own = [k for k in (found.identity.keys if found else {}).get("salesforce_id", []) if k in at]
        named.update(own)
        written = bool(found and any(c.text.strip() for c in found.compilations))
        why = ", ".join(f"{k} {'read' if k in read else 'held' if k in held else 'not listed'}"
                        f"{' (older)' if k in older else ''}" for k in own) or "no deal, call or email of its own"
        print(f"approved  {id}: {'written' if written else 'EMPTY'}; own: {why}")
        if not written:
            empty.append(id)
            for line in said_of(result, id):
                print(f"  the pass: {line}")
    extra = sorted((read & older) - named)
    cost = {id: sum(row["usd"] for row in spend if row.get("run") == id) for id in extra}
    print(f"empty     {len(empty)} of {len(approved)} approved articles have nothing written: {empty}")
    print(f"read      {len(read)} deal, call and email records read: {sorted(read)}")
    print(f"older     read, older than the preview, and no approved article's own: {len(extra)} {extra}")
    print(f"cost      their extraction: ${sum(cost.values()):.4f}")
    print(f"held      older records still held unread: {sorted(older & held)}")
    print(f"spent     ${sum(row['usd'] for row in spend):.4f}")
    failed = {**(result.failed if result is not None else {})}
    return [*(["nothing was approved"] if not approved else []),
            *(f"{key} failed: {why}" for key, why in failed.items() if key.startswith("sources/"))]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--max-usd", type=float, default=1.2)
    usd = parser.parse_args(argv).max_usd
    if not os.environ.get("FIREWORKS_API_KEY") or not os.environ.get("TYPESAFE_API_KEY"):
        print("skip: set FIREWORKS_API_KEY and TYPESAFE_API_KEY")
        return 0
    logging.getLogger("httpx").setLevel(logging.WARNING)
    rows = org_rows()
    with tempfile.TemporaryDirectory() as folder:
        os.environ["XDG_CONFIG_HOME"] = str(Path(folder) / "config")  # its own, never the person's config folder
        os.environ["CEREBRO_SECRETS_STORE"] = "file"
        root = Path(folder) / "workspace"
        compilation = round(usd * 5 / 6, 2)
        scaffold.init(root, template="gtm", extraction_usd=round(usd - compilation, 2), compilation_usd=compilation,
                      domains=["ourco.example"], environ=os.environ)
        settings = root / "settings.yaml"
        held = f"budget:\n  first_run_usd: {round(compilation / 2, 2)}\n"  # discovery, charged to compilation too
        settings.write_text(settings.read_text(encoding="utf-8").replace("budget:\n", held), encoding="utf-8")
        (root / "sources" / "salesforce.yaml").write_text(source_file(), encoding="utf-8")
        with Cerebro(root, trusted=True) as workspace:
            workspace.sf_run = refuse_sf
            org = workspace.connectors["salesforce"].inner  # the connector a pass builds, on the stand-in org
            org.http, org.login = httpx.Client(transport=httpx.MockTransport(FakeOrg(rows))), lambda: (TOKEN, INSTANCE)
            out = run(workspace, choose=cli._screen(True, False), say=print)
            reasons = report(workspace, out, dated(rows))
    if reasons:
        print("FAIL")
        for reason in reasons:
            print(f"- {reason}")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
