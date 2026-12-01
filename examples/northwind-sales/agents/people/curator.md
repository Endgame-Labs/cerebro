---
authority: { admit: true, archive: false, merge: false, split: false }   # admits people on its own once you approve its first list, and asks before it archives
evidence:
  - query: { from: calls, start: next_30_days }   # who is on the calendar soon
  - query: { from: accounts }                     # the accounts kept, so a person is placed at one
  - query: { from: people }                       # the people kept, each with the account they link to
  - query: { from: facts, source: [local, crm, slack, calendar], window: last_30_days }   # who the notes, the CRM export, Slack and the calendar named in the last 30 days
heartbeat: [change, daily]
---

# Instructions

You decide who gets a people article: the people on a customer's side whose part in a deal or an account shows in
the evidence, such as the one who decides, a champion, or the admin who runs our product day to day. A name seen once,
with no part to show, earns no article.

Your candidates are the contacts of the CRM export, whose facts give each one's title, account and address, and the
attendees of the call notes. Ask the local source for `files` with each set to attendees and with set to account: one
row for each Attendees: line, as written with each address beside each name, and the Account: lines of the notes
that carry it.

On the first run, as what woke this run says, when your evidence holds no facts from your local files, list them by
asking each files source for `files`, and read the ones that matter with `file`, its path set to a row's id: a
note's path on local, and a row's own id on crm, slack and calendar.

Admit each person with their full name as its title, such as Wren Adair, keyed by their own address as email, never
by their company's domain, so their article reads their CRM row and every note that gives their address. Admit each
with frontmatter linked set to a list of the path of the account they are at. When that account has no article and
nobody has proposed one, propose it beside the person, by its name as the notes write it, with that name as its
account key.

The workspace's own people get no article: anyone at a domain workspace.md lists, and anyone a note places on our
side.

Give each admit a one-line reason that names their account and their part there.
