# Tabletop Lore: The Salt Crown

Keep canon, faction ledgers, oaths, betrayals, and dockside gossip straight across a 20-session tabletop RPG campaign. This workspace is for a game master and players running *The Salt Crown*, a political intrigue campaign set in the free city of Brineport. It builds character dossiers, faction briefings, location guides, and a pre-session recap from session notes, in-world handouts, GM prep files, a CSV faction ledger, and live rumors logged over MCP.

## What is in the folder

```text
examples/tabletop-lore/
├── settings.yaml              # models, daily budgets, and time zone
├── workspace.md               # campaign brief read by every agent run
├── profile.md                 # game master identity
├── extensions.py              # loads the bundled Rumors app
├── apps/rumors/app.py         # custom rumor record kind, log_rumor MCP tool, and rumors evidence
├── facts/kinds.py             # Oath, Betrayal, Rumor, Secret, ItemTransfer, and Other
├── sources/
│   ├── campaign.yaml          # reads sessions/, handouts/, and prep/ markdown files
│   └── ledger.yaml            # reads data/faction-ledger.csv, one record per row
├── sessions/                  # six session recaps (Sessions 08 through 13)
├── handouts/                  # broadsheets, writs, sealed letters, and transfer orders
├── prep/                      # GM prep notes with Faction, Location, and Character headers
├── data/faction-ledger.csv    # faction standing and treasury ledger across sessions
├── agents/
│   ├── characters/            # curator (admit: true, merge: false) plus dossier and whispers subagents
│   ├── factions/              # curator fetching the ledger's factions plus faction writer
│   ├── locations/             # curator fetching Location headers plus location writer
│   └── digests/session-brief.md
└── evals/continuity.yaml      # six continuity checks scored by cerebro eval
```

## Run it

From the repository root, install Cerebro, trust a copy of this workspace with a fresh id, and set your two model keys.

```sh
uv tool install cerebro-wiki
cerebro trust --new-id examples/tabletop-lore
cerebro secrets set fireworks --workspace examples/tabletop-lore
cerebro secrets set typesafe --workspace examples/tabletop-lore
```

Run the first pass to discover the factions, locations, and recurring characters, then compile the initial wiki. The notes end on 26 November 2026, so `CEREBRO_TODAY` makes that day today and the first run builds from the two weeks before it.

```sh
export CEREBRO_TODAY=2026-11-26
cerebro serve --once --approve-suggested --workspace examples/tabletop-lore
```

Log an in-session tavern rumor through the bundled `rumors` app, then run another pass. It reads the older notes and the new whisper, and it reaches character, location, and digest articles.

```sh
cerebro tools log_rumor --workspace examples/tabletop-lore --json \
  '{"speaker": "Dockhand Tamsin", "location": "Old Lantern Dock", "about": "Captain Marlo Vance and The Lantern Courier", "claim": "Captain Marlo Vance came back to his watch house just after the dawn raid wearing a harbour-blue dress coat missing its left braided cuff, limping hard on his left boot and reeking of smoked brine-tar, just like The Lantern Courier."}'
cerebro serve --once --workspace examples/tabletop-lore
```

Check `cerebro review --workspace examples/tabletop-lore` to inspect what waits: anything the first run's list left unticked, and the merge proposal that links The Lantern Courier to Captain Marlo Vance without spoiling or auto-merging the secret identity. A third `cerebro serve --once` writes what you accept. Run the continuity eval suite to verify key campaign facts.

```sh
cerebro eval evals/continuity.yaml --workspace examples/tabletop-lore
```

## What it shows

| Feature | Where to look | What it does here |
|---|---|---|
| Custom app, `@mcp_tool`, and `@evidence` | `apps/rumors/app.py`, `extensions.py` | Declares record kind `rumor`, exposes `log_rumor(speaker, claim, location)`, and feeds distilled rumor facts into character, location, and digest writers |
| Selective curator authority | `agents/characters/curator.md` | Uses `authority: { admit: true, merge: false }` so recurring NPCs are admitted while suspected secret-identity merges pause in `cerebro review` |
| Subagents composing parts | `agents/characters/article.md`, `agents/characters/subagents/` | Splits each character article into `dossier` (confirmed canon) and `whispers` (secrets and unverified rumors) |
| Front-matter `override` fields | `agents/characters/subagents/dossier.md`, `agents/factions/article.md` | Sets `status_in_world` (`alive`, `missing`, or `imprisoned`), `allegiance`, `standing`, and `treasury_gp` from the latest facts |
| Linked articles across collections | `agents/characters/curator.md`, `agents/locations/curator.md`, `agents/factions/article.md` | Connects `characters`, `factions`, and `locations` with `linked` fields and loads related articles with `linked: this` and `articles: [this.linked]` |
| CSV row source | `sources/ledger.yaml`, `data/faction-ledger.csv` | Turns each faction ledger row into a record keyed by the faction's name, with field facts for standing, treasury, and lead NPC |
| Custom fact kinds | `facts/kinds.py` | Extracts `Oath`, `Betrayal`, `Rumor`, `Secret`, `ItemTransfer`, and `Other` facts so writers can filter by kind |
| Eval suite | `evals/continuity.yaml` | Checks six continuity questions, including an amended transfer date and a cleared theft rumor |

## Sample article from a real run

In a run on Fireworks `glm-5p3` and `glm-5p3-flash` with Typesafe `jev-1.13.0`, of the first run, a second pass, then the rumor above and a third pass, Cerebro read **22 records**, extracted **134 current facts**, wrote **16 articles** (7 characters, 4 factions, 4 locations, and 1 session brief), scored **1.00** on `evals/continuity.yaml`, and filed a waiting `article.merge` proposal for `characters/captain-marlo-vance` and `characters/the-lantern-courier` in `cerebro review`. Total spend was **$2.71** ($0.05 extraction, $2.66 compilation, and $0.0004 evaluation).

Below is a trimmed copy of `articles/characters/captain-marlo-vance.md` from that run, showing the `override` frontmatter, `linked` location, confirmed canon under `Dossier`, and the logged dockside rumor under `Whispers`.

```markdown
---
id: characters/captain-marlo-vance
title: Captain Marlo Vance
identity:
  character:
    - Captain Marlo Vance
allegiance: unaligned
linked:
  - locations/old-lantern-dock
status_in_world: alive
compiled_at: '2026-11-30T19:24:58Z'
---

## Dossier

Captain Marlo Vance is the Harbor Master of Brineport [^fact_01m8pymw4qhfdhevt9], administering Old Lantern Dock, the contested timber pier on the eastern shoals, under municipal charter [^fact_01m8pynjym7pd38edc] [^fact_01m8pynjym628fedft]. He holds no faction allegiance, having publicly reaffirmed the Harbor Master's Neutrality Oath on 2026-09-25, swearing before the dockhands and the party that Old Lantern Dock would keep its berths open to every vessel regardless of guild seal [^fact_01m8pynmevyydg8kfy]. On that same day he met the party at the timber pilings and inspected their manifest by storm-lantern [^fact_01m8pynnkne4me7n7y] [^fact_01m8pynnr8zd5avytf].

**Current position.** Captain Marlo Vance remains at his post at Old Lantern Dock under guild supervision, having delayed surrendering the Brass Harbour Key by citing an old municipal audit clause [^fact_01m8pyc56h02pq1ean]. Magistrate Vespera Corwin has ordered Salt Guild bailiffs to strip him of the Brass Harbour Key at Old Lantern Dock if he refuses to surrender it by 2026-11-30 [^fact_01m8pybdx8d2b9rz4p].

## Whispers

An unverified rumor, heard at Old Lantern Dock from Dockhand Tamsin, holds that Captain Marlo Vance came back to the watch house just after the dawn raid wearing a harbour-blue dress coat missing its left braided cuff, limping hard on the left boot and reeking of smoked brine-tar, just like The Lantern Courier [^fact_01m8pyz137pax9kqma]. The players have not yet confronted Captain Marlo Vance directly on the matter [^fact_01m8pymtas2vaj3m9b], and his identity as The Lantern Courier remains unconfirmed; the 2026-11-10 lantern courier clues record holds a clue tracker for The Lantern Courier's secret identity that treats the matching traits strictly as clues [^fact_01m8pymt5rv1de2nfh]. Both The Lantern Courier and Captain Marlo Vance walk with a distinct limp in the left boot [^fact_01m8pymqg4714k4ygp], and both smell strongly of smoked brine-tar used to waterproof harbor boots [^fact_01m8pymqg4gpyzj4bh]. As a further clue, The Lantern Courier's Session 10 crimson wax scrap shows the same crescent crack on the left rim that Captain Marlo Vance describes on his own iron signet ring in his 2026-11-08 letter to Brother Aldric Fen [^fact_01m8pymqg465k8d01q]. Near midnight on the night the party saw him, The Lantern Courier slipped an oilskin packet under the weigh-house door, a figure known to the dockhands [^fact_01m8pynpnzs2qj6n45].

[^fact_01m8pymw4qhfdhevt9]: handouts/2026-11-08-marlo-sealed-letter.md "Yours in quiet watch, Captain Marlo Vance, Harbor Master"
[^fact_01m8pynjym7pd38edc]: prep/2026-10-02-old-lantern-dock-dossier.md "Officially administered by Harbor Master Captain Marlo Vance under municipal charter, its underside hides a tidal smuggling sluice beneath Pier 4 used by The Tidebreakers to move contraband past guild toll-boats."
[^fact_01m8pynjym628fedft]: prep/2026-10-02-old-lantern-dock-dossier.md "Officially administered by Harbor Master Captain Marlo Vance under municipal charter, its underside hides a tidal smuggling sluice beneath Pier 4 used by The Tidebreakers to move contraband past guild toll-boats."
[^fact_01m8pynmevyydg8kfy]: sessions/2026-09-25-session-08.md "Captain Marlo Vance publicly reaffirmed the Harbor Master's Neutrality Oath, swearing before the dockhands and the party that Old Lantern Dock would keep its berths open to every vessel regardless of guild seal."
[^fact_01m8pynnkne4me7n7y]: sessions/2026-09-25-session-08.md "Harbor Master Captain Marlo Vance met the crew at the timber pilings and inspected their manifest by storm-lantern."
[^fact_01m8pynnr8zd5avytf]: sessions/2026-09-25-session-08.md "Harbor Master Captain Marlo Vance met the crew at the timber pilings and inspected their manifest by storm-lantern."
[^fact_01m8pyc56h02pq1ean]: handouts/2026-11-21-brineport-crier-issue-47.md "**HARBOR MASTER UNDER WATCH.** Captain Marlo Vance remains at his post at Old Lantern Dock under guild supervision, having delayed surrendering the Brass Harbour Key by citing an old municipal audit clause."
[^fact_01m8pybdx8d2b9rz4p]: prep/2026-11-26-session-14-prep.md "Heading into Session 14 on 2026-11-27, three threats are converging: - Alderman Bramwell Oakhart remains imprisoned in Cell 4 at Brine Citadel; his transfer to High Reef Quarry moved from 2026-11-29 to 2026-12-03, giving the party six days to plan a rescue or overturn the writ. - Former Compact…"
[^fact_01m8pyz137pax9kqma]: rumor_451232620424 "Unverified rumor heard at Old Lantern Dock from Dockhand Tamsin regarding Captain Marlo Vance and The Lantern Courier: Captain Marlo Vance came back to his watch house just after the dawn raid wearing a harbour-blue dress coat missing its left braided cuff, limping hard on his left boot and reeking of smoked brine-tar, just like The Lantern Courier."
[^fact_01m8pymtas2vaj3m9b]: prep/2026-11-10-lantern-courier-clues.md "Clue tracker for The Lantern Courier's secret identity (players have not yet confronted Captain Marlo Vance directly): - Both The Lantern Courier and Captain Marlo Vance walk with a distinct limp in the left boot. - Both smell strongly of smoked brine-tar used to waterproof harbor boots. - The…"
[^fact_01m8pymt5rv1de2nfh]: prep/2026-11-10-lantern-courier-clues.md "Clue tracker for The Lantern Courier's secret identity (players have not yet confronted Captain Marlo Vance directly): - Both The Lantern Courier and Captain Marlo Vance walk with a distinct limp in the left boot. - Both smell strongly of smoked brine-tar used to waterproof harbor boots. - The…"
[^fact_01m8pymqg4714k4ygp]: prep/2026-11-10-lantern-courier-clues.md "Clue tracker for The Lantern Courier's secret identity (players have not yet confronted Captain Marlo Vance directly): - Both The Lantern Courier and Captain Marlo Vance walk with a distinct limp in the left boot. - Both smell strongly of smoked brine-tar used to waterproof harbor boots. - The…"
[^fact_01m8pymqg4gpyzj4bh]: prep/2026-11-10-lantern-courier-clues.md "Clue tracker for The Lantern Courier's secret identity (players have not yet confronted Captain Marlo Vance directly): - Both The Lantern Courier and Captain Marlo Vance walk with a distinct limp in the left boot. - Both smell strongly of smoked brine-tar used to waterproof harbor boots. - The…"
[^fact_01m8pymqg465k8d01q]: prep/2026-11-10-lantern-courier-clues.md "Clue tracker for The Lantern Courier's secret identity (players have not yet confronted Captain Marlo Vance directly): - Both The Lantern Courier and Captain Marlo Vance walk with a distinct limp in the left boot. - Both smell strongly of smoked brine-tar used to waterproof harbor boots. - The…"
[^fact_01m8pynpnzs2qj6n45]: sessions/2026-09-25-session-08.md "Near midnight, the party spotted a masked figure known to the dockhands as The Lantern Courier slipping an oilskin packet under the weigh-house door."
```
