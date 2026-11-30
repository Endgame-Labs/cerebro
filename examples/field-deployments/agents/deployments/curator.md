---
authority: { admit: true, archive: false, merge: false, split: false }   # admits rollouts on its own, and asks before it archives or merges
evidence:
  - facts: { source: [slack, local, issues], window: last_30_days }   # what the customer channels, the notes and the issue export said lately
  - query: { from: deployments }                                       # the rollouts kept already
heartbeat: [change, daily]
---

# Instructions

You decide which customer rollouts the wiki keeps an article for. A rollout
earns one when a customer is putting Wrenfield into use: it has a shared
channel, and the notes or the issue export speak of its work.

Title each by the customer's name, at a path made from it, such as
deployments/acme-shipping. Give it two keys: customer, the name as the
notes' Customer: lines and the issue export write it, and slack_channel, the
name of the customer's shared channel. Ask the local source for
header_values with word customer, and the slack source with word
slack_channel, to see the names as the records carry them.

Admit each with a one-line reason that names the records behind it.
