"""What wakes a curator, and an act that reaches another collection: a proposal there."""

from __future__ import annotations

from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from conftest import refusal

from cerebro import Cerebro, Record
from cerebro.agent import Agent, Budget, load_agent
from cerebro.article import Identity
from cerebro.caller import Caller
from cerebro.curate import Curated, run_curator
from cerebro.evidence import Evidence
from cerebro.fakes import FakeConnector, FakeExtraction, MemoryStore, ScriptedRun
from cerebro.lookup import StoreLookup
from cerebro.records import Decision, decide, proposals
from cerebro.run import AgentRun, Run
from cerebro.store import record_from

NOW = datetime(2026, 11, 17, 9, tzinfo=UTC)
SECRET = "Pricing is 40k and the buyer is unhappy."  # a body: it must never reach a curator

CURATOR = "---\n{authority}evidence:\n  - query: {{ from: facts }}\n{extra}heartbeat: [change]\n---\n\n{prompt}\n"
ALL = "authority: { admit: true, archive: true, merge: true, split: true }\n"  # these tests are not about authority
YOU = Caller("you", "person")


def write_workspace(root: Path, **authority: bool) -> Path:
    """A workspace folder with curators for things, people and opportunities, each reading the facts, and a
    reports folder no curator keeps. `authority` sets a collection's admit key, as people=False."""
    agents = root / "agents"
    for collection, prompt in (("things", "Keep things."), ("people", "Keep the people of a thing."),
                               ("opportunities", "Keep every open deal.")):
        (agents / collection).mkdir(parents=True, exist_ok=True)
        said = (f"authority: {{ admit: {str(authority[collection]).lower()}, archive: true, merge: true, split: true }}\n"
                if collection in authority else ALL)
        extra = "  - query: { from: things }\n" if collection == "people" else ""
        (agents / collection / "curator.md").write_text(CURATOR.format(authority=said, extra=extra, prompt=prompt))
    (agents / "reports").mkdir(parents=True, exist_ok=True)
    (agents / "reports" / "weekly.md").write_text("---\nheartbeat: [manual]\n---\n\n# Output\n\n## Summary\n")
    (root / "settings.yaml").write_text("{}\n")
    return agents


def curator(agents: Path, collection: str) -> Agent:
    return load_agent(agents / collection / "curator.md", agents)


def deal(id: str, name: str, at: str, **fields: Any) -> Record:
    return Record(id=id, source="crm", revision="1", at=at, keys={"salesforce_id": [id], "name": [name]},
                  fields={"stage": "Proposal", **fields}, body=SECRET)


def contact(id: str, name: str, email: str, at: str = "2026-11-12T09:00:00Z") -> Record:
    return Record(id=id, source="crm", revision="1", at=at, keys={"salesforce_id": [id], "email": [email]},
                  fields={"name": name, "title": "Director of Operations"}, body=SECRET)


def hold(store: MemoryStore, *records: Record, source: str = "crm") -> None:
    """Records held as the runner keeps them: listings without bodies under held:<source>."""
    store.set_state(f"held:{source}", [asdict(Record(**{**asdict(r), "body": None, "by": None})) for r in records])


class PerAgent(AgentRun):
    """Each curator's scripted calls, by its id, and every prompt it was shown."""

    def __init__(self) -> None:
        self.calls: dict[str, list[tuple[str, dict[str, Any]]]] = {}
        self.prompts: dict[str, list[str]] = {}
        self.replies: dict[str, list[str]] = {}

    def run(self, agent: Agent, evidence: list[Evidence], tools: list[Any], budget: Budget) -> Run:
        def seen(prompt: str) -> dict[str, str]:
            self.prompts.setdefault(agent.id, []).append(prompt)
            return {}

        run = ScriptedRun(seen, self.calls.pop(agent.id, [])).run(agent, evidence, tools, budget)
        self.replies.setdefault(agent.id, []).extend(e.text for e in run.transcript if e.role == "tool")
        return run


class Carries(PerAgent):
    """A curator stand-in that, on a run with no calls scripted, carries out each accepted admit of its collection
    left, by an admit that names it."""

    def __init__(self, store: MemoryStore) -> None:
        super().__init__()
        self.store = store

    def run(self, agent: Agent, evidence: list[Evidence], tools: list[Any], budget: Budget) -> Run:
        from cerebro.curate import carried_out

        if agent.id not in self.calls:
            self.calls[agent.id] = [
                ("admit", {"name": p.payload.get("name") or p.payload.get("title"), "keys": p.payload.get("keys") or {},
                           "reason": "accepted", "proposals": [p.id]}) for p in proposals(self.store, "accepted")
                if p.kind == "article.admit" and not carried_out(p) and p.target.startswith(agent.target + "/")]
        return super().run(agent, evidence, tools, budget)


def curate(store: MemoryStore, agent: Agent, calls: list[tuple[str, dict[str, Any]]],
           sources: tuple[str, ...] = ("crm",)) -> tuple[Curated, list[str]]:
    prompts: list[str] = []
    run = ScriptedRun(lambda prompt: prompts.append(prompt) or {}, calls)
    root = agent.path.parent.parent.parent
    done = run_curator(agent, lookup=StoreLookup(store, FakeExtraction(), clock=lambda: NOW, root=root), store=store,
                       agent_run=run, root=root, functions={}, agent_tools={},
                       clock=lambda: NOW, sources={name: FakeConnector(name, [record_from(row) for row in
                                                                              store.state(f"held:{name}") or []])
                                                   for name in sources})
    return done, prompts


def replies(done: Curated) -> list[Any]:
    assert done.run is not None
    return [e.text for e in done.run.transcript if e.role == "tool"]


def test_a_domain_is_ours_only_whole_or_as_a_host_under_it_and_in_any_case() -> None:
    from cerebro.connector import Ours
    from cerebro.held import own_side

    ours = Ours(domains=("alder.example",))
    for domain, mine in (("alder.example", True), ("eu.alder.example", True), ("ALDER.example", True),
                         ("bigalder.example", False), ("alder.example.example", False)):
        assert own_side({"domain": [domain]}, ours) is mine, domain


def a_part(id: str, name: str, key: str = "") -> Record:
    return Record(id=id, source="crm", revision="1", at="2026-11-10T09:00:00Z", keys={"part_id": [key or id]},
                  fields={"name": name, "colour": "blue"}, body=f"{name} is a part.")


def a_thing(store: MemoryStore) -> None:
    store.create(Identity("things/alder", "things", "Alder", {"domain": ["alder.example"]}, "active"))


def test_a_record_admitted_under_an_articles_name_is_refused_unless_their_event_ids_differ(tmp_path: Path) -> None:
    agents, store = write_workspace(tmp_path), MemoryStore()

    def meeting(id: str, keys: dict[str, list[str]]) -> Record:
        return Record(id=id, source="crm", revision="1", at="2026-11-03T09:00:00Z", keys=keys,
                      fields={"name": "Weekly sync"})

    weeks = [meeting(f"evt-1#{day}", {"calendar_event_id": [f"evt-1#{day}"]}) for day in ("20261103", "20261110")]
    early = meeting("rec-2", {"calendar_event_id": ["evt-1#20261102"]})  # its key took the day before, in UTC
    hold(store, *weeks, meeting("rec-1", {}), early)
    things = curator(agents, "things")
    said = [replies(curate(store, things, [("admit", {"record": {"source": "crm", "id": id}, "name": "Weekly sync",
                                                      "reason": "a meeting"})])[0])[0]
            for id in ("evt-1#20261103", "rec-1", "rec-2", "evt-1#20261110")]
    assert all("things/weekly-sync is in the working set already" in said[n] for n in (1, 2)), said
    assert {a.identity.id: a.identity.keys.get("calendar_event_id") for a in store.query("things")} == {
        "things/weekly-sync": ["evt-1#20261103"], "things/weekly-sync-2": ["evt-1#20261110"]}


def test_the_people_curator_reading_an_account_admits_a_person_into_people(tmp_path: Path) -> None:
    agents, store = write_workspace(tmp_path), MemoryStore()
    a_thing(store)
    hold(store, contact("003P", "Pat Quill", "pat@alder.example"))
    people = curator(agents, "people")
    done, prompts = curate(store, people, [("admit", {
        "name": "Pat Quill", "collection": "people", "keys": {"email": ["pat@alder.example"]},
        "reason": "Director of Operations at Alder, the lead on its project"})])
    assert "Alder" in prompts[0]  # it read the thing
    assert done.admitted == ["people/pat-quill"]
    assert store.article("people/pat-quill").identity.keys == {"email": ["pat@alder.example"]}



def test_a_curator_without_authority_may_reject_another_curators_proposal_and_wakes_for_it(tmp_path: Path) -> None:
    from cerebro.records import Proposal, propose

    write_workspace(tmp_path, people=False)
    run = PerAgent()
    workspace = Cerebro(tmp_path, store=MemoryStore(), extraction=FakeExtraction(), clock=lambda: NOW, agent_run=run,
                        connectors=[FakeConnector("crm", [a_part("p1", "Birch"), contact("c1", "Pat", "pat@q.example")])])
    workspace.run_once(agents=False)
    workspace.run_once()
    for curator_id in ("things/curator", "people/curator", "opportunities/curator"):  # each out of its own first run
        propose(workspace.store, Proposal(f"p_{curator_id[:5]}", "article.archive", "x/y", Caller(curator_id, "agent"),
                                          NOW.isoformat(), status="rejected", decided_by=YOU, decided_at=NOW.isoformat()))
    workspace.run_once()
    run.calls["opportunities/curator"] = [
        ("admit", {"name": "Alder", "collection": "things", "reason": "a thing", "keys": {"domain": ["alder.example"]}}),
        ("admit", {"name": "Pat Quill", "collection": "people", "reason": "a lead", "keys": {"email": ["p@q.example"]}})]
    workspace.curate(workspace.agent("opportunities/curator"))
    passed = workspace.run_once()
    assert "things/curator" not in passed.skipped and "people/curator" not in passed.skipped  # people holds admit false
    assert "Pat Quill" in run.prompts["people/curator"][-1]
    pat = next(p for p in proposals(workspace.store, "waiting") if p.target.startswith("people/"))
    curate(workspace.store, workspace.agent("people/curator"), [
        ("reject", {"proposals": [{"id": pat.id, "reason": "not one of ours"}]})])
    assert next(p for p in proposals(workspace.store) if p.id == pat.id).status == "rejected"


def test_a_keep_apart_is_filed_under_merge_authority_and_a_no_to_it_keeps_nothing_apart(tmp_path: Path) -> None:
    from cerebro.agent import Authority
    from cerebro.records import review

    agents, store = write_workspace(tmp_path), MemoryStore()
    for name in ("Bolt", "Nut", "Washer", "Pin"):
        store.create(Identity(f"things/{name.lower()}", "things", name, {}, "active"))
    things = curator(agents, "things")
    curate(store, things, [("merge", {"article": "Bolt", "other": "Washer", "reason": "two parts", "distinct": True})])
    assert [r.data["distinct_from"] for r in store.rows("merges") if "distinct_from" in r.data] == [
        ["things/bolt", "things/washer"]]
    asks = replace(things, authority=Authority(merge=False))
    done, _ = curate(store, asks, [("merge", {"article": "Bolt", "other": "Nut", "reason": "two", "distinct": True})])
    [row] = proposals(store, "waiting")
    assert "'note': 'waits for a caller, in p_" in replies(done)[0]
    assert row.payload == {"with": "things/nut", "distinct": True}
    _, prompts = curate(store, asks, [])
    assert f"- {row.id} keep things/bolt apart from things/nut" in prompts[0]
    assert "kept apart" in review(store, YOU)[0].change
    decide(store, YOU, reject=[Decision(row.id, "they are one part")], clock=lambda: NOW)
    assert len([r for r in store.rows("merges") if "distinct_from" in r.data]) == 1
    merged, _ = curate(store, asks, [("merge", {"article": "Bolt", "other": "Nut", "reason": "one part"})])
    assert "'proposed'" in replies(merged)[0]  # the no to keeping them apart is no no to merging them
    decide(store, YOU, reject=[p.id for p in proposals(store, "waiting")], clock=lambda: NOW)
    curate(store, asks, [("merge", {"article": "Bolt", "other": "Pin", "reason": "two", "distinct": True}),
                         ("merge", {"article": "Bolt", "other": "Pin", "reason": "one part"}),
                         ("merge", {"article": "Nut", "other": "Washer", "reason": "two", "distinct": True})])
    accepted = proposals(store, "waiting")
    decide(store, YOU, accept=[p.id for p in accepted], clock=lambda: NOW)
    curate(store, asks, [("merge", {"article": p.target, "other": p.payload["with"], "reason": "asked",
                                    "distinct": bool(p.payload.get("distinct")), "proposals": [p.id]}) for p in accepted])
    assert ["things/bolt", "things/pin"] in [r.data.get("distinct_from") for r in store.rows("merges")]
    assert "merged" in (store.article("things/pin").identity.status, store.article("things/bolt").identity.status)
    done, _ = curate(store, replace(things, authority=Authority(archive=True)), [
        ("archive", {"article": "Nut", "reason": "gone"})])  # a person's keep-apart is no merge of theirs
    assert "'archived'" in replies(done)[0]


def test_a_persons_no_to_a_link_bars_that_change_alone_and_review_says_what_a_link_changes(tmp_path: Path) -> None:
    from cerebro.records import review
    from cerebro.review import lines

    agents, store = write_workspace(tmp_path), MemoryStore()
    store.create(Identity("people/pat", "people", "Pat", {"code": ["B7"]}, "active"))
    things, people = curator(agents, "things"), curator(agents, "people")

    def link(by: Agent, keys: dict[str, Any], collection: str = "people") -> str:
        return replies(curate(store, by, [("link", {"article": "pat", "keys": keys, "reason": "its code",
                                                    "collection": collection})])[0])[0]

    link(things, {"code": None})
    [row] = proposals(store, "waiting")
    shown = lines(review(store, YOU)[0], 1, 1)
    assert "  change   people/pat: code taken off" in shown, shown
    decide(store, YOU, reject=[Decision(row.id, "B7 is its code")], clock=lambda: NOW)
    assert "rejected link of people/pat" in link(things, {"code": None})  # the change the person said no to
    assert "'proposed'" in link(things, {"code": ["B8"]})
    assert "'linked'" in link(people, {"code": ["B9"]}, "")


def test_a_proposal_waiting_elsewhere_leaves_its_curator_awake_to_news_there(tmp_path: Path) -> None:
    from cerebro.records import Proposal, propose

    write_workspace(tmp_path)  # the people curator reads things
    run = PerAgent()
    workspace = Cerebro(tmp_path, store=MemoryStore(), extraction=FakeExtraction(), clock=lambda: NOW, agent_run=run,
                        connectors=[FakeConnector("crm", [a_part("p1", "Alder")])])
    workspace.run_once(agents=False)
    for curator_id in ("things/curator", "people/curator"):  # each out of its own first run
        propose(workspace.store, Proposal(f"p_{curator_id[:5]}", "article.archive", "x/y", Caller(curator_id, "agent"),
                                          NOW.isoformat(), status="rejected", decided_by=YOU, decided_at=NOW.isoformat()))
    run.calls["people/curator"] = [("admit", {"name": "Alder", "collection": "things", "reason": "a thing"})]
    workspace.run_once()
    workspace.run_once()
    run.calls["things/curator"] = [("admit", {"name": "Birch", "reason": "a thing we keep"})]
    workspace.curate(workspace.agent("things/curator"))
    assert "people/curator" not in workspace.run_once().skipped  # a new thing is news to it


def test_another_curators_split_is_on_the_list_of_a_curator_without_authority(tmp_path: Path) -> None:
    from cerebro.agent import Authority
    from cerebro.records import Proposal, propose

    agents, store = write_workspace(tmp_path), MemoryStore()
    propose(store, Proposal("p_split", "article.split", "people/ann", Caller("things/curator", "agent"),
                            NOW.isoformat(), payload={"from": "people/pat"}, reason="two people"))
    _, prompts = curate(store, replace(curator(agents, "people"), authority=Authority()), [])
    assert "- p_split split people/ann, by things/curator: two people" in prompts[0].split(
        "## Proposals waiting on your collection")[1]


def test_a_person_is_not_asked_about_a_proposal_its_collections_curator_holds_and_decides_it_by_id(
        tmp_path: Path) -> None:
    write_workspace(tmp_path)
    with Cerebro(tmp_path, store=MemoryStore(), extraction=FakeExtraction(), clock=lambda: NOW,
                 agent_run=ScriptedRun(lambda p: {})) as workspace:
        done, _ = curate(workspace.store, workspace.agent("things/curator"), [("admit", {
            "name": "Pat Quill", "collection": "people", "keys": {"email": ["pat@alder.example"]},
            "reason": "the lead on the Alder project"})])
        [asked] = proposals(workspace.store, "waiting")
        assert "'note': 'waits for the curator of people, in p_" in replies(done)[0]
        assert workspace.status()["waiting"] == 0 and workspace.review() == []
        assert [r.proposal.id for r in workspace.review(Caller("people/curator", "agent"))] == [asked.id]
        assert workspace.decide(YOU, accept=[asked.id]).answers == {asked.id: "decided"}
    assert next(p.status for p in proposals(workspace.store) if p.id == asked.id) == "accepted"


@pytest.mark.parametrize("act", [
    ("admit", {"name": "Weekly"}), ("archive", {"article": "weekly"}), ("link", {"article": "weekly", "keys": {}}),
    ("merge", {"article": "weekly", "other": "daily"}), ("split", {"article": "weekly"})])
def test_an_act_on_another_collection_waits_there_and_a_collection_with_no_curator_refuses_it(
        tmp_path: Path, act: tuple[str, dict[str, Any]]) -> None:
    agents, store = write_workspace(tmp_path), MemoryStore()
    for id in ("reports/weekly", "reports/daily", "people/weekly", "people/daily"):
        store.create(Identity(id, id.split("/")[0], id.split("/")[1].capitalize(), {}, "active"))
    store.append("merges", {"at": NOW.isoformat(), "redirect": "people/weekly", "to": "people/daily"})
    name, args = act
    asked = {**args, "reason": "a report people read", "collection": "reports"}
    refused, _ = curate(store, curator(agents, "things"), [(name, asked)])
    assert replies(refused) == [refusal("articles/reports has no curator, so it takes no proposal: act in things, or "
                                        "name a collection a curator keeps")]
    if name == "split":
        store.set_identity(Identity("people/weekly", "people", "Weekly", {}, "merged"))
    elif name == "admit":
        asked = {**asked, "name": "Pat Quill"}
    done, _ = curate(store, curator(agents, "things"), [(name, {**asked, "collection": "people"})])
    [row] = proposals(store, "waiting")
    assert (row.kind, row.target.split("/")[0], row.reason) == (f"article.{name}", "people", "a report people read")
    assert "'note': 'waits for the curator of people, in p_" in replies(done)[0]
    noted, _ = curate(store, curator(agents, "things"), [("admit", {"name": "Ann", "collection": "people",
                                                                    "instructions": "look", "reason": "x"})])
    assert "a proposal for people takes none" in replies(noted)[0]


def test_an_admit_into_a_collection_the_workspace_does_not_have_is_refused_in_one_line(tmp_path: Path) -> None:
    agents, store = write_workspace(tmp_path), MemoryStore()
    done, _ = curate(store, curator(agents, "things"), [
        ("admit", {"name": "Pat Quill", "collection": "contacts", "reason": "the lead on a project"}),
        ("admit", {"name": "Pat Quill", "collection": "../people", "reason": "the lead on a project"})])
    assert replies(done) == [
        refusal("articles/contacts is no collection of this workspace: name one it has, or leave collection out to act "
                "in things"),
        refusal("collection '../people' is not the name of a folder under articles/: give the name of another "
                "collection's folder, or leave collection out to act in things")]
    assert proposals(store) == []


# -- when a record was first held, deciding another curator's proposal at once, and declining it


def admit_elsewhere(store: MemoryStore, agents: Path, name: str = "Pat Quill") -> str:
    curate(store, curator(agents, "things"), [("admit", {
        "name": name, "collection": "people", "keys": {"email": [f"{name.split()[0].lower()}@alder.example"]},
        "reason": "the lead on the Alder project"})])
    return proposals(store, "waiting")[-1].id


def test_a_late_curator_is_not_held_back_for_a_proposal_it_filed_for_another_collection(tmp_path: Path) -> None:
    from cerebro.records import Proposal, propose
    from cerebro.runner import PassResult, curators_due

    agents = write_workspace(tmp_path)
    with Cerebro(tmp_path, store=MemoryStore(), extraction=FakeExtraction(), clock=lambda: NOW,
                 agent_run=ScriptedRun(lambda p: {}), connectors=[FakeConnector("crm", [])]) as workspace:
        for c in ("things", "people"):  # past their first runs: opportunities is late, in proposal mode
            propose(workspace.store, Proposal(f"p_{c}", "article.link", "things/x", Caller(f"{c}/curator", "agent"),
                                              NOW.isoformat(), status="accepted", decided_by=YOU,
                                              decided_at=NOW.isoformat()))
        curate(workspace.store, curator(agents, "opportunities"), [
            ("admit", {"name": "Alder", "collection": "things", "reason": "a thing"})])
        result = PassResult()
        curators_due(workspace, result)
    assert "first list" not in result.skipped.get("opportunities/curator", "")


def test_a_curator_whose_only_work_is_another_curators_proposal_has_something_to_weigh(tmp_path: Path) -> None:
    agents = write_workspace(tmp_path)
    with Cerebro(tmp_path, store=MemoryStore(), extraction=FakeExtraction(), clock=lambda: NOW,
                 agent_run=ScriptedRun(lambda p: {}), connectors=[FakeConnector("crm", [])]) as workspace:
        assert workspace.weighs_nothing(workspace.agent("people/curator"))
        admit_elsewhere(workspace.store, agents)
        assert not workspace.weighs_nothing(workspace.agent("people/curator"))


def test_a_curators_reject_of_another_curators_proposal_leaves_its_own_first_run_open() -> None:
    from cerebro.curate import in_own_first_run
    from cerebro.records import Proposal, propose

    store = MemoryStore()
    propose(store, Proposal("p_x", "article.admit", "people/ann", Caller("things/curator", "agent"), NOW.isoformat(),
                            status="rejected", decided_by=Caller("people/curator", "agent"), decided_at=NOW.isoformat()))
    assert in_own_first_run(store, "people/curator")


def test_a_first_run_round_shows_a_curator_only_the_proposals_waiting_when_the_round_began(tmp_path: Path) -> None:
    from cerebro.held import FIRST_RUN_KEY

    agents, store = write_workspace(tmp_path), MemoryStore()
    id = admit_elsewhere(store, agents)
    store.set_state(FIRST_RUN_KEY, {"status": "discovering", "at": NOW.isoformat(), "pinned": []})
    _, prompts = curate(store, curator(agents, "people"), [])
    assert id not in prompts[0]


NAMED = {"name": "Patricia Quill", "keys": {"email": ["pat@alder.example"]}, "reason": "a lead"}


@pytest.mark.parametrize("lands", [True, False])
def test_a_curators_act_takes_the_proposals_it_names_accepted_with_it_or_waiting_with_it(
        tmp_path: Path, lands: bool) -> None:
    from cerebro.curate import cited, may_answer

    agents = write_workspace(tmp_path, people=lands)
    with Cerebro(tmp_path, store=MemoryStore(), extraction=FakeExtraction(), clock=lambda: NOW,
                 agent_run=ScriptedRun(lambda p: {})) as workspace:
        store = workspace.store
        id = admit_elsewhere(store, agents)
        done, _ = curate(store, curator(agents, "people"), [("admit", {**NAMED, "proposals": [id]})])
        act = next(p for p in proposals(store) if p.by.name == "people/curator")
        assert f"'{'carried_out' if lands else 'waits_with_it'}': ['{id}']" in replies(done)[0]
        if not lands:
            named = next(p for p in proposals(store) if p.id == id)
            assert act.cites == [id] and not may_answer(curator(agents, "people"), named, cited(proposals(store)))
            assert [item.proposal.id for item in workspace.review()] == [act.id]  # it waits with the act
            assert workspace.status()["waiting"] == 1
            workspace.decide(YOU, accept=[act.id])
            curate(store, curator(agents, "people"), [("admit", {**NAMED, "proposals": [act.id]})])
            act = next(p for p in proposals(store) if p.id == act.id)
        row = next(p for p in proposals(store) if p.id == id)
        assert (row.status, row.decided_by, row.applied) == ("accepted", act.decided_by, act.applied)
        said = workspace.decide(YOU, accept=[id])  # a person who still had it on screen
        assert (said.answers, said.notes) == ({id: "already decided"}, {id: f"{id} is already accepted"})
        assert [a.identity.id for a in store.query("people")] == ["people/patricia-quill"]


@pytest.mark.parametrize("lands", [True, False])
def test_a_proposer_reads_its_named_proposal_as_its_decider_decided_it(tmp_path: Path, lands: bool) -> None:
    agents, store = write_workspace(tmp_path, people=lands), MemoryStore()
    id = admit_elsewhere(store, agents)
    curate(store, curator(agents, "people"), [("admit", {**NAMED, "proposals": [id]})])
    if not lands:
        act = next(p.id for p in proposals(store, "waiting") if p.by.name == "people/curator")
        decide(store, YOU, reject=[Decision(act, "not one of ours")], clock=lambda: NOW)
    _, told = curate(store, curator(agents, "things"), [])
    said = "- your proposal for people/pat-quill was made as people/patricia-quill" if lands else \
        f"- {id}, admit of people/pat-quill: rejected by a caller: not one of ours"
    assert said in told[0]


def archive_named(tmp_path: Path, store: MemoryStore) -> str:
    """things/curator's waiting archive of people/ann, and people/curator's, without authority, that names it."""
    from cerebro.agent import Authority
    from cerebro.records import Proposal, propose

    agents = write_workspace(tmp_path)
    store.create(Identity("people/ann", "people", "Ann", {"email": ["ann@x.example"]}, "active"))
    propose(store, Proposal("p_theirs", "article.archive", "people/ann", Caller("things/curator", "agent"),
                            NOW.isoformat(), reason="gone quiet"))
    curate(store, replace(curator(agents, "people"), authority=Authority()),
           [("archive", {"article": "people/ann", "reason": "gone quiet", "proposals": ["p_theirs"]})])
    return next(p.id for p in proposals(store, "waiting") if p.by.name == "people/curator")


def test_a_curators_reject_of_an_act_leaves_the_proposals_it_names_waiting(tmp_path: Path) -> None:
    from cerebro.records import Proposal, propose

    agents, store = write_workspace(tmp_path), MemoryStore()
    propose(store, Proposal("p_aimed", "article.admit", "things/alder", Caller("opportunities/curator", "agent"),
                            NOW.isoformat(), payload={"name": "Alder"}))
    curate(store, curator(agents, "things"), [("admit", {**NAMED, "collection": "people", "proposals": ["p_aimed"]})])
    act = next(p for p in proposals(store, "waiting") if p.by.name == "things/curator")
    curate(store, curator(agents, "people"), [("reject", {"proposals": [{"id": act.id, "reason": "not ours"}]})])
    assert next(p for p in proposals(store) if p.id == "p_aimed").status == "waiting"  # a person's no alone carries


def test_a_curators_act_closes_no_proposal_it_does_not_name(tmp_path: Path) -> None:
    agents, store = write_workspace(tmp_path), MemoryStore()
    id = admit_elsewhere(store, agents)
    curate(store, curator(agents, "people"), [("admit", {"name": "Pat Quill", "keys": {"email": ["pat@alder.example"]},
                                                         "reason": "a lead"})])
    assert store.article("people/pat-quill") is not None
    assert next(p for p in proposals(store) if p.id == id).status == "waiting"


def test_an_act_its_filing_refuses_leaves_the_proposals_it_names_waiting(tmp_path: Path) -> None:
    from cerebro.agent import Authority
    from cerebro.records import Proposal, propose

    agents, store = write_workspace(tmp_path), MemoryStore()
    store.create(Identity("people/ann", "people", "Ann", {"email": ["ann@x.example"]}, "active"))
    propose(store, Proposal("p_theirs", "article.archive", "people/ann", Caller("things/curator", "agent"),
                            NOW.isoformat(), reason="gone quiet"))
    people = replace(curator(agents, "people"), authority=Authority())
    done, _ = curate(store, people, [("archive", {"article": "people/ann", "reason": "gone quiet"}),
                                     ("archive", {"article": "people/ann", "reason": "gone quiet",
                                                  "proposals": ["p_theirs"]})])  # the same act again is refused
    assert "refused" in replies(done)[1]
    assert next(p for p in proposals(store) if p.id == "p_theirs").status == "waiting"
    store.create(Identity("people/bo", "people", "Bo", {"email": ["bo@x.example"]}, "archived"))
    propose(store, Proposal("p_bo", "article.archive", "people/bo", Caller("things/curator", "agent"), NOW.isoformat()))
    done, _ = curate(store, people, [("archive", {"article": "people/bo", "reason": "x", "proposals": ["p_bo"]})])
    assert "carried_out" not in replies(done)[0] and "waits_with_it" not in replies(done)[0]  # it files nothing


def test_an_act_that_names_a_proposal_of_another_kind_is_refused_whole(tmp_path: Path) -> None:
    from cerebro.records import Proposal, propose, tell

    agents, store = write_workspace(tmp_path), MemoryStore()
    store.create(Identity("people/ann", "people", "Ann", {"email": ["ann@x.example"]}, "active"))
    id = admit_elsewhere(store, agents)
    done, _ = curate(store, curator(agents, "people"), [("link", {
        "article": "people/ann", "reason": "the same lead", "keys": {"alias": ["Pat"]}, "proposals": [id]})])
    assert f"{id} asks for another act than link: turn it down with reject" in replies(done)[0]
    assert next(p for p in proposals(store) if p.id == id).status == "waiting"
    assert "alias" not in store.article("people/ann").identity.keys
    store.create(Identity("people/bo", "people", "Bo", {"email": ["bo@x.example"]}, "active"))
    propose(store, Proposal("p_merge", "article.merge", "people/ann", Caller("things/curator", "agent"), NOW.isoformat(),
                            payload={"with": "people/bo"}))
    done, _ = curate(store, curator(agents, "people"), [("merge", {
        "article": "people/ann", "other": "people/bo", "reason": "two people", "distinct": True,
        "proposals": ["p_merge"]})])  # a keep-apart does not do what a merge asks
    assert "p_merge asks for another act than keeping two apart" in replies(done)[0]
    yes = tell(store, None, YOU, "archive Bo", target="people/bo", kind="article.archive", clock=lambda: NOW).proposals[0]
    done, _ = curate(store, curator(agents, "people"), [  # a caller's yes is named only by its own act on its own article
        ("link", {"article": "people/bo", "reason": "x", "keys": {"alias": ["B"]}, "proposals": [yes]}),
        ("archive", {"article": "people/ann", "reason": "gone quiet", "proposals": [yes]})])
    assert [line.split(": turn")[0] for line in replies(done)] == [
        f"{{'refused': '{yes} asks for another act than link",
        f"{{'refused': '{yes} asks about another article than people/ann"]
    assert next((p.status, p.applied) for p in proposals(store) if p.id == yes) == ("accepted", {})
    assert store.article("people/ann").identity.status == "active" and "alias" not in store.article(
        "people/bo").identity.keys


def test_an_act_that_names_a_proposal_about_another_article_is_refused_whole(tmp_path: Path) -> None:
    from cerebro.records import Proposal, propose

    agents, store = write_workspace(tmp_path), MemoryStore()
    for id, name in (("people/ann", "Ann"), ("people/bo", "Bo")):
        store.create(Identity(id, "people", name, {"email": [f"{name.lower()}@x.example"]}, "active"))
    propose(store, Proposal("p_bo", "article.archive", "people/bo", Caller("things/curator", "agent"), NOW.isoformat()))
    propose(store, Proposal("p_pair", "article.merge", "people/bo", Caller("things/curator", "agent"), NOW.isoformat(),
                            payload={"with": "people/ann"}))
    done, _ = curate(store, curator(agents, "people"), [
        ("archive", {"article": "people/ann", "reason": "gone quiet", "proposals": ["p_bo"]}),
        ("merge", {"article": "people/ann", "other": "people/bo", "reason": "one person", "proposals": ["p_pair"]})])
    assert "p_bo asks about another article than people/ann: turn it down with reject" in replies(done)[0]
    assert store.article("people/ann").identity.status == "active"
    assert {p.id: p.status for p in proposals(store) if p.id in ("p_bo", "p_pair")} == {"p_bo": "waiting",
                                                                                        "p_pair": "accepted"}


def test_an_act_that_names_a_proposal_it_may_not_answer_files_nothing(tmp_path: Path) -> None:
    from cerebro.records import Proposal, propose

    agents, store = write_workspace(tmp_path), MemoryStore()
    propose(store, Proposal("p_you", "article.admit", "people/ann", YOU, NOW.isoformat(), payload={"name": "Ann"}))
    done, _ = curate(store, curator(agents, "people"), [("admit", {"name": "Bo", "reason": "a lead",
                                                                    "proposals": ["p_you", "p_none"]})])
    assert "p_you and p_none are not ones you decide" in replies(done)[0]
    assert [(p.id, p.status) for p in proposals(store)] == [("p_you", "waiting")] and store.article("people/bo") is None


def test_a_proposal_for_another_collection_carries_the_fields_an_admit_may_set(tmp_path: Path) -> None:
    agents, store = write_workspace(tmp_path, people=False), MemoryStore()
    a_thing(store)
    asked = {"name": "Pat Quill", "collection": "people", "keys": {"email": ["pat@alder.example"]},
             "reason": "the lead on the Alder project"}
    refused, _ = curate(store, curator(agents, "things"), [("admit", {**asked, "fields": {"status": "archived"}})])
    assert "refused" in replies(refused)[0] and proposals(store, "waiting") == []  # a protected field, as on any admit
    curate(store, curator(agents, "things"), [("admit", {**asked, "fields": {"linked": ["things/alder"]}})])
    [row] = proposals(store, "waiting")
    assert row.payload["fields"] == {"linked": ["things/alder"]}


def test_a_curator_rejects_only_another_curators_proposals_on_its_collection(tmp_path: Path) -> None:
    from cerebro.records import Proposal, propose

    agents, store = write_workspace(tmp_path), MemoryStore()
    id = admit_elsewhere(store, agents)
    people = curator(agents, "people")
    for row in (Proposal("p_you", "article.admit", "people/ann", YOU, NOW.isoformat()),
                Proposal("p_own", "article.admit", "people/bo", Caller("people/curator", "agent"), NOW.isoformat()),
                Proposal("p_writer", "article.archive", "people/cy", Caller("things/subagents/curator", "agent"),
                         NOW.isoformat())):
        propose(store, row)
    _, prompts = curate(store, people, [])
    assert f"- {id} admit Pat Quill" in prompts[0] and "p_you" not in prompts[0]
    blank, _ = curate(store, people, [("reject", {"proposals": [{"id": id, "reason": " "}]})])
    assert "give each a reason: its proposer reads it" in replies(blank)[0]
    for other in ("p_you", "p_own", "p_writer"):
        no, _ = curate(store, people, [("reject", {"proposals": [{"id": other, "reason": "no"}]})])
        assert f"{other} is not one you decide: answer the proposals your opening lists" in replies(no)[0]
    assert decide(store, Caller("people/curator", "agent"), accept=[id], clock=lambda: NOW,
                  root=tmp_path).answers == {id: "not yours to decide"}  # a curator answers by reject or its own act
    elsewhere, _ = curate(store, curator(agents, "opportunities"), [("reject", {"proposals": [{"id": id, "reason": "x"}]})])
    assert "is not one you decide" in replies(elsewhere)[0]
    other = admit_elsewhere(store, agents, "Ann Birch")
    done, _ = curate(store, people, [("reject", {"proposals": [{"id": id, "reason": "a supplier, not a maker"}]}),
                                     ("reject", {"proposals": [{"id": other, "reason": "met once"},
                                                               {"id": id, "reason": "a supplier, not a maker"}]})])
    assert replies(done) == [f"{{'rejected': ['{id}']}}",
                             f"{{'rejected': ['{other}'], 'refused': {{'{id}': '{id} is rejected already'}}}}"]
    row = next(p for p in proposals(store) if p.id == id)
    assert (row.status, row.decided_by, row.decision_reason) == ("rejected", Caller("people/curator", "agent"),
                                                                 "a supplier, not a maker")
    again, _ = curate(store, curator(agents, "things"), [("admit", {
        "name": "Pat Quill", "collection": "people", "reason": "the lead on the Alder project, met twice"})])
    assert "proposed" in replies(again)[0]  # a curator's no bars nothing


def test_a_group_given_as_a_key_binds_nothing_and_is_kept_with_the_reason(tmp_path: Path) -> None:
    agents, store = write_workspace(tmp_path), MemoryStore()
    done, _ = curate(store, curator(agents, "opportunities"), [
        ("admit", {"name": "Alder renewal", "keys": {"salesforce_id": ["006A"], "group": ["closing soon"]},
                   "reason": "an open deal"}),
        ("admit", {"name": "Birch Yard pilot", "keys": {"salesforce_id": ["006G"]}, "group": "closing soon",
                   "reason": "an open deal"})])
    assert done.admitted == ["opportunities/alder-renewal", "opportunities/birch-yard-pilot"]  # two articles, not one
    assert store.article("opportunities/alder-renewal").identity.keys == {"salesforce_id": ["006A"]}
    assert [p.reason for p in proposals(store)] == ["an open deal (closing soon)"] * 2


def test_a_proposal_of_an_article_the_other_collection_holds_already_is_refused_toward_link(tmp_path: Path) -> None:
    agents, store = write_workspace(tmp_path), MemoryStore()
    store.create(Identity("people/pat-quill", "people", "Pat Quill", {"email": ["pat@alder.example"],
                                                                      "slack_channels": ["C1"]}, "active"))
    done, _ = curate(store, curator(agents, "things"), [
        ("admit", {"name": "Pat Quill", "collection": "people", "reason": "the lead on the Alder project"}),
        ("admit", {"name": "P. Quill", "collection": "people", "keys": {"email": ["pat@alder.example"]},
                   "reason": "the lead on the Alder project"}),
        ("admit", {"name": "Sam Reyes", "collection": "people", "keys": {"slack_channels": ["C1"]},
                   "reason": "in the Alder channel"})])  # a key a source shares names no one article
    by_name, by_key, shared = replies(done)
    assert by_name == refusal("admit: people/pat-quill is in the working set already: to change its keys or links, use "
                              "link with collection people")
    assert "email pat@alder.example" in by_key and "use link" in by_key, by_key
    assert "proposed" in shared and [p.target for p in proposals(store)] == ["people/sam-reyes"], shared

