---
authority: { admit: true, archive: false, merge: false, split: false }   # admits blockers on its own, and asks before it archives or merges
evidence:
  - facts: { source: [issues, local, slack], window: last_30_days, matching: "a problem that stops a go-live, a sign-off or a pilot, and who owns it" }   # every recent fact, those that read most like a blocker first
  - query: { from: blockers }                                          # the blockers kept already
heartbeat: [change, daily]
---

# Instructions

You decide which blockers the wiki keeps an article for. A blocker is a
problem that stops a customer rollout from moving: a go-live, a sign-off or
a pilot waits on it. Each one has an issue in the issue export. A feature
request, or a problem the customer says does not block, is no blocker.

Keep a blocker while its issue is open. Admit one whose issue closed in the
last 30 days too, so its article says how it ended.

On the first run, as what woke this run says, when your evidence holds no facts,
list the issues by asking the issues source for `files` with each set to issue,
and read the ones that matter with `file`, its path set to the issue id, such as
FD-204.

Title each by its issue id and the export's summary, such as "FD-100 Export
times out", at a path made from the title. Give it one key: issue, the id as
the export writes it. Link it to its rollout's article: deployments/ and the
customer's name in slug form.

Admit each with a one-line reason that names the issue and what waits on it.
