"""The daily caps, and the ledger of what model calls cost.

Four layers spend: extraction, which turns records into facts, compilation, which writes articles, evaluation,
which `cerebro eval` spends, and rerank, which the decision model's re-ranking of a search spends when settings turn
it on. Each has its own cap in dollars a day, a day that ends at midnight in the workspace's `timezone`, set in
`settings.yaml`:

    budget:
      extraction_daily_usd: 5
      compilation_daily_usd: 15
      evaluation_daily_usd: 2  # evals take $2 a day when it is left out
      rerank_daily_usd: 0.5    # a search's re-ranking takes $0.50 a day when it is left out

Evaluation and rerank keep their own caps when their keys are left out, and extraction or compilation left out, or
empty, has no cap. A decision call counts toward the layer that asked it.

A workspace's first run has a cap of its own on what discovering spends, `budget.first_run_usd`, $10 when the key is
left out, beside the day's caps: its curators' runs count toward it in the same ledger, by their run ids, across the
runs of one first run. `run_estimate` prices one run of an agent before it runs, for a first run that asks to go on past
its cap: at what that agent's last run spent, or for an agent with no run that spent anything, its file's own
`budget.tokens_per_run` when it sets one, else `DEFAULT_RUN`, priced on its model at the catalog's prices. A figure with
any such run in it is a guess, and says so; a model the catalog has no price for makes the cost unknown, never $0.

Spend is kept as rows of the store's `spend` log: when, which layer, dollars, provider, model, and which run. Rows
are only appended, one per call, or per reply and run, so runs that finish at once never lose one another's spend. A
layer's spend for a day is the sum of that day's rows.

Before a model call a caller asks `check`, which refuses it past a cap; after it, `record`. Each model call of an
agent run is checked before it starts through its `Spending`, which keeps each reply as a row the moment it comes, so
a check in any process counts the runs under way. Past its cap a layer's calls stop until midnight and the other
layers carry on. A call that began finishes and counts, so a day can pass a cap by what was in flight. Reads never
touch the ledger, so they keep working. A model with no known price is refused while its layer has a cap, since it
would count $0; with no cap it runs and is kept at $0, marked unpriced. The time is always an argument: nothing here
reads the clock.

A caller may approve one article's run past the day's compilation cap, `overage`: the model calls of each agent in it
start past that cap, are kept in the ledger as any call is, and stop at that agent's own budget. A judge's call, a
`Held` one, and every other layer stay held to their caps.
"""

from __future__ import annotations

import logging
import math
import threading
import weakref
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, fields
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Any

from .clock import stamp
from .connector import Record
from .errors import CerebroError
from .facts import Extracted, Extraction, ExtractionFailed, Fact, _Hooks, held_calls
from .models import PROVIDERS, TRIES, Decider, Decision, ModelSpec, TokenCount, Tokens, cost, decides, price_of
from .store import Store, StoreBusy

__all__ = [
    "DEFAULT_RUN",
    "EVALUATION_DAILY_USD",
    "FIRST_RUN_USD",
    "LAYERS",
    "LOG",
    "METER",
    "RERANK_DAILY_USD",
    "SETTINGS_KEYS",
    "SPENDING",
    "Approval",
    "BudgetError",
    "BudgetSpent",
    "CallRefused",
    "Caps",
    "Held",
    "Ledger",
    "Meter",
    "MeterTurn",
    "Metered",
    "Priced",
    "RoundCut",
    "Spend",
    "Spending",
    "Stopped",
    "UnpricedModel",
    "approve_line",
    "cancelling",
    "first_run_cap",
    "overage",
    "read_caps",
    "run_estimate",
    "spend_digits",
    "spent_words",
    "stop",
    "stop_line",
    "stopping",
    "under",
    "waits_for",
]

LAYERS = ("extraction", "compilation", "evaluation", "rerank")
EVALUATION_DAILY_USD = 2.0  # the evaluation layer's cap when settings name none: evals are run by hand
# The rerank layer's cap when settings name none. A search's re-ranking is one decision call on about 20 passages,
# some 4,000 input tokens: at the decision models' $0.042 per million, about $0.0002, so $0.50 is some 3,000 searches.
RERANK_DAILY_USD = 0.5
SEARCH_CHARS = 400  # the longest facts search a handler is handed
LOG = "spend"
ROWS_READ = 5000  # the most rows of the log one read of it holds
LOWEST, HIGHEST = 1e-9, 1e9  # the amounts a cap may name: a nano-dollar to a billion
FIRST_RUN_USD = 10.0  # what a first run may spend discovering when settings name no budget.first_run_usd
# One run of an agent that has spent nothing yet, as an estimate prices it: some $0.01 a run on glm-5p3, where 6,000
# input tokens and 600 output price at $0.011.
DEFAULT_RUN = TokenCount(input_tokens=6_000, output_tokens=600)


class BudgetError(CerebroError, ValueError):
    """A `budget:` setting Cerebro cannot run on, or a call that names no layer or no time zone."""


class BudgetSpent(CerebroError):
    """A layer's spend for the day has reached its cap. Its calls wait for the next day. `layer` is the cap's, when the
    ledger refused the call."""

    def __init__(self, message: str = "", layer: str = ""):
        super().__init__(message)
        self.layer = layer


class CallRefused(BudgetSpent):
    """A host refused a model call for its key, for payment due or for a spend limit: the pass sends it no more. Its
    text is the stop line, and `said` what the host refused, for the line of each piece of work it holds."""

    def __init__(self, line: str, said: str):
        super().__init__(line)
        self.said = said


class RoundCut(BudgetSpent):
    """A model call a meter refused: the spend it meters, of runs under way and runs ended, has reached its cap, so
    the run stops where it is, keeping what its turns spent."""


class Meter:
    """The spend of a set of runs side by side, held to one cap, as a first-run round is metered: every
    model call of a run under it is checked against the cap before it starts, and what each reply cost is counted
    the moment it comes, so a run under way is cut as soon as the cap is reached, not once it ends. `base` gives what
    the set spent before, as the ledger has it. A run opens a `turn` of it, which the `METER` context variable holds
    while the run is under way, and `stop` cuts every run at its next call, as a signal or a refusal does."""

    def __init__(self, cap: float, base: Callable[[], float]):
        self.cap, self.base = cap, base
        self._lock = threading.Lock()
        self._turns: list[MeterTurn] = []
        self.stopped = ""

    def spent(self) -> float:
        """What the set spent: what the ledger has of the runs that ended, and what the replies of each run still
        under way cost so far. A run's spend is in the ledger once it ends, before its turn closes, so for that moment
        it counts twice: the cap errs toward stopping."""
        with self._lock:
            running = sum(turn.usd for turn in self._turns if not turn.closed)
        return self.base() + running

    def reached(self) -> bool:
        return bool(self.stopped) or self.spent() >= self.cap

    def turn(self, name: str) -> MeterTurn:
        made = MeterTurn(self, name)
        with self._lock:
            self._turns.append(made)
        return made

    def stop(self, why: str) -> None:
        """Cut every run under the meter at its next model call."""
        self.stopped = self.stopped or why


class MeterTurn:
    """One run's share of a `Meter`: `before` refuses a call once the meter's cap is reached, `add` counts what a
    reply cost, `usd` for `usage`, and `close` says the run ended and the ledger has its spend."""

    def __init__(self, meter: Meter, name: str):
        self.meter, self.name, self.usd, self.closed, self.cut = meter, name, 0.0, False, False

    def before(self) -> None:
        if self.meter.stopped or self.meter.spent() >= self.meter.cap:
            self.cut = True
            raise RoundCut(self.meter.stopped or f"the cap of ${self.meter.cap:g} was reached while {self.name} ran, "
                                                 "so its run stopped there")

    def add(self, usd: float, usage: Tokens) -> None:
        with self.meter._lock:
            self.usd += max(usd, 0.0)

    def close(self) -> None:
        self.closed = True


METER: ContextVar[MeterTurn | None] = ContextVar("cerebro_meter", default=None)  # the run's turn of a meter, if any


class Spending:
    """One agent run's model calls under `layer`'s daily cap: `before` is the ledger's `check`, made before each call
    starts as before the run starts, and `add` keeps what each reply cost, `usd` for `usage`, as a row of the ledger
    under the run `run` the moment it comes, so every process's check counts the runs under way. `close` keeps the
    rest of what the run spent once it ends."""

    def __init__(self, ledger: Ledger, layer: str, model: ModelSpec, clock: Callable[[], datetime], run: str):
        self.ledger, self.layer, self.model, self.clock, self.run = ledger, layer, model, clock, run
        self.kept: list[Tokens] = []  # the replies whose rows the ledger holds

    def before(self) -> None:
        self.ledger.check(self.layer, self.clock(), self.model)

    def add(self, usd: float, usage: Tokens) -> None:  # a run's replies come one at a time
        if usd > 0:
            try:
                self.ledger.keep(self.layer, self.clock(), self.model, usd, self.run)
            except StoreBusy:  # another process holds the store's write: `close` keeps this reply's spend
                return
            self.kept.append(usage)

    def close(self, usage: Tokens, run: str) -> None:
        """Keep what the run spent that no reply's row holds, priced on its model: a reply the store was too busy to
        keep, a request a stop cut, or a run with no replies to count."""
        left = {kind: max(getattr(usage, kind) - sum(getattr(u, kind) for u in self.kept), 0)
                for kind in (f.name for f in fields(TokenCount))}
        self.ledger.record(self.layer, self.clock(), self.model, TokenCount(**left), run)


SPENDING: ContextVar[Spending | None] = ContextVar("cerebro_spending", default=None)  # the agent run's, if any
class Approval:
    """A caller's approval of one article's run past the day's compilation cap, and whether the cap held a decision
    model's check of it, a `Held` call, there."""

    judged = False


_OVERAGE: ContextVar[Approval | None] = ContextVar("cerebro_overage", default=None)


@contextmanager
def overage(approved: bool) -> Iterator[Approval | None]:
    """Run the block as a run a caller named and, when `approved`, approved past the day's compilation cap."""
    approval = Approval() if approved else None
    token = _OVERAGE.set(approval)
    try:
        yield approval
    finally:
        _OVERAGE.reset(token)


class Stopped(BaseException):
    """A model call refused, or a run cancelled, because the process serving the workspace is stopping. It is no
    failure: what it left runs on a later pass. Like asyncio's
    CancelledError it is no `Exception`, so a pass's catch-all for one record's failure lets it through."""


class _Stop:
    """The stop of one workspace in this process: once set, no model call starts, and each under way is cancelled."""

    def __init__(self) -> None:
        self.lock, self.set, self.calls = threading.Lock(), False, dict[int, Callable[[], None]]()


_STOPS: weakref.WeakKeyDictionary[Any, _Stop] = weakref.WeakKeyDictionary()
_STOPS_LOCK = threading.Lock()
_UNDER: ContextVar[_Stop | None] = ContextVar("cerebro_stop", default=None)


def _stop_of(store: Any) -> _Stop:
    with _STOPS_LOCK:
        return _STOPS.setdefault(store, _Stop())


def stop(store: Any) -> None:
    """Stop every agent's run on the workspace of `store` in this process: none starts after this, each under way is
    cancelled now, and no model call starts inside one."""
    found = _stop_of(store)
    with found.lock:
        found.set, calls = True, list(found.calls.values())
    for cancel in calls:
        try:
            cancel()
        except Exception:
            logging.getLogger(__name__).debug("a cancel of a run under way failed", exc_info=True)


def stopping(store: Any) -> bool:
    """Whether `stop` was called on the workspace of `store`."""
    with _STOPS_LOCK:
        found = _STOPS.get(store)
    return found is not None and found.set


@contextmanager
def under(store: Any) -> Iterator[None]:
    """Run the block as a model call on the workspace of `store`, so `cancelling` in it reaches its stop."""
    token = _UNDER.set(_stop_of(store))
    try:
        yield
    finally:
        _UNDER.reset(token)


@contextmanager
def cancelling(cancel: Callable[[], None]) -> Iterator[None]:
    """Hand `cancel` to the stop of the model call the block runs under, called the moment the stop comes, at once
    when it came already. Outside `under`, nothing calls it."""
    found = _UNDER.get()
    if found is None:
        yield
        return
    with found.lock:
        key, now = id(cancel), found.set
        if not now:
            found.calls[key] = cancel
    if now:
        cancel()
    try:
        yield
    finally:
        with found.lock:
            found.calls.pop(key, None)


class UnpricedModel(BudgetSpent):
    """A call on a model with no known price, while its layer has a cap."""


@dataclass(frozen=True)
class Caps:
    """Dollars a day: one cap for each layer. None means no cap."""

    extraction: float | None = None
    compilation: float | None = None
    evaluation: float | None = EVALUATION_DAILY_USD
    rerank: float | None = RERANK_DAILY_USD

    def of(self, layer: str) -> float | None:
        return {"extraction": self.extraction, "compilation": self.compilation, "evaluation": self.evaluation,
                "rerank": self.rerank}[layer]


def _cap(block: Mapping[str, Any], key: str) -> float | None:
    value = block.get(key)
    if value is None:
        return None
    where = f"settings.yaml budget.{key} is {value!r}"
    if isinstance(value, bool) or not isinstance(value, (int, float)) or (
            isinstance(value, float) and not math.isfinite(value)):  # a whole number of any size is finite
        raise BudgetError(f"{where}: write a number of dollars, or leave the key out for no cap")
    if value <= 0:
        raise BudgetError(f"{where}, which would stop every model call: write an amount above zero, or leave the "
                          "key out for no cap")
    if not LOWEST <= value <= HIGHEST:
        raise BudgetError(f"{where}: write an amount from 0.000000001 to 1000000000, or leave the key out for no cap")
    return float(value)


SETTINGS_KEYS = {"budget": dict.fromkeys(("extraction_daily_usd", "compilation_daily_usd", "evaluation_daily_usd",
                                          "rerank_daily_usd", "first_run_usd"))}


def read_caps(settings: Mapping[str, Any]) -> Caps:
    """The caps in the `budget:` block of settings. An empty or absent block means no caps."""
    block = settings.get("budget")
    if block is None:
        return Caps()
    if not isinstance(block, dict):
        raise BudgetError("settings.yaml budget is not a map: write extraction_daily_usd and compilation_daily_usd "
                          "under it")
    evaluation = _cap(block, "evaluation_daily_usd")
    rerank = _cap(block, "rerank_daily_usd")
    return Caps(_cap(block, "extraction_daily_usd"), _cap(block, "compilation_daily_usd"),
                EVALUATION_DAILY_USD if evaluation is None else evaluation,
                RERANK_DAILY_USD if rerank is None else rerank)


def first_run_cap(settings: Mapping[str, Any]) -> float:
    """What a first run may spend discovering: `budget.first_run_usd`, or `FIRST_RUN_USD` when it is left out."""
    block = settings.get("budget")
    given = _cap(block, "first_run_usd") if isinstance(block, dict) else None
    return FIRST_RUN_USD if given is None else given


def spend_digits(total: float, parts: list[float], least: int = 2) -> int:
    """The fewest places, `least` at least, at which the parts of a spend read as adding up to its total and no
    amount spent reads as nothing."""
    for digits in range(least, 7):
        if round(sum(round(p, digits) for p in parts), digits) == round(total, digits) and all(
                round(p, digits) > 0 for p in [total, *parts] if p > 0):
            return digits
    return 6


def _clock(at: str, zone: tzinfo) -> str:
    return datetime.fromisoformat(at).astimezone(zone).strftime("%H:%M %Z")


def spent_words(layer: str) -> str:
    """What work a daily cap holds is told: the cap of its job, `layer`."""
    return f"the daily {layer} budget is spent"


def waits_for(error: BaseException | None, layer: str) -> str:
    """Why work `error` refused waits: what a host refused, else the daily cap it met, or of `layer`."""
    return error.said if isinstance(error, CallRefused) else spent_words(getattr(error, "layer", "") or layer)


def approve_line(error: BaseException | None, command: str) -> str:
    """For a run a person named that the daily compilation cap held, by `error`, the command that approves one
    article's run past it: `command`, which names one article, with the flag. Empty for any other refusal."""
    if getattr(error, "layer", "") != "compilation":
        return ""
    return f"approve one article's run past the budget: {command} --approve-overage"


def stop_line(reached: Mapping[str, Any], zone: tzinfo) -> str:
    """The stop line of a cap reached, as `Ledger.reached` gives it, in the workspace's zone: the
    sum at the call that reached it, the cap and the minute that was, then what waits, by the count a pass kept under
    `records` or `agent_runs`, none included, or when calls resume, with none kept:
    `Daily extraction budget: $52.40 of $50.00 spent at 07:02 PDT. 412 records wait.`"""
    layer = reached["layer"]
    head = (f"Daily {layer} budget: ${reached['spent']:,.2f} of ${reached['usd']:,.2f} spent at "
            f"{_clock(reached['at'], zone)}.")
    counts = [(int(reached[kind]), noun) for kind, noun in (("records", "record"), ("agent_runs", "agent run"))
              if reached.get(kind) is not None]
    if not counts:
        return f"{head} {layer.capitalize()} calls resume at {_clock(reached['resumes'], zone)}."
    n, noun = counts[0]  # a cap holds one kind of work: records for extraction, agent runs for compilation
    return f"{head} {n:,} {noun}{'' if n == 1 else 's'} {'waits' if n == 1 else 'wait'}."


@dataclass(frozen=True)
class Priced:
    """An estimate: dollars at catalog prices, whether any run in it was guessed, having nothing run yet to go by, and
    each model the catalog has no price for, which makes the cost unknown."""

    usd: float = 0.0
    guessed: bool = False
    unpriced: tuple[str, ...] = ()

    def __add__(self, other: Priced) -> Priced:
        return Priced(self.usd + other.usd, self.guessed or other.guessed,
                      tuple(dict.fromkeys([*self.unpriced, *other.unpriced])))


def run_estimate(store: Store, agent: str, model: ModelSpec | None, tokens: int | None = None) -> Priced:
    """What one run of the agent `agent`, by its id, is estimated to cost: what its last run that spent anything
    spent; else, a guess, `guessed_run`: `DEFAULT_RUN`, held to `tokens`, its file's own budget per run when it sets
    one, on `model`; else unknown, when the catalog has no price for `model`."""
    for row in reversed(store.rows("agent-runs", {"agent": agent})):
        if run := row.data.get("run"):
            spent = store.total(LOG, "usd", {"run": run})
            if spent > 0:
                return Priced(spent)
    if model is None or price_of(model.provider, model.model) is None:
        return Priced(unpriced=(f"{model.provider} {model.model}" if model else "no model",))
    return Priced(cost(model.provider, model.model, guessed_run(tokens)), guessed=True)


def guessed_run(tokens: int | None = None) -> TokenCount:
    """What a run nothing has priced yet is guessed to spend: `DEFAULT_RUN`, and no more than `tokens`, an agent's own
    budget per run, in the same share of input and output. A budget is what a run may spend, not what it does, so it
    lowers the guess and never raises it."""
    whole = DEFAULT_RUN.input_tokens + DEFAULT_RUN.output_tokens
    if not tokens or tokens >= whole:
        return DEFAULT_RUN
    return TokenCount(input_tokens=DEFAULT_RUN.input_tokens * tokens // whole,
                      output_tokens=DEFAULT_RUN.output_tokens * tokens // whole)


def _utc(at: datetime) -> datetime:
    if not isinstance(at, datetime) or at.tzinfo is None or at.utcoffset() is None:
        raise BudgetError(f"the time {at!r} has no time zone: pass an aware datetime, such as datetime.now(UTC)")
    return at.astimezone(UTC)


def _layer(layer: str) -> str:
    if layer not in LAYERS:
        raise BudgetError(f"{layer!r} is not a layer that spends: use extraction, compilation, evaluation or rerank")
    return layer


@dataclass(frozen=True)
class Spend:
    """One day's spend, as one read of the ledger found it."""

    sums: dict[tuple[str, bool], float]  # dollars by layer and whether a decision model spent them
    planned: dict[str, bool]  # by layer, whether every row of it was on a plan
    rows: list[tuple[str, str, float]]  # each row's layer, time and dollars, in order
    caps: Caps
    resumes: str  # when calls resume: the midnight that ends the day

    def spent(self, layer: str | None = None, decisions: bool = False) -> float:
        """Dollars spent by one layer, or by every layer with no layer; with `decisions`, only what decision models
        spent of it."""
        return sum(usd for (kind, decided), usd in self.sums.items()
                   if (layer is None or kind == layer) and (decided or not decisions))

    def on_plan(self, layer: str) -> bool:
        """Whether `layer` spent, and every call of it ran on a plan."""
        return self.planned.get(layer, False)

    def reached(self) -> list[dict[str, Any]]:
        """Each cap the spend reached: its setting, its layer, the cap, the sum at the call that reached it, when that
        was, and when calls resume."""
        out = []
        for layer in LAYERS:
            cap, key = self.caps.of(layer), f"{layer}_daily_usd"
            if cap is None:
                continue
            spent = 0.0
            for kind, when, usd in self.rows:
                if kind != layer:
                    continue
                spent += usd
                if spent >= cap:
                    out.append({"cap": key, "layer": layer, "usd": cap, "spent": round(spent, 6), "at": when,
                                "resumes": self.resumes})
                    break
        return out


class Ledger:
    """The day's spend of a workspace, kept in its store, held to its caps, each day ending at midnight in `zone`, the
    workspace's own, which `serve` sets again as it reads settings.yaml. A row counts on the day its time falls on in
    the zone in force when it is read, so after an edit every row counts on its day in the new zone."""

    def __init__(self, store: Store, caps: Caps, refused: Callable[[str], None] = lambda provider: None,
                 zone: tzinfo = UTC):
        self.store = store
        self.caps = caps
        self.zone = zone
        self.refused = refused  # raises `CallRefused` once the host a provider's calls go to refused one this pass
        self._lock = threading.Lock()
        self.recorded = 0  # the calls and runs this ledger kept the cost of: what its command paid for
        self._seq = 0  # the last row of the log read
        self._sums: dict[tuple[Any, Any, bool], float] = {}  # the dollars of the rows read, by day, layer and
        # whether a decision model spent them
        self._runs: dict[Any, float] = {}  # and by run
        self._planned: dict[tuple[Any, Any], bool] = {}  # by day and layer, whether every row of it was on a plan
        self._kept: dict[Any, list[tuple[Any, str, float]]] = {}  # by day, each row's layer, time and dollars, in order
        self._summed_in = zone  # the zone the sums count days in
        self._from = "\uffff"  # the UTC text the rows read start at: a read from earlier sums them again
        self._waiting: list[dict[str, Any]] = []  # rows of extractions under way, counted before they are written

    def _read(self, at: datetime | None) -> None:
        """Add the rows any process kept since the last read to the sums, those of the day of `at` and later, or with
        no `at` every row, so each read costs what its new rows do. A zone set since the last read, or an earlier
        start, sums the rows again, each on its day in that zone."""
        start = stamp(datetime.combine(self.day(at), time(), self.zone)) if at is not None else ""
        if self._summed_in != self.zone or start < self._from:
            self._seq, self._sums, self._runs, self._planned, self._kept = 0, {}, {}, {}, {}
            self._summed_in, self._from = self.zone, start
        while page := self.store.rows(LOG, since=self._seq, limit=ROWS_READ, at_from=self._from):
            for row in page:
                self._add(row.data, self._sums, self._runs, self._planned, self._kept)
            self._seq = page[-1].seq

    def _add(self, data: dict[str, Any], sums: dict[tuple[Any, Any, bool], float], runs: dict[Any, float],
             planned: dict[tuple[Any, Any], bool], kept: dict[Any, list[tuple[Any, str, float]]]) -> None:
        usd, run = data.get("usd"), data.get("run")
        if isinstance(usd, (int, float)) and not isinstance(usd, bool):
            key = (self.day(datetime.fromisoformat(data["at"])), data.get("layer"),
                   decides(str(data.get("provider")), str(data.get("model"))))
            sums[key] = sums.get(key, 0.0) + usd
            runs[run] = runs.get(run, 0.0) + usd
            plan = PROVIDERS.get(str(data.get("provider")))
            planned[key[:2]] = planned.get(key[:2], True) and bool(plan and plan.program)
            kept.setdefault(key[0], []).append((key[1], str(data["at"]), usd))

    def day(self, at: datetime) -> date:
        """The day a daily cap counts `at` toward: its date in the workspace's zone."""
        return _utc(at).astimezone(self.zone).date()

    def day_ends(self, at: datetime) -> datetime:
        """The midnight that ends the day of `at`, 23 or 25 hours after the last on a day the zone's clocks change, as
        its clocks read then: 01:00 where a change skips midnight."""
        midnight = datetime.combine(self.day(at) + timedelta(days=1), time(), self.zone)
        return midnight.astimezone(UTC).astimezone(self.zone)

    def today(self, at: datetime) -> Spend:
        """The spend of `at`'s day from one read of the log, for a caller that shows more than one thing of it."""
        day = self.day(at)
        with self._lock:
            self._read(at)
            every, planned_by, kept = dict(self._sums), dict(self._planned), {day: list(self._kept.get(day, []))}
            for data in self._waiting:
                self._add(data, every, {}, planned_by, kept)
            sums = {(kind, decided): usd for (d, kind, decided), usd in every.items() if d == day}
            planned = {kind: on for (d, kind), on in planned_by.items() if d == day}
            rows = kept[day]
        return Spend(sums, planned, rows, self.caps, stamp(self.day_ends(at)))

    def spent(self, at: datetime, layer: str | None = None, decisions: bool = False) -> float:
        """Dollars spent on the day of `at`, by one layer, or by every layer with no layer; with `decisions`, only
        what decision models spent of it."""
        name = None if layer is None else _layer(layer)
        return self.today(at).spent(name, decisions)

    def spent_by_runs(self, runs: list[str]) -> float:
        """Dollars the ledger holds for these runs, by their ids, whatever the day."""
        with self._lock:
            self._read(None)
            by_run = dict(self._runs)
            for data in self._waiting:
                self._add(data, {}, by_run, {}, {})
            return sum(by_run.get(run, 0.0) for run in dict.fromkeys(runs) if run)

    def check(self, layer: str, at: datetime, model: ModelSpec | None = None) -> None:
        """Refuse a call `layer` would start at `at`: `BudgetSpent` past a cap, but not a compilation call under an
        approved `overage`, `UnpricedModel` for a model with no known price while a cap is set, `CallRefused` once the
        host `model`'s calls go to refused one. With no cap, nothing is refused but a call inside an agent's run on a
        workspace whose serve is stopping, `Stopped`. A call outside a run, such as a request's own, is not: a request
        has the stop's wait to answer."""
        if _UNDER.get() is not None and stopping(self.store):
            raise Stopped(f"serve is stopping, so no {layer} model call starts: it runs on a later pass")
        self.refused(model.provider if model is not None else "")
        cap = self.caps.of(_layer(layer))
        day = self.day(at)
        if cap is None:
            return
        if model is not None and price_of(model.provider, model.model) is None:
            raise UnpricedModel(f"{model.provider} model {model.model} has no known price, so {layer} does not run "
                                "it while a daily cap is set: pick a priced model, or remove the cap")
        if (spent := self.spent(at, layer)) >= cap and not (layer == "compilation" and _OVERAGE.get() is not None):
            raise BudgetSpent(f"{layer} spent ${spent:.2f} of its ${cap:g} cap on {day} ({self.zone}): its "
                              f"model calls wait for {self.day_ends(at):%H:%M %Z}, or raise budget.{layer}_daily_usd",
                              layer)

    def record(self, layer: str, at: datetime, model: ModelSpec, usage: Tokens, run: str = "",
               waiting: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Keep what one call or run cost, priced on the model it asked for. Gives the row kept."""
        return self.keep(layer, at, model, cost(model.provider, model.model, usage), run, waiting)

    def keep(self, layer: str, at: datetime, model: ModelSpec, usd: float, run: str = "",
             waiting: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Keep `usd` spent on `model` at `at` as a row of the log, or with `waiting`, hold it there for `held` to
        write, counted from now on as if written. Gives the row kept."""
        when = _utc(at)
        row: dict[str, Any] = {"at": stamp(when), "layer": _layer(layer), "usd": usd, "provider": model.provider,
                               "model": model.model, "run": run}
        if price_of(model.provider, model.model) is None:
            row["unpriced"] = True
        with self._lock:
            self.recorded += 1
            if waiting is not None:
                waiting.append(row)
                self._waiting.append(row)
                return row
        return self.store.append(LOG, row).data

    def record_extracted(self, at: datetime, model: ModelSpec, spent: Extracted, run: str = "",
                         waiting: list[dict[str, Any]] | None = None) -> None:
        """Keep what an extraction spent under extraction, a row for each model that spent it, priced on that model.
        What no model is named for, or a model with no known price spent, is `model`'s, so no row of Factoid's work
        counts $0 under a cap. One row is kept when nothing was spent."""
        rows = []
        for name, (given, taken) in spent.models.items():
            provider, _, named = name.partition("/")
            if (given or taken) and price_of(provider, named) is not None:
                rows.append((ModelSpec(provider, named), TokenCount(given, taken)))
        rest = TokenCount(spent.input_tokens - sum(u.input_tokens for _, u in rows),
                          spent.output_tokens - sum(u.output_tokens for _, u in rows),
                          spent.cache_read_tokens, spent.cache_write_tokens)
        if rest != TokenCount() or not rows:
            rows.insert(0, (model, rest))
        for spec, usage in rows:
            self.record("extraction", at, spec, usage, run, waiting)

    def billed(self, clock: Callable[[], datetime], model: ModelSpec, run: str,
               waiting: list[dict[str, Any]] | None = None) -> Callable[[str, int, int], None]:
        """What keeps one extraction call's cost the moment it ends, as the facts layer's `settle` hands it over: a
        row under `run`, priced on the model that billed it, its `provider/model`."""

        def kept(name: str, given: int, taken: int) -> None:
            if given or taken:
                self.record_extracted(clock(), model, Extracted([], given, taken, models={name: (given, taken)}), run,
                                      waiting)

        return kept

    @contextmanager
    def held(self, model: ModelSpec, clock: Callable[[], datetime], run: str) -> Iterator[None]:
        """Hold each extraction model call the block makes to the cap: checked before it starts, and kept as a row
        under `run` the moment it ends, counted at once and written in one write as the block ends. A call the cap
        refused ends the block as that refusal, not as a failed read."""
        waiting: list[dict[str, Any]] = []
        with held_calls(_Hooks(lambda _: self.check("extraction", clock(), model),
                               self.billed(clock, model, run, waiting))):
            try:
                yield
            except ExtractionFailed as error:
                if isinstance(error.__cause__, BudgetSpent):
                    raise error.__cause__ from None
                raise
            finally:
                with self._lock:  # written and let go in one step, so a check counts each row once
                    if waiting:
                        with self.store.whole_write():
                            for row in waiting:
                                self.store.append(LOG, row)
                    self._waiting = [row for row in self._waiting if all(row is not mine for mine in waiting)]


class Held(Decider):
    """A decider, or a writing model asked one request (`run.Rewriter`), held to `layer`'s cap call by call and try
    by try: each call, and each try of it again, is checked against the ledger before it starts, and what each try
    spent is recorded right after it under `run`, a try that failed at what it sent. `calls`, `usage` and `usd` total
    what it was asked and spent."""

    def __init__(self, inner: Any, ledger: Ledger, layer: str, model: ModelSpec, clock: Callable[[], datetime],
                 run: str):
        self.inner, self.ledger, self.layer, self.model, self.clock, self.run = inner, ledger, layer, model, clock, run
        self.calls, self.usage, self.usd = 0, TokenCount(), 0.0
        self._lock = threading.Lock()

    def decide(self, state: Any, questions: Mapping[str, Any]) -> Decision:
        return self._held(lambda: self.inner.decide(state, questions), lambda decision: decision.usage)

    def rewrite(self, system: str, request: str) -> tuple[str, Tokens]:
        return self._held(lambda: self.inner.rewrite(system, request), lambda reply: reply[1])

    def _held(self, call: Callable[[], Any], usage: Callable[[Any], Tokens]) -> Any:
        self.again()
        with self._lock:
            self.calls += 1
        tried = TRIES.set(self)
        try:
            out = call()  # a call that raises gives no count of what it spent: each try that failed told `spent`
        finally:
            TRIES.reset(tried)
        self.spent(usage(out))
        return out

    def again(self) -> None:
        approval = _OVERAGE.get()
        with overage(False):  # a judge's call is held to the cap: an approval is for the agent's own calls alone
            try:
                self.ledger.check(self.layer, self.clock(), self.model)
            except BudgetSpent as error:
                if approval is not None and error.layer == "compilation":
                    approval.judged = True
                raise

    def spent(self, tokens: Tokens) -> None:
        usd = float(self.ledger.record(self.layer, self.clock(), self.model, tokens, self.run)["usd"])
        with self._lock:
            u = self.usage
            self.usd += usd
            self.usage = TokenCount(u.input_tokens + tokens.input_tokens, u.output_tokens + tokens.output_tokens,
                                    u.cache_read_tokens + tokens.cache_read_tokens,
                                    u.cache_write_tokens + tokens.cache_write_tokens)


class Metered(Extraction):
    """An extraction handler held to the extraction cap: each `extract` and `search`, and each model call of an
    `extract`, is checked against the ledger before it starts, and what it spent is recorded after, priced on each
    model that spent it, even when it raises. Every other call goes straight through. A tell's extraction goes through
    one, as the runner's does through its own checks: `lacking` says why extraction makes no call now, or nothing."""

    def __init__(self, handler: Extraction, ledger: Ledger, model: ModelSpec, clock: Callable[[], datetime], *,
                 lacking: Callable[[], str] = lambda: ""):
        self.handler, self.ledger, self.model, self.clock, self.lacking = handler, ledger, model, clock, lacking
        # one extraction at a time, so it is checked when it starts, not before it waits behind another
        self._one = threading.Lock()

    def extract(self, record: Record) -> Extracted:
        if why := self.lacking():
            raise ExtractionFailed(why)
        with self._one:
            self.ledger.check("extraction", self.clock(), self.model)
            extracted = Extracted([])  # a handler that raises spent what its error reports, or nothing
            try:
                with self.ledger.held(self.model, self.clock, record.id):
                    extracted = self.handler.extract(record)
                return extracted
            except ExtractionFailed as error:
                extracted = error.spent
                raise
            finally:
                self.ledger.record_extracted(self.clock(), self.model, extracted, record.id)

    def sent(self, record: Record) -> str:
        return self.handler.sent(record)

    def facts(self, **filters: Any) -> list[Fact]:
        return self.handler.facts(**filters)

    def retract(self, fact_id: str) -> None:
        self.handler.retract(fact_id)

    def withdraw(self, source: str, record: str) -> list[str]:
        return self.handler.withdraw(source, record)

    def search(self, text: str, top_k: int = 10, **options: Any) -> list[Any]:
        """A search, held to the extraction cap, since the handler may embed its words, and to `SEARCH_CHARS`.
        What it spent, as the handler's `search_spent` reports it, is recorded under extraction, priced on the model that
        spent it as an extraction's own embedding is, when it spent any, and when it raised after spending too."""
        if len(text) > SEARCH_CHARS:
            raise BudgetError(f"a facts search takes at most {SEARCH_CHARS} characters, and this one has "
                              f"{len(text)}: search by a few words")
        self.ledger.check("extraction", self.clock(), self.model)
        spent = Extracted([])
        try:
            with self.ledger.held(self.model, self.clock, "search"):  # counted apart from an extraction beside it
                hits, spent = self.handler.search_spent(text, top_k, **options)
            return hits
        except ExtractionFailed as error:  # a search that failed after its calls still spent them
            spent = error.spent
            raise
        finally:
            if spent.input_tokens or spent.output_tokens:
                self.ledger.record_extracted(self.clock(), self.model, spent, "search")
