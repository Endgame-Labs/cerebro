# Lantern lease

Take over a community theater's lease matter with a cited handoff, an agreement history, and two focused issue articles. You can see why a signed amendment moves a $38,600 roof project to the landlord, while competing accounts of notice receipt leave renewal disputed. All people, documents, and contract terms are fictional.

## In the folder

```text
settings.yaml           Models, spending cap, and time zone
workspace.md, profile.md Reader and handoff brief
AGENTS.md               Workspace editing guide
local/                 Eight original documents
register/documents.json Ten register entries, including a mistaken status
sources/               File and JSON row sources
facts/kinds.py         Obligations, deadlines, claims, states, and instructions
agents/matters/         Handoff curator and writer
agents/agreements/      Agreement curator and writer
agents/issues/          Issue curator and writer
evals/handoff.yaml     Evidence and field-query checks
```

## Run it

From the repository root, install Cerebro and trust your copy:

```sh
uv tool install cerebro-wiki
cerebro trust --new-id examples/lantern-lease
cd examples/lantern-lease
cerebro secrets set fireworks
cerebro secrets set typesafe
export CEREBRO_TODAY=2026-11-20
cerebro serve --once --approve-suggested
cerebro serve --once
cerebro serve --once
cerebro eval evals/handoff.yaml
```

The packet ends on 20 November 2026, so `CEREBRO_TODAY` makes that day today, and the first run's 14 days hold its newest documents. `--approve-suggested` takes what the first run's list ticks. Decide anything it leaves with `cerebro review`. The first run writes the four articles from those newest documents, so the agreement and roof articles give the lease's terms only after the next pass: the lease and its amendments are older than the preview's 14 days. The two passes after it read the whole packet, so each article links what it should. Each pass warns that two register rows, the office errands, name no matter: they carry no key, so no article reads them.

## What you can try

| Feature | File | What it does |
| --- | --- | --- |
| Custom fact kinds | `facts/kinds.py` | Distinguishes duties, dates, disputed claims, document states, and client instructions |
| JSON rows | `sources/register.yaml` | Reads each register entry as a separate record |
| Curator authority | `agents/issues/curator.md` | Admits supported issues, leaving archive, merge, and split decisions for review |
| Focused evidence | `agents/issues/article.md` | Queries five fact kinds across this single-matter packet |
| Linked articles | `agents/matters/article.md` | Reads agreements and issues, then links them from the handoff |
| Queryable fields | `agents/agreements/article.md` | Uses override to set `notice_due` and `execution_state` from evidence |
| Real-model evals | `evals/handoff.yaml` | Checks governing terms, the live dispute, unsupported conclusions, and field queries |

Read the signed amendments beside the unsigned proposal. The register preserves a mistaken unsigned label for Amendment Two that the handoff corrects, and office errands remain evidence without becoming articles.

You can query the fields without searching prose:

```sh
cerebro tools query --json '{"from":"agreements","notice_due":"2026-11-15","execution_state":"executed"}'
```

## From the real run

The first run, its next pass and the eval cost $0.53 together. After the next pass the workspace holds 97 current
facts and 6 contradicted ones from 18 records, and all six eval cases pass.

The roof article opens with this paragraph, copied with its footnotes:

The governing roof term is Amendment Two to Lease L-17, effective 2 November 2026, which replaces clause 6 to provide that Morrow maintains and replaces the roof at Morrow's sole cost [^fact_01m8ssh88a3g508tpy]. The lease originally placed that obligation on Lantern at its own cost [^fact_01m8ssj0f7s1enhgbe], and no roof cost passes through to Lantern as rent or a service charge under Amendment Two [^fact_01m8ssh88abb3cy647]. Eda confirmed on 19 November 2026 that Amendment Two is signed and that Morrow accepts roof maintenance and replacement responsibility [^fact_01m8ssaqwm8zejd7qf] [^fact_01m8ssar0v7rm8ta4q]; the register entry marking it unsigned on 3 November was mistaken, and Mira Vale instructs correcting it to executed [^fact_01m8ssan6cqhan62ze] [^fact_01m8ssan6c86x5hjnk].

[^fact_01m8ssh88a3g508tpy]: local/04-amendment-two.md "Effective 2 November 2026, replace clause 6: Morrow maintains and replaces the roof at Morrow's sole cost."

[^fact_01m8ssj0f7s1enhgbe]: local/01-lease.md "Clause 6: Lantern maintains the roof, including replacement, at its own cost."

[^fact_01m8ssh88abb3cy647]: local/04-amendment-two.md "No roof cost is passed through as rent or a service charge."

[^fact_01m8ssaqwm8zejd7qf]: local/08-handoff-correction.md "Eda confirmed on 19 November that Amendment Two is signed and Morrow now accepts responsibility for roof maintenance and replacement."

[^fact_01m8ssar0v7rm8ta4q]: local/08-handoff-correction.md "Eda confirmed on 19 November that Amendment Two is signed and Morrow now accepts responsibility for roof maintenance and replacement."

[^fact_01m8ssan6cqhan62ze]: local/08-handoff-correction.md "Our register mistakenly marked Amendment Two unsigned on 3 November."

[^fact_01m8ssan6c86x5hjnk]: local/08-handoff-correction.md "Correct that entry to executed."

You supply your own provider keys with the commands above. Continuous serving, and archive, merge, and split review
actions, were not exercised.
