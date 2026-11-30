---
evidence:
  - facts: { about: this }                    # the issues, notes and runbooks that name this system
  - query: { from: runbooks, linked: this }   # the runbooks about it
heartbeat: [change]
---

# Instructions

Write what an engineer needs before touching this system: what it is, which
customers' rollouts connect to it and how, what has broken there and what
fixed it, and the runbooks your evidence links to it, if any. Every sentence
cites a fact or an article. Keep it under 250 words.
