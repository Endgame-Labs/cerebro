"""Single model calls under a cap: the keep judge and grounding's judge under compilation, the re-ranker under
rerank, and metered extraction and search under extraction. Each call is checked against the cap before it starts,
and once the cap is met nothing new starts."""
from __future__ import annotations

import json
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from cerebro import Record
from cerebro.budget import LOG, BudgetSpent, Caps, Held, Ledger, Metered
from cerebro.evidence import DecisionKeepJudge, Passage, estimate_tokens
from cerebro.facts import Extracted
from cerebro.fakes import FakeExtraction
from cerebro.models import DEFAULTS, Answer, Decision, ModelSpec, Score, TokenCount, cost
from cerebro.rerank import DecisionReranker
from cerebro.run import RewriteFailed
from cerebro.search import FACT, Hit
from cerebro.store import OWN, SQLiteStore

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)
RUNE = ModelSpec("fireworks", "rune", job="decision")
FLASH = ModelSpec("fireworks", "glm-5p3-flash", "low", "extraction")


class StandIn:
    """A decision model that answers yes to each question and spends what it was sent, after `meet`, which stands
    for the time a real call takes."""

    def __init__(self, meet: Callable[[], None] = lambda: None):
        self.meet, self.calls, self.lock = meet, 0, threading.Lock()

    def decide(self, state: Any, questions: Any) -> Decision:
        with self.lock:
            self.calls += 1
        self.meet()
        sent = estimate_tokens(json.dumps([state, {k: str(q) for k, q in questions.items()}], default=str))
        return Decision({k: Answer(yes=0.9) for k in questions}, model="stand-in",
                        usage=TokenCount(input_tokens=sent))


class Extracting(FakeExtraction):
    """Extraction that spends what its record's body holds."""

    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    def extract(self, record: Record) -> Extracted:
        self.calls += 1
        got = super().extract(record)
        return Extracted(got.facts, input_tokens=estimate_tokens(record.body or ""))

    def search_spent(self, text: str, top_k: int = 10, *, source: str | None = None) -> tuple[list[Hit], Extracted]:
        self.calls += 1
        return [], Extracted([], input_tokens=estimate_tokens(text))


def note(n: int) -> Record:
    return Record(id=f"n{n}", source="notes", revision="1", body=f"A note {n} on the west team. " * 40)


def test_keep_scores_cached_side_by_side_are_all_kept() -> None:
    met = threading.Barrier(2, timeout=0.5)  # both read the cache before either writes it back
    decider = StandIn(met.wait)
    store = SQLiteStore()
    judge = DecisionKeepJudge(decider, store, lambda: NOW, None, RUNE, None, again=False)  # type: ignore[arg-type]
    threads = [threading.Thread(target=judge.score, args=("keep what matters", [Passage(f"a/{n}", "S", f"passage {n}")]))
               for n in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert decider.calls == 2
    keys = [k for (k,) in store._all("select key from state") if k.startswith(OWN + "keep")]
    assert len(keys) == 1
    assert len(store.state(keys[0])) == 2, "a score paid for was dropped from the cache"
    again = DecisionKeepJudge(decider, store, lambda: NOW, None, RUNE, None, again=False)  # type: ignore[arg-type]
    for n in range(2):
        assert again.score("keep what matters", [Passage(f"a/{n}", "S", f"passage {n}")]).cached == 1
    assert decider.calls == 2  # nothing is paid for twice


def _keep(ledger: Ledger) -> tuple[Callable[[int], Any], Callable[[], int]]:
    decider = StandIn()
    judge = DecisionKeepJudge(decider, None, lambda: NOW, ledger, RUNE, None, again=False)  # type: ignore[arg-type]
    return lambda n: judge.score("keep what matters", [Passage(f"a/{n}", "S", "passage " * 40)]), lambda: decider.calls


def _ground(ledger: Ledger) -> tuple[Callable[[int], Any], Callable[[], int]]:
    decider = StandIn()
    held = Held(decider, ledger, "compilation", RUNE, lambda: NOW, "ground x")  # type: ignore[arg-type]
    return lambda n: held.decide({"sentence": "a sentence " * 40}, {"q": "is it grounded?"}), lambda: decider.calls


def _rerank(ledger: Ledger) -> tuple[Callable[[int], Any], Callable[[], int]]:
    decider = StandIn()
    rr = DecisionReranker(decider, ledger=ledger, decision=RUNE, clock=lambda: NOW)  # type: ignore[arg-type]
    return (lambda n: rr.order(f"search {n}", [Hit(f"f{n}", 1.0, {"kind": FACT, "text": "a fact " * 40})]),
            lambda: decider.calls)


def _extract(ledger: Ledger) -> tuple[Callable[[int], Any], Callable[[], int]]:
    handler = Extracting()
    metered = Metered(handler, ledger, FLASH, lambda: NOW)
    return lambda n: metered.extract(note(n)), lambda: handler.calls


def _search(ledger: Ledger) -> tuple[Callable[[int], Any], Callable[[], int]]:
    handler = Extracting()
    metered = Metered(handler, ledger, FLASH, lambda: NOW)
    return lambda n: metered.search(f"the west team {n} " * 10), lambda: handler.calls


ROADS = {"keep judge": ("compilation", _keep), "grounding judge": ("compilation", _ground),
         "rerank": ("rerank", _rerank), "extraction": ("extraction", _extract), "search": ("extraction", _search)}


@pytest.mark.parametrize("road", list(ROADS))
def test_each_call_is_checked_before_it_starts_and_once_the_cap_is_met_none_starts(road: str) -> None:
    layer, make = ROADS[road]
    probe = Ledger(SQLiteStore(), Caps())
    call, _ = make(probe)
    call(0)  # one call alone, to price a call of this road
    one = probe.spent(NOW, layer)
    store = SQLiteStore()
    ledger = Ledger(store, Caps(**{layer: one * 5.5}))
    call, calls = make(ledger)
    for n in range(20):
        try:
            call(n)
        except BudgetSpent:
            pass
    assert calls() == 6, f"{calls()} calls started under a cap that five and a half fill"
    assert len(store.rows(LOG, {"layer": layer})) == 6



def test_a_metered_call_waiting_behind_one_under_way_is_checked_when_it_starts() -> None:
    class Counting(Ledger):
        checks, second = 0, threading.Event()

        def check(self, *args: Any, **kwargs: Any) -> None:
            self.checks += 1
            if self.checks == 2:
                self.second.set()
            super().check(*args, **kwargs)

    one, inside = threading.Lock(), threading.Event()  # as the facts layer holds one lock for a whole extraction

    class Alone(Extracting):
        def extract(self, record: Record) -> Extracted:
            with one:
                if not inside.is_set():
                    inside.set()
                    ledger.second.wait(0.5)  # the next caller's check, were it made before this call ends
                return super().extract(record)

    ledger = Counting(SQLiteStore(), Caps(extraction=1e-9))
    handler = Alone()
    metered = Metered(handler, ledger, FLASH, lambda: NOW)
    first = threading.Thread(target=metered.extract, args=(note(0),))
    first.start()
    inside.wait(5)
    with pytest.raises(BudgetSpent):
        metered.extract(note(1))
    first.join()
    assert handler.calls == 1, "a call checked before the one under way met the cap still started after it"


def test_once_the_cap_is_met_an_agent_run_under_way_makes_no_further_model_call(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Its first reply meets the cap before the run ends: its next call is refused, a call another process on the
    workspace would start meanwhile is refused too, and the run ends as budget spent, its reply counted once."""
    from pydantic_ai.messages import ModelResponse, ToolCallPart
    from pydantic_ai.models.function import FunctionModel
    from suites.agent_run import AGENT, EVIDENCE

    from cerebro.compile import run_agent
    from cerebro.run import PydanticRun

    calls: list[int] = []
    store = SQLiteStore()
    ledger, beside = Ledger(store, Caps(compilation=1.0)), Ledger(store, Caps(compilation=1.0))  # beside: another
    refused: list[str] = []  # process's ledger, which sees only what the store holds

    def reply(messages: object, info: object) -> ModelResponse:  # a run that would look things up all day
        calls.append(1)
        return ModelResponse(parts=[ToolCallPart("look", {})])

    def look() -> str:
        """Look one thing up."""
        try:
            beside.check("compilation", NOW, DEFAULTS["compilation"])
        except BudgetSpent as error:
            refused.append(str(error))
        return "nothing more"

    monkeypatch.setattr("cerebro.run.cost", lambda *args: 1.0)  # each reply costs the whole cap
    run = run_agent(AGENT, EVIDENCE, [look], agent_run=PydanticRun(FunctionModel(reply)), store=store,
                    ledger=ledger, model=DEFAULTS["compilation"], clock=lambda: NOW)
    assert len(calls) == 1 and run.status == "budget spent", (len(calls), run.status, run.note)
    assert "compilation spent $1.00 of its $1 cap" in run.note
    assert refused, "another process started a call while the run under way had met the cap"
    assert store.total(LOG, "usd", {"run": run.id}) == 1.0


def test_a_try_that_failed_counts_whether_its_connection_dropped_or_the_server_erred() -> None:
    from test_models import Network

    from cerebro.models import HttpDecider, YesNo

    store, net, sent = SQLiteStore(), Network(), []
    drops: list[Any] = [503, ConnectionResetError()]  # a dropped connection, then a server error, then the answer

    def flaky(url: str, headers: dict[str, str], data: bytes) -> tuple[int, dict[str, str], bytes]:
        sent.append(url)
        drop = drops.pop() if drops else None
        if isinstance(drop, int):
            return drop, {}, b""
        if drop is not None:
            raise drop
        return net.send(url, headers, data)

    decider = HttpDecider(RUNE, key=lambda: "k", send=flaky, sleep=lambda _: None)
    Held(decider, Ledger(store, Caps(compilation=10.0)), "compilation", RUNE, lambda: NOW, "ground x").decide(
        {"passage": "a sentence " * 400}, {"q": YesNo("Is it backed?")})
    rows = store.rows(LOG, {"layer": "compilation"})
    assert len(sent) == 3 and len(rows) == 3 and all(r.data["usd"] > 0 for r in rows)


QUESTION = Score.of("How well is it backed?", ["not", "fully"])
USED = {"input_tokens": 500_000}


@pytest.mark.parametrize("reply", [
    json.dumps({"model": "m", "usage": USED}).encode(), b"<html>",
    json.dumps({"model": "m", "usage": USED,
                "answers": {QUESTION.key(): {"type": "score", "score": 5, "confidence": 1.0}}}).encode()],
    ids=["no answers", "not json", "a score outside its levels"])
def test_a_reply_that_came_back_and_cannot_be_read_counts_what_it_cost(reply: bytes) -> None:
    from cerebro.models import DecisionUnread, HttpDecider

    store = SQLiteStore()
    decider = HttpDecider(RUNE, key=lambda: "k", send=lambda *_: (200, {}, reply), sleep=lambda _: None)
    with pytest.raises(DecisionUnread):
        Held(decider, Ledger(store, Caps(compilation=10.0)), "compilation", RUNE, lambda: NOW, "ground x").decide(
            {"passage": "a sentence"}, {"q": QUESTION})
    [row] = store.rows(LOG, {"layer": "compilation"})
    booked = cost(RUNE.provider, RUNE.model, TokenCount(500_000, 0)) if b"usage" in reply else 0.0
    assert row.data["usd"] > 0 and float(row.data["usd"]) >= float(booked)  # its own usage, where it gives one


def _grounding_road(tmp_path: Path, decider: Any, store: Any) -> None:
    from cerebro.agent import Agent
    from cerebro.article import Citation
    from cerebro.compile import _Grounding
    from cerebro.evidence import Evidence
    from cerebro.fakes import MemoryStore
    from cerebro.lookup import StoreLookup

    agent = Agent(id="things/a", path=tmp_path / "a.md", role="writer", target="things/a", prompt="Write it.")
    reads = [Evidence("Facts", ["- [^f_1] A thing moved."], [Citation("fact", "f_1", "r", "A thing moved.")])]
    grounding = _Grounding("things/a", lookup=StoreLookup(MemoryStore()), root=tmp_path, ledger=Ledger(store, CAPS),
                           clock=lambda: NOW, decider=decider, decision=RUNE, zone=UTC, floor=0.6)
    grounding.editor(agent, lambda: reads).marked("A thing moved [^f_1].")


def _keep_road(tmp_path: Path, decider: Any, store: Any) -> None:
    DecisionKeepJudge(decider, None, lambda: NOW, Ledger(store, CAPS), RUNE, None, again=False).score(
        "what matters", [Passage("things/a", "Part", "A thing moved.")])


def _sort_road(tmp_path: Path, decider: Any, store: Any) -> None:
    from cerebro.caller import Caller
    from cerebro.records import tell

    tell(store, None, Caller("you", "person"), "A thing moved on Monday.", decider=decider,
         ledger=Ledger(store, CAPS), clock=lambda: NOW, decision_model=RUNE)


def _eval_road(tmp_path: Path, decider: Any, store: Any) -> None:
    from cerebro import evals

    fact = {"id": "f_1", "text": "A thing moved.", "subject": "a thing", "at": "2026-11-03", "source": "local/a.md"}
    (tmp_path / "corpus.json").write_text(json.dumps({"facts": [fact], "cases": [
        {"id": "c1", "sentence": "A thing moved [^f_1].", "label": "supported-in-other-words"}]}))
    evals.run(None, evals.load(tmp_path / "corpus.json"), decider=decider, model=RUNE, ledger=Ledger(store, CAPS),
              cap_usd=1.0, clock=lambda: NOW)


def _proof_road(tmp_path: Path, decider: Any, store: Any) -> None:
    from cerebro import scaffold
    from cerebro.app import Cerebro

    root = scaffold.init(tmp_path / "wiki", extraction_usd=None, compilation_usd=None, timezone="UTC", environ={}).root
    workspace = Cerebro(root, store=store, clock=lambda: NOW, trusted=True)  # left open: the test reads its store
    workspace.ledger = Ledger(store, CAPS)
    workspace.prove_key("decision", RUNE, "k-proof")


def _rerank_road(tmp_path: Path, decider: Any, store: Any) -> None:
    DecisionReranker(decider, ledger=Ledger(store, CAPS), decision=RUNE, clock=lambda: NOW).order(
        "a thing", [Hit("f1", 1.0, {"kind": FACT, "text": "A thing moved."})])


CAPS = Caps(extraction=1.0, compilation=1.0, evaluation=1.0)
# Each decision caller that tries a call again, by the layer it spends, as it builds and holds its decider.
TRIED = {"grounding judge": ("compilation", _grounding_road), "keep judge": ("compilation", _keep_road),
         "tell sort": ("extraction", _sort_road),
         "eval judge": ("evaluation", _eval_road), "key proof": ("compilation", _proof_road),
         "rerank": ("rerank", _rerank_road)}


@pytest.mark.parametrize("road", list(TRIED))
def test_each_try_of_a_decision_call_is_checked_against_the_cap_before_it_starts_and_a_failed_try_counts(
        road: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from test_models import Network

    from cerebro.models import HttpDecider

    layer, make = TRIED[road]
    store, net = SQLiteStore(), Network(503)

    def meet(_: float) -> None:  # while the first try waits to go again, calls side by side meet every cap
        for spent in ("extraction", "compilation", "evaluation", "rerank"):
            Ledger(store, CAPS).record(spent, NOW, RUNE, TokenCount(input_tokens=10**9), "side by side")

    def flaky(spec: ModelSpec, **kw: Any) -> HttpDecider:
        return HttpDecider(spec, **{**kw, "key": lambda: "k"}, send=net.send, sleep=meet)

    monkeypatch.setattr("cerebro.app.HttpDecider", flaky)  # the key proof makes its own client
    try:
        make(tmp_path, flaky(RUNE), store)
    except BudgetSpent:
        pass
    assert len(net.sent) == 1, f"{len(net.sent)} tries started; the second after the cap was met"
    paid = [r for r in store.rows(LOG, {"layer": layer}) if r.data["run"] != "side by side"
            and r.data["model"] in (RUNE.model, DEFAULTS["decision"].model)]
    assert len(paid) == 1, [r.data for r in store.rows(LOG)]  # the try that failed counts


CUT = (b'data: {"id": "c", "object": "chat.completion.chunk", "created": 0, "model": "m", "choices": [], '
       b'"usage": {"prompt_tokens": 0, "completion_tokens": 1000000, "total_tokens": 1000000}}\n\n')


@pytest.mark.parametrize(("status", "raised"), [(503, BudgetSpent), (402, RewriteFailed), (200, BudgetSpent)])
def test_each_try_of_a_writing_models_call_is_checked_against_the_cap_before_it_starts_and_a_failed_try_counts(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: int, raised: type[Exception]) -> None:
    import httpx
    import pydantic_ai.models
    import pydantic_ai.providers
    from openai import AsyncOpenAI

    from cerebro import scaffold
    from cerebro.app import Cerebro

    store, sent = SQLiteStore(), []
    root = scaffold.init(tmp_path / "wiki", extraction_usd=None, compilation_usd=None, timezone="UTC", environ={}).root
    workspace = Cerebro(root, store=store, clock=lambda: NOW, trusted=True)  # left open: the test reads its store
    workspace.ledger = Ledger(store, CAPS)

    def erred(request: httpx.Request) -> httpx.Response:  # a server error, a refusal, or a reply cut short that
        sent.append(request.url)  # counted what it wrote and not what it read, while calls side by side meet the cap
        Ledger(store, CAPS).record("extraction", NOW, RUNE, TokenCount(input_tokens=10**9), "side by side")
        if status == 200:
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=CUT)
        return httpx.Response(status, headers={"retry-after": "0"})

    made = pydantic_ai.providers.infer_provider_class
    monkeypatch.setattr(pydantic_ai.providers, "infer_provider_class", lambda name: lambda **kw: made(name)(
        openai_client=AsyncOpenAI(api_key=kw["api_key"], max_retries=0,
                                  http_client=httpx.AsyncClient(transport=httpx.MockTransport(erred)))))
    monkeypatch.setattr(pydantic_ai.models, "ALLOW_MODEL_REQUESTS", True)
    monkeypatch.setattr("cerebro.run.WAIT_MOST", 0)
    monkeypatch.setenv(workspace.models["extraction"].variable, "k")
    with pytest.raises(raised):
        workspace.ask_model("slack-channel-grouping", "{}")
    assert len(sent) == 1, f"{len(sent)} tries started; the second after the cap was met"
    paid = [r for r in store.rows(LOG, {"layer": "extraction"}) if r.data["run"] != "side by side"]
    assert len(paid) == 1 and (paid[0].data["usd"] > 0) == (status != 402)  # at what it sent, unless it was refused
    spec = workspace.models["extraction"]
    assert status != 200 or paid[0].data["usd"] >= cost(spec.provider, spec.model, TokenCount(output_tokens=10**6))


@pytest.mark.parametrize(("name", "args"), [("query", {"source": "facts", "filters": {"matching": "budget"}}),
                                            ("read", {"ids": ["memo"], "matching": "budget"})])
def test_a_writers_own_search_at_the_extraction_cap_ends_its_run_as_budget_spent(name: str, args: dict[str, Any]) -> None:
    from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart
    from pydantic_ai.models.function import AgentInfo, FunctionModel

    from cerebro.agent import Agent, Budget
    from cerebro.caller import Caller
    from cerebro.compile import agent_surface
    from cerebro.fakes import MemoryStore
    from cerebro.lookup import StoreLookup
    from cerebro.run import PydanticRun

    store, extraction = MemoryStore(), FakeExtraction()
    extraction.extract(Record(id="memo", source="notes", revision="1", at="2026-11-01T09:00:00Z", body="Budget is set."))
    ledger = Ledger(store, Caps(extraction=0.01))
    ledger.record("extraction", NOW, FLASH, Extracted([], input_tokens=10_000_000))
    writer = Agent(id="reports/weekly", path=Path("agents/reports/weekly.md"), role="writer", target="reports/weekly",
                   prompt="Write it.\n\n# Output\n\n## Summary", output=["Summary"])
    tools = agent_surface(StoreLookup(store, Metered(extraction, ledger, FLASH, lambda: NOW)), Caller(writer.id, "agent"))

    def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        asked = any(isinstance(m, ModelResponse) for m in messages)
        return ModelResponse(parts=[ToolCallPart("nothing_to_write", {"reason": "none"}) if asked else
                                    ToolCallPart(name, args)])

    done = PydanticRun(FunctionModel(reply)).run(writer, [], list(tools), Budget())
    assert done.status == "budget spent" and "extraction spent" in done.note  # it waits for the cap, as no failure
