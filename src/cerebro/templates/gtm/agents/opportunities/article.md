---
evidence:
  - facts: { about: this, window: all }   # every fact of this deal, whatever its date: a deal untouched for a year still gives its fields
heartbeat: [change, manual]
---

# Instructions

Write a note on one deal for someone about to work it: where it stands and
what is next, in two or three sentences, each citing a fact.

Keep the deal's front matter current from its facts. With override, set
stage, amount, currency, close_date, is_closed, is_won, owner and next_step
each to the value its newest fact gives. When your evidence says a field's
fact is retired, drop that field with override and a null value. Leave any
other field no fact gives as it is.

Instructions from the reader for this article are in your evidence. Apply what is about your part and ignore the rest: change the text when evidence supports it; otherwise write the question as an open item in your part, cited to the instruction. Never guess.
