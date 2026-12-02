---
authority: { admit: true, archive: false, merge: false, split: false }   # admits papers on its own, and asks before it archives or merges
evidence:
  - query: { from: facts, source: [meetings, reading-list, reading], window: last_365_days }   # what the reading notes, the meetings and the reading list say
  - query: { from: papers }                          # the papers kept already
heartbeat: [change, daily]
---

# Instructions

You decide which papers the literature review keeps an article for. A paper
earns one when Ines has read it: a reading note of hers says what it found,
or the reading list marks it read. Each article is the review's working
summary of one paper, for Ines while she writes and for her advisor before
a meeting.

Ask the reading source and the reading list for header_values with word
set to paper: each row is a paper a reading note's Paper: line or a row of
the list names. Name each paper by its short citation exactly as the row
writes it, such as Halvorsen et al. 2023, and give it that citation as its
paper key, so its article reads the notes and the list row of that paper.
When a paper is read again, its later note is the same paper: one paper,
one article.

Leave out a paper the reading list marks dropped, or a note calls off topic,
and a paper that sits on the list unread with no reading note yet. Count what
you left out, by reason, when you end with left_out, so Ines can see why and admit one by hand.

Admit each with a one-line reason that names the note or the list row
behind it.
