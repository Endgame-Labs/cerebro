"""What the gtm template's curators ask of their tools: admit's own arguments, `articles`, the people curator's rules for a reason."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from conftest import GTM

from cerebro.agent import Agent, Authority, load_agent
from cerebro.article import Identity
from cerebro.caller import Caller
from cerebro.connector import Record
from cerebro.curate import Curated, run_curator
from cerebro.fakes import FakeConnector, FakeExtraction, MemoryStore, ScriptedRun
from cerebro.lookup import StoreLookup
from cerebro.records import _slug, decide, review
from cerebro.store import SQLiteStore, Store

NOW = datetime(2026, 11, 17, 9, tzinfo=UTC)
YOU = Caller("you", "person")


@pytest.fixture(params=["memory", "sqlite"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Store]:
    made: Store = MemoryStore() if request.param == "memory" else SQLiteStore(tmp_path / "cerebro.sqlite")
    with made:
        yield made


# the authority these tests run a curator under: admits and splits land, archives and merges wait. The template's
# own authority is a template test's (test_starter_authority).
ADMITS = Authority(admit=True, archive=False, merge=False, split=True)


def agent(collection: str) -> Agent:
    return replace(load_agent(GTM / collection / "curator.md", GTM), authority=ADMITS)


def curate(store: Store, curator: Agent, calls: list[tuple[str, dict[str, Any]]], root: Path,
           prompts: list[str] | None = None, sources: tuple[str, ...] = ()) -> tuple[Curated, list[Any]]:
    run = ScriptedRun(lambda prompt: (prompts.append(prompt) if prompts is not None else None) or {}, calls)
    done = run_curator(curator, lookup=StoreLookup(store, FakeExtraction(), clock=lambda: NOW), store=store,
                       agent_run=run, root=root, functions={}, agent_tools={}, clock=lambda: NOW,
                       sources={name: FakeConnector(name, [Record(**row) for row in store.state(f"held:{name}") or []])
                                for name in sources})
    assert done.run is not None
    return done, [ast.literal_eval(e.text) if e.text.startswith("{") else e.text for e in done.run.transcript
                  if e.role == "tool"]


def accounts(store: Store, *names: str, status: str = "active") -> None:
    for name in names:
        store.create(Identity(f"accounts/{name.lower()}", "accounts", name, {}, status))


# -- admit's own arguments ------------------------------------------------------------------------------------------

def test_an_admit_gives_its_aliases_as_a_field_of_their_own_and_a_find_reads_them(store: Store,
                                                                                    tmp_path: Path) -> None:
    _, replies = curate(store, agent("accounts"), [("admit", {
        "article": "accounts/acme", "reason": "its channel and repository name it", "frontmatter": {
            "title": "Acme", "identity": {"slack_channels": ["acme-shared"], "github_repos": ["acme-corp/api"]},
            "aliases": ["Acme Corp"]}})], tmp_path)
    assert "refused" not in replies[0], replies
    acme = store.article("accounts/acme").identity
    assert acme.keys == {"slack_channels": ["acme-shared"], "github_repos": ["acme-corp/api"]}
    assert acme.aliases == ["Acme Corp"]
    found = StoreLookup(store, FakeExtraction(), clock=lambda: NOW).find(YOU, "acme corp")
    assert found.matches == ["accounts/acme"] and found.matched_on == {"accounts/acme": "name"}


# -- a curator's reasons -------------------------------------------------------------------------------------------

def test_another_curators_short_reason_stands(store: Store, tmp_path: Path) -> None:
    _, replies = curate(store, agent("calls"), [("admit", {"article": "calls/kickoff", "reason": "TBD"})], tmp_path)
    assert replies[0]["article"] == "calls/kickoff" and "proposed" not in replies[0]


def test_a_curator_reads_each_article_of_its_query_with_who_admitted_it_and_why(store: Store, tmp_path: Path) -> None:
    curator = Caller("risk-radar/curator", "agent")
    store.create(Identity("risk-radar/acme-risk-brief", "risk-radar", "Acme risk brief", {}, "archived", curator,
                          "2026-11-01T09:00:00Z", "close Nov 20, the security review is open"))
    prompts: list[str] = []
    curate(store, agent("risk-radar"), [], tmp_path, prompts)
    assert "admitted by risk-radar/curator on 2026-11-01: close Nov 20, the security review is open" in prompts[0]


# -- instructions: what a curator tells an article's writers ---------------------------------------------------------

def inbox(store: Store, article: str) -> list[str]:
    from cerebro.compile import _inbox
    writer = load_agent(GTM / "risk-radar" / "article.md", GTM)
    return [line for entry in _inbox(store, writer, article) for line in entry.lines]


def test_a_curators_instruction_is_context_for_the_writers_and_never_cited_even_by_the_record_it_names(
        store: Store) -> None:
    from cerebro.compile import _inbox
    from cerebro.records import Proposal, propose

    curator, at = Caller("risk-radar/curator", "agent"), "2026-11-17T09:00:00Z"
    propose(store, Proposal(id="p_note", kind="article.instruct", target="risk-radar/acme-risk-brief", by=curator,
                            at=at, payload={"text": "Lead with the review."}, cites=["notes:n1"], status="accepted",
                            decided_by=curator, decided_at=at))
    [entry] = _inbox(store, load_agent(GTM / "risk-radar" / "article.md", GTM), "risk-radar/acme-risk-brief")
    assert entry.citations == [] and entry.lines[0].startswith("- [p_note]") and "Lead with the review." in entry.lines[0]


def test_a_curators_edit_instructions_stand_until_a_caller_gives_theirs_and_never_replace_a_callers(
        store: Store, tmp_path: Path) -> None:
    from cerebro.records import tell
    accounts(store, "Acme")
    store.append("agent-runs", {"agent": "risk-radar/curator", "status": "done"})
    article = "risk-radar/acme-risk-brief"
    said = "The security review has to pass before the board meets on Nov 12."
    curate(store, agent("risk-radar"), [("admit", {"article": article, "reason": "close Nov 20, the review is open",
                                                   "frontmatter": {"instructions": said}})], tmp_path)
    [line] = inbox(store, article)
    assert "the curator's instruction, context and never a source, from risk-radar/curator (agent)" in line
    assert line.endswith(said)

    def edit(text: str) -> None:
        curate(store, agent("risk-radar"), [("edit", {"article": article, "reason": "the review moved",
                                                      "frontmatter": {"instructions": text}})], tmp_path)

    edit("The review passed. The budget sign-off on Nov 30 is open.")
    [line] = inbox(store, article)
    assert line.endswith("The budget sign-off on Nov 30 is open.")  # in place of the words before
    tell(store, None, YOU, "Lead with the budget sign-off.", article, kind="instruct", clock=lambda: NOW)
    edit("The review passed. The budget sign-off on Nov 30 is open.")
    edit("")  # a curator takes back only its own note
    edit("Lead with the review.")
    lines = inbox(store, article)
    assert [line.endswith("Lead with the budget sign-off.") and "from you (person)" in line for line in lines] == [
        True, False] and lines[1].endswith("Lead with the review.")  # beside the caller's, never in its place


def test_a_person_sees_every_instruction_to_the_writers_in_review_read_and_status(store: Store,
                                                                                tmp_path: Path) -> None:
    from cerebro.mcp import render_read
    accounts(store, "Acme", "Globex")
    store.append("agent-runs", {"agent": "risk-radar/curator", "status": "done"})
    curate(store, agent("risk-radar"), [("admit", {"article": "risk-radar/acme", "reason": "close Nov 20, review open",
                                                   "frontmatter": {"linked": ["accounts/acme"],
                                                                   "instructions": "Weigh the open review first."}})],
           tmp_path)
    held = replace(agent("risk-radar"), authority=Authority(admit=False))
    curate(store, held, [("admit", {"article": "risk-radar/globex", "reason": "close Nov 20, review open",
                                    "frontmatter": {"linked": ["accounts/globex"],
                                                    "instructions": "Weigh the\nbudget first."}})], tmp_path)
    [item] = review(store, YOU)
    from cerebro.review import lines
    assert "  instruct Weigh the budget first." in lines(item, 1, 1)
    read = StoreLookup(store, FakeExtraction(), clock=lambda: NOW).read(YOU, ["risk-radar/acme"])
    assert [(i["by"], i["text"]) for i in read.instructions["risk-radar/acme"]] == [
        ("risk-radar/curator", "Weigh the open review first.")]
    assert "instruction to its writers from risk-radar/curator (agent)" in render_read(read)


def test_admit_instructions_wait_with_an_admit_a_caller_decides(store: Store, tmp_path: Path) -> None:
    accounts(store, "Globex")
    held = replace(agent("risk-radar"), authority=Authority(admit=False))
    _, replies = curate(store, held, [("admit", {"article": "risk-radar/globex", "reason": "close Nov 20, review open",
                                                 "frontmatter": {"linked": ["accounts/globex"], "instructions":
                                                                 "Weigh the open security review first."}})], tmp_path)
    assert not any("instruction" in line for line in inbox(store, "risk-radar/globex"))
    id = replies[0]["proposed"]
    decide(store, YOU, accept=[id], clock=lambda: NOW)
    [line] = inbox(store, "risk-radar/globex")  # the yes makes the article as stated, with no curator run
    assert line.endswith("Weigh the open security review first.")


# -- admit by a record -----------------------------------------------------------------------------------------------

def listed(store: Store, *records: Any, at: str = "", carried: tuple[str, ...] = ()) -> None:
    """The records the source `crm` lists, as a pass keeps those no article reads yet."""
    from dataclasses import asdict

    store.set_state("held:crm", [asdict(Record(id=id, source="crm", revision="1", keys=keys, at=at,
                                               carried=[k for k in carried if k in keys]))
                                 for id, keys in records])


def test_an_admit_by_record_takes_its_name_and_the_keys_that_name_it_never_one_it_only_carries(
        store: Store, tmp_path: Path) -> None:
    listed(store, ("003A", {"name": ["Nessa Torvik"], "email": ["nessa@acme.example"], "domain": ["acme.example"]}),
           carried=("domain",))
    _, replies = curate(store, agent("people"), [
        ("admit", {"article": "people/nessa", "record": {"source": "crm", "id": "003A"},
                   "reason": "VP of Operations, on three calls"})], tmp_path, sources=("crm",))
    assert replies[0]["article"] == "people/nessa", replies
    nessa = store.article("people/nessa").identity
    assert (nessa.title, nessa.keys) == ("Nessa Torvik", {"name": ["Nessa Torvik"], "email": ["nessa@acme.example"]})


def test_a_keyless_article_admitted_from_a_note_with_no_header_lines_reads_that_notes_facts_and_no_other(
        store: Store, tmp_path: Path) -> None:
    from cerebro.lookup import reads

    listed(store, ("003A", {}), ("003B", {}))
    _, replies = curate(store, agent("people"), [("admit", {
        "article": "people/kim-vale", "record": {"source": "crm", "id": "003A"}, "frontmatter": {"title": "Kim Vale"},
        "reason": "on three calls"})], tmp_path, sources=("crm",))
    assert replies[0]["article"] == "people/kim-vale" and store.article("people/kim-vale").identity.keys == {}
    extraction = FakeExtraction()
    for id, body in (("003A", "Kim Vale moved the review."), ("003B", "Lee Park moved the launch.")):
        extraction.extract(Record(id=id, source="crm", revision="1", body=body))
    assert [f.text for f in reads(store, extraction, "people/kim-vale")] == ["Kim Vale moved the review."]


def test_a_record_two_admits_were_made_from_is_read_by_both_articles(store: Store, tmp_path: Path) -> None:
    from cerebro.lookup import reads

    listed(store, ("003A", {}))
    for name in ("Kim Vale", "Lee Park"):
        curate(store, agent("people"), [("admit", {
            "article": f"people/{name.lower().replace(' ', '-')}", "record": {"source": "crm", "id": "003A"},
            "frontmatter": {"title": name}, "reason": "on the call"})], tmp_path, sources=("crm",))
    extraction = FakeExtraction()
    extraction.extract(Record(id="003A", source="crm", revision="1", body="Kim Vale moved the review."))
    assert [[f.text for f in reads(store, extraction, f"people/{id}")] for id in ("kim-vale", "lee-park")] == [
        ["Kim Vale moved the review."]] * 2


# -- what woke the run ----------------------------------------------------------------------------------------------

def woken(store: Store, tmp_path: Path, wake: str, prompts: list[str], name: str = "Hooli") -> Any:
    run = ScriptedRun(lambda prompt: prompts.append(prompt) or {}, [("admit", {
        "article": f"accounts/{_slug(name)}", "reason": "an open deal closing Dec 1 (across the company)"})])
    done = run_curator(agent("accounts"), lookup=StoreLookup(store, FakeExtraction(), clock=lambda: NOW), store=store,
                       agent_run=run, root=tmp_path, functions={}, agent_tools={}, clock=lambda: NOW, wake=wake)
    return ast.literal_eval(done.run.transcript[-1].text)


def test_the_run_says_what_woke_it(store: Store, tmp_path: Path) -> None:
    prompts: list[str] = []
    assert woken(store, tmp_path, "change", prompts)["article"] == "accounts/hooli"  # its first run, whatever woke it
    assert "What woke this run: the first run." in prompts[-1]
    for wake, said in (("change", "a change wake: your evidence moved since your last run."),
                       ("hand", "a run you asked for with agents run."), ("daily", "the daily schedule.")):
        assert "article" in woken(store, tmp_path, wake, prompts, f"Hooli {wake}")
        assert f"What woke this run: {said}" in prompts[-1]


# -- the person rules are the curator file's, not the framework's ---------------------------------------------------

def changed_pass_skips(store: Store, tmp_path: Path, calls: list[tuple[str, dict[str, Any]]],
                       between: Any = None) -> bool:
    """Whether, after a run that makes `calls`, and `between` after it, the next change pass finds nothing it reads
    moved."""
    def run(changed_only: bool, made: list[tuple[str, dict[str, Any]]]) -> Curated:
        return run_curator(agent("people"), lookup=StoreLookup(store, FakeExtraction(), clock=lambda: NOW),
                           store=store, agent_run=ScriptedRun(lambda prompt: {}, made), root=tmp_path, functions={},
                           agent_tools={}, clock=lambda: NOW, sources={"crm": FakeConnector("crm", [])},
                           changed_only=changed_only, wake="change" if changed_only else "daily")
    run(False, calls)
    if between is not None:
        between()
    return run(True, []).skipped




def test_status_names_each_instruction_that_stands_for_the_writers_a_persons_first(tmp_path: Path) -> None:
    from click.testing import CliRunner

    from cerebro import Cerebro
    from cerebro.cli import main
    from cerebro.records import Proposal, propose
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "settings.yaml").write_text("budget:\n  extraction_daily_usd: 20\n  compilation_daily_usd: 20\n")
    with Cerebro(root, trusted=True) as workspace:
        curator = Caller("risk-radar/curator", "agent")
        propose(workspace.store, Proposal("p_i", "article.instruct", "risk-radar/acme", curator, "2026-11-17T09:00:00Z",
                                      {"text": "Weigh the\x1b[2J open review first."}, status="accepted",
                                      decided_by=curator))
        dana = Caller("dana", "person")
        propose(workspace.store, Proposal("p_j", "article.instruct", "risk-radar/globex", dana, "2026-11-17T10:00:00Z",
                                      {"text": "Lead with the budget sign-off."}, status="accepted", decided_by=dana))
    said = CliRunner().invoke(main, ["status", "--workspace", str(root)])
    lines = [line for line in said.output.splitlines() if line.startswith("instruct  ")]
    assert lines == [
        "instruct  risk-radar/globex: dana, a caller, instructs its writers: Lead with the budget sign-off.",
        ("instruct  risk-radar/acme: risk-radar/curator instructs its writers, until a person gives theirs: Weigh "
         "the\\x1b[2J open review first.")]


