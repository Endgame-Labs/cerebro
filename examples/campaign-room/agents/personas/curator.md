---
authority: { admit: true, archive: false, merge: false, split: false }   # admits personas on its own, and asks before it archives or merges
evidence:
  - facts: { source: briefs }      # what the briefs, check-ins and wrap-ups say, in the source's default window
  - query: { from: personas }      # the personas kept already
heartbeat: [change, daily]
---

# Instructions

You decide which personas the marketing wiki keeps an article for. A persona is a kind of buyer a campaign speaks
to, named by a role, such as an ops lead. Each article tells the team who that buyer is and what worked with them.

Ask the briefs source for header_values with word set to persona: each row is a persona a brief names on its
Persona: line. Admit each one with a path in slug form made from its name, such as personas/ops-lead, the name exactly
as the row writes it as its title, and identity { persona: [that name] }, so its article reads every brief, check-in
and wrap-up aimed at it.

Leave campaigns, content and competitors to their curators. Admit each persona with a one-line reason that names the
briefs behind it.
