"""The two daily caps and the spend ledger, on the in-memory store and on SQLite."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from cerebro.budget import LOG, BudgetError, BudgetSpent, Caps, Ledger, UnpricedModel, read_caps
from cerebro.fakes import MemoryStore
from cerebro.models import ModelSpec
from cerebro.run import Usage
from cerebro.store import SQLiteStore, Store

NOON = datetime(2026, 11, 17, 12, tzinfo=UTC)
FLASH = ModelSpec("fireworks", "glm-5p3-flash", "low", "extraction")
GLM = ModelSpec("fireworks", "glm-5p3", "high", "compilation")
DOLLAR_ON_GLM = Usage(input_tokens=714_286)  # at $1.40 a million input tokens, just over $1


@pytest.fixture(params=["memory", "sqlite"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> Store:
    return MemoryStore() if request.param == "memory" else SQLiteStore(tmp_path / "cerebro.db")


def test_caps_read_one_per_layer() -> None:
    assert read_caps({"budget": {"extraction_daily_usd": 5, "compilation_daily_usd": 15.5}}) == Caps(5, 15.5)
    assert read_caps({}) == read_caps({"budget": {}}) == read_caps({"budget": {"extraction_daily_usd": None}}) == Caps()


@pytest.mark.parametrize(("block", "names"), [
    ({"extraction_daily_usd": 0}, "budget.extraction_daily_usd is 0, which would stop every model call"),
    ({"compilation_daily_usd": -1}, "budget.compilation_daily_usd is -1"),
    ({"extraction_daily_usd": "ten"}, "budget.extraction_daily_usd is 'ten': write a number"),
    ({"compilation_daily_usd": True}, "budget.compilation_daily_usd is True"),
    ({"extraction_daily_usd": 2e9}, "budget.extraction_daily_usd is 2000000000.0: write an amount from"),
])
def test_a_bad_cap_is_refused_with_a_line_that_names_its_key(block: dict[str, object], names: str) -> None:
    with pytest.raises(BudgetError, match=names):
        read_caps({"budget": block})


def test_past_its_cap_a_layer_stops_and_the_other_carries_on(store: Store) -> None:
    ledger = Ledger(store, Caps(extraction=0.5, compilation=2))
    ledger.check("compilation", NOON, GLM)
    ledger.record("compilation", NOON, GLM, DOLLAR_ON_GLM, run="run_1")
    ledger.check("compilation", NOON, GLM)
    ledger.record("compilation", NOON, GLM, DOLLAR_ON_GLM, run="run_2")
    with pytest.raises(BudgetSpent, match=r"compilation spent \$2.00 of its \$2 cap on 2026-11-17 \(UTC\)"):
        ledger.check("compilation", NOON + timedelta(minutes=1), GLM)
    ledger.check("extraction", NOON, FLASH)
    assert ledger.spent(NOON, "compilation") == pytest.approx(2, abs=1e-5)
    assert ledger.spent(NOON, "extraction") == 0
    exactly = Ledger(store, Caps(compilation=ledger.spent(NOON, "compilation")))
    with pytest.raises(BudgetSpent):
        exactly.check("compilation", NOON)
    tomorrow = Ledger(store, Caps())
    assert tomorrow.spent(NOON + timedelta(days=1)) == 0
    assert tomorrow.spent_by_runs(["run_1", "run_2"]) == pytest.approx(2, abs=1e-5)  # a run's spend, whatever its day
    row = store.rows(LOG)[0].data
    assert row == {"at": "2026-11-17T12:00:00Z", "layer": "compilation",
                   "usd": pytest.approx(1, abs=1e-5), "provider": "fireworks", "model": "glm-5p3", "run": "run_1"}


def test_a_day_ends_at_midnight_in_the_workspaces_zone(tmp_path: Path) -> None:
    """Spend a minute before midnight in Los Angeles counts toward that day, whose cap holds until midnight there, and
    spend at midnight toward the next, though both fall on one UTC day, as a command that starts on the next day
    reads it too."""
    from cerebro import Cerebro

    (tmp_path / "settings.yaml").write_text("timezone: America/Los_Angeles\nbudget: { compilation_daily_usd: 1 }\n")
    before = datetime(2026, 11, 18, 7, 59, tzinfo=UTC)  # 23:59 PST on the 17th
    midnight = before + timedelta(minutes=1)
    with Cerebro(tmp_path, trusted=True) as workspace:
        ledger = workspace.ledger
        ledger.record("compilation", before, GLM, DOLLAR_ON_GLM)
        with pytest.raises(BudgetSpent, match="on 2026-11-17 .*wait for 00:00 PST"):
            ledger.check("compilation", before + timedelta(seconds=59))
        ledger.check("compilation", midnight)
        ledger.record("compilation", midnight, GLM, DOLLAR_ON_GLM)
        assert ledger.spent(before) == pytest.approx(1, abs=1e-5)
        assert ledger.spent(midnight + timedelta(hours=23)) == pytest.approx(1, abs=1e-5)
        later = Ledger(workspace.store, Caps(compilation=1), zone=ledger.zone)
        with pytest.raises(BudgetSpent, match="on 2026-11-18 "):
            later.check("compilation", midnight + timedelta(hours=23))


@pytest.mark.parametrize("reads", ["serve's wake", "an mcp call"])
def test_a_serve_or_mcp_whose_timezone_is_edited_counts_spend_on_the_new_zones_day(tmp_path: Path, reads: str) -> None:
    """Spend at 16:00 UTC counts on the 1st while serve or `cerebro mcp` runs in UTC, and on the 2nd once an edit it
    reads at a wake or a tool call sets Tokyo, where it was 01:00 on the 2nd."""
    from cerebro import Caller, Cerebro
    from cerebro.mcp import _Surface
    from cerebro.runner import _read_caps

    (tmp_path / "settings.yaml").write_text("budget: { compilation_daily_usd: 1 }\n")
    spent = datetime(2026, 12, 1, 16, tzinfo=UTC)
    with Cerebro(tmp_path, store=MemoryStore(), trusted=True) as workspace:
        workspace.ledger.record("compilation", spent, GLM, DOLLAR_ON_GLM)
        with pytest.raises(BudgetSpent, match=r"on 2026-12-01 \(UTC\)"):
            workspace.ledger.check("compilation", spent)
        (tmp_path / "settings.yaml").write_text("timezone: Asia/Tokyo\nbudget: { compilation_daily_usd: 1 }\n")
        if reads == "serve's wake":
            _read_caps(workspace, {}, None)
        else:
            _Surface(workspace, 1000, False, workspace.clock).answer("find", Caller("you", "person"), {}, dict)
        with pytest.raises(BudgetSpent, match=r"on 2026-12-02 \(Asia/Tokyo\)"):
            workspace.ledger.check("compilation", spent + timedelta(hours=1))


def test_a_requests_next_model_call_is_refused_once_another_process_spent_past_the_cap(tmp_path: Path) -> None:
    """Between two model calls of one MCP request, another process on the workspace's store spends past the cap, so
    the request's second call is refused."""
    from cerebro import Caller, Cerebro
    from cerebro.mcp import Refusal, _Surface

    (tmp_path / "settings.yaml").write_text("budget: { compilation_daily_usd: 1 }\n")
    path = tmp_path / "cerebro.db"
    with Cerebro(tmp_path, store=SQLiteStore(path), trusted=True) as workspace:
        other = Ledger(SQLiteStore(path), Caps(compilation=1))  # another process's, on its own connection

        def two_calls() -> None:
            workspace.ledger.check("compilation", NOON, GLM)
            other.keep("compilation", NOON, GLM, 1.0)
            workspace.ledger.check("compilation", NOON, GLM)

        with pytest.raises(Refusal, match=r"compilation spent \$1.00 of its \$1 cap"):
            _Surface(workspace, 1000, False, workspace.clock).answer("find", Caller("you", "person"), {}, two_calls)


def test_where_a_clock_change_skips_midnight_calls_resume_at_the_time_the_clocks_show() -> None:
    """Santiago's clocks go from 23:59 on September 5 to 01:00 on the 6th, so that day ends at 01:00."""
    ledger = Ledger(MemoryStore(), Caps(compilation=1), zone=ZoneInfo("America/Santiago"))
    noon = datetime(2026, 9, 5, 16, tzinfo=UTC)
    ledger.keep("compilation", noon, GLM, 1.0)
    with pytest.raises(BudgetSpent, match="wait for 01:00 -03,"):
        ledger.check("compilation", noon)


def test_an_unpriced_model_is_refused_under_a_cap_and_kept_at_zero_without_one(store: Store) -> None:
    preview = ModelSpec("fireworks", "rune-preview", job="decision")
    with pytest.raises(UnpricedModel, match="rune-preview has no known price"):
        Ledger(store, Caps(extraction=5)).check("extraction", NOON, preview)
    Ledger(store, Caps(compilation=5)).check("extraction", NOON, preview)
    row = Ledger(store, Caps()).record("extraction", NOON, preview, Usage(input_tokens=1000))
    assert row["usd"] == 0 and row["unpriced"] is True
    assert Ledger(store, Caps()).spent(NOON) == 0


def test_runs_that_finish_at_once_lose_none_of_each_others_spend(tmp_path: Path) -> None:
    path = tmp_path / "cerebro.db"
    ledgers = [Ledger(SQLiteStore(path), Caps(compilation=1000)) for _ in range(4)]
    record: Callable[[int], object] = lambda i: ledgers[i % 4].record(
        "compilation", NOON, GLM, DOLLAR_ON_GLM, run=f"run_{i}")
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(record, range(40)))
    assert ledgers[0].spent(NOON, "compilation") == pytest.approx(40, abs=1e-3)
    assert len({row.data["run"] for row in ledgers[1].store.rows(LOG)}) == 40


def test_an_agent_runs_spend_is_what_each_request_cost_a_reply_the_store_was_too_busy_to_keep_included(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """On a model whose price per call rises past a long prompt, three requests each under it, which add up past it,
    cost three requests' list price, though the store was busy when the first reply's row was kept."""
    from dataclasses import replace

    from pydantic_ai.messages import ModelResponse, ToolCallPart
    from pydantic_ai.models.function import FunctionModel
    from pydantic_ai.usage import RequestUsage
    from suites.agent_run import AGENT, EVIDENCE

    from cerebro.agent import Budget
    from cerebro.compile import run_agent
    from cerebro.models import cost
    from cerebro.run import PydanticRun
    from cerebro.store import StoreBusy

    haiku, each = ModelSpec("anthropic", "claude-haiku-5-5"), RequestUsage(input_tokens=90_000, output_tokens=200)
    monkeypatch.setattr("cerebro.run.cost", lambda provider, wire, usage: cost(haiku.provider, haiku.model, usage))
    store = SQLiteStore()
    ledger, rows = Ledger(store, Caps(compilation=100.0)), []
    keep = ledger.keep

    def busy_at_first(*args: object) -> object:
        rows.append(args)
        if len(rows) == 1:
            raise StoreBusy("another process holds the store's write lock")
        return keep(*args)

    monkeypatch.setattr(ledger, "keep", busy_at_first)

    def reply(messages: list[object], info: object) -> ModelResponse:  # two lookups, then the hand-in
        if sum(isinstance(m, ModelResponse) for m in messages) < 2:
            return ModelResponse(parts=[ToolCallPart("look", {})], usage=each)
        hand_in = next(t.name for t in info.output_tools if t.name != "nothing_to_write")  # type: ignore[attr-defined]
        return ModelResponse(parts=[ToolCallPart(hand_in, {"text": "## Summary\n\nIt moved [^f_1]."})], usage=each)

    def look() -> str:
        """Look one thing up."""
        return "nothing more"

    run = run_agent(replace(AGENT, budget=Budget(tokens_per_run=10_000_000)), EVIDENCE, [look],
                    agent_run=PydanticRun(FunctionModel(reply)), store=store, ledger=ledger, model=haiku,
                    clock=lambda: NOON)
    assert run.status == "done" and run.usage.requests == 3, (run.status, run.note)
    assert store.total(LOG, "usd", {"run": run.id}) == pytest.approx(3 * cost(haiku.provider, haiku.model, each))


def test_a_time_with_no_zone_or_an_unknown_layer_is_refused(store: Store) -> None:
    ledger = Ledger(store, Caps())
    with pytest.raises(BudgetError, match="has no time zone"):
        ledger.check("extraction", datetime(2026, 11, 17, 12))
    with pytest.raises(BudgetError, match="'decision' is not a layer that spends"):
        ledger.record("decision", NOON, GLM, DOLLAR_ON_GLM)


def test_an_extraction_that_fails_after_its_model_calls_still_books_what_they_cost() -> None:
    from cerebro.budget import Metered
    from cerebro.connector import Record
    from cerebro.facts import Extracted, ExtractionFailed
    from cerebro.fakes import FakeExtraction

    class FailsLate(FakeExtraction):
        def extract(self, record: Record) -> Extracted:
            raise ExtractionFailed("factoid failed after two calls", Extracted([], input_tokens=50_000))

    store, at = MemoryStore(), datetime(2026, 11, 17, 9, tzinfo=UTC)
    metered = Metered(FailsLate(), Ledger(store, Caps()), ModelSpec("fireworks", "glm-5p3-flash"), lambda: at)
    with pytest.raises(ExtractionFailed):
        metered.extract(Record(id="n1", source="notes", revision="1", body="A note."))
    assert store.rows(LOG)[0].data["usd"] > 0


def test_a_facts_search_books_what_its_handler_says_it_spent_under_extraction_and_nothing_when_it_spent_none() -> None:
    from cerebro.budget import Metered
    from cerebro.connector import Record
    from cerebro.facts import Extracted
    from cerebro.fakes import FakeExtraction
    from cerebro.search import Hit

    class Embeds(FakeExtraction):
        def search_spent(self, text: str, top_k: int = 10, *, source: str | None = None) -> tuple[list[Hit],
                                                                                                    Extracted]:
            return self.search(text, top_k, source=source), Extracted([], input_tokens=1_000_000)

    store = MemoryStore()
    for handler in (FakeExtraction(), Embeds()):
        handler.extract(Record(id="n1", source="notes", revision="1", body="The budget is short."))
        hits = Metered(handler, Ledger(store, Caps()), FLASH, lambda: NOON).search("budget")
        assert len(hits) == 1
    rows = [row.data for row in store.rows(LOG)]
    assert [(row["layer"], row["run"], row["usd"]) for row in rows] == [("extraction", "search", 0.15)]


def test_a_facts_search_that_fails_after_its_model_calls_still_books_what_they_cost() -> None:
    from cerebro.budget import Metered
    from cerebro.facts import Extracted, ExtractionFailed
    from cerebro.fakes import FakeExtraction

    class FailsLate(FakeExtraction):
        def search_spent(self, text: str, top_k: int = 10, **options: object) -> tuple[list, Extracted]:
            raise ExtractionFailed("the index went away after the embedding", Extracted([], input_tokens=50_000))

    ledger, at = Ledger(MemoryStore(), Caps()), datetime(2026, 11, 17, 9, tzinfo=UTC)
    metered = Metered(FailsLate(), ledger, ModelSpec("fireworks", "glm-5p3-flash"), lambda: at)
    with pytest.raises(ExtractionFailed):
        metered.search("pricing")
    assert ledger.spent(at, "extraction") > 0


def test_an_extraction_books_each_priced_model_on_its_own_row_and_an_unpriced_one_on_the_extraction_models() -> None:
    from cerebro.facts import Extracted

    store, at = MemoryStore(), datetime(2026, 11, 17, 9, tzinfo=UTC)
    ledger = Ledger(store, Caps())
    spent = {"fireworks/glm-5p3-flash": (1_000_000, 200_000), "typesafe/jev-1.13.0": (500_000, 0),
             "fireworks/qwen3-embedding-8b": (300_000, 0)}
    ledger.record_extracted(at, FLASH, Extracted([], 1_800_000, 200_000, models=spent), "n1")
    rows = {f"{r.data['provider']}/{r.data['model']}": r.data["usd"] for r in store.rows(LOG)}
    # glm-5p3-flash $0.15 in, $0.50 out; jev $0.042 in; qwen3-embedding-8b $0.10 in
    assert rows == pytest.approx({"fireworks/glm-5p3-flash": 0.15 + 0.1, "typesafe/jev-1.13.0": 0.021,
                                  "fireworks/qwen3-embedding-8b": 0.03})
    assert ledger.spent(at, "extraction") == pytest.approx(0.25 + 0.021 + 0.03)

    store = MemoryStore()
    Ledger(store, Caps()).record_extracted(at, FLASH, Extracted([], 1_000_000, models={
        "openai/text-embedding-3-small": (1_000_000, 0)}))
    assert [(r.data["model"], r.data["usd"]) for r in store.rows(LOG)] == [("glm-5p3-flash", pytest.approx(0.15))]


def test_a_subagent_that_names_no_model_counts_toward_the_cap_at_the_settings_model_it_runs_on(tmp_path: Path) -> None:
    from dataclasses import replace

    from cerebro import Cerebro
    from cerebro.fakes import ScriptedRun
    from cerebro.run import Run

    class Reads(ScriptedRun):  # each run reads a million input tokens
        def run(self, *args: object) -> Run:
            done = super().run(*args)
            done.usage = replace(done.usage, input_tokens=1_000_000)
            return done

    agents = tmp_path / "agents" / "reports"
    (agents / "subagents").mkdir(parents=True)
    (tmp_path / "settings.yaml").write_text("budget: { compilation_daily_usd: 5 }\n")  # it compiles on glm-5p3
    (agents / "weekly.md").write_text("---\nmodel: { provider: fireworks, model: glm-5p3-flash }\nsubagents: [risks]\n"
                                      "---\n\nA weekly brief.\n\n# Composing\n\nJoin the parts.\n")
    (agents / "subagents" / "risks.md").write_text("---\n---\n\nName the risks.\n\n# Output\n\n## Risks\n")
    with Cerebro(tmp_path, store=MemoryStore(), agent_run=Reads(lambda p: "A risk."), trusted=True,
                 clock=lambda: NOON) as workspace:
        workspace.compile(workspace.agent("reports/weekly"))
        agent = {row.data["run"]: row.data["agent"] for row in workspace.store.rows("agent-runs")}
        booked = {agent[row.data["run"]]: (row.data["model"], row.data["usd"]) for row in workspace.store.rows(LOG)}
    # a million input tokens: $0.15 on glm-5p3-flash, $1.40 on glm-5p3
    assert booked == {"reports/weekly": ("glm-5p3-flash", 0.15), "reports/subagents/risks": ("glm-5p3", 1.4)}
