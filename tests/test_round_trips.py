"""Each command and each MCP tool makes no more store calls than its budget: calls on the workspace's own store, opened
by name from settings.yaml as a command opens it, and on Factoid's. A hosted store pays a round trip for each, so a
change that adds one raises a budget here, where a reviewer sees it."""

from __future__ import annotations

import collections
import functools
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, ClassVar

import anyio
import factoid.search
import factoid.store
import httpx
import pytest
from click.testing import CliRunner
from mcp import Client
from suites.connector import every_page
from test_cli import EachHeading
from test_cli_basics import _leaves
from test_connector_salesforce import FakeOrg, seed, sf_id
from test_connector_salesforce import _sf as sf_cli
from test_connector_slack import ACME as CHANNEL
from test_connector_slack import NOW as SLACK_NOW
from test_connector_slack import StandIn
from test_connector_slack import make as slack
from test_facts import ScriptedModels
from test_thin_path import WEEKLY

from cerebro import Caller, Cerebro, cli, records, scaffold
from cerebro.article import Compilation, Identity
from cerebro.cli import main
from cerebro.connector import Connector
from cerebro.facts import FactoidExtraction
from cerebro.fakes import FakeDecider, FakeExtraction, FakeSecrets, MemoryStore
from cerebro.lookup import OPERATIONS
from cerebro.mcp import server
from cerebro.reach import keyed
from cerebro.records import Proposal, Record, propose, told_landed
from cerebro.search import DurableIndex, Index
from cerebro.store import SQLiteIndex, Store
from cerebro.trust import trust

# Each command's and each MCP tool's budget, as (opens of the workspace's store, calls on it, calls on Factoid's store,
# its opens included). A tool's calls are counted once its server is up. Lower a budget when a change saves calls.
BUDGETS = {
    "admit": (1, 14, 0), "agents list": (1, 5, 0), "agents new": (1, 2, 0), "agents run": (1, 99, 17),
    "archive": (1, 14, 0), "compile": (1, 96, 17), "completion bash": (0, 0, 0), "completion fish": (0, 0, 0),
    "completion zsh": (0, 0, 0), "connect": (3, 12, 0), "distill": (1, 46, 2), "eval": (1, 4, 0),
    "forget": (0, 0, 0), "help": (0, 0, 0), "init": (1, 7, 0), "mcp": (1, 11, 1), "prompts eject": (1, 2, 0),
    "prompts list": (1, 2, 0), "review": (1, 24, 1), "secrets list": (1, 4, 0), "secrets set": (1, 2, 0),
    "secrets unset": (1, 4, 0), "serve": (1, 164, 20), "sources check": (1, 18, 0), "sources new": (1, 2, 0),
    "status": (1, 45, 3), "tokens list": (1, 5, 0), "tokens new": (1, 7, 0), "tokens revoke": (1, 8, 0),
    "tools": (1, 9, 0), "trust": (2, 4, 0), "upgrade": (2, 10, 0), "version": (0, 0, 0),
    "mcp find": (0, 11, 0), "mcp query": (0, 7, 0), "mcp read": (0, 9, 0), "mcp tell": (0, 14, 1),
    "mcp query matching": (0, 20, 0), "mcp decide": (0, 22, 1), "mcp retract": (0, 17, 26), "mcp admit": (0, 19, 0),
    "mcp edit": (0, 17, 0), "mcp archive": (0, 18, 0), "mcp merge": (0, 22, 0), "mcp split": (0, 24, 0),
}
TOLD_FACTS = (0, 32, 30)  # mcp tell's calls once its facts, which come out after it answers, are in

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)

# What a command is given after its name, what runs before it uncounted, and its standard input.
ARGS = {
    "admit": ["projects/mercury", "--title", "Mercury"], "agents new": ["things/article"],
    "agents run": ["reports/weekly"], "archive": ["projects/vega"], "compile": ["--article", "reports/weekly"],
    "connect": ["local"], "eval": [str(Path(__file__).parent / "data" / "ground" / "corpus.json"), "--no-model"],
    "forget": ["--yes"], "prompts eject": ["curator"], "review": ["--accept", "p_0a1f"], "secrets set": ["github"],
    "secrets unset": ["github"], "serve": ["--once"], "sources check": ["local"],
    "sources new": ["more", "--glob", "more/*.md"], "tokens new": ["desk"], "tokens revoke": ["desk"],
    "tools": ["read", "--json", '{"ids": ["projects/apollo"]}'],
}
BEFORE = {"secrets unset": ["secrets", "set", "github"], "tokens revoke": ["tokens", "new", "desk"]}
INPUT = {"secrets set": "ghp-stand-in\n", "secrets unset": "ghp-stand-in\n"}

TOOL_ARGS: dict[str, dict[str, Any]] = {
    "find": {"name": "Apollo"}, "query": {"from": "projects"}, "read": {"ids": ["projects/apollo"]},
    "query matching": {"from": "projects", "matching": "moved"}, "tell": {"text": "Apollo is on track."},
    "decide": {"accept": ["p_0a1f"]},
    "admit": {"article": "projects/mercury", "frontmatter": {"title": "Mercury"}, "reason": "x"},
    "edit": {"article": "projects/apollo", "frontmatter": {"title": "Apollo Two"}, "reason": "x"},
    "archive": {"article": "projects/vega", "reason": "x"},
    "merge": {"article": "projects/apollo", "other": "projects/vega", "reason": "x"},
    "split": {"article": "projects/apollo", "into": [{"article": "projects/apollo-two"}], "reason": "x"},
}

# The methods that read and keep nothing: each of the others is a statement on a hosted store.
LOCAL = {"close", "scrubbing", "masked", "titled", "valued", "landed", "logged", "brief_wait", "writer",
         "search_index", "from_settings", "exists", "ahead"}
COUNTED = sorted(name for name, value in vars(Store).items()
                 if callable(value) and not name.startswith("__") and name not in LOCAL)
INDEXED = sorted({name for kind in (Index, DurableIndex) for name in vars(kind) if not name.startswith("_")})
FACTOID_INDEXED = sorted({name for kind in (factoid.search.Index, factoid.search.LocalIndex) for name, value in
                          vars(kind).items() if callable(value) and not name.startswith("_")})

tally: collections.Counter[str] = collections.Counter()
_inside = threading.local()
_lock = threading.Lock()


def _counting(name: str, call: Callable[..., Any]) -> Callable[..., Any]:
    """`call`, counted under `name` unless another counted call made it, as a store's own method calls its others."""
    @functools.wraps(call)
    def counted(*args: Any, **kwargs: Any) -> Any:
        depth = getattr(_inside, "depth", 0)
        if depth == 0:
            with _lock:
                tally[name] += 1
        _inside.depth = depth + 1
        try:
            return call(*args, **kwargs)
        finally:
            _inside.depth = depth

    return counted


class Counted(MemoryStore):
    """The memory store as settings.yaml names it: each open is one more open of the test's one store."""

    one: ClassVar[MemoryStore | None] = None

    @classmethod
    def from_settings(cls, root: Path, **options: Any) -> Store:
        with _lock:
            tally["open"] += 1
        assert cls.one is not None
        return cls.one

    @classmethod
    def exists(cls, root: Path, **options: Any) -> bool:
        with _lock:
            tally["exists"] += 1
        return True


def _counted(thing: Any, names: list[str], kind: str = "") -> Any:
    for name in names:
        setattr(thing, name, _counting(kind + name, getattr(thing, name)))
    return thing


def _counted_store() -> MemoryStore:
    """A memory store whose calls are counted, each search index it gives too, made anew as its default makes it."""
    store = _counted(MemoryStore(), COUNTED)
    store.search_index = lambda: _counted(SQLiteIndex(), INDEXED, "index ")
    return store


@pytest.fixture(autouse=True)
def factoid_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    """Factoid as it ships, on its own files, with its model client stood in for, each call on its store and its index
    counted. A transaction counts once, and the calls of its store that open one count once each, but for
    `entities_named`, whose two queries count as two."""
    monkeypatch.setattr("cerebro.app.FactoidExtraction",
                        lambda *args, **kwargs: FactoidExtraction(*args, client=ScriptedModels(), **kwargs))
    for name, value in vars(factoid.store.Store).items():
        if callable(value) and name not in ("close", "entities_named") and (
                name == "__init__" or not name.startswith("_")):
            monkeypatch.setattr(factoid.store.Store, name, _counting(f"factoid {name}", value))
    for name in FACTOID_INDEXED:
        monkeypatch.setattr(factoid.search.LocalIndex, name,
                            _counting(f"factoid index {name}", getattr(factoid.search.LocalIndex, name)))


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A trusted workspace on the counted store: two projects, one written, a proposal, and a note of three facts."""
    root = tmp_path / "workspace"
    scaffold.init(root, extraction_usd=20, compilation_usd=20)
    with (root / "settings.yaml").open("a") as settings:
        settings.write("store:\n  class: test_round_trips:Counted\n")
    (root / "agents" / "reports").mkdir(parents=True)
    (root / "agents" / "reports" / "weekly.md").write_text(WEEKLY)
    monkeypatch.setattr(Counted, "one", _counted_store())
    monkeypatch.setattr(cli, "open_workspace", lambda root: Cerebro(root, agent_run=EachHeading(),
                                                                    decider=FakeDecider(), clock=lambda: NOW))
    for name in ("FIREWORKS_API_KEY", "TYPESAFE_API_KEY"):
        monkeypatch.setenv(name, "stand-in")
    trust(root)
    with Cerebro(root, clock=lambda: NOW) as workspace:
        workspace.extraction.extract(Record(id="memo-1", source="notes", revision="1", at="2026-11-01T09:00:00Z",
                                            body="The review moved.\n\nVega leads it.\n\nThe budget is set."))
        for id, title in (("projects/apollo", "Apollo"), ("projects/vega", "Vega")):
            workspace.store.create(Identity(id, "projects", title))
        for id in ("projects/apollo", "projects/vega"):  # two graded articles, as status counts their grounding
            workspace.store.write_compilation(Compilation(id, "Overview", "It moved.", by="projects/article",
                                                          at="2026-11-02T09:00:00Z"))
            workspace.store.append("agent-runs", {"agent": "projects/article", "article": id, "status": "done",
                                                  "grounding": {"weak": 1}})
        propose(workspace.store, Proposal("p_0a1f", "article.archive", "projects/vega",
                                          Caller("projects/curator", "agent"), "2026-11-03T09:00:00Z", reason="x"))
    yield root


def _command(name: str, root: Path) -> tuple[bool, str]:
    workspace = ["--workspace", str(root)]
    if name in BEFORE:
        CliRunner().invoke(main, [*BEFORE[name], *workspace], input=INPUT.get(name))
    if name == "init":  # a folder of its own, on a store of its own
        Counted.one = _counted_store()
        workspace = [str(root.parent / "fresh"), "--store", "test_round_trips:Counted"]
    tally.clear()
    told = CliRunner().invoke(main, [*name.split(), *ARGS.get(name, []), *workspace], input=INPUT.get(name))
    return told.exit_code == 0, told.output


def _tool(case: str, root: Path) -> tuple[bool, str]:
    name = case.split()[0]

    async def run() -> Any:
        workspace = cli.open_workspace(root)
        async with Client(server(workspace, clock=lambda: NOW)) as client:
            args = TOOL_ARGS.get(case, {})
            if name == "retract":
                told = await client.call_tool("tell", TOOL_ARGS["tell"])
                told_landed(workspace.store)
                args = {"id": told.structured_content["record"]}
            tally.clear()
            return await client.call_tool(name, args)

    reply = anyio.run(run)
    return not reply.is_error, reply.content[0].text


@pytest.mark.untrusted  # trusted as a person trusts it, so a command's trust check opens what it opens
@pytest.mark.parametrize("name", [" ".join(path) for path in _leaves()] + [f"mcp {tool}" for tool in OPERATIONS]
                         + ["mcp query matching"])
def test_each_command_and_mcp_tool_keeps_to_its_budget_of_store_calls(name: str, root: Path,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    def within(budget: tuple[int, int, int]) -> None:
        factoid_calls = sum(n for call, n in tally.items() if call.startswith("factoid "))
        measured = (tally["open"], sum(tally.values()) - tally["open"] - factoid_calls, factoid_calls)
        assert all(m <= most for m, most in zip(measured, budget, strict=True)), (
            f"{name} made {measured} store calls, over its budget of {budget}: {dict(tally)}")

    go = threading.Event()
    if name == "mcp tell":  # its reply is counted before its facts come out, then with them
        extract = records.extract_told
        monkeypatch.setattr(records, "extract_told", lambda *args, **options: go.wait(10) and extract(*args, **options))
    tool = name.startswith("mcp ")
    worked, said = _tool(name.removeprefix("mcp "), root) if tool else _command(name, root)
    assert worked, said
    within(BUDGETS[name])
    if name == "mcp tell":
        go.set()
        told_landed(Counted.one)
        within(TOLD_FACTS)


def _pass(connector: Connector) -> int:
    """The calls on the store of one pass over `connector`: every page listed, then every record it listed got."""
    tally.clear()
    for record in every_page(connector).records:
        connector.get(record.id)
    return sum(tally.values())


def test_a_pass_over_a_source_read_narrow_makes_no_more_store_calls_for_more_pages_records_or_articles(
        tmp_path: Path) -> None:
    org, api = FakeOrg(seed()), StandIn()
    for folder in ("agents/things", "sources"):
        (tmp_path / folder).mkdir(parents=True)
    (tmp_path / "sources" / "crm.yaml").write_text("kind: salesforce\norg: work\n")
    (tmp_path / "settings.yaml").write_text("{}\n")
    (tmp_path / "agents" / "things" / "article.md").write_text(
        "---\nevidence:\n  - facts: { about: this }\n---\n\n# Output\n\n## Summary\n")
    chat = slack(api)
    with Cerebro(tmp_path, store=_counted_store(), extraction=FakeExtraction(), secrets=FakeSecrets(),
                 connectors=[chat], http=httpx.Client(transport=httpx.MockTransport(org)), clock=lambda: NOW) as ws:
        ws.sf_run, crm = sf_cli, ws.connectors["crm"]
        chat.bound = lambda: keyed(ws, "slack", "slack_channel")  # as its build reads it, for a source read narrow
        ws.store.create(Identity("things/acme", "things", "Acme", {"salesforce_id": [sf_id("001", 1)],
                                                                    "slack_channel": [CHANNEL]}))
        ws.store.create(Identity("things/short", "things", "Short", {"salesforce_id": [sf_id("001", 4)[:15]]}))
        one = [_pass(crm), _pass(chat)]
        for n in range(20):
            id = org.add("Account", {"Name": f"Thing {n}"})
            ws.store.create(Identity(f"things/{n}", "things", f"Thing {n}", {"salesforce_id": [id]}))
            api.post(CHANNEL, SLACK_NOW - timedelta(minutes=n + 1), f"Note {n}.", seq=n)
        crm.inner.page_size = chat.page_size = 1
        assert [_pass(crm), _pass(chat)] == one


THING = "---\nevidence:\n  - facts: { about: this }\nheartbeat: [change]\n---\n\n# Output\n\n## Summary\n"
INDEX = "---\nevidence:\n  - articles: [things]\nheartbeat: [change]\n---\n\n# Output\n\n## Summary\n"


def test_a_pass_that_finds_nothing_new_makes_no_more_store_calls_for_more_facts_and_keeps_to_a_budget_an_article(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("FIREWORKS_API_KEY", "TYPESAFE_API_KEY"):
        monkeypatch.setenv(name, "stand-in")
    scaffold.init(tmp_path, extraction_usd=20, compilation_usd=20)
    for rel, text in (("things/article.md", THING), ("digests/index.md", INDEX)):
        (tmp_path / "agents" / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "agents" / rel).write_text(text)
    with Cerebro(tmp_path, store=_counted_store(), agent_run=EachHeading(), decider=FakeDecider(),
                 clock=lambda: NOW) as ws:

        def settled(things: range, facts: range) -> int:
            """The calls of a pass that finds nothing new, once each of `things` holds a record of `facts` more."""
            for n in things:
                if ws.store.article(f"things/t{n}") is None:
                    ws.store.create(Identity(f"things/t{n}", "things", f"T{n}", {"code": [f"C{n}"]}))
                ws.extraction.extract(Record(id=f"r{n}-{facts.start}", source="notes", revision="1", keys={
                    "code": [f"C{n}"]}, at="2026-11-01T09:00:00Z", body="\n\n".join(
                        f"Vega moved part {p} of T{n}." for p in facts)))
            ws.run_once()
            tally.clear()
            ws.run_once()
            return sum(tally.values())

        two = settled(range(2), range(2))
        assert two <= 202 and settled(range(2), range(2, 8)) <= two  # 2 facts an article, then 8: no more calls
        assert settled(range(2, 6), range(8)) <= two + 4 * 41  # at most 41 calls for each article more


def test_a_query_of_facts_makes_no_more_calls_on_factoids_store_for_more_disputed_or_retired_facts(
        root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    models = ScriptedModels()
    monkeypatch.setattr("cerebro.app.FactoidExtraction",
                        lambda *args, **kwargs: FactoidExtraction(*args, client=models, **kwargs))

    def queried(parts: range) -> tuple[int, set[str]]:
        """Factoid's calls of a query of every save once each of `parts` has a fact disputed and one retired."""
        with Cerebro(root, clock=lambda: NOW) as workspace:
            for p in parts:
                for n, (pairs, said) in enumerate((("unrelated", f"Orla leads review {p}."),
                                                   ("contradicts", f"Orla skips review {p}."),
                                                   ("unrelated", f"Bram hosts tour {p}."),
                                                   ("supersedes", f"Bram now runs tour {p}."))):
                    models.pairs = pairs
                    workspace.extraction.extract(Record(id=f"r{p}-{n}", source="notes", revision="1",
                                                        at=f"2026-11-0{n + 1}T09:00:00Z", body=said))

        async def run() -> Any:
            async with Client(server(cli.open_workspace(root), clock=lambda: NOW)) as client:
                tally.clear()
                return await client.call_tool("query", {"from": "facts", "latest": False})

        reply = anyio.run(run)
        assert not reply.is_error, reply.content[0].text
        return sum(n for call, n in tally.items() if call.startswith("factoid ")), \
            {row["status"] for row in reply.structured_content["items"]}

    one, statuses = queried(range(1))
    assert {"contradicted", "superseded"} <= statuses
    assert queried(range(1, 4))[0] <= one  # three times as many: no more calls
