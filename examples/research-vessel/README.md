# Research Vessel (*R/V Shearwater*)

Build a voyage operations and sensor wiki for chief scientists, bridge officers, and deck engineers aboard a synthetic research vessel (*R/V Shearwater*) on a 30-day North Atlantic survey. Cerebro reads watch logs, a CSV sampling station manifest, and a SQLite telemetry database, then writes instrument readiness articles, station plans, and a daily morning bridge brief. All vessels, crew, logs, and telemetry readings are fictional.

## What's in the folder

```text
examples/research-vessel/
├── settings.yaml               # models, $5 daily budgets, UTC time zone
├── workspace.md                # voyage context and readiness states
├── profile.md                  # chief scientist profile
├── AGENTS.md                   # guide for agents working in this workspace
├── facts/kinds.py              # CalibrationDrift, EquipmentFault, SafetyLimit, SamplingChange, Other
├── sources/
│   ├── logs.yaml               # markdown watch logs, calibration notes, and weather advisories
│   ├── stations.yaml           # CSV row source for the sampling station manifest
│   └── telemetry.yaml          # read-only SQLite database for sql evidence
├── logs/                       # 18 original voyage logs (15 operational, 3 noise)
├── data/
│   ├── stations.csv            # 6 North Atlantic sampling stations
│   └── telemetry.sqlite        # 21 per-cast salinity, tension, depth-bias, and battery readings
├── scripts/build_telemetry.py  # rebuilds data/telemetry.sqlite from scratch
├── agents/
│   ├── instruments/            # curator.md and article.md (sets readiness via override)
│   ├── stations/               # curator.md (from the manifest's rows) and article.md
│   └── briefings/daily.md      # daily heartbeat bridge and science brief
└── evals/bridge.yaml           # 5-question bridge readiness eval suite
```

## Run it

Install Cerebro from the repository root, trust a copy of this workspace, add your model keys, and run two passes:

```sh
uv tool install .
cerebro trust --new-id examples/research-vessel
cd examples/research-vessel
cerebro secrets set fireworks
cerebro secrets set typesafe
export CEREBRO_TODAY=2026-11-26
cerebro serve --once --yes
cerebro serve --once
```

The logs end on 26 November 2026, so `CEREBRO_TODAY` makes that day today, and the daily brief's 30-day windows stay
where the logs are. `--yes` takes what the list ticks, and the first run writes those articles from the two weeks before it. The second pass
reads the older logs. Both curators ask before they admit, so a station the list left unticked waits: run `cerebro
review` to decide it, then `cerebro serve --once` a third time.

Read what Cerebro wrote under `articles/`, inspect the workspace state, and run the bridge eval suite:

```sh
cerebro status
cerebro eval evals/bridge.yaml
```

To rebuild the SQLite telemetry database yourself, run `python3 scripts/build_telemetry.py` from `examples/research-vessel`.

## What it shows

| Feature | Where it lives | What it does |
| --- | --- | --- |
| Daily heartbeat digest | `agents/briefings/daily.md` | Writes the morning bridge brief on a `daily` and `change` heartbeat, querying instruments by `readiness`. |
| SQLite `database` source and `sql` evidence | `sources/telemetry.yaml`, `agents/instruments/article.md`, `agents/briefings/daily.md` | Runs read-only SQL against `data/telemetry.sqlite` and cites telemetry rows beside watch-log facts. |
| CSV row source with `identity:` and `fields:` | `sources/stations.yaml`, `data/stations.csv` | Turns each row of the station manifest into a record keyed by the station's name, with `depth_m`, `sea_state`, and `cast_status`. |
| Agent-set frontmatter via `override` | `agents/instruments/article.md`, `agents/stations/article.md` | Sets `readiness` (`ready`, `degraded`, or `grounded`) on instruments and syncs station fields from facts. |
| Custom fact kinds | `facts/kinds.py` | Sorts voyage facts into `CalibrationDrift`, `EquipmentFault`, `SafetyLimit`, `SamplingChange`, and `Other`. |
| Curator noise filtering | `agents/instruments/curator.md`, `agents/stations/curator.md` | Admits 4 tracked instruments and 6 stations while leaving out galley, fire-drill, and crew Wi-Fi logs. |
| Question eval suite | `evals/bridge.yaml` | Checks readiness fields, key numbers, and bridge-hold answers with `cerebro eval`. |

## Sample output

On a real run (`24` records across `logs/` and `data/stations.csv`, plus `21` rows in `data/telemetry.sqlite`), the three passes above extracted `108` current facts and wrote `11` articles (`1` daily brief, `4` instruments, and `6` stations). The eval scored `0.96` across the `5` checks in `evals/bridge.yaml`: the judge marked down the Pelagia answer, whose article repeats the superseded battery plan after the corrected one. The run spent `$1.00`, `$0.04` of it extraction and `$0.001` the eval.

Here is `articles/instruments/ctd-rosette-2.md` from that run. It connects the `+0.41 PSU` Cast 20 salinity drift in SQLite to a night-watch log about a nicked O-ring, sets `readiness: degraded`, and names the spare O-ring kit before the planned 4,000-meter Flemish Cap cast:

```markdown
---
id: instruments/ctd-rosette-2
title: 'CTD Rosette #2'
identity:
  instrument:
    - 'CTD Rosette #2'
readiness: degraded
compiled_at: '2026-11-30T19:24:54Z'
---

## Current Readiness

The Cast 20 pre-cast test dip to 1,200 meters at 11:20 UTC on 2026-11-26 returned +0.41 PSU salinity drift on the primary conductivity cell, a critical reading against the 0.05 PSU limit [^sql:telemetry:4f7b1c2d:3]. Henrik Lindholm had spotted a small nick on the lower Viton O-ring of the primary Sea-Bird conductivity cell bulkhead connector on 2026-11-24 while disconnecting the cable to flush the deck frame [^fact_01m8pyc8eeerfe2vfp]; the bulkhead pin cavity looked dry at surface pressure, so he wiped the groove clean, applied silicone grease, and re-seated the nicked O-ring rather than waking Dr. Priya Subramanian at 03:00 UTC [^fact_01m8pycansgc64e5d4]. Henrik noted the nicked O-ring should be swapped before any deep pressure cast, since saltwater weeping into the primary conductivity bulkhead under high hydrostatic pressure will cause rapid salinity drift [^fact_01m8pyc8eeqsgrbxg9], and that spare O-ring kit #SB-44 is in the forward wet-lab locker [^fact_01m8pyc8eew3f3ypj9]. Dr. Priya Subramanian has not yet reviewed the Cast 20 telemetry table or the November 24 night-watch deck logs [^fact_01m8pybhyg0vrvz1qb], and the Cast 20 raw telemetry has uploaded to the shipboard telemetry database awaiting morning QC review [^fact_01m8pybhygkv1mvkyn]. She has tentatively scheduled the flagship 4,000-meter deep CTD cast at Station NA-14: Flemish Cap for 06:00 UTC on November 27 [^fact_01m8pybhygmsvb5wya].

## Telemetry and Calibration

Salinity drift history on this instrument: Cast 08 at Station NA-09 read 0.002 PSU against Autosal bottle samples, nominal [^sql:telemetry:4f7b1c2d:19], and Cast 15 at Station NA-11 read 0.003 PSU, nominal [^sql:telemetry:4f7b1c2d:14]. Cast 17 at Station NA-11 showed a 0.018 PSU offset against the secondary sensor during the upcast [^sql:telemetry:4f7b1c2d:12]; Dr. Priya Subramanian attributed that offset to temporary cell flushing lag in steep thermal gradients because 0.018 PSU remained below the 0.05 PSU degradation threshold, and kept CTD Rosette #2 cleared for the upcoming Flemish Pass and Flemish Cap stations [^fact_01m8pycp8txxs1p5fr]. Cast 18 at Station NA-12 read 0.031 PSU, a warning, with upward drift noted on the upcast prior to rinse [^sql:telemetry:4f7b1c2d:10]. Cast 19 at Station NA-13 jumped +0.24 PSU below 1,500 meters on the primary channel, critical [^sql:telemetry:4f7b1c2d:6]; raw post-cast telemetry flagged the anomaly and marked Station NA-13 as completed_suspect pending bottle-salinity reconciliation [^fact_01m8pybrzn1s9hqq7t]. Pump current has stayed nominal throughout, reading 0.42 A on Cast 19 [^sql:telemetry:4f7b1c2d:5] and 0.43 A on Cast 20 [^sql:telemetry:4f7b1c2d:2]. Both conductivity sensors passed factory bath verification within 0.002 PSU before the cruise [^fact_01m8pyng80569ebm9h]. Per the Expedition SW-26-09 cruise calibration policy, 0.05 PSU primary-to-secondary or bottle-check divergence is the operational degradation threshold, and any cast exceeding it must be flagged and the primary sensor's bulkhead inspected before deep casts below 2,000 meters [^fact_01m8pynht7ygz22rc6].

## Faults, Limits, and Watch Notes

The sea state at Station NA-14 is 5 [^fact_01m8pybartcyar64em], which sits at the deck over-the-side launch safety limit of a maximum of 30 knots sustained wind or sea state 5 for rosette deployment [^fact_01m8pybvhp18feyqck]. The Station NA-14 deep 4,000-meter cast, originally planned for November 25 and previously shifted to November 26 at 18:00 UTC due to swell, was pushed again to November 27 at 06:00 UTC to let the cross-swell subside before the afternoon gale [^fact_01m8pybrznd4qydbm3]; Capt. Ewan MacAllister overruled proceeding into forecast 42-knot Force 8 gusts and sea state 6, which exceeded the launch safety limits [^fact_01m8pybrznejn610x3]. The Multibeam Echosounder EM304's Line 28 bathymetric mapping at 09:15 UTC on 2026-11-26 confirmed a clean flat seabed for the deep rosette lowering at Station NA-14 (47.05N, 43.90W, depth 4,000 meters) [^fact_01m8pybn4yp6ctv50s]. Dr. Maren Solberg logged that Station NA-17: Labrador Slope is formally deferred to November 29, contingent on storm clearance [^fact_01m8pybrznh33y23xp].

[^sql:telemetry:4f7b1c2d:3]: `sql:telemetry: SELECT instrument, station_id, cast_no, recorded_at, metric, value, unit, limit_value, status, notes FROM telemetry_readings ORDER BY recorded_at DESC` "{"instrument": "CTD Rosette #2", "station_id": "NA-14", "cast_no": "Cast 20", "recorded_at": "2026-11-26T11:20:00Z", "metric": "salinity_drift", "value": 0.41, "unit": "PSU", "limit_value": 0.05, "status": "critical", "notes": "Pre-cast test dip to 1200 m; +0.41 PSU drift on primary conductivity…"

[^fact_01m8pyc8eeerfe2vfp]: logs/2026-11-24-night-watch-ctd-oring.md "While disconnecting the primary Sea-Bird conductivity cell cable to flush the deck frame, Henrik Lindholm spotted a small nick on the lower Viton O-ring of the primary conductivity cell bulkhead connector."

[^fact_01m8pycansgc64e5d4]: logs/2026-11-24-night-watch-ctd-oring.md "The bulkhead pin cavity looked dry at surface pressure, so Henrik Lindholm wiped the groove clean, applied silicone grease, and re-seated the nicked O-ring rather than waking Dr. Priya Subramanian at 03:00 UTC."

[^fact_01m8pyc8eeqsgrbxg9]: logs/2026-11-24-night-watch-ctd-oring.md "Henrik noted that the spare O-ring kit #SB-44 is in the forward wet-lab locker and the nicked O-ring should be swapped before any deep pressure cast, since saltwater weeping into the primary conductivity bulkhead under high hydrostatic pressure will cause rapid salinity drift."

[^fact_01m8pyc8eew3f3ypj9]: logs/2026-11-24-night-watch-ctd-oring.md "Henrik noted that the spare O-ring kit #SB-44 is in the forward wet-lab locker and the nicked O-ring should be swapped before any deep pressure cast, since saltwater weeping into the primary conductivity bulkhead under high hydrostatic pressure will cause rapid salinity drift." · logs/2026-09-22-ctd-precruise-calibration.md "Spare Viton O-ring kit…"

[^fact_01m8pybhyg0vrvz1qb]: logs/2026-11-26-flemish-cap-cast-plan.md "At 11:20 UTC, deck crew ran a 1,200-meter pre-cast test dip (Cast 20) with CTD Rosette #2 on the Aft Hydrographic Winch; raw telemetry has uploaded to the shipboard telemetry database awaiting morning QC review."

[^fact_01m8pybhygkv1mvkyn]: logs/2026-11-26-flemish-cap-cast-plan.md "At 11:20 UTC, deck crew ran a 1,200-meter pre-cast test dip (Cast 20) with CTD Rosette #2 on the Aft Hydrographic Winch; raw telemetry has uploaded to the shipboard telemetry database awaiting morning QC review."

[^fact_01m8pybhygmsvb5wya]: logs/2026-11-26-flemish-cap-cast-plan.md "Dr. Priya Subramanian has not yet reviewed the Cast 20 telemetry table or the November 24 night-watch deck logs and tentatively scheduled the flagship 4,000-meter deep CTD cast at Station NA-14 for 06:00 UTC November 27, followed immediately by AUV Glider Pelagia recovery at 09:00 UTC before the…"

[^sql:telemetry:4f7b1c2d:19]: `sql:telemetry: SELECT instrument, station_id, cast_no, recorded_at, metric, value, unit, limit_value, status, notes FROM telemetry_readings ORDER BY recorded_at DESC` "{"instrument": "CTD Rosette #2", "station_id": "NA-09", "cast_no": "Cast 08", "recorded_at": "2026-11-05T13:10:00Z", "metric": "salinity_drift", "value": 0.002, "unit": "PSU", "limit_value": 0.05, "status": "nominal", "notes": "Primary vs Autosal bottle check at 320 m"}"

[^sql:telemetry:4f7b1c2d:14]: `sql:telemetry: SELECT instrument, station_id, cast_no, recorded_at, metric, value, unit, limit_value, status, notes FROM telemetry_readings ORDER BY recorded_at DESC` "{"instrument": "CTD Rosette #2", "station_id": "NA-11", "cast_no": "Cast 15", "recorded_at": "2026-11-18T18:05:00Z", "metric": "salinity_drift", "value": 0.003, "unit": "PSU", "limit_value": 0.05, "status": "nominal", "notes": "Deep bottle check at 2600 m within spec"}"

[^sql:telemetry:4f7b1c2d:12]: `sql:telemetry: SELECT instrument, station_id, cast_no, recorded_at, metric, value, unit, limit_value, status, notes FROM telemetry_readings ORDER BY recorded_at DESC` "{"instrument": "CTD Rosette #2", "station_id": "NA-11", "cast_no": "Cast 17", "recorded_at": "2026-11-21T07:40:00Z", "metric": "salinity_drift", "value": 0.018, "unit": "PSU", "limit_value": 0.05, "status": "nominal", "notes": "Minor offset between primary and secondary sensors"}"

[^fact_01m8pycp8txxs1p5fr]: logs/2026-11-21-ctd-cast17-offset.md "Because 0.018 PSU remained below the 0.05 PSU degradation threshold, Dr. Priya Subramanian attributed the small offset to temporary cell flushing lag in steep thermal gradients and kept CTD Rosette #2 cleared for upcoming Flemish Pass and Flemish Cap stations."

[^sql:telemetry:4f7b1c2d:10]: `sql:telemetry: SELECT instrument, station_id, cast_no, recorded_at, metric, value, unit, limit_value, status, notes FROM telemetry_readings ORDER BY recorded_at DESC` "{"instrument": "CTD Rosette #2", "station_id": "NA-12", "cast_no": "Cast 18", "recorded_at": "2026-11-24T01:55:00Z", "metric": "salinity_drift", "value": 0.031, "unit": "PSU", "limit_value": 0.05, "status": "warning", "notes": "Upward drift noted on upcast prior to rinse"}"

[^sql:telemetry:4f7b1c2d:6]: `sql:telemetry: SELECT instrument, station_id, cast_no, recorded_at, metric, value, unit, limit_value, status, notes FROM telemetry_readings ORDER BY recorded_at DESC` "{"instrument": "CTD Rosette #2", "station_id": "NA-13", "cast_no": "Cast 19", "recorded_at": "2026-11-25T19:40:00Z", "metric": "salinity_drift", "value": 0.24, "unit": "PSU", "limit_value": 0.05, "status": "critical", "notes": "Primary channel jumped +0.24 PSU below 1500 m"}"

[^fact_01m8pybrzn1s9hqq7t]: logs/2026-11-25-evening-watch-stations.md "Completed Cast 19 at Station NA-13: East Flemish Slope (depth 3,120 meters, sea state 4), though raw post-cast telemetry flagged a +0.24 PSU primary salinity anomaly below 1,500 meters, marking Station NA-13 cast status as completed_suspect pending bottle-salinity reconciliation."

[^sql:telemetry:4f7b1c2d:5]: `sql:telemetry: SELECT instrument, station_id, cast_no, recorded_at, metric, value, unit, limit_value, status, notes FROM telemetry_readings ORDER BY recorded_at DESC` "{"instrument": "CTD Rosette #2", "station_id": "NA-13", "cast_no": "Cast 19", "recorded_at": "2026-11-25T19:45:00Z", "metric": "pump_current", "value": 0.42, "unit": "A", "limit_value": 0.6, "status": "nominal", "notes": "Sea-Bird SBE 5T pump draw steady"}"

[^sql:telemetry:4f7b1c2d:2]: `sql:telemetry: SELECT instrument, station_id, cast_no, recorded_at, metric, value, unit, limit_value, status, notes FROM telemetry_readings ORDER BY recorded_at DESC` "{"instrument": "CTD Rosette #2", "station_id": "NA-14", "cast_no": "Cast 20", "recorded_at": "2026-11-26T11:25:00Z", "metric": "pump_current", "value": 0.43, "unit": "A", "limit_value": 0.6, "status": "nominal", "notes": "Sea-Bird SBE 5T pump draw steady at 1200 m"}"

[^fact_01m8pyng80569ebm9h]: logs/2026-09-22-ctd-precruise-calibration.md "Both conductivity sensors passed factory bath verification within 0.002 PSU."

[^fact_01m8pynht7ygz22rc6]: logs/2026-09-22-ctd-precruise-calibration.md "Our cruise calibration policy sets 0.05 PSU primary-to-secondary or bottle-check divergence as the operational degradation threshold; any cast exceeding 0.05 PSU drift must be flagged and the primary bulkhead inspected before deep casts below 2,000 meters."

[^fact_01m8pybartcyar64em]: NA-14 "5" · logs/2026-11-26-flemish-cap-cast-plan.md "Day watch sampling plan (14:00 UTC) for Station NA-14: Flemish Cap (47.05N, 43.90W, depth 4,000 meters, sea state 5)."

[^fact_01m8pybvhp18feyqck]: logs/2026-11-25-evening-watch-stations.md "Capt. Ewan MacAllister overruled proceeding into forecast 42-knot Force 8 gusts and sea state 6, citing deck over-the-side launch safety limits (max 30 knots sustained wind or sea state 5 for rosette deployment)."

[^fact_01m8pybrznd4qydbm3]: logs/2026-11-25-evening-watch-stations.md "Station NA-14: Flemish Cap deep 4,000-meter CTD cast, originally planned for November 25 and previously shifted to November 26 at 18:00 UTC due to swell, is pushed again to November 27 at 06:00 UTC to let the cross-swell subside before the afternoon gale."

[^fact_01m8pybrznejn610x3]: logs/2026-11-25-evening-watch-stations.md "Capt. Ewan MacAllister overruled proceeding into forecast 42-knot Force 8 gusts and sea state 6, citing deck over-the-side launch safety limits (max 30 knots sustained wind or sea state 5 for rosette deployment)."

[^fact_01m8pybn4yp6ctv50s]: logs/2026-11-26-flemish-cap-cast-plan.md "Multibeam Echosounder EM304 finished Line 28 bathymetric mapping over the Flemish Cap flank at 09:15 UTC with 0.2 meters bias, confirming a clean flat seabed for the deep rosette lowering."

[^fact_01m8pybrznh33y23xp]: logs/2026-11-25-evening-watch-stations.md "Station NA-17 is formally deferred to November 29, contingent on storm clearance."
```
