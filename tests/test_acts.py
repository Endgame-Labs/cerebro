"""The five acts, admit, edit, archive, merge and split, as a caller and a curator make them: each names its article by
a path in slug form and states it in one frontmatter. A caller's act lands in the call. A curator's lands as its
authority grants, and a caller's yes on one a curator stated applies it as stated. Fakes only."""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from cerebro import Cerebro
from cerebro.agent import Authority
from cerebro.article import Identity, Property
from cerebro.caller import Caller
from cerebro.errors import CerebroError
from cerebro.fakes import FakeConnector, FakeExtraction, MemoryStore, ScriptedRun
from cerebro.lookup import LINKED
from cerebro.records import proposals, tell

YOU = Caller("you", "person")
CURATOR = ("---\nauthority: {{ admit: {admit}, archive: true, merge: true, split: true }}\nevidence:\n"
           "  - query: {{ from: things }}\nheartbeat: [manual]\n---\n\nKeep the things.\n")


def workspace(root: Path, *, curator: bool = True, admit: bool = True, calls: list[Any] | None = None) -> Cerebro:
    (root / "agents" / "things").mkdir(parents=True)
    (root / "settings.yaml").write_text("{}\n")
    if curator:
        (root / "agents" / "things" / "curator.md").write_text(CURATOR.format(admit=str(admit).lower()))
    return Cerebro(root, store=MemoryStore(), extraction=FakeExtraction(), connectors=[FakeConnector("src", [])],
                   agent_run=ScriptedRun(lambda prompt: {}, calls if calls is not None else []))


def act(w: Cerebro, name: str, **args: Any) -> dict[str, Any]:
    return w.call(YOU, name, {"reason": "a caller's word", **args})


def keys(w: Cerebro, id: str) -> dict[str, list[str]]:
    found = w.store.article(id)
    assert found is not None
    return found.identity.keys


def curated(w: Cerebro, *calls: tuple[str, dict[str, Any]]) -> list[str]:
    """Run the things curator once on `calls`, and give its tool replies."""
    w.agent_run.calls[:] = list(calls)  # type: ignore[attr-defined]
    done = w.curate(w.agent("things/curator"))  # type: ignore[arg-type]
    return [e.text for e in done.run.transcript if e.role == "tool"]  # type: ignore[union-attr]


def test_a_callers_admit_into_a_collection_with_no_curator_makes_the_article_in_the_call(tmp_path: Path) -> None:
    with workspace(tmp_path, curator=False) as w:
        made = act(w, "admit", article="things/alder", frontmatter={"title": "Alder", "identity": {"code": ["a1"]}})
        assert made == {"article": "things/alder", "note": "things/alder is a new article in the working set."}
        assert keys(w, "things/alder") == {"code": ["a1"]} and w.store.article("things/alder").identity.title == "Alder"


def test_a_curators_admit_its_authority_holds_back_waits_and_a_callers_yes_makes_it_with_no_agent_run(
        tmp_path: Path) -> None:
    with workspace(tmp_path, admit=False, calls=[]) as w:
        [reply] = curated(w, ("admit", {"article": "things/alder", "reason": "two notes",
                                        "frontmatter": {"title": "Alder", "identity": {"code": ["a1"]}}}))
        assert "waits for a caller" in reply and w.store.article("things/alder") is None
        runs = len(w.store.rows("agent-runs"))
        [row] = proposals(w.store, "waiting")
        decided = w.decide(YOU, accept=[row.id])
        assert decided.notes[row.id] == f"Accepted {row.id}. things/alder is a new article in the working set."
        assert keys(w, "things/alder") == {"code": ["a1"]} and len(w.store.rows("agent-runs")) == runs


def test_each_act_lands_for_a_caller_without_loading_the_mcp_layer(tmp_path: Path,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """An act shapes no arguments through the MCP layer, so `cerebro admit` and the like never load its SDK."""
    monkeypatch.setitem(sys.modules, "cerebro.mcp", None)
    with workspace(tmp_path) as w:
        act(w, "admit", article="things/alder", frontmatter={"identity": {"code": ["a1"]}})
        act(w, "admit", article="things/birch")
        assert "set" in act(w, "edit", article="things/alder", frontmatter={"title": "Alder Works"})["note"]
        assert act(w, "merge", article="things/alder", other="things/birch")["merged"] == "things/birch"
        assert act(w, "split", article="things/alder", into=[{"article": "things/cedar"}])["into"] == ["things/cedar"]
        assert act(w, "archive", article="things/cedar")["article"] == "things/cedar"
        assert [w.store.article(id).identity.status for id in ("things/alder", "things/birch", "things/cedar")] == [
            "active", "merged", "archived"]


@pytest.mark.parametrize(("name", "args", "line"), [
    ("admit", {"article": "things/Alder Works"}, ('admit: things/Alder Works is not a path in slug form: give '
                                                  'things/alder-works with title "Alder Works"')),
    ("edit", {"article": "things/nowhere"}, "edit: things/nowhere is no article"),
    ("archive", {"article": "things/nowhere"}, "archive: things/nowhere is no article"),
    ("merge", {"article": "things/alder", "other": "things/alder"}, "are one article"),
    ("split", {"article": "things/alder", "into": []}, "split: into lists each new article")])
def test_each_act_refuses_what_cannot_land_as_stated_and_changes_nothing(tmp_path: Path, name: str,
                                                                         args: dict[str, Any], line: str) -> None:
    with workspace(tmp_path) as w:
        act(w, "admit", article="things/alder")
        before = proposals(w.store)
        with pytest.raises(CerebroError, match="^" + name) as refused:
            act(w, name, **args)
        assert line in str(refused.value) and proposals(w.store) == before


def test_an_edit_of_a_one_article_agents_article_before_its_first_run_says_to_admit_it(tmp_path: Path) -> None:
    (tmp_path / "agents" / "probe").mkdir(parents=True)
    (tmp_path / "agents" / "probe" / "scaffold.md").write_text("---\nevidence:\n  - facts: { about: this }\n---\n\nSay.\n")
    with workspace(tmp_path) as w, pytest.raises(CerebroError, match="^edit: probe/scaffold is not in the working "
                                                 "set yet: cerebro admit probe/scaffold adds it$"):
        act(w, "edit", article="probe/scaffold", frontmatter={"identity": {"project": ["Atlas"]}})


def test_an_admit_of_an_articles_path_is_refused_and_any_number_of_articles_may_have_one_key(tmp_path: Path) -> None:
    with workspace(tmp_path) as w:
        act(w, "admit", article="things/alder", frontmatter={"identity": {"domain": ["alder.example"]}})
        with pytest.raises(CerebroError, match="admit: things/alder is in the working set already: edit changes it"):
            act(w, "admit", article="things/alder")
        act(w, "admit", article="things/alder-works", frontmatter={"identity": {"domain": ["alder.example"]}})
        assert keys(w, "things/alder") == keys(w, "things/alder-works") == {"domain": ["alder.example"]}


def test_an_edit_replaces_each_key_it_gives_drops_one_given_empty_and_refuses_what_is_no_value(tmp_path: Path) -> None:
    with workspace(tmp_path) as w:
        act(w, "admit", article="things/alder", frontmatter={"identity": {"code": ["a1", "a2"], "site": ["s1"],
                                                                          "tag": ["red"]}})
        edited = act(w, "edit", article="things/alder", frontmatter={"identity": {"code": ["a2"], "site": []}})
        assert keys(w, "things/alder") == {"code": ["a2"], "tag": ["red"]}
        assert edited["gone"] == ["code a1", "site s1"]
        assert edited["note"] == "things/alder: key code set. Gone: code a1, site s1."  # a key dropped is gone, not set
        act(w, "edit", article="things/alder", frontmatter={"identity": {"code": [1234]}})  # a number, as its text
        for wrong in ([["a3"]], {"a": "a3"}, [None]):
            with pytest.raises(CerebroError, match=r"^edit: frontmatter identity code takes one value or a list of"):
                act(w, "edit", article="things/alder", frontmatter={"identity": {"code": wrong}})
        assert keys(w, "things/alder") == {"code": ["1234"], "tag": ["red"]}


def test_an_act_with_an_argument_no_act_takes_is_refused_by_the_argument_check(tmp_path: Path) -> None:
    from cerebro.mcp import UnknownArgument

    with workspace(tmp_path) as w:
        for given in ({"fields": {"stage": "won"}}, {"records": []}, {"group": "deals"}):
            with pytest.raises(UnknownArgument):
                w.mcp_server().checked("admit", {"article": "things/alder", "reason": "x", **given})


def test_a_merge_keeps_only_what_it_states_of_the_other_and_names_the_rest(tmp_path: Path) -> None:
    with workspace(tmp_path) as w:
        act(w, "admit", article="things/alder", frontmatter={"identity": {"code": ["a1"]}, "aliases": ["Alder Co"]})
        act(w, "admit", article="things/birch", frontmatter={"identity": {"code": ["b1"], "site": ["s1"]}})
        merged = act(w, "merge", article="things/alder", other="things/birch",
                     frontmatter={"identity": {"code": ["a1", "b1"]}})
        assert keys(w, "things/alder") == {"code": ["a1", "b1"]}
        assert w.store.article("things/alder").identity.aliases == ["Alder Co"]  # a part it leaves out stays
        assert merged["gone"] == ["site s1"]
        act(w, "admit", article="things/cedar", frontmatter={"identity": {"code": ["c1"]}})
        bare = act(w, "merge", article="things/alder", other="things/cedar")  # states nothing: the first stays its own
        assert keys(w, "things/alder") == {"code": ["a1", "b1"]} and bare["gone"] == ["code c1"]


def test_an_admit_of_a_path_a_merge_led_away_is_refused_naming_the_article_it_leads_to(tmp_path: Path) -> None:
    with workspace(tmp_path) as w:
        act(w, "admit", article="things/alder")
        act(w, "admit", article="things/birch")
        act(w, "merge", article="things/alder", other="things/birch")
        with pytest.raises(CerebroError, match="admit: things/alder is in the working set already: edit changes it"):
            act(w, "admit", article="things/birch")
        assert w.store.article("things/birch").identity.status == "merged"


def test_an_admit_that_carries_out_a_callers_request_of_an_article_there_closes_it_and_names_it(
        tmp_path: Path) -> None:
    with workspace(tmp_path) as w:
        act(w, "admit", article="things/patricia-quill", frontmatter={"title": "Pat Quill"})
        [asked] = w.tell(YOU, "Admit Pat Quill.", target="things/Pat Quill", kind="article.admit").proposals
        answer = {"article": "things/patricia-quill", "reason": "Pat is Patricia", "proposals": [asked]}
        w.agent_run.calls[:] = [("admit", answer)]  # type: ignore[attr-defined]
        done = w.curate(w.agent("things/curator"))  # type: ignore[arg-type]
        [reply] = [e.text for e in done.run.transcript if e.role == "tool"]  # type: ignore[union-attr]
        assert "things/patricia-quill is in the working set already: nothing is admitted, and the request is carried out" in reply, reply
        assert f"'carried_out': ['{asked}']" in reply, reply
        assert done.admitted == [] and done.carried == [asked]  # the run admitted nothing
        act(w, "admit", article="things/pat")
        act(w, "merge", article="things/patricia-quill", other="things/pat")
        [again] = w.tell(YOU, "Admit Pat.", target="things/pat", kind="article.admit").proposals
        [reply] = curated(w, ("admit", {"article": "things/pat", "reason": "its path", "proposals": [again]}))
        assert "things/patricia-quill is in the working set already: nothing is admitted" in reply, reply  # where it leads


def test_a_split_leaves_each_article_with_what_it_states(tmp_path: Path) -> None:
    with workspace(tmp_path) as w:
        act(w, "admit", article="things/alder", frontmatter={"identity": {"code": ["a1", "a2"], "site": ["s1"]}})
        split = act(w, "split", article="things/alder", frontmatter={"identity": {"code": ["a1"]}},
                    into=[{"article": "things/alder-two", "frontmatter": {"title": "Alder two",
                                                                          "identity": {"code": ["a2"]}}}])
        assert keys(w, "things/alder") == {"code": ["a1"]} and keys(w, "things/alder-two") == {"code": ["a2"]}
        assert w.store.article("things/alder-two").identity.title == "Alder two"
        assert split["gone"] == ["site s1"]


def test_a_split_into_a_path_that_leads_elsewhere_and_holds_no_article_takes_the_path_back(tmp_path: Path) -> None:
    from cerebro.identity import redirects

    with workspace(tmp_path) as w:
        act(w, "admit", article="things/alder")
        w.store.append("merges", {"redirect": "things/alder-two", "to": "things/alder", "path": "things/alder-two"})
        act(w, "split", article="things/alder", into=[{"article": "things/alder-two"}])
        assert "things/alder-two" not in redirects(w.store)


def test_an_edit_gives_a_new_title_and_the_path_stays(tmp_path: Path) -> None:
    from cerebro.article import markdown

    with workspace(tmp_path) as w:
        act(w, "admit", article="things/alder-works", frontmatter={"title": "Alder Wroks"})
        act(w, "edit", article="things/alder-works", frontmatter={"title": "Alder Works"})
        copy = markdown(w.store.article("things/alder-works"))  # type: ignore[arg-type]
        assert "id: things/alder-works\ntitle: Alder Works\n" in copy


def test_an_edits_instructions_keep_their_lines_and_lose_only_the_space_at_their_ends(tmp_path: Path) -> None:
    from cerebro.records import instructions_on

    with workspace(tmp_path) as w:
        act(w, "admit", article="things/alder")
        act(w, "edit", article="things/alder", frontmatter={"instructions": "  Lead with the risk.\n\n- then the plan \n"})
        assert [p.payload["text"] for p in instructions_on(w.store, "things/alder")] == [
            "Lead with the risk.\n\n- then the plan"]


def test_an_acts_linked_replaces_the_articles_links_and_empty_takes_them_off(tmp_path: Path) -> None:
    with workspace(tmp_path) as w:
        act(w, "admit", article="things/alder", frontmatter={"linked": ["things/birch", "things/cedar"]})
        assert w.store.article("things/alder").properties[LINKED].value == ["things/birch", "things/cedar"]
        edited = act(w, "edit", article="things/alder", frontmatter={"linked": ["things/birch"]})
        assert w.store.article("things/alder").properties[LINKED].value == ["things/birch"]
        assert edited["gone"] == ["link things/cedar"]


def test_a_curators_act_reads_the_store_as_it_lands_so_an_admit_a_caller_made_meanwhile_refuses_it(
        tmp_path: Path) -> None:
    class Meanwhile(ScriptedRun):
        def run(self, *args: Any, **kwargs: Any) -> Any:  # the caller admits once the curator's run has opened
            w.call(YOU, "admit", {"article": "things/alder", "reason": "by hand"})
            return super().run(*args, **kwargs)

    with workspace(tmp_path) as w:
        w.agent_run = Meanwhile(lambda prompt: {}, [("admit", {"article": "things/alder", "reason": "two notes"})])
        done = w.curate(w.agent("things/curator"))  # type: ignore[arg-type]
        [reply] = [e.text for e in done.run.transcript if e.role == "tool"]  # type: ignore[union-attr]
        assert "admit: things/alder is in the working set already: edit changes it" in reply


def test_a_tell_of_kind_article_edit_is_filed_and_article_link_is_an_unknown_kind(tmp_path: Path) -> None:
    with workspace(tmp_path) as w:
        act(w, "admit", article="things/alder")
        told = w.tell(YOU, "Its code is a1.", target="things/alder", kind="article.edit")
        [row] = [p for p in proposals(w.store) if p.id == told.proposals[0]]
        assert (row.kind, row.status, row.applied) == ("article.edit", "accepted", {})  # for its curator to carry out
        with pytest.raises(CerebroError, match="kind article.link is not one of"):
            w.tell(YOU, "Its code is a1.", target="things/alder", kind="article.link")


def test_a_split_of_the_article_a_merged_away_path_leads_to_answers_a_tells_split_of_that_path(
        tmp_path: Path) -> None:
    with workspace(tmp_path) as w:
        act(w, "admit", article="things/alder")
        act(w, "admit", article="things/birch")
        act(w, "merge", article="things/alder", other="things/birch")
        told = tell(w.store, None, YOU, "Birch is its own thing.", target="things/birch", kind="article.split")
        [asked] = told.proposals
        [reply] = curated(w, ("split", {"article": "things/alder", "into": [{"article": "things/birch"}],
                                        "reason": "two things", "proposals": [asked]}))
        assert f"'carried_out': ['{asked}']" in reply, reply
        assert w.store.article("things/birch").identity.status == "active"


def test_an_admit_that_carries_out_a_callers_request_lands_as_the_curator_states_it(tmp_path: Path) -> None:
    with workspace(tmp_path) as w:
        [told] = w.tell(YOU, "Admit it.", target="things/Alder Co", kind="article.admit").proposals
        curated(w, ("admit", {"article": "things/alder", "reason": "asked", "proposals": [told],
                              "frontmatter": {"title": "Alder", "identity": {"code": ["a1"]}}}))
        made = w.store.article("things/alder").identity  # type: ignore[union-attr]
        assert (made.title, made.keys) == ("Alder", {"code": ["a1"]})  # no code writes the request's words in


def test_a_new_article_a_split_makes_shows_who_set_its_title_and_keys(tmp_path: Path) -> None:
    from cerebro.records import set_by

    with workspace(tmp_path) as w:
        act(w, "admit", article="things/alder", frontmatter={"identity": {"code": ["a1"]}})
        act(w, "split", article="things/alder", into=[
            {"article": "things/birch", "frontmatter": {"title": "Birch", "identity": {"code": ["b1"]}}}])
        labels = set_by(w.store, "things/birch")
        assert [label.partition(",")[0] for label in labels] == ["title set by you", "key code set by you"], labels


def test_a_curator_sees_who_set_each_part_of_an_article_and_when(tmp_path: Path) -> None:
    with workspace(tmp_path) as w:
        w.store.create(Identity("things/alder", "things", "Alder", {}, "active", Caller("things/curator", "agent")))
        w.store.set_field("things/alder", "colour", Property("red", YOU, "2026-11-20T09:00:00Z"))
        act(w, "edit", article="things/alder", frontmatter={"identity": {"code": ["a1"]}})
        [edit] = [p for p in proposals(w.store) if p.kind == "article.edit"]
        seen: list[str] = []
        w.agent_run = ScriptedRun(lambda prompt: seen.append(prompt) or {}, [])
        w.curate(replace(w.agent("things/curator"), authority=Authority()))  # type: ignore[arg-type]
        assert f"  key code set by you, {edit.at[:10]}" in seen[0]
