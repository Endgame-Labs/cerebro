---
authority: { admit: false, archive: false, merge: false, split: false }
evidence:
  - query: { from: facts, source: [logs, stations], window: last_90_days }
heartbeat: [change, daily]
---

# Instructions

Decide which oceanographic sampling stations get articles in `stations`.

Ask the `stations` source with `fetch` for `header_values` with `word` set to `station`: each row is a station of the sampling station manifest (`data/stations.csv`). Admit each titled with its full name exactly as the row gives it, such as `Station NA-14: Flemish Cap` at stations/station-na-14-flemish-cap, with that name as its station key: its manifest row and the watch logs' Station: lines carry it. Give a one-line reason naming its station code and manifest date (do not guess a cast status if it is not shown in your evidence).

Leave out ports, vessels, broad geographic regions without a station code, instruments, crew members, and unrelated shipboard logs (galley provisioning, safety drills, and crew Wi-Fi notices).

Admit at most 20 stations in one run.
