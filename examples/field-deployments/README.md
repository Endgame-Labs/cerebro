# Field deployments

A wiki for a forward-deployed engineering team. The team at Wrenfield, a data platform, is rolling it out at three customers: Harrowgate Freight, Bramblecroft Health and Larkmoor Mutual. From each customer's Slack Connect channel export, the issue tracker's export, call and standup notes, and the team's runbooks, Cerebro writes one article for each rollout, each customer system a rollout connects to, each blocker, and each runbook. An engineer reads the rollout's article before a customer sync, and their agent asks the facts over MCP for the rest. The companies, people and systems are all made up.

## What's in the folder

```text
field-deployments/
├── settings.yaml, workspace.md, profile.md, AGENTS.md
├── sources/
│   ├── slack.yaml           # slack/*.jsonl, one record per message, keyed by its channel
│   ├── issues.yaml          # issues/*.csv, one record per row, keyed by issue, customer and system
│   ├── local.yaml           # local/*.md, notes keyed by their Customer:, Integration: and Issue: lines
│   └── runbooks.yaml        # runbooks/*.md, one record per runbook, keyed by its file
├── slack/                   # 3 channel exports, 20 messages from June to November 2026
├── issues/2026-11-27.csv    # the issue export, 8 issues
├── local/                   # 9 call and standup notes, one of them off topic
├── runbooks/                # 3 runbooks
├── later/2026-11-30.csv     # the next issue export, which no source reads until you copy it in
├── agents/
│   ├── deployments/         # curator.md and article.md
│   ├── integrations/        # curator.md and article.md
│   ├── blockers/            # curator.md and article.md
│   └── runbooks/            # curator.md and article.md
└── evals/sync-prep.yaml     # 8 questions an engineer asks before a sync
```

## Run it

From the Cerebro repository, copy the example into a folder of its own and run it there:

```sh
uv tool install cerebro-wiki
mkdir -p ~/wikis
cp -R examples/field-deployments ~/wikis/field-deployments
cd ~/wikis/field-deployments
cerebro trust --new-id
cerebro secrets set fireworks
cerebro secrets set typesafe
export CEREBRO_TODAY=2026-11-30
cerebro init
cerebro serve --once --approve-suggested
cerebro review
cerebro serve --once
cerebro eval evals/sync-prep.yaml --no-model   # words alone, free
cerebro eval evals/sync-prep.yaml              # the model judges too
```

- `CEREBRO_TODAY` sets today to the day the data ends. Every window counts from it, so the first run's 14 days hold the newest records.
- `cerebro init` in the folder checks what is set: you, the models and their keys. At a terminal it also offers the first run.
- `cerebro serve --once --approve-suggested` is the first run. Each curator proposes from what it looks up in the sources, `--approve-suggested` takes what the list ticks, and Cerebro writes those articles from what their keys reach in the last 14 days.
- `cerebro review` opens what the list left unticked, if anything. In earlier runs that was FD-219, a blocker that had already ended, and sometimes a runbook or an integration. Approve them.
- The next `cerebro serve --once` reads everything the sources and agent files declare, and each writer runs again.

## What it shows

| Feature | Where |
|---|---|
| Each source's own `ingest:` and `default_window:`, wide and shallow | `sources/*.yaml` |
| A writer line that reads its own channel back six months, narrow and deep | `agents/deployments/article.md` |
| A channel's own key, `slack_channel`, so an article follows one channel | `sources/slack.yaml`, `agents/deployments/curator.md` |
| A file's own key, `file`, so each runbook's article reads its own file | `agents/runbooks/curator.md` |
| `matching:` ranking a curator's facts by meaning, blockers first | `agents/blockers/curator.md` |
| One system two customers use, linked to both rollouts | `agents/integrations/curator.md` |
| Fields an agent sets, `go_live`, `state` and `owner`, for a query to filter on | `agents/deployments/article.md`, `agents/blockers/article.md` |
| A blocker that ends when its issue closes | `issues/2026-11-27.csv`, `later/2026-11-30.csv` |
| A daily budget for fact extraction and one for article compilation | `settings.yaml` |
| Noise a curator leaves out: a feature request, a problem with a workaround, a team offsite | `issues/2026-11-27.csv`, `local/2026-11-20-offsite.md` |

## Wide and shallow, narrow and deep

Each source says what it reads with no agent asking, `ingest:`, and how far back an agent's line reaches when it names no window, `default_window:`. The channel exports and the issue export read their last 90 days. The notes and the runbooks read everything.

```yaml
# sources/slack.yaml
ingest: last_90_days
default_window: last_90_days
```

Each rollout's writer reads what every source says of it, in each source's default window. Its second line reaches further back, on its own channel alone:

```yaml
# agents/deployments/article.md
evidence:
  - facts: { about: this }                                         # what each source says of this rollout, in its default window
  - facts: { about: this, source: slack, window: last_180_days }   # its own customer channel, back six months
  - query: { from: blockers, linked: this }                        # the blockers on this rollout
```

The second line reaches only the messages that carry the rollout's `slack_channel` key. So the five Harrowgate messages from June to August are read, and no other record older than 90 days. `cerebro status` shows it:

```text
reads      slack: everything since 2026-09-01, and what agent evidence reaches since 2026-06-03
```

That is how the Harrowgate article knows what the customer agreed at kickoff in June: success means dispatch planners see the previous day's shipments by 7:00 a.m. Central. Take the second line out, and those five messages are never read.

## Rank by meaning

The blockers curator reads every fact of the last 30 days, and `matching:` puts those that read most like a blocker first. It drops nothing.

```yaml
# agents/blockers/curator.md
evidence:
  - facts: { source: [issues, local, slack], window: last_30_days, matching: "a problem that stops a go-live, a sign-off or a pilot, and who owns it" }
```

Of the issues it reads, it admits four blockers. It leaves out a feature request and a problem the customer says does not block, and counts them, by reason, when it ends with `left_out`.

## Ask the facts before a sync

An agent connected over [MCP](../../docs/mcp.md) can ask the facts what an article leaves out. `about` names an article or a key, `source` the sources, `window` how far back, and `matching` ranks by meaning. These replies are from our run, with each fact's quote left out:

```text
query { "from": "facts", "about": "deployments/harrowgate-freight", "matching": "what blocks go-live", "window": "last_14_days", "limit": 3 }

31 matches in facts, best match first; 1 to 3 shown
- fact_01m8q1nnw3k7m1ey45 [2026-11-24T21:00:00Z, ext-harrowgate/2026-11-24T21:00:00Z] Dana Whitlock said in the ext-harrowgate channel that Hollis confirmed the 8 December go-live, as long as the backfill finishes by 4 December.
- fact_01m8q1nrczh1xgv2y6 [2026-11-24T00:00:00Z, FD-204] The go-live on 8 December 2026 needs the 18-month backfill for FD-204.
- fact_01m8q1q1p2s4x16qcg [2026-11-18T00:00:00Z, local/2026-11-18-harrowgate-weekly.md] Noor Haddad will add an alert for when a nightly export lands more than an hour late before the Harrowgate go-live on 8 December 2026.
```

```text
query { "from": "facts", "about": { "slack_channel": "ext-larkmoor" }, "window": "last_14_days", "limit": 3 }

5 matches in facts; 1 to 3 shown
- fact_01m8q1n3vsfjhx0z6e [2026-11-26T16:15:00Z, ext-larkmoor/2026-11-26T16:15:00Z] In the ext-larkmoor channel, Sofia Lindgren said that on FD-233, the Larkmoor Mutual Claimsbook admin confirms that policy number plus loss date stays the same when a claim is reopened.
- fact_01m8q1n3vsjef9jjwt [2026-11-26T16:15:00Z, ext-larkmoor/2026-11-26T16:15:00Z] In the ext-larkmoor channel, Sofia Lindgren asked whether claims can be keyed on policy number plus loss date staying the same when a claim is reopened.
- fact_01m8q1p51jpvmj2dhd [2026-11-23T15:50:00Z, ext-larkmoor/2026-11-23T15:50:00Z] Owen Pratt said that in the ext-larkmoor channel of Larkmoor Mutual, adjusters land as viewers because the role mapping ignores nested Lochgate groups.
```

```text
query { "from": "facts", "about": "deployments/bramblecroft-health", "source": "local", "matching": "compliance sign-off", "limit": 3 }

9 matches in facts, best match first; 1 to 3 shown
- fact_01m8q1ntg0wf2nk3tt [2026-11-24T00:00:00Z, local/2026-11-24-bramblecroft-standup.md] Jun Okada sends the 500-note sample to compliance by 2 December in the Bramblecroft Health record about FD-226.
- fact_01m8q1xjmxtnk4rb3g [2026-11-10T00:00:00Z, local/2026-11-10-bramblecroft-standup.md] Compliance found patient names in free-text visit notes in Bramblecroft Health's issue FD-226.
- fact_01m8q1pxx9nhnknw9y [2026-11-19T00:00:00Z, local/2026-11-19-bramblecroft-compliance-review.md] Grace Odum and Nadia Brook of Bramblecroft Health attended the 2026-11-19 Bramblecroft compliance review.
```

The blockers' writer sets `state` and `owner`, so a query lists the open ones:

```text
query { "from": "blockers", "state": "open" }

3 matches in blockers, newest first by compiled_at; 1 to 3 shown
- blockers/fd-204-large-tms-export-files-time-out-on-sftp: FD-204 Large TMS export files time out on SFTP (linked: ["deployments/harrowgate-freight"]; owner: Callum Voss; state: open)
- blockers/fd-226-patient-names-in-free-text-visit-notes-are-not-masked: FD-226 Patient names in free-text visit notes are not masked (linked: ["deployments/bramblecroft-health"]; owner: Jun Okada; state: open)
- blockers/fd-233-claims-duplicate-when-a-claim-is-reopened: FD-233 Claims duplicate when a claim is reopened (linked: ["deployments/larkmoor-mutual"]; owner: Ruth Adeyemi; state: open)
```

## Watch a blocker end

On 30 November, Ruth Adeyemi closes FD-233. Copy in that day's issue export and run a pass:

```sh
cp later/2026-11-30.csv issues/
cerebro serve --once
```

The newer export's FD-233 row takes the place of the older one, and its `state` moves from Open to Done. So the fact "The state of FD-233 is Open." no longer holds. Read it by its id, and its status says so:

```text
read { "ids": ["fact_01m8q1nb66wj8jgw5t"] }

facts:
- fact_01m8q1nb66wj8jgw5t [2026-11-26T00:00:00Z, FD-233] The state of FD-233 is Open. "Open" [superseded]
```

The blocker's writer runs again on that pass. Its article now reads `state: ended` and leads with how it ended:

```markdown
## Ended

FD-233 has closed: its status is Done, resolved on 2026-11-30. It was fixed on 30 November by keying claims on policy number plus loss date, after the Larkmoor Mutual Claimsbook admin confirmed those stay the same when a claim is reopened.
```

`query { "from": "blockers", "state": "open" }` now lists two. FD-219 shows the other way a blocker ends: its issue closed before the wiki was built, so its article says from the start that it ended on 20 November, and how.

## One article it wrote

`deployments/harrowgate-freight`, from our last run, with its footnotes left out. The kickoff agreements come from the June messages that only the writer's second line reads.

```markdown
---
id: deployments/harrowgate-freight
title: Harrowgate Freight
identity:
  customer:
    - Harrowgate Freight
  slack_channel:
    - ext-harrowgate
go_live: '2026-12-08'
compiled_at: '2026-11-30T20:22:24Z'
---

## Rollout status

Dana Whitlock of Harrowgate Freight said Hollis confirmed the 8 December go-live, as long as the backfill finishes by 4 December. The date has moved: Noor Haddad of Wrenfield said on 18 August 2026 that go-live was set for 30 September, with Hollis's sign-off at a review on 29 September, and on 24 September he said the team was moving it from 30 September to 3 November so Callum could finish a chunked export for the large files.

## Kickoff agreements

Dana Whitlock stated that, per the team's kickoff agreement, success means dispatch planners see the previous day's shipments in Wrenfield by 7:00 a.m. Central every day, and that Hollis Grant of Harrowgate Freight signs off on go-live against the criterion that Harrowgate Freight's dispatch planners see the previous day's shipments in Wrenfield by 7:00 a.m. Central every day, and nothing else. Marco Bellini of Harrowgate Freight said one security requirement before any data moves is that Wrenfield reaches their network only over the private link, with no public IP allowlists, and that he owns that review; the private link was up and Marco's review passed on 14 July 2026.

## Blockers now

FD-204 is the open blocker: nightly shipment export files over about 2 GB time out on the SFTP hop in the Dockside TMS integration, and it is In Progress and owned by Callum Voss of Wrenfield. The 18-month backfill comes from Dockside TMS as 6 GB files, and the 8 December go-live needs it. The chunked export, which splits each 6 GB backfill file into 1 GB chunks, passed review. Callum runs the backfill from 1 to 4 December. Dana asked for an alert when a nightly export lands more than an hour late, and Noor Haddad will add it before go-live.

FD-219, the SSO redirect loop after Lochgate rotated Harrowgate's signing certificate on 10 November, closed on 20 November and logins work.

## Next dates

Callum Voss runs the backfill from 1 December. Hollis Grant wants a dry run with the dispatch team on 7 December, the day before go-live. At the 24 November standup, the speaker asked Noor Haddad to post blocker status in the customer channel before Thursday, 26 November 2026.

## Last two weeks

Callum Voss shipped connector 2.14 to production on 20 November. FD-219 is fixed in connector 2.14, which trusts both the old and the new Lochgate certificate during a rotation, and Dana confirmed dispatchers can log in again. On 24 November, Dana Whitlock reported Hollis's confirmation of the 8 December go-live, conditional on the backfill finishing by 4 December; FD-204 remains In Progress.
```

## The run's numbers

One real run on the default models (`glm-5p3` writing, `glm-5p3-flash` extracting, `jev-1.13.0` deciding), as Run it shows:

| | |
|---|---|
| Records | 40: 20 channel messages, 8 issue rows, 9 notes and 3 runbooks |
| Facts | 168 current and 2 contradicted, from 40 records. The 2 are the old and the new go-live dates for Harrowgate, and its article says how the date moved. |
| Articles | 14: 3 rollouts, 4 integrations, 4 blockers and 3 runbooks |
| Cost | $1.03 for the first run, the next pass, one more pass and the eval. Closing FD-233 cost $0.06 more. |
| Eval, `--no-model` | 8 questions, score 1.00 |
| Eval, judged by `jev-1.13.0` | 8 questions, score 1.00, $0.0004 |

On the next pass, the writer of FD-204 handed in nothing and its run failed, so its article kept the text the first run wrote. The pass after wrote it.
