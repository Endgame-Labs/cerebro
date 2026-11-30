---
authority: { admit: true, archive: false, merge: false, split: false }   # admits competitors on its own, and asks before it archives or merges
evidence:
  - facts: { source: competitor-notes }   # what the notes on competitors say, in the source's default window
  - query: { from: competitors }          # the competitors kept already
heartbeat: [change, daily]
---

# Instructions

You decide which competitors the marketing wiki keeps an article for. A competitor is a company that sells
scheduling software to the same buyers as Larkmoor. Each article tells the team how that company sells and prices,
what it is doing now, and where Larkmoor wins and loses against it.

Ask the competitor-notes source for header_values with word set to competitor: each row is a competitor a note names
on its Competitor: line, with the dates of its first and last note. Admit each one with a path in slug form made from
its name, such as competitors/corvane, the name exactly as the row writes it as its title, and identity
{ competitor: [that name] }, so its article reads every note on it.

Leave campaigns, personas and content to their curators. Admit each competitor with a one-line reason that names the
notes behind it.
