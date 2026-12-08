# Product feedback: Kettlebird

A feedback wiki for a product team, read before its monthly roadmap review. Kettlebird is an inspection app: inspectors fill in forms with photos on their phones, and managers sign off and export the reports. From snippets of customer calls, the support desk's ticket export, the #feedback Slack channel, and the team's PRDs and decision notes, Cerebro writes one article for each feature customers ask for, each theme of what they ask, each launch, and each decision. The product, the customers, and the people are all made up.

## What's in the folder

```text
product-feedback/
├── settings.yaml, workspace.md, profile.md, AGENTS.md
├── sources/
│   ├── calls.yaml       # calls/*.md, keyed by their Customer: and Feature: lines
│   ├── tickets.yaml     # support/tickets.csv, one record per row, keyed by its customer and feature
│   ├── feedback.yaml    # slack/feedback.jsonl, one record per message, with no key of its own
│   └── docs.yaml        # docs/**/*.md, keyed by Feature:, Launch:, Decision: and Replaces: lines
├── calls/               # 9 call snippets, June to November 2026
├── support/tickets.csv  # 10 tickets, one of them billing and one a login
├── slack/feedback.jsonl # 8 messages from #feedback, two of them team chatter
├── docs/                # 2 PRDs, 2 launch notes, 5 decision notes
├── agents/
│   ├── features/        # curator.md and article.md
│   ├── themes/          # one file per theme: who-approves-reports.md, work-without-signal.md
│   ├── launches/        # curator.md and article.md
│   └── decisions/       # curator.md and article.md
└── evals/roadmap.yaml   # 8 questions from a roadmap review
```

## Run it

From the Cerebro repository, install Cerebro, copy the example, trust the copy with a fresh id, and add your two model keys:

```sh
uv tool install cerebro-core
cp -r examples/product-feedback ~/product-feedback && cd ~/product-feedback
cerebro trust --new-id .
cerebro secrets set fireworks
cerebro secrets set typesafe
```

The records end on 25 November 2026, so set today to two days later. Every window then counts from that day, whenever you run it:

```sh
export CEREBRO_TODAY=2026-11-27
cerebro serve --once --approve-suggested  # the first run: the curators propose, and --approve-suggested takes what is ticked
cerebro serve --once         # the next pass: reads everything the sources and agents declare
cerebro eval evals/roadmap.yaml
```

The first run builds what you approved from the records dated 13 to 27 November that its keys reach. A proposal it leaves unticked waits for `cerebro review`. The next pass reads the rest and writes again what has new facts.

## What it reads

Each source reads its own records with no agent asking, and each agent line reaches as far as it says:

| Source | `ingest:` | `default_window:` | Keys its records carry |
|---|---|---|---|
| `calls` | `last_90_days` | `last_90_days` | `customer`, `feature` |
| `tickets` | `last_90_days` | `last_90_days` | `customer`, `feature` |
| `feedback` | `last_90_days` | `last_90_days` | none but `file` |
| `docs` | `all` | `all` | `feature`, `launch`, `decision`, `replaces` |

Calls, tickets and Slack are read wide and shallow: everything from the last 90 days. Docs are few and a decision holds until another replaces it, so every one is read. Each record also carries its `file` key.

A feature's writer then reaches narrow and deep, back past those 90 days for its own records alone:

```yaml
evidence:
  - facts: { about: this }                                          # what each source says of this feature, in its default window
  - facts: { about: this, source: [calls, tickets], window: all }   # this feature's own calls and tickets, as far back as they go
```

Offline mode is the feature with history that old. Osprey Ridge Schools first asked for it on a call on 9 June, and filed a ticket in July. Both records reach the Offline mode article through the second line alone. Older records that no line reaches stay unread: on the run below, 33 of the 36 records were read, and a login ticket from August and two Slack posts from July and August were not.

## The collections

| Collection | What decides its articles | Keys | What its writer reads |
|---|---|---|---|
| `features` | its curator, from `Feature:` lines and the tickets' feature column | `feature` | `about: this`, and its own calls and tickets with `window: all` |
| `themes` | one agent file per theme | none | every customer fact of the last 90 days, ranked by `matching:` |
| `launches` | its curator, from `Launch:` lines, linking the features each ships | `launch` | `about: this`, and what customers said of its features with `about: this.linked` |
| `decisions` | its curator, from `Decision:` lines | `decision` and `replaces` | `about: this` |

## What it shows

| Feature | Where |
|---|---|
| Each source's own `ingest:` and `default_window:` | `sources/*.yaml` |
| A writer line that reaches further back for its own article's records | `agents/features/article.md` |
| A theme writer that ranks every customer fact by meaning with `matching:`, and drops none | `agents/themes/*.md` |
| Two customers who want opposite things, shown as both sides | `themes/who-approves-reports`, from `calls/2026-11-16-*` and `calls/2026-11-17-*` |
| A later decision that replaces an earlier one, so the earlier one no longer holds | `docs/decisions/2026-11-19-dec-06.md`, whose `Replaces: DEC-03` line reaches DEC-03's article through its `replaces` key |
| A Slack message with no key that reaches a theme by what it says | Copperline's post of 6 November in `slack/feedback.jsonl` |
| A curator that links each launch to the features it ships, from its notes' header lines | `agents/launches/curator.md` |
| Fields a writer sets: `stage` on a feature, `date` on a launch, `date` and `state` on a decision | `agents/*/article.md` |
| The two daily budgets | `settings.yaml` |
| Noise a curator leaves out: a billing ticket and a login ticket | `support/tickets.csv` |

## Ask it before a roadmap review

Connect your agent over MCP as [MCP](../../docs/mcp.md) shows, then ask it what you would ask in the review. These are the calls it makes, and what it reads back on the run below.

Start with the themes, and read each one whole with `read`:

```text
query { "from": "themes" }

2 matches in themes, newest first by compiled_at; 1 to 2 shown
- themes/who-approves-reports: Who approves reports
- themes/work-without-signal: Work without signal
```

Filter articles by the fields their writers set:

```text
query { "from": "features", "stage": "planned" }

2 matches in features, newest first by compiled_at; 1 to 2 shown
- features/offline-mode: Offline mode (stage: planned)
- features/report-sign-off: Report sign-off (stage: planned)

query { "from": "decisions", "state": "replaced" }

1 match in decisions, newest first by date; 1 to 1 shown
- decisions/dec-03: DEC-03 No offline mode in 2026 (date: 2026-07-14; state: replaced)
```

Go under the articles to the facts. `source` and `window` say which records, and `matching` puts what you ask about first and drops nothing:

```text
query { "from": "facts", "source": ["calls", "tickets"], "window": "last_30_days", "matching": "who approves a report", "limit": 3 }

41 matches in facts, best match first; 1 to 3 shown
- fact_01m8q1254szpbba6tg [2026-11-23T00:00:00Z, T-1074] Support ticket T-1074 is about the Report sign-off feature. ...
- fact_01m8q12tkq6anec5k1 [2026-11-17T00:00:00Z, calls/2026-11-17-tamarack-health.md] Ruth Calloway said one person should never inspect and approve the same report. ... [contradicted]
- fact_01m8q12ee820vfyxee [2026-11-20T00:00:00Z, T-1072] Support ticket T-1072 was about the Report sign-off feature. ...
```

A fact marked `[contradicted]` is one another fact disagrees with. It still stands, and a writer gives both sides.

`about` takes an article's path or a key. With no `window`, a query reads all time, so the June call comes back too:

```text
query { "from": "facts", "about": "features/offline-mode", "source": "calls", "matching": "lost an inspection", "limit": 2 }

18 matches in facts, best match first; 1 to 2 shown
- fact_01m8q12q50xfrxmbn3 [2026-11-18T00:00:00Z, calls/2026-11-18-juniper-freight.md] Sam Ortega, fleet safety lead at Juniper Freight, said that a driver at Depot 4 lost a whole pre-trip inspection the week of November 9, 2026 when the signal dropped, and the truck left with no inspection on record. ...
- fact_01m8q1bkv199xezw6q [2026-06-09T00:00:00Z, calls/2026-06-09-osprey-ridge-schools.md] Dana Whitlock asked whether Kettlebird could work with no connection and send the inspection once the phone is back online. ...
```

To see everything one customer said lately, pass their key:

```text
query { "from": "facts", "about": { "customer": "Juniper Freight" }, "window": "last_30_days" }
```

The quotes behind each fact are cut here with `...`. `cerebro tools query --json '<arguments>'` makes the same call from the command line and prints the reply as JSON.

## One article it wrote

`themes/who-approves-reports`, from a real run, with its 14 footnotes left out. Its file says only what the theme is about, as `matching: "who must approve or sign off a report before it counts"`. Its writer read every customer fact of the last 90 days, those closest to that first. Brindlewick and Tamarack ask for opposite things, and the article gives both sides. Copperline's request reached it from a Slack post that carries no key.

```markdown
---
id: themes/who-approves-reports
title: Who approves reports
compiled_at: '2026-11-30T20:14:17Z'
---

<!-- This is a read-only copy, rewritten after each run. Edits are handled via tell commands. Learn more at docs/tell.md. -->

## What customers ask

Customers ask who must approve a report before it counts. Tamarack Health asks that each equipment report be signed off by two different people [^fact_01m8q123ph4sqgfntk], because last quarter the state surveyor found two reports that the inspector had signed off himself [^fact_01m8q12tkqw03zafc3]. Brindlewick Property Group asks for a setting so their inspectors' reports go to the tenant without a manager's sign-off [^fact_01m8q12ee820vfyxee], and their director of operations says "Our inspectors are licensed" [^fact_01m8q12w6q94tc2d3a]. Copperline asked if a site lead could approve reports instead of only the account admin [^fact_01m8q1aczsb1a67va0].

## Who asks

- Tamarack Health, in ticket T-1074 created 2026-11-23, asks that each equipment report be signed off by two different people [^fact_01m8q123ph4sqgfntk] [^fact_01m8q1254szpbba6tg]. As of that ticket, one manager can approve an equipment report alone [^fact_01m8q124xcrs733j2q]. Ruth Calloway, compliance manager at Tamarack Health, asked on a call on 2026-11-17 that every equipment report need a second sign-off by a different person, saying "One person should never inspect and approve the same report" [^fact_01m8q12tkq3f9b84xd] [^fact_01m8q12tkq6anec5k1]. Her reason: last quarter the state surveyor found two reports that the inspector had signed off himself, as the clinic's manager [^fact_01m8q12tkqw03zafc3].
- Brindlewick Property Group, in ticket T-1072 created 2026-11-20, asks for a setting so their inspectors' reports go to the tenant without a manager's sign-off [^fact_01m8q12ee820vfyxee]. Marcus Feld, director of operations at Brindlewick Property Group, asked on a call on 2026-11-16 for a way to turn off report sign-off for his inspectors [^fact_01m8q12w6qtrpf6h1x] [^fact_01m8q12w6qmf5k89zv]. His reason: "Our inspectors are licensed" [^fact_01m8q12w6q94tc2d3a].
- Copperline, in the team's feedback channel on 2026-11-06, asked if a site lead could approve reports instead of only the account admin [^fact_01m8q1aczsb1a67va0]. Dev Anand noted in the same channel that Copperline's one admin signs off reports for all 40 Copperline sites [^fact_01m8q1aebsaa0kaffb].

## Where they disagree

Ruth Calloway at Tamarack Health and Marcus Feld at Brindlewick Property Group ask for opposite things, and the facts contradict each other on which way a report should go. Ruth said one person should never inspect and approve the same report, after a state surveyor found reports the inspector had signed off himself [^fact_01m8q12tkq6anec5k1] [^fact_01m8q12tkqw03zafc3]. Marcus said Brindlewick Property Group's inspectors are licensed and asked to let them publish their own reports [^fact_01m8q12w6qx1ww49f4] [^fact_01m8q12w6q94tc2d3a]. Dev Anand noted that Brindlewick and Tamarack are both big accounts [^fact_01m8q11ncrtbn5r80w].
```

## A real run

On the default models (`glm-5p3-flash` for extraction, `jev-1.13.0` for decisions, `glm-5p3` for compilation), from a fresh copy:

- The first run read 14 records. The curators proposed 13 articles, and `--approve-suggested` took 10. It built 8 from the preview. Scheduled inspections, DEC-04 and DEC-05, which no record of the preview names, waited for `cerebro review`. Which proposals come ticked can differ from run to run.
- The next pass read 19 more records, linked each launch to its features, and wrote 10 articles.
- The workspace ended with 12 articles, and 144 current facts and 2 contradicted ones from 33 records.
- The two passes cost $0.98: $0.05 for extraction and $0.93 for compilation.
- `cerebro eval evals/roadmap.yaml` scored 1.00 over its 8 questions, for $0.0004.
