"""A curator admits, archives, merges and splits through its run, and the working set decides what is extracted."""

from __future__ import annotations

from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, ClassVar

import pytest
from conftest import GTM, refusal
from test_held import PerAgent

from cerebro import Cerebro
from cerebro.agent import Agent, Authority, load_agent
from cerebro.article import Compilation, Identity, Property
from cerebro.caller import Caller
from cerebro.clock import stamp
from cerebro.connector import Record
from cerebro.curate import Curated, in_scope, run_curator
from cerebro.evidence import gather, render
from cerebro.facts import Fact
from cerebro.fakes import FakeConnector, FakeExtraction, MemoryStore, ScriptedRun
from cerebro.identity import held_by, link, redirects
from cerebro.lookup import StoreLookup
from cerebro.records import Decision, Proposal, _slug, decide, proposals, propose, tell
from cerebro.review import held_lines
from cerebro.runner import collection_order
from cerebro.tree import Group, Row, tree

NOW = datetime(2026, 11, 17, 9, tzinfo=UTC)
YOU = Caller("you", "person")


# the authority these tests run the accounts curator under: admits and splits land, archives and merges wait. The
# template's own authority is a template test's (test_starter_authority).
ADMITS = Authority(admit=True, archive=False, merge=False, split=True)


def curator() -> Agent:
    return replace(load_agent(GTM / "accounts" / "curator.md", GTM), authority=ADMITS)


def curate(store: MemoryStore, agent: Agent, calls: list[tuple[str, dict[str, Any]]], root: Path,
           prompts: list[str] | None = None, *, at: datetime = NOW, extraction: Any = None) -> Curated:
    """Run `agent` once at `at`, making `calls`, over the facts layer `extraction`, with one source, `src`."""
    run = ScriptedRun(lambda prompt: (prompts.append(prompt) if prompts is not None else None) or {}, calls)
    return run_curator(agent, lookup=StoreLookup(store, extraction or FakeExtraction(), clock=lambda: at), store=store,
                       agent_run=run, root=root, functions={}, agent_tools={}, clock=lambda: at,
                       sources={"src": FakeConnector("src", [])})


def things(root: Path, **authority: bool) -> Agent:
    """A things curator on a file of its own under `root`, with only the authority given."""
    (root / "agents" / "things").mkdir(parents=True, exist_ok=True)
    (root / "agents" / "things" / "curator.md").write_text(
        "---\nevidence:\n  - query: { from: things }\nheartbeat: [change]\n---\n\nKeep things.\n")
    return replace(load_agent(root / "agents" / "things" / "curator.md", root / "agents"),
                   authority=Authority(**authority))


def said(done: Curated) -> list[str]:
    assert done.run is not None
    return [e.text for e in done.run.transcript if e.role == "tool"]


def hour(n: int) -> datetime:
    return NOW + timedelta(hours=n)


def row(store: MemoryStore, id: str) -> Proposal:
    return next(p for p in proposals(store) if p.id == id)


def told(store: MemoryStore, kind: str, target: str, text: str, at: datetime, by: Caller = YOU) -> str:
    """A caller's tell of one proposal, accepted as sent: its id."""
    return tell(store, None, by, text, target=target, kind=kind, clock=lambda: at).proposals[0]


def dated(store: MemoryStore, layer: FakeExtraction, article: str, at: datetime, tied: datetime | None = None) -> None:
    """A record dated `at`, kept in the store as an app keeps one and taken in by the facts layer, its fact tied to
    `article` at `tied`, or at `at`."""
    record = store.keep(Record(id=f"r-{article}-{stamp(at)}", source="src", revision="1", at=stamp(at),
                               body=f"{article} news."))
    for fact in layer.extract(record).facts:
        store.link(fact.id, [article], at=stamp(tied or at))


def held(store: MemoryStore, code: str, at: datetime) -> None:
    """A record of `src`, dated `at`, held for things, that the key code `code` binds."""
    store.set_state("held:src", [*(store.state("held:src") or []), asdict(Record(
        id=f"h-{code}-{stamp(at)}", source="src", revision="1", at=stamp(at), keys={"code": [code]}, into="things"))])


def record(id: str, **keys: list[str]) -> Record:
    return Record(id=id, source="mail", revision="1", keys=dict(keys), into="accounts")


def test_a_curator_admits_an_article_and_a_record_with_its_key_is_in_scope_and_its_facts_link_to_it(
        tmp_path: Path) -> None:
    store, prompts = MemoryStore(), []
    store.append("mcp-requests", {"at": "2026-11-16T10:00:00Z", "tool": "find", "args": {"name": "Acme Corp"},
                                  "caller": "outside", "result": "miss", "signal": "admit"})
    mail = record("mail:1", domain=["ACME.example"])
    assert in_scope(store, mail) and not in_scope(store, mail, curated={"accounts"})

    done = curate(store, curator(), [("admit", {"article": "accounts/acme-corp",
                                                "frontmatter": {"title": "Acme Corp", "identity": {"domain": ["acme.example"]}},
                                                "reason": "asked for 1 time this week"})], tmp_path, prompts)
    assert done.admitted == ["accounts/acme-corp"] and done.run is not None and done.run.status == "done"
    assert "Acme Corp" in prompts[0]  # the miss an outside agent left is the curator's evidence
    assert store.rows("agent-runs")[-1].data["agent"] == "accounts/curator"
    assert [r.data["status"] for r in store.latest("proposals")] == ["accepted"]

    assert in_scope(store, mail, curated={"accounts"})
    assert not in_scope(store, record("mail:2", domain=["globex.example"]), curated={"accounts"})
    fact = Fact(id="f1", text="Acme Corp renewed for two years.", subject="the renewal", kind="note", at="",
                source="mail", record="mail:1")
    assert link(store, fact, mail) == ["accounts/acme-corp"]
    assert store.facts_of("accounts/acme-corp") == ["f1"]

    archived = curate(store, curator(), [("archive", {"article": "accounts/acme-corp", "reason": "no activity in 90 days"})],
                      tmp_path)
    assert archived.archived == [] and len(archived.proposed) == 1  # the template's archive: false, so it waits
    decide(store, YOU, accept=archived.proposed, clock=lambda: NOW)
    assert not in_scope(store, mail, curated={"accounts"})  # the yes archives it, as its curator stated it


def test_a_curator_that_archives_on_its_own_can_admit_what_it_archived_back(tmp_path: Path) -> None:
    store = MemoryStore()
    mail = record("mail:1", domain=["acme.example"])
    alone = replace(curator(), authority=Authority(admit=True, archive=True))  # its file sets these two true
    curate(store, alone, [("admit", {"article": "accounts/acme-corp",
                                     "frontmatter": {"title": "Acme Corp", "identity": {"domain": ["acme.example"]}},
                                     "reason": "asked for 1 time this week"})], tmp_path)
    archived = curate(store, alone, [("archive", {"article": "accounts/acme-corp", "reason": "no activity in 90 days"})], tmp_path)
    assert archived.archived == ["accounts/acme-corp"] and not in_scope(store, mail, curated={"accounts"})
    back = curate(store, alone, [("admit", {"article": "accounts/acme-corp", "frontmatter": {"title": "acme corp"},
                                            "reason": "asked again"})], tmp_path)
    assert back.admitted == ["accounts/acme-corp"] and in_scope(store, mail)


def test_a_curator_without_authority_files_proposals_and_changes_no_article(tmp_path: Path) -> None:
    store = MemoryStore()
    store.create(Identity("accounts/brackwell", "accounts", "Brackwell", {"domain": ["brackwell.example"]}))
    store.create(Identity("accounts/brackwell-inc", "accounts", "Brackwell Inc."))
    held = replace(curator(), authority=Authority(admit=False, archive=False, merge=False, split=False))
    done = curate(store, held, [
        ("admit", {"article": "accounts/globex", "frontmatter": {"title": "Globex"}, "reason": "a meeting next week"}),
        ("archive", {"article": "accounts/brackwell", "reason": "closed"}),
        ("merge", {"article": "accounts/brackwell", "other": "accounts/brackwell-inc", "reason": "same company"}),
    ], tmp_path)
    assert done.admitted == [] and done.archived == [] and len(done.proposed) == 3
    waiting = store.latest("proposals", where={"status": "waiting"})
    assert [r.data["kind"] for r in waiting] == ["article.admit", "article.archive", "article.merge"]
    assert store.article("accounts/globex") is None and store.article("accounts/brackwell").identity.status == "active"
    assert store.rows("merges") == []


def test_a_merge_keeps_the_first_article_named_and_a_merge_after_a_callers_split_is_refused_naming_it(
        tmp_path: Path) -> None:
    store = MemoryStore()
    store.create(Identity("people/j-doe", "people", "J. Doe", {"phone": ["555"]}))
    store.create(Identity("people/jane-doe", "people", "Jane Doe", {"email": ["jane@alder.example"]}))
    people = replace(curator(), id="people/curator", target="people", path=Path("agents/people/curator.md"),
                     authority=Authority(admit=True, merge=True, split=True))  # its file sets these true
    done = curate(store, people, [("merge", {"article": "people/jane-doe", "other": "people/j-doe", "reason": "one person",
                                             "frontmatter": {"identity": {"email": ["jane@alder.example"],
                                                                          "phone": ["555"]}, "aliases": ["J. Doe"]}})],
                  tmp_path)
    assert done.merged == ["people/j-doe"]
    jane = store.article("people/jane-doe").identity
    assert (jane.keys, jane.aliases) == ({"email": ["jane@alder.example"], "phone": ["555"]}, ["J. Doe"])
    assert in_scope(store, record("call:1", phone=["555"]))

    split = told(store, "article.split", "people/j-doe", "two people", hour(1))
    back = curate(store, people, [
        ("split", {"article": "people/jane-doe", "reason": "two people", "proposals": [split],
                   "frontmatter": {"identity": {"email": ["jane@alder.example"]}, "aliases": []},
                   "into": [{"article": "people/j-doe", "frontmatter": {"identity": {"phone": ["555"]}}}]}),
        ("merge", {"article": "people/jane-doe", "other": "people/j-doe", "reason": "again"})], tmp_path, at=hour(2))
    assert back.split == ["people/jane-doe"] and back.merged == []
    assert store.article("people/jane-doe").identity.keys == {"email": ["jane@alder.example"]}
    assert store.article("people/j-doe").identity.keys == {"phone": ["555"]}
    assert f"a caller split people/jane-doe in {split}" in said(back)[-1]


def test_with_no_curator_every_record_is_extracted() -> None:
    store = MemoryStore()
    assert in_scope(store, Record(id="notes/1.md", source="local", revision="1"))
    assert in_scope(store, record("mail:1", domain=["alder.example"]), curated={"people"})


def test_the_working_set_a_connector_is_bounded_by_is_the_one_a_pass_extracts_by() -> None:
    from cerebro.curate import working_set

    store = MemoryStore()
    store.create(Identity("things/alder", "things", "Alder", {"domain": ["alder.example"]}))
    store.create(Identity("things/birch-yard", "things", "Birch Yard", {"domain": ["birch.example"]}, "archived"))
    store.create(Identity("people/ann", "people", "Ann", {"domain": ["ann.example"]}, "merged"))
    from cerebro.connector import NOBODY, address_keys
    from cerebro.curate import address_form

    said = address_keys(["Ada@Mail.Alder.example"], NOBODY)  # what a connector lists, and what an admit keeps
    assert address_form({"email": ["Ada@Mail.Alder.example"], "domain": ["www.Alder.example"]}) == said
    bounds = {value for who in working_set(store) for value in who.keys.get("domain", [])}
    assert bounds == {"alder.example"}
    for value in ("alder.example", "birch.example", "ann.example"):
        assert in_scope(store, record("mail:1", domain=[value]), curated={"things"}) == (value in bounds)


def test_a_key_named_in_another_case_or_spacing_is_read_as_the_name_its_source_writes(tmp_path: Path) -> None:
    from cerebro.identity import bound_to

    store, agent = MemoryStore(), things(tmp_path, admit=True)
    listed = Record(id="h-1", source="src", revision="1", keys={"thing_code": ["T-1"]}, into="things")
    store.set_state("held:src", [asdict(listed)])
    curate(store, agent, [("admit", {"article": "things/alder",
                                     "frontmatter": {"title": "Alder", "identity": {"Thing Code": ["T-1"]}},
                                     "reason": "a maker"})], tmp_path)
    assert store.article("things/alder").identity.keys == {"thing_code": ["T-1"]}
    assert bound_to(store, listed) == ["things/alder"]
    curate(store, agent, [("edit", {"article": "things/alder", "frontmatter": {"identity": {"THING_CODE": []}},
                                    "reason": "not it"})], tmp_path)
    assert store.article("things/alder").identity.keys == {}


def test_a_key_named_exactly_is_itself_and_one_a_link_adds_in_another_spelling_is_the_sources_name(
        tmp_path: Path) -> None:
    store, agent = MemoryStore(), things(tmp_path, admit=True)
    curate(store, agent, [("admit", {"article": "things/alder",
                                     "frontmatter": {"title": "Alder", "identity": {"Thing Code": ["T-1"]}},
                                     "reason": "a maker"})], tmp_path)
    store.set_state("held:src", [asdict(Record(id=f"h-{n}", source="src", revision="1", keys=keys, into="things"))
                                 for n, keys in enumerate([{"Code": ["X"]}, {"code": ["Y"]}, {"thing_code": ["T-2"]}])])
    curate(store, agent, [("admit", {"article": "things/birch",
                                     "frontmatter": {"title": "Birch", "identity": {"code": ["Y"]}},
                                     "reason": "a maker"}),
                          ("edit", {"article": "things/alder", "frontmatter": {"identity": {"THING CODE": ["T-2"]}},
                                    "reason": "its code"})],
           tmp_path)
    assert store.article("things/birch").identity.keys == {"code": ["Y"]}
    assert store.article("things/alder").identity.keys == {"Thing Code": ["T-1"], "thing_code": ["T-2"]}


def test_one_key_given_in_two_spellings_lands_as_one_key_with_the_values_of_both(tmp_path: Path) -> None:
    store, agent = MemoryStore(), things(tmp_path, admit=True)
    curate(store, agent, [("admit", {"article": "things/cedar",
                                     "frontmatter": {"title": "Cedar", "identity": {"tag": ["c-1"], "Tag ": ["c-2"]}},
                                     "reason": "a maker"})],
           tmp_path)
    assert store.article("things/cedar").identity.keys == {"tag": ["c-1", "c-2"]}


def test_what_a_template_file_asks_for_and_the_workspace_skips_gets_a_line_that_names_the_file() -> None:
    from cerebro.agent import load_agents
    from cerebro.curate import unbuilt

    lines = unbuilt(load_agents(GTM)[0])
    assert not [line for line in lines if "declares no evidence" in line]  # each reads its held list
    bare = replace(curator(), evidence=[])
    said = (f"agents/{bare.id}.md declares no evidence, so it reads no held record and runs on its "
            f"tools alone: add - held: {{}} under evidence: to read what its sources hold for {bare.target}")
    assert [line for line in unbuilt([bare]) if "declares" in line] == [said]
    assert not [line for line in lines if "leave_out" in line]  # built: a curator calls it
    assert not any("record: document" in line for line in lines)  # built: it names the kind


def test_two_alike_proposals_filed_at_one_instant_keep_two_ids_and_a_second_ask_is_filed_beside_the_first(
        tmp_path: Path) -> None:
    held = replace(curator(), authority=Authority(admit=False, archive=False, merge=False, split=False))
    done = curate(MemoryStore(), held, [("admit", {"article": "accounts/globex", "frontmatter": {"title": "Globex"},
                                                   "reason": "a meeting"}),
                                        ("admit", {"article": "accounts/initech", "frontmatter": {"title": "Initech"},
                                                   "reason": "a meeting"})], tmp_path)
    assert len(set(done.proposed)) == 2
    store = MemoryStore()
    first = curate(store, held, [("admit", {"article": "accounts/globex", "frontmatter": {"title": "Globex"},
                                            "reason": "a meeting"})], tmp_path)
    again = curate(store, held, [("admit", {"article": "accounts/globex",
                                            "frontmatter": {"title": "Globex", "identity": {"domain": ["globex.example"]}},
                                            "reason": "a second meeting"})], tmp_path)
    assert first.proposed and again.proposed and first.proposed != again.proposed
    assert [(p.target, p.reason) for p in proposals(store, "waiting")] == [
        ("accounts/globex", "a meeting"), ("accounts/globex", "a second meeting")]


def test_an_exact_repeat_of_a_curators_own_waiting_ask_is_not_filed_and_another_askers_is(tmp_path: Path) -> None:
    held = replace(curator(), authority=Authority(admit=False, archive=False, merge=False, split=False))
    store = MemoryStore()
    curate(store, held, [("admit", {"article": "accounts/globex", "frontmatter": {"title": "Globex"},
                                    "reason": "a meeting"})], tmp_path)
    again = curate(store, held, [("admit", {"article": "accounts/globex", "frontmatter": {"title": "Globex"},
                                            "reason": "the meeting again"})], tmp_path)
    assert again.proposed == [] and "waits already" in again.run.transcript[-1].text
    other = replace(held, id="people/curator")
    assert curate(store, other, [("admit", {"article": "accounts/globex", "frontmatter": {"title": "Globex"},
                                            "reason": "a meeting"})], tmp_path).proposed
    assert len(proposals(store, "waiting")) == 2


def test_an_ask_rejected_beside_an_accept_is_told_as_no_deferral_and_one_not_taken_keeps_proposal_mode(
        tmp_path: Path) -> None:
    from cerebro.curate import proposing
    from cerebro.held import FIRST_RUN_KEY
    from cerebro.records import Proposal, propose

    store, you = MemoryStore(), Caller("you", "person")
    store.set_state(FIRST_RUN_KEY, {"status": "done", "at": "2026-11-10T09:00:00Z"})
    for id, by in (("p_a", "accounts/curator"), ("p_b", "accounts/curator"), ("p_c", "people/curator")):
        propose(store, Proposal(id, "article.admit", "accounts/globex", Caller(by, "agent"), "2026-11-11T09:00:00Z",
                                payload={"name": "Globex"}, reason="a meeting"))
    decide(store, you, accept=["p_a"], reject=["p_b"], clock=lambda: NOW)
    prompts: list[str] = []
    curate(store, curator(), [], tmp_path, prompts)
    assert "accounts/globex), deferred" not in prompts[0]
    assert proposing(store, "people/curator")  # p_c closed as not taken: no person decided an admit of its


def test_carrying_out_a_persons_own_ask_ends_proposal_mode_for_neither_the_curator_nor_a_row_it_folds_in(
        tmp_path: Path) -> None:
    from cerebro.curate import proposing
    from cerebro.held import FIRST_RUN_KEY

    store = MemoryStore()
    store.set_state(FIRST_RUN_KEY, {"status": "done", "at": stamp(NOW)})
    asked = told(store, "article.admit", "things/alder", "keep Alder", hour(1))
    propose(store, Proposal("p_waits", "article.admit", "things/alder", Caller("people/curator", "agent"),
                            stamp(hour(1)), payload={"name": "Alder"}))
    curate(store, things(tmp_path, admit=True), [("admit", {"article": "things/alder",
                                                            "frontmatter": {"title": "Alder"},
                                                            "reason": "asked",
                                                            "proposals": [asked, "p_waits"]})], tmp_path, at=hour(2))
    assert store.article("things/alder") is not None
    assert proposing(store, "things/curator") and proposing(store, "people/curator")  # no person decided their admit


def test_the_engine_neither_refuses_nor_hides_the_workspaces_own_side(tmp_path: Path) -> None:
    """A collection about the workspace's own members: a member admitted by name or by record lands with the own
    address it is keyed by, and a note that names the member by name binds to that article and ties it its fact."""
    from test_held import ALL, CURATOR

    from cerebro.identity import bound_to

    (tmp_path / "agents" / "members").mkdir(parents=True)
    (tmp_path / "agents" / "members" / "curator.md").write_text(
        CURATOR.format(authority=ALL, extra="", prompt="Keep the workspace's own members."))
    (tmp_path / "workspace.md").write_text("---\nidentity: { domains: [ourco.example] }\n---\n\nWho we are.\n")
    (tmp_path / "settings.yaml").write_text("{}\n")
    user = Record(id="u1", source="notes", revision="1", at="2026-11-15T09:00:00Z", into="members",
                  keys={"email": ["bo@ourco.example"]}, fields={"name": "Bo Lin"})
    note = Record(id="n1", source="notes", revision="1", at="2026-11-16T09:00:00Z", into="calls",
                  keys={"attendees": ["Ann Ross, Kim Vale"]}, fields={"ours": ["Kim Vale"]},
                  body="Kim Vale will send Ann Ross the plan.")
    run = PerAgent()
    run.calls["members/curator"] = [
        ("admit", {"article": "members/kim-vale",
                   "frontmatter": {"title": "Kim Vale", "identity": {"email": ["kim@ourco.example"]}},
                   "reason": "A member."}),
        ("admit", {"article": "members/bo-lin", "record": {"source": "notes", "id": "u1"},
                   "reason": "A member, by their own record."})]
    with Cerebro(tmp_path, store=MemoryStore(), extraction=FakeExtraction(names=["Kim Vale", "Ann Ross"]),
                 clock=lambda: NOW, connectors=[FakeConnector("notes", [user, note])], agent_run=run) as workspace:
        workspace.run_once(agents=False)
        workspace.curate(next(a for a in workspace.agents if a.id == "members/curator"))
        assert '"of_this_workspaces_own_side": ["Bo Lin"]' in run.prompts["members/curator"][0]
        assert {a.identity.id: a.identity.keys for a in workspace.store.query("members")} == {
            "members/kim-vale": {"email": ["kim@ourco.example"]}, "members/bo-lin": {"email": ["bo@ourco.example"]}}
        workspace.run_once()
        assert bound_to(workspace.store, note) == ["members/kim-vale"]
        assert workspace.store.facts_of("members/kim-vale")


def _accepted(kind: str, target: str, payload: dict[str, Any]) -> Any:
    from cerebro.records import Proposal

    return Proposal("p_1", kind, target, Caller("you", "person"), "2026-11-18T09:00:00Z", payload)


def test_an_accepted_admit_takes_its_given_title_over_its_slug() -> None:
    from cerebro.curate import apply

    store = MemoryStore()
    apply(store, _accepted("article.admit", "things/alder-works", {"frontmatter": {"title": "Alder Works Ltd"}}),
          "2026-11-18T09:00:00Z")
    assert store.article("things/alder-works").identity.title == "Alder Works Ltd"
    apply(store, _accepted("article.admit", "things/vega-labs", {}), "2026-11-18T09:00:00Z")
    assert store.article("things/vega-labs").identity.title == "vega-labs"  # with no title, its slug


def test_merging_an_article_already_merged_away_is_refused() -> None:
    import pytest

    from cerebro.curate import Gone, apply

    store = MemoryStore()
    for id, title in (("things/alder", "Alder"), ("things/alder-inc", "Alder Inc"), ("things/vega", "Vega")):
        store.create(Identity(id, "things", title))
    apply(store, _accepted("article.merge", "things/alder", {"with": "things/alder-inc"}), "2026-11-18T09:00:00Z")
    merged = next(id for id in ("things/alder", "things/alder-inc")
                  if store.article(id).identity.status == "merged")
    with pytest.raises(Gone, match=f"{merged} was merged away already"):
        apply(store, _accepted("article.merge", merged, {"with": "things/vega"}), "2026-11-18T09:01:00Z")


def test_each_key_weighs_what_the_connector_that_issues_it_declares() -> None:
    from cerebro.connectors.salesforce import SalesforceConnector
    from cerebro.curate import ADDRESS_WEIGHTS, key_weights

    weights = key_weights()
    assert weights["salesforce_id"] == 1000 and SalesforceConnector.IDENTITY_KEYS == {"salesforce_id": 1000}
    assert weights["email"] == 100 and weights["domain"] == 10 and ADDRESS_WEIGHTS == {"email": 100, "domain": 10}


def test_a_key_no_connector_declares_weighs_the_default_and_one_a_listed_connector_declares_counts() -> None:
    from cerebro.connector import Connector
    from cerebro.connectors import CONNECTORS
    from cerebro.curate import key_weights

    assert "part_code" not in key_weights()

    class PartsConnector(Connector):
        IDENTITY_KEYS: ClassVar[dict[str, int]] = {"part_code": 500}

    assert "part_code" not in key_weights()  # defined, and so loaded, but no kind builds it: it counts nothing
    assert key_weights({**CONNECTORS, "parts": PartsConnector})["part_code"] == 500
    assert "salesforce_id" not in key_weights({"files": CONNECTORS["files"]})  # the table, not what is imported


def test_two_connectors_that_weigh_one_key_differently_are_refused_with_both_named() -> None:
    from cerebro.connector import Connector
    from cerebro.curate import KeyWeightError, key_weights

    class FirstConnector(Connector):
        IDENTITY_KEYS: ClassVar[dict[str, int]] = {"part_code": 500}

    class SecondConnector(Connector):
        IDENTITY_KEYS: ClassVar[dict[str, int]] = {"part_code": 50}

    with pytest.raises(KeyWeightError) as refused:
        key_weights({"first": FirstConnector, "second": SecondConnector})
    assert str(refused.value) == ("the key part_code weighs 500 by FirstConnector (kind first) and 50 by "
                                  "SecondConnector (kind second): declare one weight for it, on the connector that "
                                  "issues it")
    FirstConnector.IDENTITY_KEYS = {"email": 1}  # nor may a connector weigh an address key otherwise than the engine
    with pytest.raises(KeyWeightError, match="weighs 100 by the engine's address keys and 1 by FirstConnector"):
        key_weights({"first": FirstConnector})


def test_a_fresh_process_weighs_a_source_key_from_the_connectors_table_with_nothing_imported_before() -> None:
    import subprocess
    import sys

    code = "from cerebro.curate import key_weights\nprint(key_weights()['salesforce_id'])\n"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    assert done.stdout.split() == ["1000"]


ARCHIVE = ("archive", {"article": "things/alder", "reason": "no longer bought from"})
BY_THINGS = Caller("things/curator", "agent")
TWO = [("admit", {"article": "things/alder", "frontmatter": {"title": "Alder", "identity": {"code": ["a-1"]}},
                  "reason": "a maker"}),
       ("admit", {"article": "things/alder-works",
                  "frontmatter": {"title": "Alder Works", "identity": {"code": ["w-1"]}},
                  "reason": "a maker"})]


def test_a_curator_does_not_undo_what_a_caller_decided_until_something_new_arrives(tmp_path: Path) -> None:
    agent, other = things(tmp_path, admit=True, archive=True, merge=True, split=True), Caller("laptop", "person")
    lift = "until a new fact or record about it arrives"

    def run(store: MemoryStore, *calls: tuple[str, dict[str, Any]], at: datetime, layer: Any = None,
            by: Agent = agent) -> list[str]:
        return said(curate(store, by, list(calls), tmp_path, at=at, extraction=layer))

    # a no on a curator's act is a no on what it names: the archive is refused, never left to wait
    store = MemoryStore()
    run(store, TWO[0], at=hour(0))
    propose(store, Proposal("p_theirs", "article.archive", "things/alder", Caller("people/curator", "agent"),
                            stamp(hour(0)), reason="quiet"))
    run(store, (ARCHIVE[0], {**ARCHIVE[1], "proposals": ["p_theirs"]}), at=hour(1), by=replace(agent, authority=Authority()))
    [act] = [p for p in proposals(store, "waiting") if p.by.name == "things/curator"]
    decide(store, YOU, reject=[Decision(act.id, "we still buy spares")], clock=lambda: hour(2))
    assert row(store, "p_theirs").status == "rejected"
    assert run(store, ARCHIVE, at=hour(3)) == [(
        refusal(f"a caller rejected archive of things/alder in p_theirs: we still buy spares: it is not done "
                f"again {lift}"))]
    assert proposals(store, "waiting") == [] and store.article("things/alder").identity.status == "active"
    mine = told(store, "article.archive", "things/alder", "archive it after all", hour(4), by=other)  # never refused
    assert "archived" in run(store, (ARCHIVE[0], {**ARCHIVE[1], "proposals": [mine]}), at=hour(4))[0]

    # a rejected merge, asked again in the other order, until a newer held record binds one of the pair
    store = MemoryStore()
    run(store, *TWO, at=hour(0))
    run(store, ("merge", {"article": "things/alder", "other": "things/alder-works", "reason": "one maker"}), at=hour(1),
        by=replace(agent, authority=Authority()))
    [no] = proposals(store, "waiting")
    decide(store, YOU, reject=[Decision(no.id, "two makers")], clock=lambda: hour(2))
    again = ("merge", {"article": "things/alder-works", "other": "things/alder", "reason": "one maker"})
    assert f"a caller rejected merge of things/alder and things/alder-works in {no.id}: two makers" in run(
        store, again, at=hour(3))[0]
    held(store, "w-1", hour(1))  # dated before the no: nothing new
    assert "refused" in run(store, again, at=hour(4))[0]
    held(store, "w-1", hour(5))
    assert "merged" in run(store, again, at=hour(6))[0]

    # a caller's admit, carried out: neither the old records it brings in, read late, nor the curator's own re-key is
    # anything new
    store = MemoryStore()
    layer = FakeExtraction()
    asked = told(store, "article.admit", "things/alder", "keep Alder", hour(0))
    run(store, ("admit", {"article": "things/alder",
                          "frontmatter": {"title": "Alder", "identity": {"code": ["a-1"]}},
                          "reason": "asked", "proposals": [asked]}),
        at=hour(1))
    held(store, "a-1", hour(-1))
    dated(store, layer, "things/alder", hour(-1), tied=hour(2))
    run(store, ("edit", {"article": "things/alder", "frontmatter": {"identity": {"code": ["a-2"]}},
                         "reason": "its new code"}), at=hour(2))
    dated(store, layer, "things/alder", hour(-2), tied=hour(3))
    assert run(store, ARCHIVE, at=hour(3), layer=layer) == [
        refusal(f"a caller admitted things/alder in {asked}: keep Alder: an archive of it is not done {lift}")]
    dated(store, layer, "things/alder", hour(4))
    assert run(store, ARCHIVE, at=hour(5), layer=layer)[0].startswith("{'article': 'things/alder'")

    # a caller's admit carried out under another path than the one asked holds on the article it made
    store = MemoryStore()
    bolt = told(store, "article.admit", "things/bolt", "keep Bolt", hour(0))
    run(store, ("admit", {"article": "things/bolt-co", "frontmatter": {"title": "Bolt Co"}, "reason": "asked",
                          "proposals": [bolt]}), at=hour(1))
    assert run(store, ("archive", {"article": "things/bolt-co", "reason": "quiet"}), at=hour(2)) == [
        refusal(f"a caller admitted things/bolt-co in {bolt}: keep Bolt: an archive of it is not done {lift}")]

    # a caller's archive of an article a caller made refuses an admit back
    store = MemoryStore()
    made = told(store, "article.admit", "things/alder", "keep Alder", hour(0))
    run(store, ("admit", {"article": "things/alder", "frontmatter": {"title": "Alder"}, "reason": "asked",
                          "proposals": [made]}), at=hour(0))
    gone = told(store, "article.archive", "things/alder", "we stopped buying", hour(1))
    run(store, (ARCHIVE[0], {**ARCHIVE[1], "proposals": [gone]}), at=hour(1))
    assert f"a caller archived things/alder in {gone}: we stopped buying: an admit of it" in run(
        store, TWO[0], at=hour(2))[0]

    # a caller's archive asked on a merged-away path holds on the article it landed on, once the path is split out
    store = MemoryStore()
    run(store, *TWO, at=hour(0))
    run(store, ("merge", {"article": "things/alder", "other": "things/alder-works", "reason": "one"}), at=hour(1))
    gone = told(store, "article.archive", "things/alder-works", "we stopped buying", hour(2))
    run(store, ("archive", {"article": "things/alder-works", "reason": "asked", "proposals": [gone]}), at=hour(2))
    run(store, ("split", {"article": "things/alder", "into": [{"article": "things/alder-works"}],
                          "reason": "two makers"}), at=hour(3))
    assert f"a caller archived things/alder in {gone}" in run(store, TWO[0], at=hour(4))[0]

    # a caller's merge, carried out, moves old facts: the split is refused until news of either article
    store = MemoryStore()
    layer = FakeExtraction()
    run(store, *TWO, at=hour(0))
    dated(store, layer, "things/alder-works", hour(0))
    merge = told(store, "article.merge", "things/alder", "merge it with things/alder-works", hour(1))
    run(store, ("merge", {"article": "things/alder", "other": "things/alder-works", "reason": "asked",
                          "proposals": [merge]}), at=hour(2))
    split = ("split", {"article": "things/alder", "into": [{"article": "things/alder-works"}], "reason": "two makers"})
    assert f"a caller merged things/alder and things/alder-works in {merge}" in run(store, split, at=hour(3),
                                                                                   layer=layer)[0]
    dated(store, layer, "things/alder", hour(4))
    assert "is split, into things/alder-works" in run(store, split, at=hour(5), layer=layer)[0]

    # two that land: a merge of two articles a caller made
    store = MemoryStore()
    for name, key in (("Alder", "a-1"), ("Alder Works", "w-1")):
        made = told(store, "article.admit", f"things/{name.lower().replace(' ', '-')}", name, hour(0))
        run(store, ("admit", {"article": f"things/{_slug(name)}",
                              "frontmatter": {"title": name, "identity": {"code": [key]}},
                              "reason": "asked", "proposals": [made]}),
            at=hour(0))
    assert "merged" in run(store, ("merge", {"article": "things/alder", "other": "things/alder-works",
                                             "reason": "one maker"}), at=hour(1))[0]

    # an admit carrying out an ask is checked on the article it lands on, but for the ask's own path
    store = MemoryStore()
    run(store, TWO[0], at=hour(0))
    gone = told(store, "article.archive", "things/alder", "we stopped buying", hour(1))
    run(store, (ARCHIVE[0], {**ARCHIVE[1], "proposals": [gone]}), at=hour(1))
    bolt = told(store, "article.admit", "things/bolt", "keep Bolt", hour(2))
    assert run(store, ("admit", {"article": "things/alder", "frontmatter": {"title": "Alder"},
                                 "reason": "the one meant", "proposals": [bolt]}), at=hour(2)) == [(
        refusal(f"a caller archived things/alder in {gone}: we stopped buying: an admit of it is not done {lift}. "
                f"The ask this act carries out, {bolt}, stays accepted until then, or until a caller asks for "
                "things/alder itself"))]
    assert row(store, bolt).status == "accepted"
    back = told(store, "article.admit", "things/alder", "bring Alder back", hour(3))
    run(store, ("admit", {"article": "things/alder", "frontmatter": {"title": "Alder"}, "reason": "asked",
                          "proposals": [back]}), at=hour(3))
    assert store.article("things/alder").identity.status == "active"

    # a yes the curator leaves is shown as not carried out yet, and wakes it once, not on every pass
    (tmp_path / "settings.yaml").write_text("{}\n")
    with Cerebro(tmp_path, store=MemoryStore(), extraction=FakeExtraction(), clock=lambda: NOW,
                 agent_run=PerAgent()) as workspace:
        workspace.store.create(Identity("things/alder", "things", "Alder", {}, "active"))
        workspace.run_once()
        left = told(workspace.store, "article.archive", "things/alder", "archive it", NOW)
        assert held_lines(workspace) == [(f"{left} archive of things/alder: accepted, not carried out yet: its "
                                          "curator carries it out on its next run")]
        assert "things/curator" in workspace.run_once().due
        assert "things/curator" not in workspace.run_once().due


def test_a_yes_on_what_a_curator_stated_lands_at_once_and_on_an_ask_waits_for_its_curator(tmp_path: Path) -> None:
    store, agent = MemoryStore(), things(tmp_path)
    for id, name in (("things/alder", "Alder"), ("things/alder-works", "Alder Works"), ("things/cedar", "Cedar")):
        store.create(Identity(id, "things", name, {}, "active"))
    curate(store, agent, [("admit", {"article": "things/birch", "frontmatter": {"title": "Birch"},
                                     "reason": "a maker"}),
                          ("merge", {"article": "things/alder", "other": "things/alder-works", "reason": "one"})],
           tmp_path)
    propose(store, Proposal("p_theirs", "article.archive", "things/cedar", Caller("people/curator", "agent"),
                            stamp(NOW), reason="quiet"))
    asked = [p.id for p in proposals(store, "waiting")]
    decide(store, YOU, accept=asked, clock=lambda: NOW)
    asked.append(told(store, "article.admit", "things/dune", "keep Dune", NOW))
    assert [(row(store, id).status, row(store, id).decided_by, bool(row(store, id).applied)) for id in asked] == [
        ("accepted", YOU, True), ("accepted", YOU, True), ("accepted", YOU, False), ("accepted", YOU, False)]
    assert [(a.identity.id, a.identity.status) for a in store.query("things")] == [
        ("things/alder", "active"), ("things/alder-works", "merged"), ("things/birch", "active"),
        ("things/cedar", "active")]  # what the curator stated is made by the yes, and the asks wait for it

    cedar, dune = asked[2:]
    curate(store, agent, [("archive", {"article": "things/cedar", "reason": "asked", "proposals": [cedar]}),
                          ("admit", {"article": "things/dune", "frontmatter": {"title": "Dune"}, "reason": "asked",
                                     "proposals": [dune]})], tmp_path)
    assert [(a.identity.id, a.identity.status) for a in store.query("things")] == [
        ("things/alder", "active"), ("things/alder-works", "merged"), ("things/birch", "active"),
        ("things/cedar", "archived"), ("things/dune", "active")]
    assert all(row(store, id).applied for id in asked)


def test_a_curators_act_that_carries_out_a_yes_lands_as_its_own_whatever_its_authority_and_the_yes_stays_one(
        tmp_path: Path) -> None:
    store, agent = MemoryStore(), things(tmp_path)
    store.create(Identity("things/dune", "things", "Dune", {}, "active"))
    asked = told(store, "article.admit", "things/alder", "keep Alder", NOW)
    propose(store, Proposal("p_waits", "article.admit", "things/alder", Caller("people/curator", "agent"), stamp(NOW),
                            payload={"name": "Alder"}))
    done = curate(store, agent, [("admit", {"article": "things/alder", "frontmatter": {"title": "Alder"},
                                            "reason": "asked",
                                            "proposals": [asked, "p_waits"]})],
                  tmp_path, at=hour(1))
    act = next(p for p in proposals(store) if p.by == BY_THINGS)
    assert done.admitted == ["things/alder"] and (act.status, act.decided_by, act.cites) == (
        "accepted", BY_THINGS, [asked, "p_waits"])
    assert [(p.id, p.decided_at) for p in proposals(store) if p.decided_by == YOU] == [(asked, stamp(NOW))]
    assert [(row(store, id).status, row(store, id).decided_by, row(store, id).applied) for id in (asked, "p_waits")] == [
        ("accepted", YOU, act.applied), ("accepted", BY_THINGS, act.applied)]
    assert store.article("things/alder").identity.admitted_by == YOU

    # an act that waited, accepted with the proposal it named, is carried out with it
    propose(store, Proposal("p_theirs", "article.archive", "things/dune", Caller("people/curator", "agent"),
                            stamp(NOW), reason="quiet"))
    curate(store, agent, [("archive", {"article": "things/dune", "reason": "quiet", "proposals": ["p_theirs"]})],
           tmp_path)
    [waits] = [p for p in proposals(store, "waiting") if p.by == BY_THINGS]
    decide(store, YOU, accept=[waits.id], clock=lambda: NOW)  # it stated the archive: the yes applies it
    assert store.article("things/dune").identity.status == "archived"
    assert row(store, "p_theirs").applied == row(store, waits.id).applied != {}

    # a merge asked in one order and carried out in the other keeps the article the caller named first
    store.create(Identity("things/alder-works", "things", "Alder Works", {}, "active"))
    merge = told(store, "article.merge", "things/alder", "merge it with things/alder-works", NOW)
    done = curate(store, agent, [("merge", {"article": "things/alder-works", "other": "things/alder", "reason": "asked",
                                            "proposals": [merge]})], tmp_path)
    assert "'merged': 'things/alder-works'" in said(done)[0] and redirects(store) == {"things/alder-works": "things/alder"}

    # a yes is never left to wait behind an act on another collection
    (tmp_path / "agents" / "parts").mkdir()
    (tmp_path / "agents" / "parts" / "curator.md").write_text(
        "---\nevidence:\n  - query: { from: parts }\nheartbeat: [change]\n---\n\nKeep parts.\n")
    ask = told(store, "article.admit", "things/elm", "keep Elm", NOW)
    done = curate(store, agent, [("admit", {"article": "parts/elm", "frontmatter": {"title": "Elm"},
                                            "reason": "a part",
                                            "proposals": [ask]})],
                  tmp_path)
    assert "is accepted by a caller" in said(done)[0] and not [p for p in proposals(store, "waiting") if ask in p.cites]

    # a yes on a proposal its own waiting act names is carried out all the same
    propose(store, Proposal("p_fir", "article.admit", "things/fir", Caller("people/curator", "agent"), stamp(NOW),
                            payload={"name": "Fir", "keys": {}}))
    fir = ("admit", {"article": "things/fir", "frontmatter": {"title": "Fir"}, "reason": "agreed",
                     "proposals": ["p_fir"]})
    curate(store, agent, [fir], tmp_path)
    decide(store, YOU, accept=["p_fir"], clock=lambda: NOW)
    curate(store, agent, [fir], tmp_path)
    assert store.article("things/fir") is not None and row(store, "p_fir").applied != {}


def test_an_accepted_proposal_whose_target_is_gone_or_done_closes_with_no_model(tmp_path: Path) -> None:
    things(tmp_path)
    (tmp_path / "agents" / "things" / "curator.md").write_text(  # it reads no article: nothing it reads moves
        "---\nevidence:\n  - held: {}\nheartbeat: [change]\n---\n\nKeep things.\n")
    (tmp_path / "settings.yaml").write_text("{}\n")
    with Cerebro(tmp_path, store=MemoryStore(), extraction=FakeExtraction(), clock=lambda: NOW,
                 agent_run=PerAgent()) as workspace:
        store = workspace.store
        for id, status in (("things/alder", "active"), ("things/birch", "active"), ("things/dune", "active")):
            store.create(Identity(id, "things", id[7:].title(), {}, status))
        workspace.run_once()
        propose(store, Proposal("p_theirs", "article.archive", "things/dune", Caller("people/curator", "agent"),
                                stamp(NOW), reason="quiet"))
        curate(store, replace(workspace.agent("things/curator"), authority=Authority()), [
            ("archive", {"article": "things/dune", "reason": "quiet", "proposals": ["p_theirs"]})], tmp_path)
        [act] = [p.id for p in proposals(store, "waiting") if p.by.name == "things/curator"]
        decide(store, YOU, accept=[act], clock=lambda: NOW)
        rows = [told(store, "article.admit", "things/alder", "keep Alder", NOW),
                told(store, "article.archive", "things/birch", "archive it", NOW), act, "p_theirs"]
        for id in ("things/birch", "things/dune"):  # taken out by another road since
            gone = store.article(id).identity
            gone.status = "archived"
            store.set_identity(gone)
        result = workspace.run_once()
        assert "things/curator" not in result.due
        assert [(row(store, id).status, row(store, id).decision_reason) for id in rows] == [
            ("withdrawn", "things/alder is in the working set already, so nothing is left to do"),
            ("withdrawn", "things/birch is archived already, so nothing is left to do"),
            ("accepted", ""), ("accepted", "quiet")]  # stated, so the yes archived it


# -- what a curator reads: its replies and its opening -----------------------------------------------------------------

def test_a_reply_says_done_waits_or_refused_and_which_proposals_it_carried_out(tmp_path: Path) -> None:
    import ast

    from cerebro.run import refused

    store, agent = MemoryStore(), things(tmp_path, admit=True)
    yes = told(store, "article.admit", "things/birch", "keep Birch", hour(0))
    done = curate(store, agent, [("admit", {"article": "things/alder", "frontmatter": {"title": "Alder"},
                                            "reason": "a maker"}),
                                 ("archive", {"article": "things/alder", "reason": "gone quiet"}),
                                 ("archive", {"article": "things/oak", "reason": "gone quiet"}),
                                 ("admit", {"article": "things/birch", "frontmatter": {"title": "Birch"},
                                            "reason": "asked",
                                            "proposals": [yes]})], tmp_path)
    made, waits, no, carried = map(ast.literal_eval, said(done))
    assert made["note"] == "things/alder is a new article in the working set."
    assert waits["note"] == f"waits for a caller, in {waits['proposed']}" and "waits_for" not in waits
    assert no["note"] == f"refused: {no['refused']}" and refused(no) and not refused(made)
    assert not refused({"rejected": [yes], "refused": {"p_x": "p_x is accepted already"}})  # reject's, in part
    assert carried["carried_out"] == [yes] and "answers" not in carried


def test_the_opening_marks_what_is_new_since_the_last_run_and_names_an_accepted_wake(tmp_path: Path) -> None:
    (tmp_path / "agents" / "things").mkdir(parents=True)
    (tmp_path / "settings.yaml").write_text("{}\n")
    (tmp_path / "agents" / "things" / "curator.md").write_text(
        "---\nauthority: { admit: true }\nevidence:\n  - query: { from: things }\nheartbeat: [change]\n---\n\nKeep.\n")
    run = PerAgent()
    with Cerebro(tmp_path, store=MemoryStore(), extraction=FakeExtraction(), clock=lambda: NOW, agent_run=run) as ws:
        run.calls["things/curator"] = [("admit", {"article": "things/alder", "frontmatter": {"title": "Alder"},
                                                  "reason": "a maker"})]
        ws.curate(ws.agent("things/curator"))
        assert "[new]" not in run.prompts["things/curator"][-1]  # a first run marks nothing
        yes = told(ws.store, "article.admit", "things/birch", "keep Birch", NOW)
        run.calls["things/curator"] = [("admit", {"article": "things/birch", "frontmatter": {"title": "Birch"},
                                                  "reason": "asked",
                                                  "proposals": [yes]})]
        ws.run_once()
        woken = run.prompts["things/curator"][-1]
        assert f"What woke this run: a proposal was accepted for your collection: {yes}" in woken
        assert "What woke this run: a change wake" not in woken  # the accepted proposal alone woke it
        assert "## Accepted proposals for your collection" in woken
        ws.store.create(Identity("things/cedar", "things", "Cedar"))
        ws.curate(ws.agent("things/curator"))
        marked = [line for line in run.prompts["things/curator"][-1].splitlines() if "[new]" in line]
        assert len(marked) == 1 and "Cedar" in marked[0]  # what its own acts made is not news to it
        tell(ws.store, None, YOU, "admit it", target="things/Fir Group", kind="article.admit",
             clock=lambda: NOW)  # a bare name: no path to make it at is shown
        run.calls["things/curator"] = []
        ws.curate(ws.agent("things/curator"))
        assert "admit what a caller named Fir Group," in run.prompts["things/curator"][-1]
        assert "at things/fir-group" not in run.prompts["things/curator"][-1]


def test_a_curator_left_out_by_name_is_shown_again(tmp_path: Path) -> None:
    store, agent, prompts = MemoryStore(), things(tmp_path), []
    curate(store, agent, [("leave_out", {"name": "Cedar", "keys": {"domain": ["cedar.example"]},
                                         "reason": "named once"})], tmp_path, at=hour(0))
    curate(store, agent, [], tmp_path, prompts, at=hour(1))
    assert "## Candidates you left out" in prompts[0]
    assert "- Cedar, domain cedar.example: named once, 2026-11-17" in prompts[0]


def test_a_merged_path_is_followed_by_every_reader_and_a_proposer_is_shown_where_its_proposal_was_made(
        tmp_path: Path) -> None:
    store = MemoryStore()
    layer = FakeExtraction()
    store.create(Identity("things/alder", "things", "Alder"))
    store.create(Identity("things/alder-works", "things", "Alder Works"))
    store.create(Identity("parts/bolt", "parts", "Bolt"))
    store.set_field("parts/bolt", "linked", Property(["things/alder-works"], Caller("parts/curator", "agent"),
                                                     stamp(NOW)))
    store.write_compilation(Compilation("things/alder", "Overview", "Alder is a thing.", by="things/article"))
    keeper = things(tmp_path, merge=True)
    curate(store, keeper, [("merge", {"article": "things/alder", "other": "things/alder-works", "reason": "one"})],
           tmp_path)
    dated(store, layer, "things/alder", hour(1))  # a fact of the article the merged path leads to, and of it alone
    lookup, writer = StoreLookup(store, layer, clock=lambda: hour(2)), Caller("parts/article", "agent")
    (tmp_path / "agents" / "parts").mkdir(parents=True)
    (tmp_path / "agents" / "parts" / "article.md").write_text(
        "---\nevidence:\n  - articles: [this.linked]\n  - articles: [things/alder-works]\n---\n\nWrite it.\n")

    shown = render(gather(load_agent(tmp_path / "agents" / "parts" / "article.md", tmp_path / "agents"), lookup, {},
                          this="parts/bolt", now=hour(2)))
    assert "articles/things/alder.md" in shown and "does not exist yet" not in shown
    assert [f.text for f in lookup.query(writer, "facts", {"articles": "things/alder-works"}).items] == [
        "things/alder news."]
    assert [a.identity.id for a in lookup.query(writer, "things", {"id": "things/alder-works"}).items] == [
        "things/alder"]
    assert lookup.find(writer, "things/alder-works").matches == ["things/alder"]
    curate(store, keeper, [("edit", {"article": "things/alder-works", "reason": "its note",
                                     "frontmatter": {"instructions": "Say what it is."}})], tmp_path, at=hour(3))
    assert [p.target for p in proposals(store) if p.kind == "article.instruct"] == ["things/alder"]
    assert held_by(store, "parts/bolt", "things") == ["things/alder"]  # the label on what holds it
    bolt = Group([Row("p_1", "parts/curator", "parts", "Bolt", path="parts/bolt", linked=["things/alder-works"])])
    [top] = tree([bolt], {"things/alder": "Alder"}, redirects(store))  # the first-run tree
    assert top.article == ("things/alder", "Alder") and top.under == [bolt]
    store.append("merges", {"at": stamp(NOW), "redirect": "things/pegs", "to": "things/alder", "path": "things/pegs"})
    store.set_field("parts/bolt", "linked", Property(["things/pegs"], Caller("parts/curator", "agent"), stamp(NOW)))
    order = tmp_path / "order"
    for collection in ("parts", "things"):  # a path no article holds, which the first run led to another
        (order / collection).mkdir(parents=True)
        (order / collection / "article.md").write_text("---\nevidence:\n  - articles: [this.linked]\n---\n\nWrite.\n")
    agents = [load_agent(order / c / "article.md", order) for c in ("parts", "things")]
    assert collection_order(store, agents, ["parts", "things"]).groups == [["things"], ["parts"]]

    (tmp_path / "agents" / "parts" / "curator.md").write_text("---\nheartbeat: [change]\n---\n\nKeep parts.\n")
    proposer = load_agent(tmp_path / "agents" / "parts" / "curator.md", tmp_path / "agents")
    curate(store, proposer, [("admit", {"article": "things/pat-quill", "frontmatter": {"title": "Pat Quill"},
                                        "reason": "a maker"})], tmp_path,
           at=hour(4))
    [asked] = proposals(store, "waiting")
    curate(store, things(tmp_path, admit=True), [("admit", {"article": "things/patricia-quill",
                                                            "frontmatter": {"title": "Patricia Quill"},
                                                            "reason": "one maker",
                                                            "proposals": [asked.id]})], tmp_path, at=hour(5))
    quiet = run_curator(proposer, lookup=lookup, store=store, agent_run=ScriptedRun(lambda p: {}, []), root=tmp_path,
                        functions={}, agent_tools={}, clock=lambda: hour(6), changed_only=True)
    assert quiet.skipped  # the decision does not wake the proposer
    prompts: list[str] = []
    curate(store, proposer, [], tmp_path, prompts, at=hour(7))
    assert "- your proposal for things/pat-quill was made as things/patricia-quill" in prompts[0]


def test_an_item_the_budget_cut_wakes_no_quiet_pass_and_reads_new_when_first_shown(tmp_path: Path) -> None:
    store = MemoryStore()
    for n in range(40):
        store.create(Identity(f"things/t{n:02d}", "things", f"Thing {n:02d} " + "word " * 40))
    (tmp_path / "agents" / "things").mkdir(parents=True)
    file = tmp_path / "agents" / "things" / "curator.md"

    def agent(tokens: int) -> Agent:
        file.write_text(f"---\nevidence:\n  - query: {{ from: things }}\nbudget: {{ tokens_per_run: {tokens} }}\n"
                        "heartbeat: [change]\n---\n\nKeep things.\n")
        return load_agent(file, tmp_path / "agents")

    small, prompts = agent(3000), []
    curate(store, small, [], tmp_path, prompts)
    shown = {line for line in prompts[0].splitlines() if line.startswith("- [^things/")}
    assert 0 < len(shown) < 40  # the budget cut some
    quiet = run_curator(small, lookup=StoreLookup(store, FakeExtraction(), clock=lambda: NOW), store=store,
                        agent_run=ScriptedRun(lambda p: {}, []), root=tmp_path, functions={}, agent_tools={},
                        clock=lambda: NOW, changed_only=True)
    assert quiet.skipped  # what was cut is no news
    curate(store, agent(400000), [], tmp_path, prompts)
    marked = [line for line in prompts[1].splitlines() if line.startswith("- [new] [^things/")]
    assert len(marked) == 40 - len(shown)  # each cut item reads new once shown, and nothing read before does
