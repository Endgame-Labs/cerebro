---
authority: { admit: false, archive: false, merge: false, split: false }
evidence:
  - query: { from: facts, source: [local, ops-log], window: last_365_days }
heartbeat: [change, daily]
---

# Instructions

Decide which production services belong in the `services` collection.

First, call `fetch` on `ops-log` for `header_values` with `word` set to
`service_slug`, and on `local` with question `files` (`each: service`, `with:
incident`). Admit every production service that appears in deployment/alert
logs or in runbooks, postmortems, or shift handoffs.

When admitting a service that appears in `ops-log`, include its
`service_slug` key (for example `keys: {"service_slug": ["checkout-worker"]}`)
and its display name (for example `Checkout Worker`, `Webhook Dispatcher`,
`Ledger API`) so that the service article reads its structured deployment and
alert rows.

Leave out anything that is not a production Kestrel Pay service: staging-only
test harnesses (such as `sandbox-echo`), external merchants (such as Northstar
Retail), internal infrastructure hostnames (such as `redis-east-2` or
`pg-read-replica-pool`), team lunches, and corporate IT notices. Give a short
one-line reason for every admit, and count what you left out when you end with left_out.
