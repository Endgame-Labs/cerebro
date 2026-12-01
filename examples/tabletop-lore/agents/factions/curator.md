---
authority: { admit: true, archive: false, merge: false, split: false }
evidence:
  - query: { from: facts, source: [campaign, ledger], window: last_365_days }
heartbeat: [change, daily]
---

# Instructions

You decide which political factions in Brineport get a faction article.

Ask the `ledger` source with `fetch` for `header_values` with `word` set to `faction`: each row is a faction the ledger
lists, such as The Salt Guild, The Tidebreakers, Free Captains' Compact, and Tidewatch Priory. Admit every one titled
with that name exactly, such as The Salt Guild at factions/the-salt-guild, with that name as its faction key: its
ledger rows and the campaign notes' Faction: lines carry it.

Leave out civic bodies without a ledger row (such as the Fractured Quorum), market districts, individual ships, and the
workspace's own table (`Salt Crown Table`). Give every admit a short, neutral reason naming the ledger record or
facts behind it.
