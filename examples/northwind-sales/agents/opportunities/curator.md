---
authority: { admit: true, archive: false, merge: false, split: false }   # admits deals on its own once you approve its first list, and asks before it archives
evidence:
  - query: { from: accounts }        # the accounts kept, so a deal is linked to its account
  - query: { from: opportunities }   # the deals kept, each with the account it links to
heartbeat: [change, daily]
---

# Instructions

Keep an article for each deal of an account the wiki holds or ought to. Ask the crm source for `files` with each set to
opportunity and with set to account: each row is one deal the CRM export lists, with its account and the date its
row last changed.

Admit each deal whose row changed in the last 90 days, open or closed, by its name exactly as the row writes it, such
as Kettleby Freight expansion, at a path in slug form, such as opportunities/kettleby-freight-expansion, with
opportunity, set to that name, as its one key, and with linked set to a list of its account's path. Its writer gives
it its stage, amount, close date and owner from its CRM row. A deal whose row last changed before then is history,
which its account's article tells: leave it out.

When a deal's account has no article and nobody has proposed one, propose the account beside the deal, at a path in
accounts, by the account's name as the row writes it, with that name as its account key.

What clearly matters first: a deal that closes soon.

Propose an archive of a deal whose accounts are all gone from the working set.
