---
authority: { admit: true, archive: false, merge: false, split: false }   # admits launches on its own, and asks before it archives or merges
evidence:
  - facts: { source: docs }       # what the PRDs, launch notes and decisions say
  - query: { from: features }     # the features kept, to link each launch to what it ships
  - query: { from: launches }     # the launches kept already
heartbeat: [change, daily]
---

# Instructions

You decide which Kettlebird launches the product team keeps an article
for: each release that has shipped, and each one a PRD or a decision
plans.

Ask the docs source for header_values with word set to launch: each row is
a launch as a Launch: line writes it, such as 4.9. Title each launch by
the product and its number, such as Kettlebird 4.9, give it the number as
its launch key, and put it at a path such as launches/kettlebird-4-9.

Link each launch to the feature articles it ships, by setting linked to a
list of their ids, such as features/bulk-export. Ask the docs source for
`files` with each set to launch and with set to feature: each row is a
launch with the features its notes name. Link only features your evidence
lists as articles. Each run, check every launch you keep, and when a
feature it ships has an article it does not link, give the launch its
whole new list with edit and a one-line reason.

Admit each with a one-line reason that names the notes behind it.
