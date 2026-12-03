"""Grounding scores each sentence against what it cites and marks the weak ones: it never cuts a word."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from cerebro.article import Article, Compilation, Identity, body
from cerebro.budget import BudgetSpent, CallRefused
from cerebro.facts import Fact, Quote
from cerebro.fakes import FakeDecider
from cerebro.ground import AGAIN, Editor, Judge, fields_of, split_sentences
from cerebro.models import Decision, DecisionError, DecisionTooLarge, DecisionUnread, Question

DATA = Path(__file__).parent / "data" / "ground"
SENTENCES = json.loads((DATA / "sentences.json").read_text(encoding="utf-8"))
FACT = Fact("f_1", "Alder renews in March.", "Alder", "", "2026-10-08T15:00:00Z", "local", "local/calls/alder.md",
            [Quote("We renew in March.", "Ines Calder", "2026-10-08T15:00:00Z",
                   paragraph="Ines Calder: Thanks for making time. We renew in March.")])


def found(ids: list[str]) -> dict[str, dict[str, Any]]:
    return {id: fields_of(id, None, FACT) or {} for id in ids if id == FACT.id}


def editor(decider: Any, **kwargs: Any) -> Editor:
    records = lambda ids: {id: {"title": "Alder check-in"} for id in ids if id == FACT.record}
    return Editor(Judge(decider, "things/alder", "A workspace for one team.", "2026-10-25", records), found, **kwargs)


@pytest.mark.parametrize("case", SENTENCES["cases"], ids=lambda c: c["name"])
def test_a_paragraph_splits_into_sentences_as_its_case_expects(case: dict[str, Any]) -> None:
    found_ = split_sentences(case["text"])
    assert [s.text for s in found_] == case["want"]
    assert all(case["text"][s.start:s.end] == s.text for s in found_)


TEXT = """Alder renews in March [^f_1]. Alder signs for ten years [^f_1].

## Where it stands

| Thing | State |
| --- | --- |
| Renewal | March [^f_1] |
| Term | ten years [^f_1] |

> Ines Calder: "Renovamos en marzo." [^f_1]

<!-- Alder signs for ten years [^f_1]. -->

Held for ten years [^f_1]
=====

**For ten years:**

| Term | ten years [^f_1] |

Write `[^unsupported]` as code. Run `make ten years. Then ship` now [^f_1].

## Signed for ten years [^f_1]

```yaml
term: ten years
```
"""
MARKED = TEXT.replace("ten years [^f_1].", "ten years [^f_1].[^unsupported]").replace(
    "now [^f_1].", "now [^f_1].[^unsupported]").replace(
    "ten years [^f_1] |", "ten years [^f_1][^unsupported] |").replace(
    "ten years\n```\n", "ten years\n```\n[^unsupported]\n").replace("years:**", "years:**[^unsupported]")


class Weak(FakeDecider):
    """Scores made up each sentence that holds `words`, and backs the rest."""

    def __init__(self, words: str):
        super().__init__()
        self.words = words

    def decide(self, state: Any, questions: dict[str, Question]) -> Decision:
        self.answers = {s["id"]: 0 for s in state["passage"] if self.words in s["sentence"]}
        return super().decide(state, questions)


def test_each_line_a_reader_sees_under_the_floor_lands_whole_with_one_mark_after_it_and_nothing_else_moves() -> None:
    assert editor(Weak("ten years")).marked(TEXT) == MARKED  # a row, a comment, a label and a fence, never a heading
    copied = MARKED + "[^unsupported]: Not fully backed by the facts it cites.\n"
    assert editor(FakeDecider()).marked(copied) == TEXT  # a mark a later score does not call for comes off


CODE = {  # code as CommonMark reads it, and the text as it lands: no mark inside code, and none after an open fence
    "1.  Step one [^f_1].\n\n    ```yaml\n    term: ten years\n    ```\n2.  Step two [^f_1].\n":
        "1.  Step one [^f_1].[^unsupported]\n\n    ```yaml\n    term: ten years\n    ```\n    [^unsupported]\n"
        "2.  Step two [^f_1].[^unsupported]\n",
    "Run this [^f_1].\n\n        make ten years. Then ship.\n\nDone [^f_1].\n":
        "Run this [^f_1].[^unsupported]\n\n        make ten years. Then ship.\n[^unsupported]\n\nDone [^f_1].[^unsupported]\n",
    "> Run this [^f_1].\n>\n> ```\n> term: ten years\n> ```\n\nDone [^f_1].\n":
        "> Run this [^f_1].[^unsupported]\n>\n> ```\n> term: ten years\n> ```\n> [^unsupported]\n\nDone [^f_1].[^unsupported]\n",
    "Run this [^f_1].\n\n```yaml\nterm: ten years\n": "Run this [^f_1].[^unsupported]\n\n```yaml\nterm: ten years\n",
    "Run this [^f_1].\r\n\r\n```yaml\r\nterm: ten years\r\n```\r\nDone [^f_1].\r\n":
        "Run this [^f_1].[^unsupported]\r\n\r\n```yaml\r\nterm: ten years\r\n```\r\n[^unsupported]\r\n"
        "Done [^f_1].[^unsupported]\r\n"}


@pytest.mark.parametrize("text", CODE, ids=["a fence in a list item", "a block indented past its own indent",
                                             "a fence in a quote", "an open fence", "CRLF"])
def test_no_mark_lands_inside_code_and_text_marked_again_gains_none(text: str) -> None:
    once = editor(Weak("")).marked(text)
    assert once == CODE[text] and editor(Weak("")).marked(once) == once


def test_the_judge_reads_one_passage_a_request_each_cited_fact_once_by_its_sources_words_and_an_id_read_nowhere_as_not_found(
) -> None:
    decider = FakeDecider()
    weak = editor(decider)
    weak.marked("Alder renews in March [^f_1]. It renews [^f_1] [^f_9].\n\n## Next\n\nAlder signs [^f_1].")
    (first, questions), (second, _) = decider.asked
    assert [s["sentence"] for s in first["passage"]] == ["Alder renews in March.", "It renews."]
    assert first["passage"][1]["cited"] == ["f_1", "f_9"] and first["not_found"] == ["f_9"]
    assert first["facts"] == {"f_1": {"about": "Alder", "stated_on": "Oct 8, 2026", "speaker": "Ines Calder",
                                      "quote": "We renew in March.",
                                      "paragraph": "Ines Calder: Thanks for making time. We renew in March.",
                                      "record": "local/calls/alder.md"}}  # never its text, the facts layer's reading
    assert first["records"] == {"local/calls/alder.md": {"title": "Alder check-in"}}
    assert first["today"] == "2026-10-25" and second["heading"] == "Next" and set(questions) == {"s1", "s2"}
    assert all("Alder" not in q.instructions for q in questions.values())  # the text it scores is data alone
    assert "not found in what was read" in weak.scores[1] and "[^f_9]" in weak.scores[1]


def test_the_first_hand_in_hears_of_each_sentence_under_the_floor_and_one_with_none_hears_nothing() -> None:
    told = editor(FakeDecider({"s1": 2}), floor=0.6).review("Alder signs for ten years [^f_1].")
    assert '"Alder signs for ten years [^f_1].": 0.50' in told
    assert editor(FakeDecider()).review("Alder renews in March [^f_1].") == ""


def test_a_numbered_reference_with_no_definition_goes_back_to_its_writer() -> None:
    told = editor(FakeDecider()).review("Alder renews in March (term_id T8),[1] [^f_1]. It renews in March[2] "
                                        "[^f_1][3].\n\n```\n[2]: https://example.com\n```\n")
    assert re.findall(r"\[(\d+)\]", told) == ["1", "2", "3"]  # though every sentence is backed
    linked = ("Alder renews in March [^f_1] [3], [4](https://example.com), [5][6], `e = [7]`, \\[8] and [11].\n\n"
              "    x = [9]\n\n```\nd = [10]\n```\n\n[3]: https://example.com\n[6]: https://example.com\n\n"
              "- [11] local/alder.md\n")
    assert editor(FakeDecider()).review(linked) == ""  # a definition, a list of sources, a link, an escape or code
    both = editor(FakeDecider({"s1": 0})).review("Alder signs for ten years [^f_1] [1].")
    assert "[1]" in both and both.count(AGAIN) == 1  # one hand-in asked for, whatever it is told


def test_a_passage_scored_once_or_seeded_with_its_scores_is_not_asked_again_and_each_reader_marks_by_its_floor(
        ) -> None:
    """Unless a sentence of it was left unscored, or cited an id not found: then a later run, or a seed, asks about
    it again. One run asks about a passage once while what it finds of its ids stays the same."""
    read, decider, known = {FACT.id}, FakeDecider(), {}
    said = "Alder renews in March [^f_9]."
    again = Editor(Judge(decider), lambda ids: {id: {"text": "Alder renews in March."} for id in ids if id in read},
                   known=known)
    again.review(said), again.marked(said)
    gap = editor(decider)
    gap.seed(said, again.kept(said), "")
    assert len(decider.asked) == 1 and gap.judged(said) and len(decider.asked) == 2  # f_9 was not found
    read.add("f_9")  # told f_9 was not found, the writer reads it and hands in the same text
    assert again.judged(said)[0].score == 1.0 and len(decider.asked) == 3
    editor(Spent(), known=known).judged(TEXT)
    editor(decider, known=known).judged(TEXT)
    assert len(decider.asked) == 3 + 4  # what one editor left unscored, the next one scores: a request a passage
    decider, known = FakeDecider({"s2": 2}), {}  # the second sentence 0.5, a reframe
    text = "Alder renews in March [^f_1]. Alder signs for ten years [^f_1]."
    first = editor(decider, known=known)
    landed = first.marked(text)
    assert landed == text.replace("years [^f_1].", "years [^f_1].[^unsupported]")
    assert editor(decider, known=known, floor=0.3).marked(text) == text and len(decider.asked) == 1  # its own floor
    editor(decider, known=known).marked(f"## Renewal\n\n{text}")
    assert len(decider.asked) == 2  # under another heading, it is another passage
    later = editor(decider)  # a later compile, handed the text as it landed, with its scores
    later.seed(landed, first.kept(landed), "")
    assert later.marked(text) == landed and len(decider.asked) == 2
    assert later.review(text).count(": 0.50") == 1


class Spent(FakeDecider):
    """Refuses each call, as the ledger at the cap does, or with `error` in its place."""

    def __init__(self, error: BudgetSpent | None = None):
        super().__init__()
        self.error, self.calls = error or BudgetSpent("compilation spent its cap", "compilation"), 0

    def decide(self, state: Any, questions: dict[str, Question]) -> Decision:
        self.calls += 1
        raise self.error


class Silent(FakeDecider):
    """Answers every question but the first."""

    def decide(self, state: Any, questions: dict[str, Question]) -> Decision:
        decided = super().decide(state, questions)
        decided.answers.pop("s1")
        return decided


def test_a_sentence_left_unscored_lands_marked_with_why_and_the_article_defines_each_mark_once() -> None:
    text = "Alder signs for ten years [^f_1].\n\n## Next\n\nAlder renews in March [^f_1]."
    capped, refused = Spent(), Spent(CallRefused("Model calls stopped: payment is due", "payment is due"))
    quiet, spent, silent = editor(None), editor(capped), editor(Silent())
    assert quiet.marked(text) == text.replace("[^f_1].", "[^f_1].[^unscored-no-model]")
    assert spent.marked(text) == text.replace("[^f_1].", "[^f_1].[^unscored-cap]") and capped.calls == 1
    assert editor(refused).marked(text) == text.replace("[^f_1].", "[^f_1].[^unscored-failed]")  # a host's refusal
    assert silent.marked(text) == text.replace("[^f_1].", "[^f_1].[^unscored-no-answer]")
    assert quiet.tally == {"unscored": 2} and all(line.endswith("no decision model is set") for line in quiet.scores)
    assert [line.split('"')[0] for line in spent.scores] == ["(before the first heading): unscored ", "Next: unscored "]
    assert spent.scores[0].endswith("compilation spent its cap") and spent.tally["unscored"] == 2
    landed = body(Article(Identity("things/alder", "things", "Alder"), [
        Compilation("things/alder", "things/article", quiet.marked(text) + " " + spent.marked(text), "things/article",
                    whole=True)]))
    defined = [line for line in landed.splitlines() if line.startswith("[^")]
    assert [line.split(":")[0] for line in defined] == ["[^unscored-no-model]", "[^unscored-cap]"]
    assert all(line.endswith("run `cerebro agents run things/article things/alder`.") for line in defined)
    assert defined[0] == ("[^unscored-no-model]: Not checked against its facts: the decision model has no key. `cerebro "
                          "status` names it: set it with `cerebro secrets set`, or name another model under "
                          "`models.decision`, then run `cerebro agents run things/article things/alder`.")
    assert editor(FakeDecider()).marked(landed).rstrip() == f"{text} {text}"  # a mark a later score does not call for comes off


class Fails(FakeDecider):
    """Fails its calls from the `first`, counted from 1, `times` calls in a row, with `error`."""

    def __init__(self, first: int, times: int, error: type[DecisionError] = DecisionUnread):
        super().__init__()
        self.calls, self.first, self.times, self.error = 0, first, times, error

    def decide(self, state: Any, questions: dict[str, Question]) -> Decision:
        self.calls += 1
        if self.first <= self.calls < self.first + self.times:
            raise self.error("the decision model gave no answer for 's1': ask again, or report the reply")
        return super().decide(state, questions)


def test_a_reply_that_cannot_be_read_is_asked_once_more_and_any_other_failure_leaves_the_rest_of_the_run_marked(
        ) -> None:
    text = "Alder signs [^f_1].\n\n## Next\n\nAlder renews [^f_1].\n\n## Last\n\nAlder pays [^f_1]."
    failed = text.replace("renews [^f_1].", "renews [^f_1].[^unscored-failed]").replace(
        "pays [^f_1].", "pays [^f_1].[^unscored-failed]")
    once = Fails(2, 1)
    assert editor(once).marked(text) == text and once.calls == 4
    twice = Fails(2, 2)
    assert editor(twice).marked(text) == failed and twice.calls == 3
    refused = Fails(2, 1, DecisionError)  # a refused key or an outage, which the transport tried again already
    assert editor(refused).marked(text) == failed and refused.calls == 2


class Bounded(FakeDecider):
    """Takes at most one sentence a request, as a decision model's bound does."""

    def decide(self, state: Any, questions: dict[str, Question]) -> Decision:
        if len(questions) > 1 or "long" in state["passage"][0]["sentence"]:
            raise DecisionTooLarge("over the bound")
        return super().decide(state, questions)


def test_a_request_too_large_is_split_and_a_lone_sentence_too_large_is_unscored() -> None:
    decider = Bounded({"s1": 0})
    weak = editor(decider)
    marked = weak.marked("Alder signs [^f_1]. A long one [^f_1]. Alder renews [^f_1].")
    assert marked == "Alder signs [^f_1].[^unsupported] A long one [^f_1].[^unscored-too-long] Alder renews [^f_1]."
    assert decider.asked[-1][0]["before"] == ["Alder signs.", "A long one."]  # a piece is read after what came before
    assert "unscored" in weak.scores[1] and "more than the judge reads" in weak.scores[1]


def test_the_judge_and_a_writer_read_a_facts_status_an_earlier_save_an_out_of_date_document_and_a_records_own_side(
) -> None:
    from dataclasses import replace

    from cerebro.evidence import _item
    from cerebro.facts import earlier_save

    old = Fact("f_2", "The limit is 10%.", "", "", "2026-09-01", "local", "local/policy.md", status="replaced",
               replaced_at="2026-11-10T00:00:00Z")
    said = fields_of("f_2", None, old, stale="stale fact: a person marked its document out of date", own=["Robin"])
    assert said["earlier_save"] == earlier_save(old) and f"[{earlier_save(old)}]" in _item(old).text  # one wording
    assert said["out_of_date"] == "a person marked its document out of date" and said["own_side"] == ["Robin"]
    gone = replace(old, status="superseded", replaced_at="")
    assert fields_of("f_2", None, gone)["status"] == "superseded" and "[superseded]" in _item(gone).text
