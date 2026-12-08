# Northwind sales

A sales team's wiki, built on the `gtm` template. Northwind Labs, a small software company, sells invoice matching to finance teams. From its CRM export, an account executive's call notes, a Slack channel shared with one customer, and the calendar, Cerebro writes an article for each account, deal, person and call, and a weekly pipeline report. Every company, person and number is made up.

## What's in the folder

```text
northwind-sales/
├── settings.yaml, workspace.md, profile.md, AGENTS.md
├── sources/
│   ├── crm.yaml          # crm/*.csv, the CRM export, one record per row
│   ├── local.yaml        # local/calls/*.md, one note per call, with Account: and Attendees: lines
│   ├── slack.yaml        # slack/*.jsonl, a shared channel's messages, keyed by slack_channel
│   └── calendar.yaml     # calendar/meetings.csv, the meetings with customers
├── crm/                  # 5 accounts, 8 contacts and 5 deals
├── local/calls/          # 13 call notes, April to November 2026
├── slack/                # 6 messages in ext-kettleby-freight
├── calendar/             # 3 meetings in early December
├── agents/               # the gtm template's accounts, opportunities, people, calls and reports
├── facts/kinds.py        # the template's kinds of fact
└── evals/sales.yaml      # 9 questions an account executive would ask
```

The files stand in for services that need a login. `crm/` is shaped like a Salesforce export, with the fields the template maps, and `slack/` gives each message the `slack_channel` key the Slack source gives it. Each source is `kind: files`, so you can run the example with only your model keys.

## Run it

The data is dated as of Monday 30 November 2026, so set `CEREBRO_TODAY` to that day. The first run then writes what you approve from the newest two weeks, and the account history from April to June stays older than the 90 days each source reads.

```sh
uv tool install cerebro-wiki
cp -r examples/northwind-sales ~/northwind-sales && cd ~/northwind-sales
cerebro trust --new-id .
cerebro secrets set fireworks
cerebro secrets set typesafe
cerebro init                          # shows what is set, and what is missing
export CEREBRO_TODAY=2026-11-30
cerebro serve --once --approve-suggested  # the first run: the curators propose, and --approve-suggested takes what is ticked
cerebro serve --once                  # the next pass reads the last 90 days and fills in every article
cerebro agents run reports/pipeline   # the report runs weekly: run it once the deals have their fields
cerebro eval evals/sales.yaml
```

On the first run each curator looks up what clearly matters in the sources and proposes it. You see one list, each account with its deals, people and calls under it. After you approve, the next pass reads every record of the last 90 days, the curators add the deals, calls and people the first run did not show, and the writers run again.

## What it shows

| Feature | Where |
|---|---|
| Each source's own `ingest:` and `default_window:`: every record of the last 90 days, broad and shallow | `sources/*.yaml` |
| A narrow, deep line: one account's own records, a year back | `agents/accounts/subagents/history.md` |
| `matching:` that puts what bears on a close date first | `agents/reports/pipeline.md` |
| Keys that carry the reach: `account`, `domain`, `email`, `opportunity`, `slack_channel`, `calendar_event_id` and `file` | `sources/*.yaml`, `agents/*/curator.md` |
| A CRM export read row by row, its columns turned into facts | `sources/crm.yaml` |
| A Slack channel an account reads once its curator gives it the channel's key | `agents/accounts/curator.md` |
| Two facts that disagree, shown as both sides: the CRM's close date and the CFO's word | `crm/opportunities.csv`, `local/calls/2026-11-23-quarry-hill-cfo.md` |
| A call article that preps a meeting ahead, and writes up one that happened | `agents/calls/article.md` |
| A weekly pipeline report built from the deals' fields | `agents/reports/pipeline.md` |
| A CRM row with nothing behind it, which the accounts curator leaves out | `crm/accounts.csv`, Ashgrove Paper Co. |
| The two daily budgets | `settings.yaml` |

### Wide and recent, narrow and deep

Each source reads every record of the last 90 days, whether an agent asks or not:

```yaml
# sources/local.yaml
kind: files
ingest: last_90_days           # every note of the last 90 days is read, whether an agent asks or not
default_window: last_90_days   # how far back an agent's line reaches here when it names no window
```

Kettleby Freight has been a customer since April, before those 90 days. One line in the account's history part reaches further back, for that account's own records alone:

```yaml
# agents/accounts/subagents/history.md
evidence:
  - facts: { about: this, window: last_365_days }
```

So the April pilot review, the June go-live and the first order in the CRM are read for Kettleby's article, and for nothing else. `cerebro status` shows both reaches:

```text
reads      local: everything since 2026-09-01, and what agent evidence reaches since 2025-11-30
```

### Keys carry the reach

A record reaches an article only through a key they share. Each curator admits with the keys its records carry:

| Collection | Its keys | What they read |
|---|---|---|
| `accounts` | `account`, `domain`, `slack_channel` | The notes, CRM rows and meetings that name the account, and its shared channel |
| `opportunities` | `opportunity` | The deal's CRM row |
| `people` | `email` | The person's CRM row, and every note that gives their address |
| `calls` | `file` or `calendar_event_id` | One call note, or one meeting |

The pipeline report has no keys. It reads the deals' fields, and the facts of every account with `about: accounts/*`.

## Query the facts over MCP

The articles answer the common questions. The facts answer the rest. An agent connected over MCP queries them with `query`, and you can make the same call from the command line with `cerebro tools`:

```sh
cerebro tools query --json '{"from": "facts", "source": "slack", "matching": "invoices stuck after the carrier changed its layout"}'
```

| Key | What it does | Example |
|---|---|---|
| `about` | Keeps the facts of an article, by its path, or of a key | `"about": "accounts/quarry-hill-foods"`, `"about": {"account": "Kettleby Freight"}` |
| `source` | Keeps the facts of one source, or of a list | `"source": "slack"` |
| `window` | Keeps a time range. With none, a query reads all time. | `"window": "last_90_days"` |
| `matching` | Ranks the facts by what they discuss, best match first. It drops nothing. | `"matching": "when they will sign"` |

For example, the account articles leave out a carrier invoice problem that was fixed within a day. The Slack query above finds it: Felix Brandt's report of about 300 Memphis invoices stuck, and Odile Varga's word that they would match again that night.

A window changes what a query reaches. Kettleby's first order is in its facts of the last year, and not in those of the last 90 days:

```sh
cerebro tools query --json '{"from": "facts", "about": {"account": "Kettleby Freight"}, "window": "last_365_days", "matching": "first order"}'
cerebro tools query --json '{"from": "facts", "about": "accounts/kettleby-freight", "window": "last_90_days", "matching": "first order"}'
```

## A real run

On real models, with `glm-5p3-flash` for extraction, `jev-1.13.0` for decisions and `glm-5p3` for compilation, the commands above ran from an empty folder in about 11 minutes. The first run read the 7 records of the last 14 days and proposed 23 articles under 4 accounts. It left out Ashgrove Paper Co., a CRM row with no call, deal or channel, and Kettleby's first order, as history. The next pass read the rest: 39 of the 40 records gave 169 current facts, and the wiki holds 31 articles: 4 accounts, 4 deals, 8 people, 14 calls and the pipeline report. Grounding marked 12 sentences in 8 articles as not fully backed.

The 9 questions in `evals/sales.yaml` score 1.00. The run spent $1.95: $0.03 on extraction, $1.92 on compilation and $0.001 on the questions.

Two parts it wrote, with their footnotes. Kettleby Freight's history comes from records older than 90 days, which only the history line reads:

```markdown
## History

A six-week pilot at the Memphis hub, reviewed on 2026-04-14, matched 91% of carrier invoices to their purchase orders with no one touching them, which Wren Adair said cleared her bar of 85% [^fact_01m8q11q3x0cv7rm0t] [^fact_01m8q11p2nj5gqg1y3]; she said then that Kettleby would buy 25 seats for the Memphis accounts payable team at $30,000 a year [^fact_01m8q11p2nbd8mv8xh]. Felix Brandt asked that the go-live wait until after Kettleby's May month-end close [^fact_01m8q11p2ndqbg57bb]. The first order, 25 seats at $30,000 USD, closed won on 2026-04-28 [^fact_01m8q11jmjzdgsf9vy] [^fact_01m8q11jmjf2tp0twa] [^fact_01m8q11jmj66wrh8jd], and the Memphis hub went live on 22 June with all 25 seats in use [^fact_01m8q11f3zznv6em1s] [^fact_01m8q11f7qx6wgwks6]. At the quarterly review on 2026-10-06, the Memphis hub was matching 94% of carrier invoices untouched [^fact_01m8q113tt0as244rb], and Wren Adair said she wanted to roll out to the Dallas and Reno hubs in 2027, which means 40 more seats [^fact_01m8q115f9cpxh93rp].

[^fact_01m8q11q3x0cv7rm0t]: local/calls/2026-04-14-kettleby-pilot-review.md "Over six weeks the pilot matched 91% of carrier invoices to their purchase orders with no one touching them."

[^fact_01m8q11p2nj5gqg1y3]: local/calls/2026-04-14-kettleby-pilot-review.md "Over six weeks the pilot matched 91% of carrier invoices to their purchase orders with no one touching them. Wren Adair said the result clears her bar of 85%, and that Kettleby will buy 25 seats for the Memphis accounts payable team, at $30,000 a year."

[^fact_01m8q11p2nbd8mv8xh]: local/calls/2026-04-14-kettleby-pilot-review.md "Wren Adair said the result clears her bar of 85%, and that Kettleby will buy 25 seats for the Memphis accounts payable team, at $30,000 a year."

[^fact_01m8q11p2ndqbg57bb]: local/calls/2026-04-14-kettleby-pilot-review.md "Felix Brandt asked that the go-live wait until after their May month-end close."

[^fact_01m8q11jmjzdgsf9vy]: 006KF00001 "30000"

[^fact_01m8q11jmjf2tp0twa]: 006KF00001 "Closed Won"

[^fact_01m8q11jmj66wrh8jd]: 006KF00001 "2026-04-28"

[^fact_01m8q11f3zznv6em1s]: local/calls/2026-06-23-kettleby-onboarding.md "Onboarding wrap-up. The Memphis hub went live on 22 June, with all 25 seats in use."

[^fact_01m8q11f7qx6wgwks6]: local/calls/2026-06-23-kettleby-onboarding.md "Onboarding wrap-up. The Memphis hub went live on 22 June, with all 25 seats in use."

[^fact_01m8q113tt0as244rb]: local/calls/2026-10-06-kettleby-quarterly-review.md "Quarterly review. The Memphis hub now matches 94% of carrier invoices with no one touching them."

[^fact_01m8q115f9cpxh93rp]: local/calls/2026-10-06-kettleby-quarterly-review.md "Wren Adair wants to roll out to the Dallas and Reno hubs next year, which means 40 more seats."
```

Quarry Hill Foods' overview gives both sides of the close date, the CRM's 15 December and the CFO's 1 February:

```markdown
## Overview

What changed: on the 23 November call, CFO Hollis Grant joined to approve the spend and said the price of $64,000 is fine, but also said spend on new software is frozen until Quarry Hill's fiscal year starts on 1 February, so the account will not sign before then [^fact_01m8q0p01ek7fx0v8y] [^fact_01m8q0nz15xg8z4vvx] [^fact_01m8q0p07k83xtebsf] [^fact_01m8q0p0bn2geps46n]. Where things stand: Mara Quill, the Controller, agreed to $64,000 for the first year, for 8 seats, and still wants the security review on 3 December so the contract is ready to sign on 1 February [^fact_01m8q11abg5nc54amd] [^fact_01m8q10cbtped4m0xh] [^fact_01m8q0p0yzt7z6epf0] [^fact_01m8q0p131dkppfx56]. The open deal that closes next is Quarry Hill Foods new business, in Negotiation, with a close date of 2026-12-15 [^opportunities/quarry-hill-foods-new-business]. The next dated step is the security review on 3 December 2026 at 13:00 Central with IT Security Lead Desmond Achebe, whose agenda is the SOC 2 report and the single sign-on setup [^fact_01m8q0n9y5gbp8e6rk] [^fact_01m8q0n9y63g1f7vma] [^fact_01m8q10bga5nhtgdv0] [^fact_01m8q10qp1d8z1phw0]. Blocker: Hollis Grant's spend freeze holds any signature until 1 February while the deal carries a 15 December close date, a date Mara Quill had asked to beat before the holiday freeze at their plants [^fact_01m8q0p0bn2geps46n] [^fact_01m8q10704663j1edw] [^fact_01m8q10ajk10j5mhvk].

[^fact_01m8q0p01ek7fx0v8y]: local/calls/2026-11-23-quarry-hill-cfo.md "Hollis Grant, the CFO, joined to approve the spend."

[^fact_01m8q0nz15xg8z4vvx]: local/calls/2026-11-23-quarry-hill-cfo.md "Hollis Grant said the price of $64,000 is fine."

[^fact_01m8q0p07k83xtebsf]: local/calls/2026-11-23-quarry-hill-cfo.md "Hollis Grant said spend on new software is frozen until their fiscal year starts on 1 February, so Quarry Hill will not sign before then."

[^fact_01m8q0p0bn2geps46n]: local/calls/2026-11-23-quarry-hill-cfo.md "Hollis Grant said spend on new software is frozen until their fiscal year starts on 1 February, so Quarry Hill will not sign before then."

[^fact_01m8q11abg5nc54amd]: local/calls/2026-09-15-quarry-hill-discovery.md "Discovery call. Mara Quill, the controller, runs an accounts payable team of six that keys about 3,000 supplier invoices a month by hand."

[^fact_01m8q10cbtped4m0xh]: local/calls/2026-11-10-quarry-hill-pricing.md "Pricing call. Mara Quill agreed to $64,000 for the first year, for 8 seats."

[^fact_01m8q0p0yzt7z6epf0]: local/calls/2026-11-23-quarry-hill-cfo.md "Mara Quill still wants the security review on 3 December, so the contract is ready to sign on 1 February."

[^fact_01m8q0p131dkppfx56]: local/calls/2026-11-23-quarry-hill-cfo.md "Mara Quill still wants the security review on 3 December, so the contract is ready to sign on 1 February."

[^opportunities/quarry-hill-foods-new-business]: opportunities/quarry-hill-foods-new-business

[^fact_01m8q0n9y5gbp8e6rk]: quarry-hill-security-review-2026-12-03 "2026-12-03T13:00:00-06:00"

[^fact_01m8q0n9y63g1f7vma]: quarry-hill-security-review-2026-12-03 "Walk through the SOC 2 report and the single sign-on setup"

[^fact_01m8q10bga5nhtgdv0]: local/calls/2026-11-10-quarry-hill-pricing.md "Desmond Achebe has our SOC 2 report, and the security review with him is set for 3 December."

[^fact_01m8q10qp1d8z1phw0]: 003QH00002 "IT Security Lead"

[^fact_01m8q10704663j1edw]: 006QH00001 "2026-12-15"

[^fact_01m8q10ajk10j5mhvk]: local/calls/2026-11-10-quarry-hill-pricing.md "Mara Quill said she wants to sign by 15 December, before the holiday freeze at their plants."
```

