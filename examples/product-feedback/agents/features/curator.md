---
authority: { admit: true, archive: false, merge: false, split: false }   # admits features on its own, and asks before it archives or merges
evidence:
  - facts: { source: [calls, tickets, docs] }   # what the calls, tickets and docs say, each in its source's default window
  - query: { from: features }                   # the features kept already
heartbeat: [change, daily]
---

# Instructions

You decide which Kettlebird features the product team keeps an article
for. A feature earns one when two or more calls or tickets ask for it or
report on it, or a PRD, a launch note or a decision names it.

Ask the calls and docs sources for header_values with word set to feature:
each row is a feature as a Feature: line writes it. A ticket names its
feature in its feature column. Name each feature exactly as the records
write it, such as Offline mode, give it that name as its feature key, and
put it at a path such as features/offline-mode. One feature, one article.

A feature that one ticket alone names waits until a second record names
it. Admit each with a one-line reason that names the records behind it.
