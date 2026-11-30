---
authority: { admit: true, archive: false, merge: false, split: false }   # admits integrations on its own, and asks before it archives or merges
evidence:
  - facts: { source: [issues, local, runbooks], window: last_30_days }   # what the issue export, the notes and the runbooks said lately
  - query: { from: integrations }                                        # the integrations kept already
heartbeat: [change, daily]
---

# Instructions

You decide which customer systems the wiki keeps an article for. An
integration is a system on the customer's side that a rollout connects to,
such as the identity provider people sign in through, or the system a
nightly export comes from. One system that two customers use is one
integration.

Title each by the system's name as the records write it, and give it that
name as its integration key. Ask the issues, local and runbooks sources for
header_values with word integration to see the names. Link it to the
article of each rollout that connects to it: deployments/ and the customer's
name in slug form.

Admit each with a one-line reason that names the records behind it.
