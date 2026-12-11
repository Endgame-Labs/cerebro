"""A curator admits, archives, merges and splits through its run, and the working set decides what is extracted."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from conftest import GTM, reached, refusal
from test_held import PerAgent

from cerebro import Cerebro
from cerebro.agent import Agent, Authority, load_agent
from cerebro.article import Compilation, Identity, Property
from cerebro.caller import Caller
from cerebro.clock import stamp
from cerebro.connector import Record
from cerebro.curate import Curated, run_curator
from cerebro.evidence import gather, render
from cerebro.fakes import FakeConnector, FakeExtraction, MemoryStore, ScriptedRun
from cerebro.identity import redirects
from cerebro.lookup import StoreLookup
from cerebro.records import TOLD, Decision, Proposal, decide, proposals, propose, tell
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


def dated(store: MemoryStore, layer: FakeExtraction, article: str, at: datetime) -> None:
    """A tell to `article` dated `at`, kept in the store and taken in by the facts layer, so the article reads its
    facts."""
    record = store.keep(Record(id=f"r-{article}-{stamp(at)}", source=TOLD, revision="1", at=stamp(at),
                               fields={"target": article}, body=f"{article} news."))
    layer.extract(record)


def held(store: MemoryStore, code: str, at: datetime) -> None:
    """A record of `src`, dated `at`, left unread, that carries the key code `code`."""
    store.keep_unread("src", [Record(id=f"h-{code}-{stamp(at)}", source="src", revision="1", at=stamp(at),
                                     keys={"code": [code]})])


def record(id: str, **keys: list[str]) -> Record:
    return Record(id=id, source="mail", revision="1", keys=dict(keys))


def test_a_curator_admits_an_article_and_a_record_with_its_key_is_in_scope(
        tmp_path: Path) -> None:
    store, prompts = MemoryStore(), []
    store.append("mcp-requests", {"at": "2026-11-16T10:00:00Z", "tool": "find", "args": {"name": "Acme Corp"},
                                  "caller": "outside", "result": "miss", "signal": "admit"})
    mail = record("mail:1", domain=["ACME.example"])
    assert not reached(store, mail)

    done = curate(store, curator(), [("admit", {"article": "accounts/acme-corp",
                                                "frontmatter": {"title": "Acme Corp", "identity": {"domain": ["acme.example"]}},
                                                "reason": "asked for 1 time this week"})], tmp_path, prompts)
    assert done.admitted == ["accounts/acme-corp"] and done.run is not None and done.run.status == "done"
    assert "Acme Corp" in prompts[0]  # the miss an outside agent left is the curator's evidence
    assert store.rows("agent-runs")[-1].data["agent"] == "accounts/curator"
    assert [r.data["status"] for r in store.latest("proposals")] == ["accepted"]

    assert reached(store, mail)
    assert not reached(store, record("mail:2", domain=["globex.example"]))

    archived = curate(store, curator(), [("archive", {"article": "accounts/acme-corp", "reason": "no activity in 90 days"})],
                      tmp_path)
    assert archived.archived == [] and len(archived.proposed) == 1  # the template's archive: false, so it waits
    decide(store, YOU, accept=archived.proposed, clock=lambda: NOW)
    assert not reached(store, mail)  # the yes archives it, as its curator stated it


def test_a_curator_that_archives_on_its_own_can_admit_what_it_archived_back(tmp_path: Path) -> None:
    store = MemoryStore()
    mail = record("mail:1", domain=["acme.example"])
    alone = replace(curator(), authority=Authority(admit=True, archive=True))  # its file sets these two true
    curate(store, alone, [("admit", {"article": "accounts/acme-corp",
                                     "frontmatter": {"title": "Acme Corp", "identity": {"domain": ["acme.example"]}},
                                     "reason": "asked for 1 time this week"})], tmp_path)
    archived = curate(store, alone, [("archive", {"article": "accounts/acme-corp", "reason": "no activity in 90 days"})], tmp_path)
    assert archived.archived == ["accounts/acme-corp"] and not reached(store, mail)
    back = curate(store, alone, [("admit", {"article": "accounts/acme-corp", "frontmatter": {"title": "acme corp"},
                                            "reason": "asked again"})], tmp_path)
    assert back.admitted == ["accounts/acme-corp"] and reached(store, mail)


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
    assert reached(store, record("call:1", phone=["555"]))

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


def test_a_curator_whose_facts_line_is_about_another_collection_runs_after_that_collections_curator(
        tmp_path: Path) -> None:
    from cerebro.agent import load_agents
    from cerebro.curate import curator_order

    for collection, line in (("parts", "  - facts: { about: things/* }\n"), ("things", "  - facts: {}\n")):
        (tmp_path / "agents" / collection).mkdir(parents=True)
        (tmp_path / "agents" / collection / "curator.md").write_text(f"---\nevidence:\n{line}---\n\nKeep them.\n")
    curators, _ = load_agents(tmp_path / "agents")
    assert [a.id for a in curator_order(curators)] == ["things/curator", "parts/curator"]


def test_the_working_set_a_connector_is_bounded_by_is_the_one_a_pass_extracts_by() -> None:
    from cerebro.curate import working_set

    store = MemoryStore()
    store.create(Identity("things/alder", "things", "Alder", {"domain": ["alder.example"]}))
    store.create(Identity("things/birch-yard", "things", "Birch Yard", {"domain": ["birch.example"]}, "archived"))
    store.create(Identity("people/ann", "people", "Ann", {"domain": ["ann.example"]}, "merged"))
    bounds = {value for who in working_set(store) for value in who.keys.get("domain", [])}
    assert bounds == {"alder.example"}
    for value in ("alder.example", "birch.example", "ann.example"):
        assert reached(store, record("mail:1", domain=[value])) == (value in bounds)


def test_a_key_lands_named_as_given(tmp_path: Path) -> None:
    store, agent = MemoryStore(), things(tmp_path, admit=True)
    curate(store, agent, [("admit", {"article": "things/alder",
                                     "frontmatter": {"title": "Alder", "identity": {"Thing Code ": ["T-1"]}},
                                     "reason": "a maker"})], tmp_path)
    assert store.article("things/alder").identity.keys == {"Thing Code": ["T-1"]}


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


def test_a_repeat_of_a_curators_own_waiting_proposal_is_filed_beside_it(tmp_path: Path) -> None:
    held = replace(curator(), authority=Authority(admit=False, archive=False, merge=False, split=False))
    store = MemoryStore()
    curate(store, held, [("admit", {"article": "accounts/globex", "frontmatter": {"title": "Globex"},
                                    "reason": "a meeting"})], tmp_path)
    again = curate(store, held, [("admit", {"article": "accounts/globex", "frontmatter": {"title": "Globex"},
                                            "reason": "the meeting again"})], tmp_path)
    assert again.proposed and len(proposals(store, "waiting")) == 2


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
    """A collection about the workspace's own members: a member admitted by name or by a row's keys lands with the
    own address it is keyed by."""
    from test_held import ALL, CURATOR

    (tmp_path / "agents" / "members").mkdir(parents=True)
    (tmp_path / "agents" / "members" / "curator.md").write_text(
        CURATOR.format(authority=ALL, extra="", prompt="Keep the workspace's own members."))
    (tmp_path / "workspace.md").write_text("---\nidentity: { domains: [ourco.example] }\n---\n\nWho we are.\n")
    (tmp_path / "settings.yaml").write_text("{}\n")
    user = Record(id="u1", source="notes", revision="1", at="2026-11-15T09:00:00Z",
                  keys={"email": ["bo@ourco.example"]}, fields={"name": "Bo Lin"})
    note = Record(id="n1", source="notes", revision="1", at="2026-11-16T09:00:00Z",
                  keys={"attendees": ["Ann Ross, Kim Vale"]}, fields={"ours": ["Kim Vale"]},
                  body="Kim Vale will send Ann Ross the plan.")
    run = PerAgent()
    run.calls["members/curator"] = [
        ("admit", {"article": "members/kim-vale",
                   "frontmatter": {"title": "Kim Vale", "identity": {"email": ["kim@ourco.example"]}},
                   "reason": "A member."}),
        ("admit", {"article": "members/bo-lin",
                   "frontmatter": {"title": "Bo Lin", "identity": {"email": ["bo@ourco.example"]}},
                   "reason": "A member, by their own record."})]
    with Cerebro(tmp_path, store=MemoryStore(), extraction=FakeExtraction(names=["Kim Vale", "Ann Ross"]),
                 clock=lambda: NOW, connectors=[FakeConnector("notes", [user, note])], agent_run=run) as workspace:
        workspace.run_once(agents=False)
        workspace.curate(next(a for a in workspace.agents if a.id == "members/curator"))
        assert {a.identity.id: a.identity.keys for a in workspace.store.query("members")} == {
            "members/kim-vale": {"email": ["kim@ourco.example"]}, "members/bo-lin": {"email": ["bo@ourco.example"]}}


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

    from cerebro.curate import Gone, apply

    store = MemoryStore()
    for id, title in (("things/alder", "Alder"), ("things/alder-inc", "Alder Inc"), ("things/vega", "Vega")):
        store.create(Identity(id, "things", title))
    apply(store, _accepted("article.merge", "things/alder", {"with": "things/alder-inc"}), "2026-11-18T09:00:00Z")
    merged = next(id for id in ("things/alder", "things/alder-inc")
                  if store.article(id).identity.status == "merged")
    with pytest.raises(Gone, match=f"{merged} was merged away already"):
        apply(store, _accepted("article.merge", merged, {"with": "things/vega"}), "2026-11-18T09:01:00Z")


ARCHIVE = ("archive", {"article": "things/alder", "reason": "no longer bought from"})
BY_THINGS = Caller("things/curator", "agent")
TWO = [("admit", {"article": "things/alder", "frontmatter": {"title": "Alder", "identity": {"code": ["a-1"]}},
                  "reason": "a maker"}),
       ("admit", {"article": "things/alder-works",
                  "frontmatter": {"title": "Alder Works", "identity": {"code": ["w-1"]}},
                  "reason": "a maker"})]


def test_a_callers_keep_holds_against_a_curators_archive_with_nothing_new_whether_or_not_the_article_was_active(
        tmp_path: Path) -> None:
    from cerebro.curate import close_moot

    agent = things(tmp_path, admit=True, archive=True)
    for active in (True, False):
        store = MemoryStore()
        curate(store, agent, [TWO[0]], tmp_path, at=hour(0))
        if not active:
            curate(store, agent, [ARCHIVE], tmp_path, at=hour(1))
        assert store.article("things/alder").identity.status == ("active" if active else "archived")
        asked = told(store, "article.admit", "things/alder", "keep Alder", hour(2))
        assert close_moot(store, {"things"}) == []  # a pass leaves the keep standing
        kept = refusal(f"a caller admitted things/alder in {asked}: keep Alder: an archive of it is not done until a "
                       "new fact or record about it arrives")
        if active:  # before its curator carries it out
            assert said(curate(store, agent, [ARCHIVE], tmp_path, at=hour(3))) == [kept]
        curate(store, agent, [("admit", {"article": "things/alder", "frontmatter": {"title": "Alder"},
                                          "reason": "asked", "proposals": [asked]})], tmp_path, at=hour(4))
        assert said(curate(store, agent, [ARCHIVE], tmp_path, at=hour(5))) == [kept]  # and after
        assert store.article("things/alder").identity.status == "active"


def test_a_callers_admit_sent_while_a_curators_archive_writes_is_never_undone_by_that_archive(tmp_path: Path) -> None:
    """The caller's admit is sent from another thread as the archive writes, after the curator read what holds it back:
    it lands before that read or after the archive, and either way the article stays active."""
    import threading

    from cerebro.fakes import FakeSecrets

    agent, sent = things(tmp_path, admit=True, archive=True), threading.Event()

    class Racing(MemoryStore):
        def _set_identity(self, identity: Identity) -> None:
            if identity.status == "archived" and not sent.is_set():
                sent.set()
                admit.start()
                admit.join(0.5)  # an admit the store lets in lands now; one it holds back, once the archive is done
            super()._set_identity(identity)

    store = Racing()
    (tmp_path / "settings.yaml").write_text("{}\n")
    workspace = Cerebro(tmp_path, trusted=True, store=store, extraction=FakeExtraction(), secrets=FakeSecrets())
    admit = threading.Thread(target=workspace.act, args=(YOU, "admit", {"article": "things/alder", "reason": "keep"}))
    curate(store, agent, [TWO[0]], tmp_path, at=hour(0))
    curate(store, agent, [ARCHIVE], tmp_path, at=hour(1))
    admit.join()
    assert sent.is_set() and store.article("things/alder").identity.status == "active"


def test_a_callers_admit_in_the_second_of_their_archive_holds_against_a_curators_archive(tmp_path: Path) -> None:
    from cerebro.curate import _Curation

    agent, store, layer = things(tmp_path, admit=True, archive=True), MemoryStore(), FakeExtraction()

    def caller(name: str, at: datetime, **args: Any) -> None:
        _Curation(None, store, lambda: at, Curated(), layer, caller=YOU).acts()[name](reason="by hand", **args)

    caller("admit", NOW, article="things/alder")
    caller("archive", NOW + timedelta(seconds=2, microseconds=100), article="things/alder")
    caller("admit", NOW + timedelta(seconds=2, microseconds=900), article="things/alder")  # times go to the second
    curate(store, agent, [ARCHIVE], tmp_path, at=hour(1), extraction=layer)
    assert store.article("things/alder").identity.status == "active"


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

    # a rejected merge, asked again in the other order, until a newer fact of one of the pair
    store = MemoryStore()
    layer = FakeExtraction()
    run(store, *TWO, at=hour(0))
    run(store, ("merge", {"article": "things/alder", "other": "things/alder-works", "reason": "one maker"}), at=hour(1),
        by=replace(agent, authority=Authority()))
    [no] = proposals(store, "waiting")
    decide(store, YOU, reject=[Decision(no.id, "two makers")], clock=lambda: hour(2))
    again = ("merge", {"article": "things/alder-works", "other": "things/alder", "reason": "one maker"})
    assert f"a caller rejected merge of things/alder and things/alder-works in {no.id}: two makers" in run(
        store, again, at=hour(3))[0]
    dated(store, layer, "things/alder-works", hour(1))  # dated before the no: nothing new
    assert "refused" in run(store, again, at=hour(4), layer=layer)[0]
    dated(store, layer, "things/alder-works", hour(5))
    assert "merged" in run(store, again, at=hour(6), layer=layer)[0]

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
    dated(store, layer, "things/alder", hour(-1))
    run(store, ("edit", {"article": "things/alder", "frontmatter": {"identity": {"code": ["a-2"]}},
                         "reason": "its new code"}), at=hour(2))
    dated(store, layer, "things/alder", hour(-2))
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

    # an admit carrying out an ask is checked on the article it lands on, but for the ask's own path
    store = MemoryStore()
    run(store, TWO[0], at=hour(0))
    gone = told(store, "article.archive", "things/alder", "we stopped buying", hour(1))
    run(store, (ARCHIVE[0], {**ARCHIVE[1], "proposals": [gone]}), at=hour(1))
    bolt = told(store, "article.admit", "things/bolt", "keep Bolt", hour(2))
    assert run(store, ("admit", {"article": "things/alder", "frontmatter": {"title": "Alder"},
                                 "reason": "the one meant", "proposals": [bolt]}), at=hour(2)) == [(
        refusal(f"a caller archived things/alder in {gone}: we stopped buying: an admit of it is not done {lift}. "
                f"The request this act carries out, {bolt}, stays accepted until then, or until a caller asks for "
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


def test_a_curators_merge_that_folds_away_or_brings_back_what_a_caller_decided_waits_for_something_new(
        tmp_path: Path) -> None:
    agent, layer, store = things(tmp_path, admit=True, archive=True, merge=True), FakeExtraction(), MemoryStore()
    lift = "is not done until a new fact or record about it arrives"
    curate(store, agent, [TWO[0]], tmp_path, at=hour(0))
    asked = told(store, "article.admit", "things/alder-works", "keep Alder Works", hour(0))
    curate(store, agent, [(TWO[1][0], {**TWO[1][1], "proposals": [asked]})], tmp_path, at=hour(0))
    fold = ("merge", {"article": "things/alder", "other": "things/alder-works", "reason": "one maker"})
    dated(store, layer, "things/alder-works", hour(-1))  # a note older than the admit is nothing new
    assert said(curate(store, agent, [fold], tmp_path, at=hour(1), extraction=layer)) == [refusal(
        f"a caller admitted things/alder-works in {asked}: keep Alder Works: a merge that folds it away {lift}")]
    assert store.article("things/alder-works").identity.keys == {"code": ["w-1"]}
    dated(store, layer, "things/alder-works", hour(2))
    assert "merged" in said(curate(store, agent, [fold], tmp_path, at=hour(3), extraction=layer))[0]

    # a merge that brings back what a caller archived
    store = MemoryStore()
    curate(store, agent, TWO, tmp_path, at=hour(0))
    gone = told(store, "article.archive", "things/alder", "we stopped buying", hour(1))
    curate(store, agent, [(ARCHIVE[0], {**ARCHIVE[1], "proposals": [gone]})], tmp_path, at=hour(1))
    assert said(curate(store, agent, [fold], tmp_path, at=hour(2))) == [refusal(
        f"a caller archived things/alder in {gone}: we stopped buying: a merge that brings it back {lift}")]
    assert store.article("things/alder").identity.status == "archived"

    # a merge that folds the curator's own article into the caller's lands
    store = MemoryStore()
    curate(store, agent, [TWO[0], (TWO[1][0], {**TWO[1][1], "proposals": [told(
        store, "article.admit", "things/alder-works", "keep Alder Works", hour(0))]})], tmp_path, at=hour(0))
    assert "merged" in said(curate(store, agent, [("merge", {
        "article": "things/alder-works", "other": "things/alder", "reason": "one maker"})], tmp_path, at=hour(1)))[0]


def test_what_a_caller_archived_or_turned_down_waits_for_a_fact_on_its_keys_said_after_the_decision(
        tmp_path: Path) -> None:
    """A record read after the decision brings nothing new when it gives no time or an older one, in any zone: when it
    was read is never news. A turned-down admit has no article, so its news is a fact on the keys it gave."""
    from datetime import timezone

    from cerebro.facts import SAVED

    agent, store, layer = things(tmp_path, admit=True, archive=True), MemoryStore(), FakeExtraction()
    curate(store, agent, [TWO[0]], tmp_path, at=hour(0))
    gone = told(store, "article.archive", "things/alder", "we stopped buying", hour(1))
    curate(store, agent, [(ARCHIVE[0], {**ARCHIVE[1], "proposals": [gone]})], tmp_path, at=hour(1))
    east = hour(0).astimezone(timezone(timedelta(hours=2))).isoformat()  # before the archive, though its text sorts after
    for id, at in (("undated", ""), ("older", stamp(hour(-5))), ("east", east)):
        layer.extract(Record(id=id, source="mail", revision="1", at=at, keys={"code": ["a-1"]}, body="Alder news."))
        store.set_state(f"{SAVED}mail/{id}", {"revision": "1", "dated": at})  # as a pass keeps a record's own time
    assert f"a caller archived things/alder in {gone}" in said(curate(store, agent, [TWO[0]], tmp_path, at=hour(3),
                                                                      extraction=layer))[0]
    layer.extract(Record(id="later", source="mail", revision="1", at=stamp(hour(4)), keys={"code": ["a-1"]},
                         body="Alder is buying again."))
    curate(store, agent, [TWO[0]], tmp_path, at=hour(5), extraction=layer)
    assert store.article("things/alder").identity.status == "active"

    store, layer = MemoryStore(), FakeExtraction()
    propose(store, Proposal("p_works", "article.admit", "things/alder-works", BY_THINGS, stamp(hour(0)),
                            payload={"frontmatter": TWO[1][1]["frontmatter"]}, reason="a maker"))
    decide(store, YOU, reject=[Decision("p_works", "not a maker")], clock=lambda: hour(1))
    layer.extract(Record(id="works", source="mail", revision="1", at=stamp(hour(0)), keys={"code": ["w-1"]},
                         body="Alder Works news."))
    assert "a caller rejected admit of things/alder-works in p_works" in said(
        curate(store, agent, [TWO[1]], tmp_path, at=hour(2), extraction=layer))[0]
    layer.extract(Record(id="works-later", source="mail", revision="1", at=stamp(hour(3)), keys={"code": ["w-1"]},
                         body="Alder Works is hiring."))
    curate(store, agent, [TWO[1]], tmp_path, at=hour(4), extraction=layer)
    assert store.article("things/alder-works").identity.status == "active"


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


def test_an_accepted_proposal_whose_target_is_gone_or_done_closes_and_a_request_of_a_name_waits_for_its_curator(
        tmp_path: Path) -> None:
    things(tmp_path)
    (tmp_path / "agents" / "things" / "curator.md").write_text(  # it reads no article: nothing it reads moves
        "---\nevidence:\n  - query: { from: facts }\nheartbeat: [change]\n---\n\nKeep things.\n")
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
        workspace.run_once()  # the yes on its own act moved what it reads: it runs once on that
        rows = [told(store, "article.admit", "things/alder", "keep Alder", NOW),
                told(store, "article.archive", "things/birch", "archive it", NOW), act, "p_theirs"]
        for id in ("things/birch", "things/dune"):  # taken out by another road since
            gone = store.article(id).identity
            gone.status = "archived"
            store.set_identity(gone)
        result = workspace.run_once()
        assert result.due.get("things/curator") == "change"  # the request: what the name refers to is its call
        assert [(row(store, id).status, row(store, id).decision_reason) for id in rows] == [
            ("accepted", ""),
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


def test_the_opening_names_an_accepted_wake_and_a_bare_names_ask_with_no_path(tmp_path: Path) -> None:
    (tmp_path / "agents" / "things").mkdir(parents=True)
    (tmp_path / "settings.yaml").write_text("{}\n")
    (tmp_path / "agents" / "things" / "curator.md").write_text(
        "---\nauthority: { admit: true }\nevidence:\n  - query: { from: things }\nheartbeat: [change]\n---\n\nKeep.\n")
    run = PerAgent()
    with Cerebro(tmp_path, store=MemoryStore(), extraction=FakeExtraction(), clock=lambda: NOW, agent_run=run) as ws:
        run.calls["things/curator"] = [("admit", {"article": "things/alder", "frontmatter": {"title": "Alder"},
                                                  "reason": "a maker"})]
        ws.curate(ws.agent("things/curator"))
        yes = told(ws.store, "article.admit", "things/birch", "keep Birch", NOW + timedelta(minutes=1))
        run.calls["things/curator"] = [("admit", {"article": "things/birch", "frontmatter": {"title": "Birch"},
                                                  "reason": "asked",
                                                  "proposals": [yes]})]
        ws.run_once()
        woken = run.prompts["things/curator"][-1]
        assert f"What woke this run: a proposal was accepted for your collection: {yes}" in woken
        assert "What woke this run: a change wake" not in woken  # the accepted proposal alone woke it
        assert "## Accepted proposals for your collection" in woken
        tell(ws.store, None, YOU, "admit it", target="things/Fir Group", kind="article.admit",
             clock=lambda: NOW)  # a bare name: no path to make it at is shown
        run.calls["things/curator"] = []
        ws.curate(ws.agent("things/curator"))
        assert "admit what a caller named Fir Group," in run.prompts["things/curator"][-1]
        assert "at things/fir-group" not in run.prompts["things/curator"][-1]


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
    assert [f.text for f in lookup.query(writer, "facts", {"about": "things/alder-works"}).items] == [
        "things/alder news."]
    assert [a.identity.id for a in lookup.query(writer, "things", {"id": "things/alder-works"}).items] == [
        "things/alder"]
    assert lookup.find(writer, "things/alder-works").matches == ["things/alder"]
    curate(store, keeper, [("edit", {"article": "things/alder-works", "reason": "its note",
                                     "frontmatter": {"instructions": "Say what it is."}})], tmp_path, at=hour(3))
    assert [p.target for p in proposals(store) if p.kind == "article.instruct"] == ["things/alder"]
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
