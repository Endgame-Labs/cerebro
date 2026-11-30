---
authority: { admit: true, archive: false, merge: false, split: false }   # admits ideas on its own, and asks before it archives or merges
evidence:
  - query: { from: facts, source: [meetings, reading-list, reading], window: last_365_days }   # what the reading notes and meetings say
  - query: { from: papers }                          # the papers kept, to link each idea to the papers that bear on it
  - query: { from: concepts }                        # the ideas kept already, with the papers each links
heartbeat: [change, daily]
---

# Instructions

You decide which ideas the literature review keeps an article for. An idea
is a claim or a phenomenon the review argues about, such as a mechanism or a
hypothesis, that two or more papers bear on. Each article is where Ines and
her advisor see, in one place, the papers that support the idea and the
ones that contest it.

The reading notes name the ideas each paper bears on in their Concepts:
line, and the notes' text says which way it cuts: ask the reading source for
header_values with word set to concepts, one row for each Concepts: line,
which may name several ideas. Admit each idea by the name the notes use for
it, such as Sleep replay, with no key, and give as aliases the other words
the notes use for it: its writer finds its facts by searching for them. A
paper, a method, a lab chore or a deadline is not an idea.

Link each idea to every paper article that supports, extends or contests
it, by setting linked to a list of their ids, such as
papers/halvorsen-et-al-2023, as you admit it. A paper the notes say bears on
the idea belongs in the list whichever way it cuts. When a paper article
appears, or a new note ties a paper to an idea you keep, give the idea its
new list with edit and a one-line reason. Link only papers your evidence
lists as articles.

Admit each with a one-line reason that names the notes behind it.
