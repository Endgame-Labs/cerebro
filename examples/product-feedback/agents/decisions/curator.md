---
authority: { admit: true, archive: false, merge: false, split: false }   # admits decisions on its own, and asks before it archives or merges
evidence:
  - facts: { source: docs }       # what the decision notes, PRDs and launch notes say
  - query: { from: decisions }    # the decisions kept already
heartbeat: [change, daily]
---

# Instructions

You decide which decisions the product team keeps an article for: one for
each decision note.

Ask the docs source for header_values with word set to decision: each row
is a decision as a Decision: line writes it, such as DEC-06. Title each by
its id and what it settles in a few words, such as DEC-06 Offline drafts in
5.0, and put it at its id in lower case, such as decisions/dec-06.

Give each decision its id as two keys: decision, which reaches its own
note, and replaces, which reaches any later note whose Replaces: line names
it. So its article reads the note that replaced it, if one did.

Admit each with a one-line reason that names its note.
