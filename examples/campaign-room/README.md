# Campaign room: a marketing team's wiki

A wiki for the marketing team at Larkmoor, a made-up company that sells shift scheduling software to warehouses. From the campaign briefs, a weekly analytics export, notes on competitors and the #marketing Slack channel, Cerebro writes one article for each campaign, persona, piece of content and competitor, a report on this quarter's campaigns, and a pricing watch. The people, companies, numbers and products are all made up.

## What's in the folder

```text
campaign-room/
├── settings.yaml, workspace.md, profile.md, AGENTS.md
├── sources/
│   ├── briefs.yaml            # briefs/*.md, with Campaign:, Persona: and Content: lines
│   ├── analytics.yaml         # analytics/*.csv, one record per row, keyed by its campaign
│   ├── competitor-notes.yaml  # competitors/*.md, with a Competitor: line
│   └── slack.yaml             # slack/marketing.jsonl, one record per message
├── briefs/                    # 3 campaign briefs, a check-in and a wrap-up, September to November 2026
├── analytics/                 # 10 weekly exports, 14 rows
├── competitors/               # 7 notes on 3 competitors, June to November 2026
├── slack/marketing.jsonl      # 8 messages, October and November 2026
├── later/                     # a note that stops a campaign, for after the first run
├── agents/
│   ├── campaigns/             # curator.md and article.md
│   ├── personas/              # curator.md and article.md
│   ├── content/               # curator.md and article.md
│   ├── competitors/           # curator.md and article.md
│   └── reports/               # active-campaigns.md and pricing-watch.md, one article each
└── evals/team.yaml            # 9 questions the team would ask
```

## Run it

The data ends on November 26, 2026. Set `CEREBRO_TODAY` to the day after, so every window counts from there. From the Cerebro repository, install Cerebro, trust a copy of the example, add your two model keys, and run the first pass:

```sh
uv tool install cerebro-wiki
cp -r examples/campaign-room ~/campaign-room && cd ~/campaign-room
cerebro trust --new-id .
cerebro secrets set fireworks
cerebro secrets set typesafe
export CEREBRO_TODAY=2026-11-27
cerebro serve --once --approve-suggested
```

The first run lists the sources and shows what each curator proposes from what it looks up there. `--approve-suggested` takes what the list ticks, and Cerebro writes those articles from what their keys reach in the last 14 days. Decide anything left with `cerebro review`. The next pass reads everything the sources and the agents declare, and writes each article again. Then ask the wiki the suite's questions:

```sh
cerebro review
cerebro serve --once
cerebro eval evals/team.yaml --no-model   # words alone, free
cerebro eval evals/team.yaml              # the model judges too
```

## Watch a campaign end

On November 27 the team stops Overtime Without Surprises early. Its note waits in `later/`. Once you have run the suite, add it, and run a pass:

```sh
cp later/2026-11-27-overtime-without-surprises-stopped.md briefs/
cerebro serve --once
```

The brief's facts that the stop changes no longer hold, such as its channels and the post's link to the free overtime report. Factoid marks each one superseded, so no writer reads it as current. The campaign's article, its persona, its post and the quarter's report write again, and say it stopped on November 27. A fact ends only when a record read after it says so, so add the note once the first two passes are done.

## How it reads

Each source reads wide and recent on its own, as its `ingest:` and `default_window:` say. A line of an agent file with no `window:` reads each source's default window:

| Source | Records | `ingest:` | `default_window:` |
|---|---|---|---|
| `briefs` | each file | `last_90_days` | `last_90_days` |
| `analytics` | each CSV row | `last_90_days` | `last_90_days` |
| `competitor-notes` | each file | `last_90_days` | `last_90_days` |
| `slack` | each message | `last_30_days` | `last_30_days` |

Three lines reach past that:

| Line | What it reads |
|---|---|
| `- facts: { about: this, source: competitor-notes, window: before_last_90_days }` in `agents/competitors/article.md` | A competitor's notes from before the last 90 days, for that competitor alone. Corvane's notes of June and August are read only through it. |
| `- facts: { about: campaigns/*, window: this_quarter }` in `agents/reports/active-campaigns.md` | Every campaign's briefs and rows of this quarter, so Night Shift Launch's September weeks stay out. |
| `- facts: { source: slack, window: this_quarter }` in the same file | The #marketing messages since October 1, past Slack's own 30 days. |

`cerebro status` shows what each source reads:

```text
reads      analytics: everything since 2026-08-29
reads      briefs: everything since 2026-08-29
reads      competitor-notes: everything since 2026-08-29, and what agent evidence reaches
reads      slack: everything since 2026-10-28, and what agent evidence reaches since 2026-10-01
```

A row of the analytics export is a record keyed by its campaign. Each field the source maps gives one fact, named by the row's `name:` field:

```yaml
    identity: { campaign: "{row.campaign}" }
    fields:
      name: "{row.campaign}, week of {row.week_start}"   # names the row in its facts
      trial_signups: "{row.trial_signups}"
```

So the row for Peak Season Readiness in the week of November 16 gives "The trial signups of Peak Season Readiness, week of 2026-11-16 is 60." A campaign's article reads it through its `campaign` key, as it reads the briefs.

The pricing watch ranks by meaning. Its one line reads the notes and #marketing, best match first, and drops nothing:

```yaml
  - facts: { source: [competitor-notes, slack], matching: "competitors' prices, discounts, free plans and trials" }
```

## Query the campaign results over MCP

An agent connected over MCP asks the facts directly with `query`. `cerebro tools` makes the same call as you and prints the reply as JSON. Here is one campaign's numbers this quarter, from the analytics export alone:

```sh
cerebro tools query --json '{"from": "facts", "about": "campaigns/night-shift-launch", "source": "analytics", "window": "this_quarter"}'
```

```text
{
  "source": "facts",
  "count": 12,
  "best_first": false,
  "items": [
    {
      "id": "fact_01m8q2hy3qgj3378m8",
      "text": "The site visits of Night Shift Launch, week of 2026-10-26 is 4300.",
      "kind": "field_value",
      "at": "2026-10-26T00:00:00Z",
      "source": "analytics",
      "record": "night-shift-launch/2026-10-26",
      "quote": "4300",
      "status": "current"
    },
    ...
```

That is 12 facts: three for each week of October. The September weeks fall outside the quarter. The same works by key, with no article, and with any window:

```sh
cerebro tools query --json '{"from": "facts", "about": {"campaign": "Peak Season Readiness"}, "window": "last_30_days"}'
```

`matching` finds what is said about one topic, best match first:

```sh
cerebro tools query --json '{"from": "facts", "source": ["competitor-notes", "slack"], "matching": "free plan"}'
```

```text
{
  "source": "facts",
  "count": 49,
  "best_first": true,
  "items": [
    {
      "id": "fact_01m8q2jj10am9rs3qk",
      "text": "Brindlecast has a free plan for up to 25 workers.",
      "at": "2026-09-30T00:00:00Z",
      "source": "competitor-notes",
      "record": "competitors/2026-09-30-brindlecast-first-look.md",
      "quote": "It has a free plan for up to 25 workers, and charges $4 per worker per month above that.",
      "status": "current"
    },
    {
      "id": "fact_01m8q2jz1sywmxqmtx",
      "text": "Joss Whitlow reports that the old free accounts move to Corvane Starter on August 1.",
      "at": "2026-06-10T00:00:00Z",
      "source": "competitor-notes",
      "record": "competitors/2026-06-10-corvane-free-plan.md",
      ...
```

A query with no `window` reads all time, whatever a source's default window, so it finds Corvane's June note too.

## What it shows

| Feature | Where |
|---|---|
| Header lines that key each brief to its campaign, personas and content | `briefs/*.md` |
| A CSV read row by row, each row keyed by its campaign and its columns turned into facts | `sources/analytics.yaml` |
| Each source's own `ingest:` and `default_window:` | `sources/*.yaml` |
| A curator that admits with the keys its records carry, found with `header_values` | `agents/*/curator.md` |
| One line that reads one competitor's older notes, narrow and deep | `agents/competitors/article.md` |
| A quarter window, `this_quarter`, for the report on this quarter's campaigns | `agents/reports/active-campaigns.md` |
| `matching` to find what competitors charge across notes and Slack | `agents/reports/pricing-watch.md` |
| A campaign's facts that stop holding once a later note stops it | `later/2026-11-27-overtime-without-surprises-stopped.md` |
| The two daily budgets | `settings.yaml` |
| An eval suite with a question only the deep line answers, `corvane-free-plan` | `evals/team.yaml` |

## One article it wrote

`competitors/corvane`, whole, from a real run. Its History part comes from Corvane's notes of June and August, older than the 90 days the source reads by default: only the narrow and deep line reads them.

```markdown
---
id: competitors/corvane
title: Corvane
identity:
  competitor:
    - Corvane
compiled_at: '2026-11-30T20:33:52Z'
---

## Now

Two deals we lost to Corvane in July were both at third-party logistics warehouses with more than 200 staff, per Joss Whitlow's July deal reviews [^fact_01m8q2jw4qcz38k8rz]. Small sites that chose Corvane for its free plan are worth a call as of June 10, 2026, after Corvane ended that free plan on June 8, 2026 [^fact_01m8q2k0zwn5rb39ec].

Corvane's Starter plan went from $4 to $5 per worker per month, and Pro stays at $8 [^fact_01m8q2jz1s4xbaxz03] [^fact_01m8q2jz1s209f197m]. Corvane ended its free plan on June 8, 2026 [^fact_01m8q2jz1sazjj7wjp], and new customers now start on a 14-day trial [^fact_01m8q2k10w7r55afnq].

The latest move is Overnight, a night shift add-on with rest-gap rules, announced on November 10 [^fact_01m8q2ajgejbhmt2gd]. It is in beta for customers in the United States only, and Corvane has not said what it will cost [^fact_01m8q2ajgen2xxvd47] [^fact_01m8q2ajgevh6zgn95]. Joss Whitlow said on November 25, 2026 that Corvane is telling prospects that Overnight will be free for the first year once it leaves beta [^fact_01m8q29z8nzcz24abt]. Two prospects in Peak Season Readiness asked whether Larkmoor is the same as Corvane Overnight [^fact_01m8q2ajgeg1e0cd4e].

## Where we win and lose

We lost two deals to Corvane in July, both at third-party logistics warehouses with more than 200 staff, per Joss Whitlow's July deal reviews [^fact_01m8q2jw4qcz38k8rz].

We won one deal against Corvane, at a cold storage site, on shift swaps, per the same July deal reviews [^fact_01m8q2jw4qgadyp4ja]. Corvane needs a manager to approve every shift swap [^fact_01m8q2jy3ykceevnf5], while Larkmoor lets workers swap shifts within rules the cold storage site sets [^fact_01m8q2jy8r3x870eah]. Larkmoor sends hours to payroll as a CSV file [^fact_01m8q2jxxmayqsdv1d].

## History

Corvane ended its free plan on June 8, 2026 [^fact_01m8q2jz1sazjj7wjp]. With that change, new customers now start on a 14-day trial, and the old free accounts move to Starter on August 1 [^fact_01m8q2k10w7r55afnq] [^fact_01m8q2jz1sywmxqmtx]. Around the same time Corvane Starter went from $4 to $5 per worker per month, while Pro stays at $8 [^fact_01m8q2jz1s4xbaxz03] [^fact_01m8q2jz1s209f197m]. Since the free plan ended, Corvane's paid entry point is Starter, now $5, replacing the free plan that the old free accounts left behind [^fact_01m8q2jz1sazjj7wjp] [^fact_01m8q2jz1s4xbaxz03] [^fact_01m8q2jz1sywmxqmtx].

[^fact_01m8q2jw4qcz38k8rz]: competitors/2026-08-12-corvane-win-loss.md "Joss Whitlow, from the July deal reviews. We lost two deals to Corvane in July, both at third-party logistics warehouses with more than 200 staff."

[^fact_01m8q2k0zwn5rb39ec]: competitors/2026-06-10-corvane-free-plan.md "Small sites that chose Corvane for its free plan are worth a call now."

[^fact_01m8q2jz1s4xbaxz03]: competitors/2026-06-10-corvane-free-plan.md "Corvane Starter went from $4 to $5 per worker per month."

[^fact_01m8q2jz1s209f197m]: competitors/2026-06-10-corvane-free-plan.md "Corvane Pro stays at $8."

[^fact_01m8q2jz1sazjj7wjp]: competitors/2026-06-10-corvane-free-plan.md "Corvane ended its free plan on June 8, 2026."

[^fact_01m8q2k10w7r55afnq]: competitors/2026-06-10-corvane-free-plan.md "New customers now start on a 14-day trial, and the old free accounts move to Starter on August 1."

[^fact_01m8q2ajgejbhmt2gd]: competitors/2026-11-16-corvane-overnight.md "Corvane announced Overnight on November 10, a night shift add-on with rest-gap rules."

[^fact_01m8q2ajgen2xxvd47]: competitors/2026-11-16-corvane-overnight.md "Corvane announced Overnight on November 10, a night shift add-on with rest-gap rules. It is in beta for customers in the United States only, and Corvane has not said what it will cost."

[^fact_01m8q2ajgevh6zgn95]: competitors/2026-11-16-corvane-overnight.md "Corvane announced Overnight on November 10, a night shift add-on with rest-gap rules. It is in beta for customers in the United States only, and Corvane has not said what it will cost."

[^fact_01m8q29z8nzcz24abt]: 1007 "id: 1007 posted: 2026-11-25T16:00:00Z text: Corvane is telling prospects that Overnight will be free for the first year once it leaves beta. I heard it on two calls today. user: Joss Whitlow"

[^fact_01m8q2ajgeg1e0cd4e]: competitors/2026-11-16-corvane-overnight.md "Two prospects in Peak Season Readiness asked whether Larkmoor is the same as Corvane Overnight."

[^fact_01m8q2jw4qgadyp4ja]: competitors/2026-08-12-corvane-win-loss.md "Joss Whitlow, from the July deal reviews. … We won one deal against Corvane, at a cold storage site, on shift swaps: Corvane needs a manager to approve every swap, and Larkmoor lets workers swap within rules the site sets."

[^fact_01m8q2jy3ykceevnf5]: competitors/2026-08-12-corvane-win-loss.md "Joss Whitlow, from the July deal reviews. … We won one deal against Corvane, at a cold storage site, on shift swaps: Corvane needs a manager to approve every swap, and Larkmoor lets workers swap within rules the site sets."

[^fact_01m8q2jy8r3x870eah]: competitors/2026-08-12-corvane-win-loss.md "Joss Whitlow, from the July deal reviews. … We won one deal against Corvane, at a cold storage site, on shift swaps: Corvane needs a manager to approve every swap, and Larkmoor lets workers swap within rules the site sets."

[^fact_01m8q2jxxmayqsdv1d]: competitors/2026-08-12-corvane-win-loss.md "Joss Whitlow, from the July deal reviews. … Larkmoor sends hours to payroll as a CSV file."

[^fact_01m8q2jz1sywmxqmtx]: competitors/2026-06-10-corvane-free-plan.md "New customers now start on a 14-day trial, and the old free accounts move to Starter on August 1."
```

## The run's numbers

One real run on the default models (`glm-5p3` writing, `glm-5p3-flash` extracting, `jev-1.13.0` deciding), from an empty folder, as Run it says:

| | |
|---|---|
| Records | 34: 5 briefs, 14 analytics rows, 7 notes on competitors, and 8 Slack messages |
| Facts | 153 current and 2 the facts layer marked contradicted, from 34 records |
| Articles | 15: 3 campaigns, 3 personas, 4 pieces of content, 3 competitors, and 2 reports |
| First run | 13 articles proposed and approved with `--approve-suggested`. Of the 15, 11 were written from the preview, and 4 had nothing to write until the next pass read the rest. |
| Cost | $0.69 for the first run and the next pass, curators included. The stop note's pass cost $0.19 more. |
| Eval, `--no-model` | 9 cases, score 1.00 |
| Eval, judged by `jev-1.13.0` | 9 cases, score 1.00, $0.0004 |
