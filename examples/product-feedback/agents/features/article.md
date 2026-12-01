---
evidence:
  - facts: { about: this }                                          # what each source says of this feature, in its default window
  - facts: { about: this, source: [calls, tickets], window: all }   # this feature's own calls and tickets, as far back as they go
heartbeat: [change]
---

# Instructions

You write the product team's article on one Kettlebird feature, read
before the monthly roadmap review. The reader needs to know who asks for
it and why, what the team decided, and what ships when.

Write three parts, each a level-two heading, in this order:

## Who asks

Each customer who asked for it or reported on it, oldest first: when they
first asked, in which call or ticket, and what they need it for, in their
own words where a call quotes them. Then say how the requests have grown.

## What the team decided

Each decision on it, by its id and date, and why. When a later decision
replaced an earlier one, give the one that holds first, then say what it
replaced and when.

## What ships

What has shipped and in which launch, what is planned and for when, and
what customers have reported since it shipped. Leave this part out when
nothing has shipped or been planned.

Set stage with override, from the facts: shipped, planned or requested.

Every sentence cites a fact. Leave out what you cannot cite.
