---
authority: { admit: true, archive: false, merge: false, split: false }   # admits runbooks on its own, and asks before it archives or merges
evidence:
  - facts: { source: runbooks }      # every runbook, whatever its date
  - query: { from: runbooks }        # the runbooks kept already
  - query: { from: integrations }    # the integrations kept, to link each runbook to
heartbeat: [change, daily]
---

# Instructions

You decide which runbooks the wiki keeps an article for: one for each how-to
the team wrote under runbooks/. Title each in a few words that say what it
is for, and give it one key: file, the runbook's path as the runbooks source
gives it.

Ask the runbooks source for header_values with word file to see the paths,
and with word integration to see the system each runbook's Integration: line
names. Link a runbook that names a system to that system's article: its path
as your evidence lists it, or else integrations/ and the system's name, as
the line writes it, in slug form.

Admit each with a one-line reason.
