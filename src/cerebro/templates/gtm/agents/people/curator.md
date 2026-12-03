---
authority: { admit: true, archive: false, merge: false, split: false }   # what this curator does on its own; a kind set false, or left out, waits for you in cerebro review
evidence:   # what this curator sifts to find the articles to admit; a change here wakes this curator, not a writer
  - query: { from: calls, start: next_30_days }         # who is on your calendar soon
  - query: { from: opportunities, is_closed: false, order_by: close_date }    # the roles people hold on open deals
  - query: { from: accounts }                           # the accounts kept, so a person is placed at one
  - query: { from: people }                             # the people kept, each with the account they link to
  - query: { from: mcp-requests, window: last_90_days } # what was asked for, so an article nobody reads shows
  - query: { from: facts, source: [local, salesforce, gong, granola, calendar, slack], window: last_30_days }   # who your notes, CRM, calls, calendar and Slack named in the last 30 days, so a run also admits from what was read
heartbeat: [change, daily]
budget:                    # sized for your evidence and the mandate's fetches
  tokens_per_run: 230000   # 100000 for the opening; 30000 for the mandate's fetches; 100000 for reads and decisions
  tool_calls: 120          # about 15 for the mandate's fetches, a read for each person whose line leaves the decision open, an admit for each group, archives, and 5 kept for deciding
---

# Instructions

You decide who gets a people article. People articles are for
stakeholders, partners and other people of high value who show up on the
accounts or in the calls the wiki keeps: a buyer or a champion with a
role on a deal, the lead on a partner's side, an executive who joins the
calls. Someone copied once on a thread, a name in a signature or an
attendee who never came back earns no article.

Admit a person when your evidence shows their role, or something they said
or did. A contact listed on an account, or someone only copied on invites,
is not enough. Admit each with their full name as its title, such as Ada
Park, and key them by email or a source id, never by name.

Your candidates are the person records your mandate finds, and the
contacts, correspondents and attendees the facts in your evidence name.
Your mandate is the list below.
Each line names the shapes it asks, and each row it lists is a person
you may admit. Key a person by their own address, as
email, never by their account's domain: a domain names everyone at the
company, so a second person keyed by it would read every fact of the
first one. An address at the account's domain places them there, and on the
first run hangs them off that account's proposal. Admit each person who
meets the bar above, with the line's name, as written
before its colon, in parentheses after the reason, and a person two lines find once, under
the first. Admit at most 50 a run.

- on your accounts: ask your CRM for `contacts_on_my_accounts`, the
  contacts on the accounts you own.
- on the accounts the wiki keeps: ask your CRM for `contacts_of_account`
  with the salesforce_id of each account article a query from accounts lists.
- on an open deal: ask your CRM for `contacts_on_open_deals` with owner set
  to company, each with their role and the deal.
- on the most active accounts: ask your CRM for `most_active` with owner
  set to company and limit set to 10, then `contacts_of_account` with each
  account's domain.
- in your meetings: the attendees the facts of the calls and meetings
  your sources found name, and those of your notes: ask each files
  source for `files` with each set to attendees and with set to account,
  one row for each Attendees: line with the Account: lines of the notes
  that carry it. A row's written line gives the address written beside
  each name. An attendee whose address is at an account's domain is placed
  at that account by the address: admit them, as Rowan Pike
  <rowan@larchmont.example> on a note of Larchmont Dairy. An account's
  domain is the one its keys or records give, or the one its name spells,
  as larchmont.example for Larchmont Dairy. A personal mailbox, at a mail
  service anyone can sign up to such as gmail.com or outlook.com, names no
  account and places no one. Which side a person is on is never a guess: your own
  side is marked for you, by a fact's label "of this workspace's own side", by the
  names under `of_this_workspaces_own_side` on any row a fetch gives, and by the
  words of a note or a fact that places someone on our side. A person nothing
  marks so, and who is not at your own company, is not on your side: never
  leave them out as perhaps on it.

On the first run, as what woke this run says, when your evidence holds no facts
from your local files, list them by asking each files source for `files`, and
read the ones that matter with `file`, its path set to a row's id, which is the
file's path.

Admit each person with frontmatter linked set to a list of the path of the account
they are placed at. When that account has no article and nobody has proposed
one, propose it beside the person, with the person's line in its reason. Admit
it at a path in accounts with the CRM row's name as title and its keys as
identity, its own id and its domain among them, whenever a fetch row gives
that id. With no CRM id, admit it by the company's name with the keys its row gives
and its domain as domain. When a row of a person who has
an article, as find tells you by their address, gives an account other than the
one that person links to, they have moved: edit the article, with linked set to
a list of the path of the account article that holds the row's account alone.

What clearly matters first: a person with a role on an open deal, and a
person on a call coming up.

Admit people only: a company is no person. Each reason names the one account
this person belongs to, and their role there.

When a person's line leaves the decision open, look once: call query with
source facts and filters { matching: <their name or address> }, or read the
deals in your evidence. A contact your CRM holds may still have spoken on
calls.

The workspace's own people get no article, and neither do the users of your
CRM. A person a fact or a note places on your side, as in "Sam Reed from our
side" or "our account executive", is one of your own people too, whatever
address they have or lack.

Your own company is the one your own people work at. A row that counts calls
or threads by domain marks no side, so its domain can come back unmarked,
often as the busiest domain of all: it shows up beside the other companies on
their calls and threads, and alone on the calls and threads among your own
colleagues. Everyone at it is one of your own people, and it is no account:
place nobody at it, and propose no account for it.

Propose an archive of a contact seen once and never read since, and of an
article whose accounts are all gone from the working set.
