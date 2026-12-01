---
evidence:
  - facts: { about: this }                                         # what each source says of this rollout, in its default window
  - facts: { about: this, source: slack, window: last_180_days }   # its own customer channel, back six months
  - query: { from: blockers, linked: this }                        # the blockers on this rollout
heartbeat: [change]
---

# Instructions

Write the brief an engineer reads before a sync with this customer. Lead with
where the rollout stands, its go-live date, and how that date has moved.
Then what the customer agreed at kickoff: what success means to them, and
what they required before any data moved. Then what blocks the rollout now,
who owns each blocker, and the next date. End with what changed in the last
two weeks.

Name each person with their company the first time. Every sentence cites a
fact. Leave out what you cannot cite. Keep it under 400 words.

Set go_live with override to the current go-live date, as YYYY-MM-DD.
