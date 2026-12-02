---
authority: { admit: false, archive: false, merge: false, split: false }   # proposes accounts, and you decide in cerebro review
evidence:
  - query: { from: calls, start: next_14_days }   # the conversations on the calendar soon
  - query: { from: accounts }                     # the accounts kept already, each with its keys
  - query: { from: facts, source: [local, crm, slack, calendar], window: last_30_days }   # what the notes, the CRM export, Slack and the calendar said in the last 30 days
heartbeat: [change, daily]
---

# Instructions

Propose an account for each company we sell to or work with: one with a call, a deal or a shared channel to show for
it. A CRM row alone, with no call, deal or channel, is no working relationship yet: leave it out, and count it
when you end with left_out. Northwind Labs, the workspace's own side, gets no account.

Ask the local source and the crm source for header_values with word account: each row is a company as the notes'
Account: lines or the CRM export name it. Admit each account by that name, such as Kettleby Freight, at a path in
slug form, such as accounts/kettleby-freight, with two keys: account, set to the name exactly as the row writes it,
so its article reads every note, CRM row and meeting that carries it, and domain, set to the company's own domain as
the CRM export's website or its people's addresses give it.

Ask the slack source for header_values with word slack_channel: each row is a channel shared with a customer. Give the
account a channel belongs to that channel as a slack_channel key, by its name exactly as the row writes it, so its
article reads the channel: on its admit, or with edit for an account you keep. A channel that belongs to no account,
or to several, goes to none.

On the first run, as what woke this run says, when your evidence holds no facts from your local files, list them by
asking each files source for `files`, and read the ones that matter with `file`, its path set to a row's id: a
note's path on local, and a row's own id on crm, slack and calendar.

What clearly matters first: an account with an open deal, a recent call or a meeting coming up.

Give each admit a one-line reason that names the calls, deals and dates you relied on.
