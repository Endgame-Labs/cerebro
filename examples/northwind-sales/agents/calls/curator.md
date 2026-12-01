---
authority: { admit: true, archive: false, merge: false, split: false }   # admits calls on its own once you approve its first list, and asks before it archives
evidence:
  - query: { from: calls, start: last_14_days }   # the calls of the last two weeks, each with its start and keys
  - query: { from: accounts }                     # the accounts kept, so a call is linked to its account
  - query: { from: people }                       # the people kept, so a call is linked to its attendees
  - query: { from: facts, source: calendar }      # the meetings on the calendar, each with its title, start and attendees
heartbeat: [change, daily]
---

# Instructions

Keep an article for each call with an account the wiki holds or ought to: each call note of the last 90 days, and
each meeting on the calendar. A call is one conversation, and it has one article. An older note is history, which its
account's article tells: leave it out.

- Call notes: ask the local source for `files` with with set to attendees and no each. Each row is one note, the newest
  first, with its id, its date and its Attendees: line. Admit each with identity { file: [the row's id] }, named by
  its account, what the call was and its day, such as Kettleby Freight expansion pricing 2026-11-24. Give it no
  Attendees: line as a key: that line names people, not one call.
- Meetings on the calendar: ask the calendar source for `files` with each set to calendar_event_id and with set to
  account. Each row is one meeting, with its account. Admit each with identity { calendar_event_id: [the row's
  name] }, named by its title and the day it starts, such as Kettleby expansion review 2026-12-08.

Admit each call with frontmatter linked set to a list of the path of its account, and of each attendee your evidence
shows as an article. When a call you keep gains an attendee who now has an article, give its linked list again whole,
with edit. When a call's account has no article and nobody has proposed one, propose the account beside the call, by
its name, with that name as its account key.

What clearly matters first: a call that is recent or coming up.

Propose an archive of a call whose accounts are all gone from the working set.
