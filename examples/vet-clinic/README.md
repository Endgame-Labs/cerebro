# Vet clinic: a patient handover wiki

A wiki for the vet or technician about to see a patient at Harborview Animal Clinic, a made-up two vet practice. It
reads visit notes, lab results, and owners' phone calls, and keeps one article per animal: what it is on today, what
could go wrong in the room, and how it got here. Every animal, owner, and clinic in it is fictional.

The records hold the mess a real chart has. An insulin dose is written wrong and corrected the next day. A surgery is
booked and then cancelled when two owners disagree. Appointments move, and a few memos and stray calls are about
nothing a patient article needs.

## What's in the folder

```text
vet-clinic/
├── settings.yaml, workspace.md, profile.md, AGENTS.md
├── visits/            # 14 visit notes, one file a visit, each opening with Patient: and Date: lines
├── calls/             # 9 phone call notes, two of them a wrong number and an adoption question
├── memos/             # 4 internal memos on hours, equipment, and staffing
├── labs/results.csv   # 12 lab results, one row each
├── sources/           # visits, calls, memos, and labs, one file each
├── facts/kinds.py     # the kinds of fact: diagnosis, medication, allergy, owner concern, finding, plan
├── agents/patients/
│   ├── curator.md     # decides which animals get an article
│   ├── article.md     # the brief every part shares, and the Composing step that writes the lead
│   └── subagents/     # current-care.md, watch-for.md, history.md, one part each
└── evals/patients.yaml  # three questions the next clinician would ask
```

## Run it

From a checkout of the repository:

```sh
uv tool install cerebro-wiki
cerebro trust --new-id examples/vet-clinic
cd examples/vet-clinic
cerebro secrets set fireworks
cerebro secrets set typesafe
export CEREBRO_TODAY=2026-11-18
cerebro serve --once --approve-suggested
cerebro serve --once
```

The records end on 18 November 2026, so `CEREBRO_TODAY` makes that day today. The first run proposes the patients,
`--approve-suggested` takes what the list ticks, and Cerebro writes them from the two weeks before it. The second pass reads the older records and
writes each article again. If proposals still wait after it, run `cerebro review` to decide them, then `cerebro serve
--once` a third time. Read the results in `articles/patients/`, and check them with `cerebro eval evals/patients.yaml`.

## What it shows

| Feature | Where |
|---|---|
| Header lines tie each note to its patient, as `Patient: Biscuit Alvarez` | `visits/`, `calls/` |
| One record per CSV row, tied to its patient by a column | `sources/labs.yaml` |
| Kinds of fact that agents filter on, such as `medication` and `owner_concern` | `facts/kinds.py` |
| A curator that admits on its own, finds patients with a `files` fetch, and leaves memos and stray calls out | `agents/patients/curator.md` |
| An article built from three subagents, each with its own evidence | `agents/patients/subagents/` |
| A `# Composing` step that writes a short lead over the parts, and sets `species` and `next_visit` | `agents/patients/article.md` |
| A corrected dose shown as it stands now, with the wrong one named | `agents/patients/subagents/current-care.md` |
| An eval suite with an expected article, words, and a judge | `evals/patients.yaml` |

## What it wrote

A run on real models, the two passes above, read 39 records into 246 facts and wrote 4 patient articles: Biscuit
Alvarez, Juniper Hale, Pepper Nakamura, and Mochi Brennan. No memo or stray call got an article. The two passes cost
$1.33, and the eval scored 1.00 on all three questions.

Here is the start of `articles/patients/biscuit-alvarez.md`. The 12 units written on 14 September became 6 units three
days later, and 7 units on 26 October, and the article gives the dose as it stands now. Its Watch for and History parts
follow in the full article.

```markdown
Biscuit Alvarez is a 9 year old neutered male Beagle, 12.1 kg [^fact_01m8pyjx3m0b11znxa] [^fact_01m8pyjzcdem92p6n3] [^fact_01m8pygth0amkqvszb], with diabetes mellitus [^fact_01m8pyjx3na6ct2gqe]. His Vetsulin dose is 7 units under the skin every 12 hours with meals, set on 26 October 2026 by Dr. Maren Okafor after she assessed his diabetes as not yet well controlled on 6 units [^fact_01m8pygth0q5d5hh1k] [^fact_01m8pygth0wykg9ghx]. Do not hand Rosa Alvarez U-100 syringes: Vetsulin is U-40 and the dose would come out wrong, and she has asked that no one hand her the wrong ones again [^fact_01m8pyc4q9nzszhnqr] [^fact_01m8pyc4q9pm8p455q].

## Current care

Vetsulin (porcine insulin zinc suspension, 40 U/mL) 7 units under the skin every 12 hours, given with meals, set on 26 October 2026 by Dr. Maren Okafor, who increased it that day from 6 units [^fact_01m8pygth0q5d5hh1k] [^fact_01m8pyjx3njz1tv39v]. The 12 units written on the 14 September discharge sheet was a charting error, corrected by Dr. Luis Ferreira on 17 September 2026 to 6 units under the skin every 12 hours, about 0.5 units per kg [^fact_01m8pyjp7rc5g86geh] [^fact_01m8pyjp3dwse21h9v] [^fact_01m8pyjr6ac75eqvda]. Rosa Alvarez gave the first 7 unit dose at the 26 October visit with his evening meal [^fact_01m8pygth0cy2c28kx].

Biscuit Alvarez is fed twice daily on a high fiber diet, as Dr. Luis Ferreira planned on 14 September 2026 [^fact_01m8pyjx3nx62x5x28].

Biscuit Alvarez's active problem is diabetes mellitus, assessed by Dr. Okafor on 26 October as not yet well controlled on 6 units [^fact_01m8pygth0wykg9ghx]. His fructosamine from 24 October was 528 umol/L, flagged High against a reference range of 200-374, and higher than Dr. Okafor wants [^fact_01m8pygth0g5x5ekn6] [^fact_01m8pygygegt2qv26g]. His 28 September glucose curve showed a nadir of 140 mg/dL at about seven hours, which the record calls a good nadir [^fact_01m8pyjh90m6asfdym], with urine ketones Negative that day [^fact_01m8pyjgsf5rsejpnt].

Next booked step: a glucose curve on 1 December, drop off at 7:30 am after his morning dose at home [^fact_01m8pybjbnxdwc1hvk] [^fact_01m8pybcwt9nhqmnx3]. Rosa Alvarez called on 18 November to move it from 23 November [^fact_01m8pybcwt9nhqmnx3] [^fact_01m8pygth0dw8exk0x].

[^fact_01m8pyjx3m0b11znxa]: visits/2026-09-14-biscuit-alvarez.md "Rosa Alvarez brought him in for drinking and urinating much more than usual for about three weeks."
[^fact_01m8pyjzcdem92p6n3]: visits/2026-09-14-biscuit-alvarez.md "Biscuit is a 9 year old neutered male Beagle, 12.4 kg."
[^fact_01m8pygth0amkqvszb]: visits/2026-10-26-biscuit-alvarez.md "Weight 12.1 kg. Fructosamine from 24 October is 528 umol/L, higher than we want."
[^fact_01m8pyjx3na6ct2gqe]: visits/2026-09-14-biscuit-alvarez.md "Assessment: diabetes mellitus, uncomplicated."
[^fact_01m8pygth0q5d5hh1k]: visits/2026-10-26-biscuit-alvarez.md "Vetsulin increased today from 6 units to 7 units under the skin every 12 hours, with meals."
[^fact_01m8pygth0wykg9ghx]: visits/2026-10-26-biscuit-alvarez.md "Assessment: diabetes mellitus, not yet well controlled on 6 units."
[^fact_01m8pyc4q9nzszhnqr]: calls/2026-11-12-biscuit-alvarez.md "I told her not to use U-100 syringes with Vetsulin, since Vetsulin is U-40 and the dose would come out wrong."
[^fact_01m8pyc4q9pm8p455q]: calls/2026-11-12-biscuit-alvarez.md "She asked us to put a note in the chart so nobody hands her the wrong ones again."
[^fact_01m8pyjx3njz1tv39v]: visits/2026-09-14-biscuit-alvarez.md "Plan: start Vetsulin (porcine insulin zinc suspension, 40 U/mL) 12 units under the skin every 12 hours, given with a meal."
[^fact_01m8pyjp7rc5g86geh]: visits/2026-09-17-biscuit-alvarez-addendum.md "I meant 6 units under the skin every 12 hours, about 0.5 units per kg, and wrote 12."
[^fact_01m8pyjp3dwse21h9v]: visits/2026-09-17-biscuit-alvarez-addendum.md "I called Rosa Alvarez this morning, apologised, and confirmed 6 units every 12 hours with meals."
[^fact_01m8pyjr6ac75eqvda]: visits/2026-09-16-biscuit-alvarez.md "Rosa has been giving 12 units twice daily, as written on the 14 September discharge sheet."
[^fact_01m8pygth0cy2c28kx]: visits/2026-10-26-biscuit-alvarez.md "Rosa gave the first 7 unit dose here with his evening meal."
[^fact_01m8pyjx3nx62x5x28]: visits/2026-09-14-biscuit-alvarez.md "Feed twice daily on a high fiber diet."
[^fact_01m8pygth0g5x5ekn6]: visits/2026-10-26-biscuit-alvarez.md "Weight 12.1 kg. Fructosamine from 24 October is 528 umol/L, higher than we want."
[^fact_01m8pygygegt2qv26g]: HV-26-1024-03 "accession: HV-26-1024-03 date: 2026-10-24 patient: Biscuit Alvarez test: Fructosamine result: 528 units: umol/L reference: 200-374 flag: High lab: Pacific Reference Lab"
[^fact_01m8pyjh90m6asfdym]: visits/2026-09-28-biscuit-alvarez.md "Nadir 140 at about seven hours, which is a good nadir."
[^fact_01m8pyjgsf5rsejpnt]: HV-26-0928-02 "accession: HV-26-0928-02 date: 2026-09-28 patient: Biscuit Alvarez test: Urine ketones result: Negative reference: Negative flag: Normal lab: In house" · visits/2026-09-14-biscuit-alvarez.md "In house glucose was 412 mg/dL with glucose in the urine and no ketones."
[^fact_01m8pybjbnxdwc1hvk]: calls/2026-11-18-biscuit-alvarez.md "Rebooked for 1 December, drop off 7:30 am after his morning dose at home."
[^fact_01m8pybcwt9nhqmnx3]: calls/2026-11-18-biscuit-alvarez.md "Rosa Alvarez called to move Biscuit's glucose curve from 23 November to 1 December. … Rebooked for 1 December, drop off 7:30 am after his morning dose at home."
[^fact_01m8pygth0dw8exk0x]: visits/2026-10-26-biscuit-alvarez.md "Glucose curve on 23 November."
```
