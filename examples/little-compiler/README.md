# Little Compiler

Join the fictional Acorn Tools compiler team with a wiki that explains what the code does, why it does it, and which failures still need work. You get component guides, design decisions, regression investigations, and a daily handoff from bundled exports. A negative zero takes you from an early wrong diagnosis to a shipped optimizer repair, while a separate printer fix stays draft.

## In the folder

```text
agents/       Three curators, component subagents, article writers, and a daily digest
sources/      Markdown and JSONL files sources
local/        Ten fictional notes and one captured fixture run
exports/      Twenty fictional issue and pull-request summaries
fixture/      Original numeric compiler subset
scripts/      Executable compiler checks
evals/        Three onboarding questions
```

## Run it

From the Cerebro repository, install the CLI and trust this workspace:

```sh
uv tool install cerebro-wiki
cerebro trust --new-id examples/little-compiler
cd examples/little-compiler
cerebro secrets set fireworks
cerebro secrets set typesafe
export CEREBRO_TODAY=2026-11-24
cerebro serve --once --approve-suggested
cerebro serve --once
```

The snapshot ends on 24 November 2026, so `CEREBRO_TODAY` makes that day today. The first run shows each curator's
list, `--approve-suggested` takes what the list ticks, and Cerebro writes those articles from the two weeks before it. The second pass reads the older records
and writes each article again. If proposals still wait after it, accept each curator's list and run a third pass:

```sh
cerebro review --accept-from agents/components/curator.md
cerebro review --accept-from agents/decisions/curator.md
cerebro review --accept-from agents/regressions/curator.md
cerebro serve --once
```

Read `articles/`, then try the compiler and ask the wiki its onboarding questions:

```sh
uv run python scripts/reproduce.py
cerebro eval evals/onboarding.yaml
cerebro status
```

The fixture checks five numeric results and one rejected call. It models literals, unary signs, addition, and multiplication, with the shipped eight-digit printer. It deliberately reproduces the open precision problem. The draft printer fix remains future work.

## What it shows

| Feature | File | What to look for |
|---|---|---|
| Stable JSONL row ids | `sources/tracker.yaml` | Moving a row keeps its record id |
| Component identity and mapped fields | `sources/tracker.yaml` | `component` keys each row to its component, while ticket state and kind become facts |
| Header lines as keys | `local/*.md` | `Component:`, `Decision:` and `Regression:` lines key each note to the articles it is about |
| Curator authority and links | `agents/regressions/curator.md` | Regressions link to the affected component |
| Subagents joined without composition | `agents/components/article.md` | Behavior, design reasons, and known failures write independently |
| Executable evidence | `agents/components/subagents/behavior.md` | `scripts/reproduce.py` reads the fixture and prints observed outputs |
| Daily digest | `agents/digests/daily.md` | Linked regression articles feed the maintainer handoff |
| Answer evaluation | `evals/onboarding.yaml` | Reasons, a corrected diagnosis, and draft versus shipped work |

Ticket state describes its own exported record, not the overall component's release state. All source people, issues, and project history are invented. The snapshot is dated 24 November 2026, so the moved review remains a future plan within that snapshot.

## A real article

A run on real models, the two passes above, reads 31 records into 158 current facts and writes nine articles. The
Team kitchen records get no article. The two passes and the three-question eval cost $1.70, and the eval passes all
three checks.

The excerpt below is the complete text of `regressions/r02-printer-precision-loss`, with its footnotes. It keeps the
draft fix apart from what shipped, and the moved review apart from a release date.

```markdown
## R02: Number printer precision loss

R02 is an open output precision regression affecting copy-and-paste users: the Number printer renders `1.0000000001` as `1` under the shipped eight-digit policy, an observation Mira Vale first recorded [^fact_01m8pyq89709f2n2em] [^fact_01m8pyq897bpqdmq1x]. The issue still reproduces on shipped 0.3.2 per ISS-123 [^fact_01m8pybnj15mxfvq1w]. Run `uv run python scripts/reproduce.py` from the workspace to reproduce it [^fact_01m8pybs0j1nm5g4ez]; the fixture supports numeric literals, parentheses, unary signs, addition, and multiplication [^fact_01m8pybs0j1f3k9y6v].

The numeric result remains 1.0000000001 internally, while pasted output loses precision [^fact_01m8pyq99n7f2tq1bq] [^fact_01m8pyqbq68bhpwqhd]. Jo Fen chose eight significant digits in release 0.3.0 to keep tutorial output short [^fact_01m8pyrjvhxer87qzb], and the D03 eight-significant-digit printer shipped in 0.3.0 through PR-104 [^fact_01m8pyrhbjye7sp6ys]. Precision round trips were not promised at that time, and Mira Vale objected that users might paste output back into the compiler [^fact_01m8pyrjvhsvzngpm1] [^fact_01m8pyrky2pn1h5grt]. R02 is distinct from the R01 sign bug and unrelated to Parser losing signed zero [^fact_01m8pyq5by5v9wmyh4] [^fact_01m8pyq897kyj3hpqh].

The proposed repair is PR-119, which replaces eight-digit formatting with shortest round-trip formatting [^fact_01m8pyc9fnng5ggdgg] [^fact_01m8pyc6hxpfsvgxja]. It is draft only, not merged, and not shipped, and it is not in 0.3.2 [^fact_01m8pycaqajg5jmsm6] [^fact_01m8pyc6hx27sbvnw8]. Mira Vale owns the review, which moved from 14 November to 25 November, and no release date is approved [^fact_01m8pyc8nx3qfrx0pk] [^fact_01m8pyc3wj0p91akv7] [^fact_01m8pyc8vc1x21tn5p].

[^fact_01m8pyq89709f2n2em]: local/2026-11-02-printer-incident.md "R02 is an open output precision regression for copy-and-paste users."

[^fact_01m8pyq897bpqdmq1x]: local/2026-11-02-printer-incident.md "Mira Vale found Number printer renders 1.0000000001 as 1 under the shipped eight-digit policy." · ISS-114 "component: Number printer date: 2026-11-02 id: ISS-114 kind: issue state: open summary: R02: 1.0000000001 prints 1."

[^fact_01m8pybnj15mxfvq1w]: ISS-123 "component: Number printer date: 2026-11-22 id: ISS-123 kind: issue state: open summary: R02 still reproduces on shipped 0.3.2." · local/2026-11-24-fixture-results.md "Acorn 0.3.2 numeric fixture, checked 24 November 2026. … R02 precision loss still reproduces."

[^fact_01m8pybs0j1nm5g4ez]: local/2026-11-20-fixture-contract.md "Run uv run python scripts/reproduce.py from the workspace."

[^fact_01m8pybs0j1f3k9y6v]: local/2026-11-20-fixture-contract.md "It supports numeric literals, parentheses, unary signs, addition, and multiplication."

[^fact_01m8pyq99n7f2tq1bq]: local/2026-11-02-printer-incident.md "The numeric result remains 1.0000000001 internally."

[^fact_01m8pyqbq68bhpwqhd]: ISS-114 "Internal binary64 value is intact, but pasted output loses precision."

[^fact_01m8pyrjvhxer87qzb]: local/2026-09-18-print-contract.md "Jo Fen chose eight significant digits for Number printer in release 0.3.0 to keep tutorial output short."

[^fact_01m8pyrhbjye7sp6ys]: PR-104 "component: Number printer date: 2026-09-19 id: PR-104 kind: pull_request state: merged summary: D03 compact eight-significant-digit printer shipped in 0.3.0."

[^fact_01m8pyrjvhsvzngpm1]: local/2026-09-18-print-contract.md "Precision round trips were not promised."

[^fact_01m8pyrky2pn1h5grt]: local/2026-09-18-print-contract.md "Mira Vale objected that users might paste output back into the compiler."

[^fact_01m8pyq5by5v9wmyh4]: ISS-115 "component: Number printer date: 2026-11-04 id: ISS-115 kind: issue state: closed summary: R02 is not the R01 sign bug."

[^fact_01m8pyq897kyj3hpqh]: local/2026-11-02-printer-incident.md "This is unrelated to Parser losing signed zero."

[^fact_01m8pyc9fnng5ggdgg]: PR-119 "component: Number printer date: 2026-11-11 id: PR-119 kind: pull_request state: draft summary: R02 proposed fix uses shortest round-trip formatting."

[^fact_01m8pyc6hxpfsvgxja]: local/2026-11-11-printer-plan.md "Jo Fen proposed PR-119 to replace eight-digit formatting with shortest round-trip formatting."

[^fact_01m8pycaqajg5jmsm6]: PR-119 "Draft only, not merged, and not shipped."

[^fact_01m8pyc6hx27sbvnw8]: local/2026-11-11-printer-plan.md "It is not in 0.3.2. Mira Vale owns the review, and no release date is approved." · local/2026-11-24-fixture-results.md "Acorn 0.3.2 numeric fixture, checked 24 November 2026. … PR-119 is not implemented."

[^fact_01m8pyc8nx3qfrx0pk]: local/2026-11-11-printer-plan.md "It is not in 0.3.2. Mira Vale owns the review, and no release date is approved."

[^fact_01m8pyc3wj0p91akv7]: ISS-120 "component: Number printer date: 2026-11-13 id: ISS-120 kind: issue state: open summary: Printer review moved from 14 November to 25 November." · local/2026-11-11-printer-plan.md "Review was planned for 14 November, then moved to 25 November because golden-output updates need review."

[^fact_01m8pyc8vc1x21tn5p]: local/2026-11-11-printer-plan.md "It is not in 0.3.2. Mira Vale owns the review, and no release date is approved."
```
