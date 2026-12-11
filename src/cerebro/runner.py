"""One pass over a workspace: list, curate, extract, compile, copy. A pass runs what is due and nothing else.

- **List.** Each source lists what changed since the cursor the last pass kept for it, page by page. With no facts
  layer, no source is listed, so its cursor waits for one.
- **Curate.** Each due curator decides what its collection holds before anything is extracted, so what it admits is
  in scope for this pass. Curators run one at a time, in `curate.curator_order`, so a pass admits the same whatever
  the timing. Only writers run side by side.
- **Read.** Tells and the records an app kept or revised since the last pass are read first. Then a record its
  source removed is withdrawn, so a fact only it stated is replaced, and the articles that read its facts become
  due. Then every source's records, those listed and those left unread before, are one queue, newest first. A
  record is read when its time falls in its source's floor or a line of an agent file reaches it, as `reach` says:
  it is fetched whole and handed to the facts layer, held to the extraction cap and its cost kept, unless its
  source extracts it into `records`, and its fields go to the facts layer too, one fact a field. Any other record,
  one that waits for the cap, and one whose read failed stay in the store's unread records, and are tested again
  each pass until they are older than their source's depth. A source's cursor moves once its records were handed
  over.
- **Compile.** Each article a due writer writes compiles through the app, side by side up to `compile.concurrency`,
  one collection at a time in the order `collection_order` gives. One article's failure stops no other.
- **Copies.** Last, each copy in `articles/` that did not write before is written, and the copy of an article out of
  the working set goes.

What is due, in order:
1. An agent on `manual` alone waits for a person.
2. An agent whose schedule word, `hourly`, `daily` or `weekly`, names a period that holds now, in the workspace's
   zone, with no scheduled run of it in that period, is due. Weeks start on Monday. A scheduled run that fails gets
   one more try in its period.
3. An agent on `change` is due, and on each article whose only news is new evidence it waits out its cooldown, as
   `cooldown` and `_at_once` say, and the pass says until when.
4. An agent on `change` is due, and its compile skips when nothing it reads has moved. A curator whose run failed,
   and a writer whose run stopped at its budget with nothing handed in, wait as `waits_after` says.
5. Any other agent is due on each article whose last finished run read other files than it has, as `_older` says.
6. Any other agent waits for its next period.

But a writer of an article that cites what a caller took back since it last ran there is due as for a change,
whatever its heartbeat, unless that is `manual`.

A subagent is never due on its own: it runs inside its composer's. What ran when is kept under
`heartbeat:<agent id>`, and each run is a row of the `agent-runs` log.

Two rules hold across every stage. A lease lets one process at a time run an agent, or list the sources. And work
a daily cap keeps from starting waits for a later pass and is no failure: `_paused` tells a cap reached, and
`_keep_stop` keeps what waits for `status`.
"""
from __future__ import annotations

import contextlib
import contextvars
import hashlib
import heapq
import logging
import os
import posixpath
import threading
import uuid
import weakref
from collections import deque
from collections.abc import Callable, Collection, Iterator
from concurrent.futures import Future, ThreadPoolExecutor, wait
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime, timedelta, tzinfo
from functools import partial
from itertools import chain, islice
from typing import TYPE_CHECKING, Any

from . import subscription
from .agent import Agent, cooldown_seconds, refused_ids
from .article import Article, fields, holds_text_of, mirror
from .budget import (
    LAYERS,
    BudgetError,
    BudgetSpent,
    CallRefused,
    Caps,
    Stopped,
    UnpricedModel,
    read_caps,
    spend_digits,
    stop_line,
    stopping,
    waits_for,
)
from .budget import stop as stop_calls
from .caller import Caller
from .clock import stamp
from .compile import (
    FAILED_WAIT,
    FAILED_WAIT_MOST,
    UNMIRRORED,
    UNREAD_YET,
    birth,
    could_not_show,
    drop_material,
    fixed,
    keep_grounding,
    left_alone,
    retracted_of,
    targets,
    unmirrored,
)
from .connector import Connector, CursorError, Record, RecordNotFound
from .curate import (
    FIRST_RUN_KEY,
    close_moot,
    curator_order,
    in_own_first_run,
    left_first_run,
    new_yes,
    proposing,
    working_set,
    yes_left,
)
from .errors import CerebroError
from .facts import (
    FIELDS,
    LIVE,
    SAVED,
    Extracted,
    ExtractionFailed,
    Fact,
    _Hooks,
    hearing,
    revision_of,
    saved_revision,
)
from .ground import counted
from .held import (
    OWN_WEIGHED,
    keep_own,
    pass_first_run,
    reweigh_own,
    weighed,
)
from .identity import follow, in_working_set, redirects
from .lookup import OperationError
from .models import INCLUDED, PROVIDERS, ModelSpec, cost
from .private import make_file, make_folder
from .project import checked_settings, read_ours, read_schedule, zone_of
from .reach import ONWARD, Reach, reach_of, unread_keys
from .records import (
    ACCEPTED,
    RETRACTS,
    RETRY,
    TRIED,
    Claimed,
    decided_by_caller,
    extract_told,
    finish_retracts,
    proposals,
    retracted_records,
    settle_told,
    was_retracted,
)
from .run import WROTE_NOTHING, Run, budget_key
from .source import read_source, span
from .store import OPEN_WAIT, Store, StoreBusy, StoreError, StoreUnwritable, own_key, update_state
from .window import Span, inside, utc_text

if TYPE_CHECKING:
    from .app import Cerebro

__all__ = ["CHECKED", "FULL", "Decision", "LeaseHeld", "PassResult", "checks", "decide", "first_list", "fulls",
           "hold", "left_by_hand", "let_go", "ran_by_hand", "refusal", "run_curators", "run_forever", "run_pass",
           "waits_by_hand"]

SCHEDULES = ("hourly", "daily", "weekly")
WRITERS = ("writer", "article", "composer", "query")


@dataclass(frozen=True)
class Progress:
    """One event of a pass, for a screen that draws it as it happens. `stage` is check, distill, agents or compile;
    `kind` is open, with the `total` the stage counts, or start or end of the work `key` names. An end's `mark` is
    done, failed, warning, skipped, or for a compile ran, a run that ran and wrote nothing, `text` what its row says
    after its key, `cost` what an agent's run spent, and `why` what went wrong, or for a curator's start in a first
    run's discovery what it does. A check's end carries in `total` how many records it listed, and a
    distill pass's `count` how many of the `total` records it reads it is `done` with, `text` its facts and how many
    of them it reads with their text, a column each. Its `heard`, under the source of the record at its turn, gives
    in `text` what a stall of the read says, as `stall_line` words it, with the `mark` moved when its turn began or a
    model call landed."""

    stage: str
    kind: str
    key: str = ""
    total: int = 0
    mark: str = ""
    text: str = ""
    why: str = ""
    done: int = 0
    cost: str = ""


@dataclass
class PassResult:
    """What one pass did: records listed by source, read whole or by their fields alone, and the facts extracted and
    retracted; the articles compiled and the runs; and why each agent was due, ran and wrote nothing, failed or was
    skipped. `held`
    names each curator a daily cap kept from starting, which runs on a later pass and is no failure. `notices` name what was
    read but not acted on, and `warnings` what went wrong around an article that stands.

    Work a daily cap kept from starting waits for the next pass and is no failure: `stops` holds the line of each cap
    reached, `stopped` each layer it holds, with the ledger's words, `crossed` the crossing its first refusal met,
    `waiting` the records of a retry list that wait, by the list, `tried` each such list as it stood when the pass
    began, `unread` how many records of each source it read wait unread, and `waiting_runs` the agent runs."""

    listed: dict[str, int] = field(default_factory=dict)
    from_start: set[str] = field(default_factory=set)  # each source listed with no cursor kept: its whole window
    read: int = 0
    extracted: int = 0
    retracted: int = 0
    compiled: list[str] = field(default_factory=list)
    runs: list[Run] = field(default_factory=list)
    due: dict[str, str] = field(default_factory=dict)
    failed: dict[str, str] = field(default_factory=dict)
    ran: dict[str, str] = field(default_factory=dict)  # each run that ran and wrote nothing, with why: no failure
    skipped: dict[str, str] = field(default_factory=dict)
    held: dict[str, str] = field(default_factory=dict)
    refused: list[str] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    empty: list[str] = field(default_factory=list)  # the curators whose run had nothing to read
    unread_yet: list[str] = field(default_factory=list)  # the articles a first run's build left for the next pass
    next: str = ""  # the command that mends a first run that failed under `serve`
    stops: list[str] = field(default_factory=list)
    halted: int = 0  # the first stops, each of a host or a plan's program: a warning, where a cap's stop is none
    stopped: dict[str, str] = field(default_factory=dict)
    waiting: dict[str, list[str]] = field(default_factory=dict)
    unread: dict[str, int] = field(default_factory=dict)
    waiting_runs: list[str] = field(default_factory=list)
    crossed: dict[str, dict[str, Any]] = field(default_factory=dict)  # by layer, the crossing its first refusal met
    tried: dict[str, list[str]] = field(default_factory=dict)  # each retry list the pass tried, as it began
    grounding: dict[str, dict[str, int]] = field(default_factory=dict)  # what grounding did, by the run's key and kind
    lost: dict[str, int] = field(default_factory=dict)  # how many spots landing dropped, by run, where it dropped any
    taken_back: dict[str, list[str]] = field(default_factory=dict)  # by writer, its articles citing what a caller took back
    told: set[str] = field(default_factory=set)  # each failure `say` was handed as it happened, not said again at the end
    token: str = field(default_factory=lambda: uuid.uuid4().hex, repr=False)  # whose leases this pass holds
    say: Callable[[str], None] | None = field(default=None, repr=False, compare=False)  # a line as each step happens
    on: Callable[[Progress], None] | None = field(default=None, repr=False, compare=False)  # an event as each happens
    _said: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    def tell(self, line: str) -> None:
        """Say a line now, as a stage starts or an agent's run ends, when the pass was handed `say`. Runs end on
        threads side by side, so one line is said at a time."""
        if self.say is not None:
            with self._said:
                self.say(line)

    def step(self, stage: str, kind: str, key: str = "", **more: Any) -> None:
        """Hand `on` one event of the pass, as `tell` hands `say` a line."""
        if self.on is not None:
            with self._said:
                self.on(Progress(stage, kind, key, **more))


# -- a pass --------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Reader:
    """What holds the lease on listing and extracting the sources, so two passes never extract one record twice. Its
    id is no agent's: an agent's id has no `#`."""

    id: str = "#sources"


SERVING = _Reader("#serve")  # held by serve while it runs, renewed before each pass: cerebro upgrade waits on it


def _sources_held(workspace: Cerebro, result: PassResult) -> str:
    """Take the lease on the sources for this pass and give "", or, when a pass in another process holds it, give when
    that lease lapses, and say on `result` that this pass leaves the sources to it."""
    if until := _lease(workspace, _Reader(), result.token, result):  # type: ignore[arg-type]
        result.skipped["sources"] = ("a pass in another process lists and extracts the sources now: this pass "
                                     f"leaves them to it, or to its lease to lapse at {until}")
    return until


def run_pass(workspace: Cerebro, *, scheduled: bool = False, only: str | None = None,
             agents: bool = True, say: Callable[[str], None] | None = None, curators: bool = True,
             on: Callable[[Progress], None] | None = None, articles: Collection[str] | None = None) -> PassResult:
    """One pass over `workspace`: list, curate, extract, compile, each agent only when it is due, and an extract that
    runs past `schedule.sources` gives way to compile, as `_extract_all` says. `scheduled`, as
    under `serve`, checks only the sources whose refresh: has passed; otherwise every source is checked now,
    or the one named `only`. With `agents` false, as `distill` runs it, no agent runs. With `curators` false, as the
    first run builds what a person approved, no curator runs and the writers do. With `articles`, only those are
    compiled, and every other one due stays due."""
    workspace.open_facts()  # a pass writes facts and runs agents: one that cannot open refuses before either
    result = PassResult(refused=list(workspace.refused), notices=list(workspace.notices), say=say, on=on)
    workspace.gateway.new_pass()  # a host's refusal, or a plan not ready, stops it for one pass: the next asks again
    if agents and workspace.store.state(FIRST_RUN_KEY) is None and left_first_run(workspace.store):
        pass_first_run(workspace.store, stamp(workspace.clock()))  # a curator's collection left its first run already
    _forget_gone(workspace)
    _take_ours(workspace, result)
    until = _sources_held(workspace, result)
    with _holding(workspace, [] if until else [_Reader()], result.token):  # type: ignore[list-item]
        if not until:
            _own_names_follow(workspace, result, only)
            result.tell("stage     list: checking the sources")
        sources = [] if until else _list(workspace, result, scheduled, only)
        for listed in sources:  # who each listing names as the workspace's own, kept before any curator weighs a name
            keep_own(workspace.store, listed.connector.name, listed.records, workspace.ours, listed.removed)
        if agents and curators:
            _curate(workspace, result, served=scheduled)
        if not until:
            result.tell("stage     extract: reading what the sources listed into facts")
            if workspace.extraction is not None:
                _leave_no_retract_half_done(workspace, result)
            if workspace.lookup.extraction is not None:
                result.failed.update(settle_told(workspace.store, workspace.lookup.extraction, workspace.clock()))
            for listed in sources:  # a withdrawal calls no model, so it goes on whatever the keys
                for id in dict.fromkeys(listed.removed):
                    _retract(workspace, listed.connector.name, id, result)
            if lacking := workspace.keys_lacking():  # what the sources listed is listed again next pass
                result.failed["extraction"] = lacking
                result.notices = workspace.keyless_said(result.notices, lacking)
            else:
                if workspace.lookup.extraction is not None:  # tells and app records first, then the sources' queue
                    _retry_told(workspace, result)
                _extract_kept(workspace, result)
                _extract_all(workspace, sources, result, compiles=agents)
    if workspace.extraction is not None:
        result.notices += workspace.class_notices()
    if agents:
        _compile(workspace, result, served=scheduled, articles=articles)
        session = workspace.store.state(FIRST_RUN_KEY)
        if (not isinstance(session, dict) or session.get("status") == "done") and not _first_waits(workspace):
            pass_first_run(workspace.store, stamp(workspace.clock()))  # nothing of a first run holds it or waits
    _copies(workspace, result)
    _keep_stop(workspace, result, runs=agents)
    result.stops[:0] = map(str, workspace.gateway.stopped.values())  # each host that refused: no call went there after
    result.halted = len(workspace.gateway.stopped)
    return result


def _first_waits(workspace: Cerebro) -> bool:
    """Whether an admit of a curator still in its own first run waits for a person, which keeps the first run open."""
    return any(p.kind == "article.admit" and p.by.kind == "agent" and in_own_first_run(workspace.store, p.by.name)
               for p in proposals(workspace.store, "waiting"))


def _going(workspace: Cerebro) -> None:
    """Raise `Stopped` once serve is stopping, between two steps of a pass."""
    if stopping(workspace.store):
        raise Stopped("serve stopped the pass: what it left runs on a later pass")


def run_forever(workspace: Cerebro, *, interval: float, stop: Callable[[], bool], sleep: Callable[[float], None],
                on_pass: Callable[[PassResult], None] | None = None,
                on_error: Callable[[Exception], None] | None = None,
                say: Callable[[str], None] | None = None) -> int:
    """The loop behind `serve`: a pass, then `sleep(interval)`, until `stop()` is true, and give the number of
    passes. Each pass goes to `on_pass`. A pass that raises goes to `on_error`, or the `cerebro.runner` log, and the
    loop goes on. `sleep` is handed in, so a caller can wake it early and a test never waits. Each wake reads the
    daily caps in settings.yaml again first, and says on `say` each cap that no longer stops calls, then reads the
    agent files again, so an edit runs on the next pass."""
    from .first_run import served  # imported here: the first run builds on this module

    passes, kept, token = 0, {}, uuid.uuid4().hex
    while not stop():
        try:
            _lease(workspace, SERVING, token)  # type: ignore[arg-type]
            _read_caps(workspace, kept, say)
            workspace.files_read()  # each pass reads workspace.md and profile.md again, and stops on a fault in either
            workspace.agents_read()
            # a workspace in its first run proposes and waits for a person; each source on its window otherwise
            result = served(workspace, say=say) or workspace.run_once(scheduled=True, say=say)
        except Stopped:
            break  # a stop of serve ended the pass by its own road: what ran is recorded, the rest runs next time
        except Exception as error:
            if on_error is not None:
                on_error(error)
            else:
                logging.getLogger(__name__).error("a pass failed, and the next runs in %ss", interval, exc_info=workspace.safe_error(error))
        else:
            if on_pass is not None:
                on_pass(result)
        passes += 1
        if stop():
            break
        waited = 0.0
        while True:  # the wait, in steps, with serve's lease renewed between them, so it never lapses
            sleep(step := min(RENEW, interval - waited))
            waited += step
            if waited >= interval or stop():
                break
            _lease(workspace, SERVING, token)  # type: ignore[arg-type]
    return passes


READERS = "lease:#readers"  # each process that holds the workspace open to answer from it, such as cerebro mcp


class Reader:
    """This process among `READERS`, holding the workspace open to answer from it, as cerebro mcp and serve do, so
    cerebro upgrade and its undo, on this machine or another that shares the store, refuse meanwhile: they would change
    what it has open. `ready` is asked before each call it answers."""

    def __init__(self, workspace: Cerebro):
        self.workspace, self.token, self.until, self.done = workspace, uuid.uuid4().hex, "", threading.Event()

    def hold(self, keep: bool = True, wait: float = OPEN_WAIT) -> None:
        """Take or renew the lease for `LEASE` seconds, or with `keep` false let it go, waiting at most `wait` seconds
        for another process's write. A store this user cannot write holds it for good: no upgrade runs on it. Once
        `done` is set, as its holder lets go, a renewal that lands holds nothing."""
        now, token = self.workspace.clock(), self.token
        until = stamp(now + timedelta(seconds=LEASE))
        try:
            with self.workspace.store.brief_wait(wait):
                update_state(self.workspace.store, READERS, lambda held: {
                    key: value for key, value in (held or {}).items() if key != token and value["until"] > stamp(now)}
                    | ({token: _held_by(self.workspace, token, now + timedelta(seconds=LEASE))}
                       if keep and not self.done.is_set() else {}))
            self.until = until if keep else ""
        except StoreUnwritable:
            self.until = "9999" if keep else ""

    def ready(self) -> None:
        """Make sure the lease holds before a call is answered: taken now, with a short wait, where it did not. Raises
        `StoreBusy` while another process's write keeps it from being taken, so the call is refused, never answered
        unheld, unless this process holds the workspace's upgrade lock."""
        if self.until > stamp(self.workspace.clock()):
            return
        if getattr(self.workspace, "_upgrade_held", None) is None:
            self.hold()
            return
        with contextlib.suppress(StoreBusy):  # no upgrade on this machine runs beside its hold on the upgrade lock: the
            self.hold(wait=0)  # lease, for one on another machine sharing the store, is taken once the store is free


@contextlib.contextmanager
def held_open(workspace: Cerebro) -> Iterator[Reader]:
    """Hold this process among `READERS` while the block runs, as `Reader` says: taken at once with a short wait, then
    renewed every `RENEW` seconds. One that ends without letting go lapses after `LEASE` seconds, or at once once its
    holder file is free, as a lease does."""
    reader = Reader(workspace)

    def keep() -> None:
        while not reader.done.wait(RENEW if reader.until else 1.0):  # one not taken yet is tried each second
            try:
                reader.hold()
            except StoreBusy:
                pass
            except Exception:  # noqa: BLE001 - said in one line, and the next renewal goes on
                logging.getLogger(__name__).error("renewing a reader's lease failed: %s", workspace.safe_error())

    with contextlib.suppress(StoreBusy):  # the first call takes it, or is refused
        reader.ready()
    keeper = threading.Thread(target=keep, name="cerebro-held-open", daemon=True)
    keeper.start()
    workspace.reader = reader
    try:
        yield reader
    finally:
        workspace.reader = None
        reader.done.set()
        keeper.join(timeout=5)
        with contextlib.suppress(StoreBusy):
            reader.hold(keep=False)


# -- what is due, and what waits ---------------------------------------------------------------------------------------------------


@dataclass
class _Beat:
    """What the runner keeps of an agent: when its last run started, when its schedule last ran it, and the period
    whose scheduled run failed once already, each as UTC text."""

    ran: str | None = None
    scheduled: str | None = None
    retried: str | None = None
    file: str | None = None  # the agent's file, and its subagents', as its last run read them
    # Each article its runs wrote on, by id: when its last run there started, the agent's files and the workspace's
    # settings as that run read them, and the facts its text cites that stood then. A writer's cooldown counts from it.
    articles: dict[str, dict[str, Any]] | None = None
    # The articles a scheduled run left to do in its period, held, waiting for a cap or failed: the period start, and
    # each article with how its next run runs. The period stays due, and its next run runs on these alone.
    pending: dict[str, Any] | None = None
    # A curator whose run stopped at its budget once it had carried out a yes, with more accepted proposals left: it
    # runs again on the next pass.
    again: bool = False


def _period(word: str, local: datetime) -> tuple[datetime, datetime]:
    """The start of the period a schedule word names that holds `local`, and the start of the next one."""
    if word == "hourly":
        start = local.replace(minute=0, second=0, microsecond=0)
        return start, start + timedelta(hours=1)
    day = local.date() - timedelta(days=local.weekday() if word == "weekly" else 0)
    zone = local.tzinfo
    start = datetime(day.year, day.month, day.day, tzinfo=zone)
    after = day + timedelta(days=7 if word == "weekly" else 1)
    return start, datetime(after.year, after.month, after.day, tzinfo=zone)


def _when(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text) if text else None


def _beat(workspace: Cerebro, agent: Agent) -> _Beat:
    return _Beat(**(workspace.store.state(f"heartbeat:{agent.id}") or {}))


def _wake(agent: Agent, beat: _Beat, moved: bool, now: datetime, zone: tzinfo) -> tuple[str | None, str, str]:
    """Whether `agent` is due at `now`: the schedule word whose period is due, or None, and why it runs, or empty with
    why it waits. One that `moved` says has an article whose last finished run read other files than it has is due as
    for a change, whatever its schedule. A writer due for a change may still wait out its cooldown on an article, which
    compile asks `_hold` once it knows that new evidence alone moved there."""
    words = agent.heartbeat
    if all(word == "manual" for word in words):
        return None, "", "heartbeat is manual: run it by hand"
    local, scheduled = now.astimezone(zone), _when(beat.scheduled)
    nexts = []
    for word in (w for w in words if w in SCHEDULES):
        start, after = _period(word, local)
        if scheduled is None or scheduled < start or scheduled > now:
            last = f"it last ran {scheduled.astimezone(zone):%Y-%m-%d %H:%M}" if scheduled else "it never ran"
            return word, f"{word}, and {last}", ""
        nexts.append(after)
    if "change" in words:
        return None, "change", ""
    if moved:
        return None, "its agent file changed", ""
    plan = ", ".join(words)
    return None, "", f"heartbeat is {plan}: it ran this period, and runs next at {min(nexts):%Y-%m-%d %H:%M}"


def _due(workspace: Cerebro, agents: list[Agent], result: PassResult,
         woken: Collection[str] = ()) -> list[tuple[Agent, str | None]]:
    """The agents of `agents` due now, each with the schedule word it runs for, or None for a change. A subagent is
    never due on its own: it drafts inside its composer's run, whose stamp covers what it reads. A curator of `woken`
    has accepted proposals to carry out, and a writer of it wrote an article that cites what a caller took back: each
    is due as for a change, whatever its heartbeat, but a writer that only a person runs waits for one."""
    now, zone, due = workspace.clock(), zone_of(workspace.settings), []
    for agent in agents:
        if agent.role == "subagent":
            continue
        word, why, waits = _wake(agent, _beat(workspace, agent), bool(_older(workspace, agent)), now, zone)
        if agent.id in woken and word is None and (agent.role == "curator" or any(w != "manual" for w in agent.heartbeat)):
            why = "a caller accepted a proposal for its collection" if agent.role == "curator" else \
                "a caller took back what an article it wrote cites"
            waits = ""
        if not waits and agent.role in (*WRITERS, "curator") and (until := _lease(workspace, agent, result.token, result)):
            waits = f"a pass in another process runs it now: it waits for that, or for its lease to lapse at {until}"
        if waits:
            result.skipped[agent.id] = waits
        elif agent.role not in (*WRITERS, "curator"):
            result.skipped[agent.id] = f"Cerebro does not run an agent of role {agent.role}"
        else:
            result.due[agent.id] = why
            due.append((agent, word))
    return due


def period_start(workspace: Cerebro, agent: Agent) -> str:
    """When the period `agent`'s schedule runs it for now began, or empty when no period is due: what its parts
    drafted since then counts toward that period's run."""
    now, zone = workspace.clock(), zone_of(workspace.settings)
    word = _wake(agent, _beat(workspace, agent), False, now, zone)[0]
    return stamp(_period(word, now.astimezone(zone))[0]) if word else ""


def _left(workspace: Cerebro, agent: Agent, word: str | None) -> dict[str, str] | None:
    """The articles a scheduled run of `agent` left to do in the period `word` names now, or None: in another period,
    or a run of no schedule word, every article runs."""
    pending = _beat(workspace, agent).pending
    if word is None or not pending:
        return None
    start = stamp(_period(word, workspace.clock().astimezone(zone_of(workspace.settings)))[0])
    return dict(pending.get("articles") or {}) if pending.get("period") == start else None


FAILED = ("failed",)  # how a period's run left an article that failed


def _ran(workspace: Cerebro, agent: Agent, word: str | None, run: Run | None, failed: bool,
         began: datetime | None = None, articles: list[str] | None = None,
         left: dict[str, str] | None = None) -> None:
    """Keep what one agent's turn did: when it ran, the files it ran on, and whether its schedule's period is spent.
    When it ran is `began`, the workspace's clock as the turn began, never the run's own stamps, and the period is the
    one it began in. Each of `articles`, those a run of this turn wrote on or a curator's collection, takes that
    time as its mark, so its cooldown counts from there. A scheduled run that fails leaves its period due for one
    more try, then spends it.
    `left` names the articles a scheduled run did not finish, as `_Beat.pending` keeps them, each `failed`, or `whole`
    or `parts` for one held or waiting for a cap: those stay pending until they run, then the period is spent."""
    beat, now = _beat(workspace, agent), workspace.clock()
    if run is not None:
        beat.ran = stamp(began or now)
        beat.file = _file_stamp(workspace, agent)
    if articles:
        beat.articles = (beat.articles or {}) | {id: _mark(workspace, agent, began or now, id) for id in articles}
    if word is not None:
        when = began or now
        start = stamp(_period(word, when.astimezone(zone_of(workspace.settings)))[0])
        waits = {article: how for article, how in (left or {}).items() if how not in FAILED}
        if failed and beat.retried != start:
            beat.retried, beat.pending = start, {"period": start, "articles": left} if left else None
        elif waits:  # a failure spent its one more try; what was held or waits for a cap stays until it runs
            beat.pending = {"period": start, "articles": waits}
        else:
            beat.scheduled, beat.retried, beat.pending = stamp(when), None, None
    workspace.store.set_state(f"heartbeat:{agent.id}", asdict(beat))


def ran_on(workspace: Cerebro, agent: Agent, article: str, began: datetime) -> None:
    """Move `article`'s mark to `began` for a run of `agent` that landed there, by hand or in a pass, so its cooldown
    counts from there and an instruction it took in is no cause again. One write under the store's lock, since a
    pass's compiles run side by side."""
    mark = _mark(workspace, agent, began, article)
    with workspace.store.exclusive():
        beat = _beat(workspace, agent)
        beat.articles = (beat.articles or {}) | {article: mark}
        workspace.store.set_state(f"heartbeat:{agent.id}", asdict(beat))


def _mark(workspace: Cerebro, agent: Agent, began: datetime, article_id: str) -> dict[str, Any]:
    """What a run of `agent` keeps on an article it ran on: when it began, the agent's files as the workspace read
    them, the workspace's settings as they stand, and the facts that stand of those the text of the agent and its
    subagents there cites, which `_at_once` and `_older` read as causes once they change."""
    return {"ran": stamp(began), "file": _file_stamp(workspace, agent), "setting": _setting_stamp(workspace),
            "stood": [f.id for f in _cited(workspace, agent, article_id) if f.status in LIVE]}


def _cited(workspace: Cerebro, agent: Agent, article_id: str) -> list[Fact]:
    """The facts the text of `agent` and its subagents on an article cites, whatever their status."""
    article, writers = workspace.store.article(article_id), (agent.id, *agent.subagent_ids)
    cites = list(dict.fromkeys(c.id for part in (article.compilations if article else []) if part.by in writers
                               for c in part.citations if c.kind == "fact"))
    return workspace.extraction.facts(ids=cites) if cites and workspace.extraction is not None else []


def _older(workspace: Cerebro, agent: Agent) -> list[str]:
    """The articles `agent` writes, as `targets` lists them, or its collection for a curator, whose last finished run
    read other files than it has now. A run that failed, was held or stopped leaves its mark where it was, so the
    article runs at once whatever the agent's schedule. An article no run finished on has no mark, and waits for the
    schedule."""
    file = _file_stamp(workspace, agent)
    marked = [id for id, mark in (_beat(workspace, agent).articles or {}).items() if mark.get("file") != file]
    if not marked or agent.role == "curator":
        return marked
    return _targeted(workspace, agent, marked)


def _targeted(workspace: Cerebro, agent: Agent, articles: list[str]) -> list[str]:
    """Those of `articles` that `agent` writes now, as `targets` lists them, so an article its target no longer
    matches wakes it no more: every one when its target does not read, which fails the agent where the pass plans."""
    try:
        writes = set(targets(agent, workspace.lookup))
    except OperationError:
        return articles
    return [id for id in articles if id in writes]


def due_articles(workspace: Cerebro, agent: Agent, word: str | None, articles: list[str],
                 taken: Collection[str]) -> list[str]:
    """The articles of `articles` a due run of `agent` for `word` runs on: every one, but for an agent no change wakes
    and no schedule word runs now, those `_older` finds and those of `taken`, which cite what a caller took back,
    since one of the two alone woke it."""
    if word is not None or "change" in agent.heartbeat:
        return articles
    older = _older(workspace, agent)
    return [article for article in articles if article in older or article in taken]


def cooldown(workspace: Cerebro, agent: Agent, cadence: bool = True) -> tuple[int, str]:
    """How long new evidence waits after `agent` runs on an article, or a curator on its collection, in seconds and as
    written: its own heartbeat's `cooldown:`, which a curator's file may not set, else the workspace's
    `schedule.articles`, 4h when left out. Without `cadence`, as a pass by hand counts it, only an agent's own cooldown
    holds."""
    if agent.cooldown is not None:
        return cooldown_seconds(agent.cooldown) or 0, agent.cooldown
    if not cadence:
        return 0, ""
    block = workspace.settings.get("schedule")
    said = block.get("articles") if isinstance(block, dict) else None
    return int(read_schedule(workspace.settings).articles.total_seconds()), str(said if said is not None else "4h")


def _file_stamp(workspace: Cerebro, agent: Agent) -> str:
    """One hash of the agent's file and of each of its subagents' files, as the workspace read them: what its runs
    read, though a file changes on disk while one is under way."""
    hashed = hashlib.sha256()
    for one in [agent, *(a for a in workspace.agents if a.id in agent.subagent_ids)]:
        hashed.update(one.id.encode() + b"\0" + one.data)
    return hashed.hexdigest()[:16]


def _read_on(workspace: Cerebro, agent: Agent, articles: list[str]) -> None:
    """Move the file of the mark of each of `articles`, those a compile read and found nothing to land on, to the
    agent's files as the workspace read them: what it read is no cause to run there again. Its time stays, so its
    cooldown counts from its last run."""
    beat, file = _beat(workspace, agent), _file_stamp(workspace, agent)
    marks = beat.articles or {}
    moved = {id: marks[id] | {"file": file} for id in articles if id in marks and marks[id].get("file") != file}
    if moved:
        workspace.store.set_state(f"heartbeat:{agent.id}", asdict(replace(beat, articles=marks | moved)))


def _setting_stamp(workspace: Cerebro) -> str:
    """One hash of `workspace.md` and of each prompt ejected under `prompts/`, as they stand now: what a run and its
    grounding read besides the agent's files and evidence."""
    hashed = hashlib.sha256()
    for path in [workspace.root / "workspace.md", *sorted((workspace.root / "prompts").glob("*.md"))]:
        if path.is_file():
            hashed.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return hashed.hexdigest()[:16]


def _at_once(workspace: Cerebro, agent: Agent, article_id: str, mark: dict[str, Any]) -> str:
    """Why `agent` runs on `article_id` now though new evidence would wait, or empty, counted since its last run there,
    `mark`: the article's first build, a change to the agent's file or a subagent's, a change to `workspace.md` or an
    ejected prompt, an instruction on the article that another than the agent decided, or a fact its text cites that
    was retracted, or that stood at that run and no longer stands. Each counts once, against the run that took it in,
    since that run moves the mark: a fact retracted while the run was under way stood at none, and still counts. A
    curator, on its collection, writes nothing there: its mark alone says it ran."""
    if agent.role != "curator" and not written(workspace, agent, article_id):
        return "its first build"
    if mark.get("file") != _file_stamp(workspace, agent):
        return "its agent file changed"
    if mark.get("setting") != _setting_stamp(workspace):
        return "workspace.md or a prompt changed"
    since, moved = _when(mark.get("ran")), redirects(workspace.store)
    if since is not None and any(
            p.kind == "article.instruct" and p.status == "accepted" and moved.get(p.target, p.target) == article_id
            and (p.decided_by or p.by).name != agent.id and _when(p.decided_at or p.at) > since  # type: ignore[operator]
            for p in proposals(workspace.store)):
        return "an instruction on it"
    stood = set(mark.get("stood") or [])
    if any(f.status == "retracted" or f.id in stood and f.status not in LIVE
           for f in _cited(workspace, agent, article_id)):
        return "a fact its text cites no longer stands"
    return ""


COOLING = "cooling down: "  # opens the line that says a writer waits out its cooldown


def _hold(workspace: Cerebro, agent: Agent, article: str, cadence: bool = True) -> Callable[[], str]:
    """What compile asks, on a pass, once it found that only evidence moved on `article`: why that rebuild waits, or
    empty when it runs now. It waits while the agent's cooldown, counted from its last run on the article, has not
    passed, unless a cause `_at_once` names runs it all the same. Without `cadence`, on a pass by hand, only an agent's
    own `cooldown:` holds, as `cooldown` says."""

    def hold() -> str:
        mark = (_beat(workspace, agent).articles or {}).get(article) or {}
        ran = _when(mark.get("ran"))
        if ran is None or _at_once(workspace, agent, article, mark):
            return ""
        seconds, said = cooldown(workspace, agent, cadence)
        until = ran + timedelta(seconds=seconds)
        if not seconds or workspace.clock() >= until:
            return ""
        return f"{COOLING}new evidence waits until {until.astimezone(zone_of(workspace.settings)):%Y-%m-%d %H:%M}, " \
               f"cooldown {said}"
    return hold


WAITS = "waits:"  # + an agent's id: its runs that wait after a failure or a stop at its budget, by article


def _wait_mark(workspace: Cerebro, agent: Agent, article: str) -> dict[str, Any]:
    """What ends a wait: the agent's files as the workspace read them, the workspace's settings and `settings.yaml` as
    they stand, the newest row of its runs on `article`, so a run there by hand or in another process ends it, and for
    a curator the newest proposal of its collection accepted and not carried out, so a new yes ends it."""
    newest = workspace.store.latest("agent-runs", "target", {"agent": agent.id, "target": article})
    settings = workspace.root / "settings.yaml"
    setting = _setting_stamp(workspace) + (hashlib.sha256(settings.read_bytes()).hexdigest()[:16] if settings.is_file()
                                       else "")
    yes = yes_left(workspace.store, agent.target) if agent.role == "curator" else []
    return {"file": _file_stamp(workspace, agent), "setting": setting, "seq": newest[-1].seq if newest else 0,
            "accepted": yes[-1] if yes else ""}


def waits_after(workspace: Cerebro, agent: Agent, article: str) -> str:
    """Why `agent`'s run on `article`, its collection for a curator, waits, or empty. A curator whose run failed, and a
    writer whose run there stopped at its budget with nothing handed in, wait as a writer's failed run does: 30
    seconds, then twice as long after each more, up to an hour. A curator whose run stopped at its budget with
    nothing decided waits for its file to change, where its budget is. Every wait ends when the agent's files,
    `workspace.md`, `settings.yaml` or a prompt change, or once it runs there elsewhere, as by hand."""
    kept = (workspace.store.state(WAITS + agent.id) or {}).get(article)
    if not kept or {key: kept.get(key, "") for key in ("file", "setting", "seq", "accepted")} != _wait_mark(
            workspace, agent, article):
        return ""
    if kept.get("stopped"):
        return (f"its run stopped at its budget with nothing decided, so it waits until agents/{agent.id}.md changes: "
                f"raise {kept['stopped']} there")
    times = int(kept.get("times", 1))
    until = _when(kept["at"]) + timedelta(seconds=min(FAILED_WAIT * 2 ** (times - 1), FAILED_WAIT_MOST))  # type: ignore[operator]
    if workspace.clock() >= until:
        return ""
    what = f"stopped at its budget with nothing handed in ({kept['spent']})" if kept.get("spent") else "failed"
    return (f"its run {what} {times} {'time' if times == 1 else 'times'}, so it waits until {stamp(until)} before it "
            "runs again, or until its file, workspace.md or settings.yaml changes")


def _waited(workspace: Cerebro, agent: Agent, article: str, *, failed: bool = False, spent: str = "",
            stopped: str = "") -> None:
    """Keep the wait of `agent` on `article` after a run there that `failed`, or stopped at the budget key `spent` with
    nothing handed in, or at `stopped` with nothing decided, counting one more when the files are the ones the last
    wait was kept on; or end it after any other run."""
    if not (failed or spent or stopped):
        if (workspace.store.state(WAITS + agent.id) or {}).get(article) is not None:
            update_state(workspace.store, WAITS + agent.id,
                         lambda kept: {k: v for k, v in (kept or {}).items() if k != article} or None)
        return
    mark, now = _wait_mark(workspace, agent, article), stamp(workspace.clock())

    def change(kept: Any) -> dict[str, Any]:
        last = (kept or {}).get(article) or {}
        same = last.get("file") == mark["file"] and last.get("setting") == mark["setting"]
        wait = {**mark, "times": int(last.get("times", 0)) + 1 if same else 1, "at": now,
                **({"spent": spent} if spent else {}), **({"stopped": stopped} if stopped else {})}
        return {**(kept or {}), article: wait}
    update_state(workspace.store, WAITS + agent.id, change)


def waiting_runs(workspace: Cerebro) -> list[str]:
    """One line for each agent's run that waits after a failure or a stop at its budget, and why, as `waits_after` says."""
    out = []
    for agent in workspace.agents:
        for article in workspace.store.state(WAITS + agent.id) or {}:
            if why := waits_after(workspace, agent, article):
                out.append(f"{_key(agent, article)}: {why}")
    return out


def failing(workspace: Cerebro, id: str) -> bool:
    """Whether the last run of the curator `id` failed, so its wait stands, whatever its time."""
    agent = workspace.agent(id)
    kept = (workspace.store.state(WAITS + id) or {}).get(agent.target) if agent is not None else None
    return bool(kept) and not kept.get("stopped") and not kept.get("spent")


# -- leases: one process runs an agent at a time -------------------------------------------------------------------


LEASE = 1800  # seconds an agent's lease holds, after which a pass that died lets go of it
RENEW = 300.0  # seconds between two renewals of the leases a run holds, while it runs
WAKE = 0.25  # seconds a pass waits on a run before it looks again, so a Ctrl-C another thread took still stops it
_TAKEN: dict[tuple[str, str], None] = {}  # (lease key, token) of each lease taken in this process and not given up
_LEFT: dict[tuple[str, str], None] = {}  # likewise, each given up whose release did not land: `let_go` gives it back
# the stores of workspaces this process is stopping: no lease is taken
_STOPPING: weakref.WeakSet[Any] = weakref.WeakSet()
_SAID: set[tuple[str, int]] = set()  # (pass token, process id) of each takeover said once


def _lease(workspace: Cerebro, agent: Agent, token: str, result: PassResult | None = None) -> str:
    """Take the agent's lease for this pass, under `lease:<agent id>` in state, and give "", or, when a pass in
    another process holds it, when that lease lapses. A lease lapses `LEASE` seconds after it was taken, so a pass
    that died does not hold its agents for good, and one whose process is gone is taken over at once, said on `result`
    once a pass."""
    key, now = f"lease:{agent.id}", workspace.clock()
    with workspace.store.exclusive():
        if stopping(workspace.store):
            raise Stopped(f"serve is stopping, so {agent.id} does not start: it runs on a later pass")
        if workspace.store in _STOPPING:
            return stamp(now)
        held = workspace.store.state(key)
        gone = bool(held) and held["by"] != token and _gone(workspace, held)
        # one this process took and gave up, whose release failed, as when the store was busy, holds no run
        left = bool(held) and (key, held["by"]) not in _TAKEN and held.get("holder") == _HOLDERS.get(
            str(workspace.root), ("", None))[0] != ""
        if held and held["by"] != token and datetime.fromisoformat(held["until"]) > now and not gone and not left:
            return held["until"]
        workspace.store.set_state(key, _held_by(workspace, token, now + timedelta(seconds=LEASE)))
        _TAKEN[(key, token)] = None
    if gone and result is not None and (token, held.get("pid")) not in _SAID:  # said once a pass
        _SAID.add((token, held.get("pid")))
        result.tell(f"note      took over the leases of pid {held['pid']}, which ended without letting them go")
    return ""


def _held_by(workspace: Cerebro, token: str, until: datetime) -> dict[str, Any]:
    return {"by": token, "until": stamp(until), "pid": os.getpid(), "holder": _holder(workspace)}


_HOLDERS: dict[str, tuple[str, Any]] = {}  # this process's holder file of each workspace: its id, and the file it locks
_HOLDERS_LOCK = threading.Lock()


def _holder(workspace: Cerebro) -> str:
    """The id this process's leases on `workspace` name: a file under `.cerebro/holders/` it holds locked for as long as
    it runs. The kernel lets the lock go when the process ends, however it ends, so the next start can tell a holder
    that ended from one that runs, in any process or container on this machine. Empty where a file cannot be locked, and
    a lease of no holder waits until it lapses. The file is touched each time it is named, so one that is free and was
    not touched for `LEASE` seconds names no lease that holds, and the next process to make its own file sweeps it."""
    if getattr(workspace, "root", None) is None:
        return ""
    root = str(workspace.root)
    with _HOLDERS_LOCK:
        if root not in _HOLDERS:
            try:
                import fcntl

                folder = workspace.root / ".cerebro" / "holders"
                make_folder(folder)
                id = uuid.uuid4().hex
                make_file(folder / f"{id}.lock")
                held = open(folder / f"{id}.lock", "w")  # noqa: SIM115 - held open, and locked, while the process runs
                fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
                made = os.fstat(held.fileno()).st_mtime
                for file in folder.glob("*.lock"):
                    with contextlib.suppress(OSError):  # another process that starts may sweep it first
                        if file.stat().st_mtime < made - LEASE and _free(file):
                            file.unlink()
                _HOLDERS[root] = (id, held)
            except (ImportError, OSError):
                _HOLDERS[root] = ("", None)
        id, held = _HOLDERS[root]
        if held is not None:
            with contextlib.suppress(OSError):  # a file that cannot be touched may be swept once its process ends:
                os.utime(held.fileno())  # its leases then wait until they lapse
        return id


def _gone(workspace: Cerebro, held: dict[str, Any]) -> bool:
    """Whether the process that holds a lease ended without giving it back, as after a second Ctrl-C, a kill or a
    power cut: its holder file is there and its lock is free. A lease of a process that runs, of another machine
    whose file this one cannot lock, or of no holder, waits until it lapses. Only a sweep removes the file, so every
    lease of a process that ended is taken over this way."""
    holder = held.get("holder")
    if not isinstance(holder, str) or len(holder) != 32 or not holder.isalnum() or \
            holder == _HOLDERS.get(str(workspace.root), ("", None))[0]:  # this process's: a reader makes none
        return False
    return _free(workspace.root / ".cerebro" / "holders" / f"{holder}.lock")


def _free(file: os.PathLike[str]) -> bool:
    """Whether the holder file `file` is there and no process holds its lock."""
    try:
        import fcntl

        fd = os.open(file, os.O_RDWR)
    except (ImportError, OSError):
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False  # its process holds it: alive
    finally:
        os.close(fd)
    return True


def _release(workspace: Cerebro, agents: list[Agent], token: str) -> None:
    for agent in agents:  # each given up first, so those a failed release leaves are taken back
        _TAKEN.pop((f"lease:{agent.id}", token), None)
        _LEFT[(f"lease:{agent.id}", token)] = None
    for agent in agents:
        with workspace.store.exclusive():
            if (workspace.store.state(f"lease:{agent.id}") or {}).get("by") == token:
                workspace.store.set_state(f"lease:{agent.id}", None)
        _LEFT.pop((f"lease:{agent.id}", token), None)


def let_go(workspace: Cerebro) -> int:
    """Give back every lease this process holds on `workspace`, and take no more, for a process that stops while a pass
    is under way. Gives how many it gave back of the passes' own."""
    given = 0
    with workspace.store.exclusive():
        _STOPPING.add(workspace.store)
        for key, token in [*_TAKEN, *_LEFT]:
            if (workspace.store.state(key) or {}).get("by") == token:
                workspace.store.set_state(key, None)
                given += key != f"lease:{SERVING.id}"  # serve's own lease is no lease of a pass
                _TAKEN.pop((key, token), None)
                _LEFT.pop((key, token), None)
    return given


def _renew(workspace: Cerebro, agents: list[Agent], token: str) -> None:
    """Extend each lease `token` still holds by `LEASE` seconds from now, by the workspace's clock."""
    until = workspace.clock() + timedelta(seconds=LEASE)
    for agent in agents:
        with workspace.store.exclusive():
            if (workspace.store.state(f"lease:{agent.id}") or {}).get("by") == token:
                workspace.store.set_state(f"lease:{agent.id}", _held_by(workspace, token, until))


@contextmanager
def _holding(workspace: Cerebro, agents: list[Agent], token: str) -> Iterator[None]:
    """Keep the leases `token` took on `agents` while the block runs, renewed every `RENEW` seconds, and give each
    back when the block ends, however it ends."""
    stop = threading.Event()

    def keep() -> None:
        while not stop.wait(RENEW):
            try:
                _renew(workspace, agents, token)
            except StoreBusy:  # another process is writing: the lease outlasts a missed renewal
                pass
            except Exception:  # noqa: BLE001 - said in one line, and the next renewal goes on
                logging.getLogger(__name__).error("renewing the leases of a run failed: %s", workspace.safe_error())

    keeper = threading.Thread(target=keep, name="cerebro-leases", daemon=True)
    if agents:
        keeper.start()
    try:
        yield
    finally:
        stop.set()
        if agents:
            keeper.join(timeout=5)
        _release(workspace, agents, token)


class LeaseHeld(CerebroError):
    """An agent is running in another process, which holds its lease."""


@contextmanager
def hold(workspace: Cerebro, agent: Agent) -> Iterator[None]:
    """Hold an agent's lease for one run outside a pass, as `agents run` and `compile` do, renewed while it runs and
    given back after. Raises `LeaseHeld` when a pass or a run in another process holds it."""
    token = uuid.uuid4().hex
    if until := _lease(workspace, agent, token):
        raise LeaseHeld(f"{agent.id} is running in another process: wait for it to finish, or for its lease to lapse "
                        f"at {until}")
    with _holding(workspace, [agent], token):
        yield


# -- list ----------------------------------------------------------------------------------------------------------


@dataclass
class _Listed:
    """What one source listed this pass: records, ids removed, and the cursor to keep once they are handed over."""

    connector: Connector
    records: list[Record] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    cursor: str | None = None
    moved: bool = False
    full: str = ""  # when a listing in full began, for a source that lists changes, kept once its records are taken in
    again: bool = False  # listed from a cursor kept back for a record left out, as `AGAIN` says
    back: list[str | None] = field(default_factory=list)  # the cursor a page that left a record out was listed from
    depth: list[str] = field(default_factory=list)  # the ranges it was listed to, kept with its cursor
    relisted: bool = False  # listed from the start, since its depth changed
    due: bool = True  # listed this pass; one not due reads on what it left unread, but not what failed


CHECKED = own_key("checked", "")  # + a source's name: when it was last checked, whether that check finished, when next
FULL = own_key("full", "")  # + a source's name: when it was last listed in full, kept once its records were taken in
FULL_EVERY = timedelta(hours=24)  # how often a source that lists changes is listed in full
AGAIN = own_key("again", "")  # + a source's name: its cursor is kept back to list again a record left out for its id
DEPTH = own_key("depth", "")  # + a source's name: the ranges its cursor was listed to


def checks(workspace: Cerebro) -> dict[str, dict[str, Any]]:
    """Each listing source's last check, as the store keeps it: when, whether it finished, and when it is next due.
    A source never checked has none."""
    return {name: workspace.store.state(CHECKED + name) or {} for name, c in sorted(workspace.connectors.items())
            if not c.lists_nothing}


def _refresh(workspace: Cerebro, name: str) -> timedelta:
    """How often a source is checked under `serve`: its file's `refresh:`, else `schedule.sources`."""
    path = workspace.root / "sources" / f"{name}.yaml"
    try:
        given = read_source(path).refresh if path.is_file() else ""
        return span(given) if given else read_schedule(workspace.settings).sources
    except (CerebroError, ValueError):
        return read_schedule(workspace.settings).sources


def _checked(workspace: Cerebro, name: str, connector: Connector, finished: bool) -> None:
    """Keep when a source was checked and when it is next due: once its `refresh:` has passed, or, for a files source
    that left a file still being written, once that file has settled."""
    from .connectors.files import FilesConnector  # here: a command that loads the runner but runs no pass reads no file

    now = workspace.clock()
    due = now + _refresh(workspace, name)
    inner = getattr(connector, "inner", connector)
    if isinstance(inner, FilesConnector) and inner.unsettled_until is not None:
        due, finished = min(due, inner.unsettled_until), False
    update_state(workspace.store, CHECKED + name, lambda _: {"at": stamp(now), "finished": finished, "next": stamp(due)})


def fulls(workspace: Cerebro) -> dict[str, dict[str, Any]]:
    """Each listing source's cursor, as the store keeps it: whether it holds one, whether it lists only what changed
    since one, and when it was last listed in full, "" for never or for a source that does not list changes."""
    out = {}
    for name, connector in sorted(workspace.connectors.items()):
        if connector.lists_nothing:
            continue
        changes = getattr(connector, "inner", connector).lists_changes
        out[name] = {"cursor": workspace.store.state(f"cursor:{name}") is not None, "changes": changes,
                     "full": (workspace.store.state(FULL + name) or {}).get("at", "") if changes else ""}
    return out


def _full_due(workspace: Cerebro, name: str, cursor: str | None) -> bool:
    """Whether a source that lists changes is listed in full this pass: with no cursor, never listed in full, last
    listed in full a day ago or more, by the app's clock, or at a time that clock has not reached yet."""
    last = (workspace.store.state(FULL + name) or {}).get("at")
    if cursor is None or not last:
        return True
    now = workspace.clock()
    try:
        at = datetime.fromisoformat(last)
    except ValueError:
        return True
    return at > now or now >= at + FULL_EVERY  # a clock that ran ahead and was set back would wait that long


def _list(workspace: Cerebro, result: PassResult, scheduled: bool = False, only: str | None = None) -> list[_Listed]:
    """List each source that is due, as `_list_one` lists one, and keep its check for `status`. A source that fails
    keeps what it listed before the failure.

    `scheduled`, as under `serve`, checks a source only once its `refresh:` has passed since its last check,
    and reads a file only once it has been left alone for `schedule.settle`. One not due whose last check finished
    is given unlisted, with no request, so the pass reads on what it left unread. Otherwise every source is checked now,
    as `serve --once` does, or the one named `only`. A check that stopped on an error, a rate limit among them, is
    tried again after its window, never at the next pass."""
    from .connectors.files import FilesConnector  # here, as in `_checked`

    out = []
    now, settle = workspace.clock(), read_schedule(workspace.settings).settle
    for name, connector in workspace.connectors.items():
        if connector.lists_nothing:  # said once, when the workspace loaded
            continue
        if only is not None and name != only:
            continue
        last = workspace.store.state(CHECKED + name) or {}
        if scheduled and last.get("next") and datetime.fromisoformat(last["next"]) > now:
            if workspace.extraction is not None and last.get("finished"):  # not listed: what it left unread is read on,
                out.append(_Listed(connector, due=False))                  # and one whose check failed waits it out
            continue
        inner = getattr(connector, "inner", connector)
        if isinstance(inner, FilesConnector):
            inner.settle = settle if scheduled else None
        if workspace.extraction is None:
            result.skipped[f"sources/{name}"] = ("no facts layer, so its records wait and its cursor stays where it "
                                                 "is: plug in an extraction handler")
            continue
        listed = _Listed(connector, cursor=workspace.store.state(f"cursor:{name}"),
                         again=bool(workspace.store.state(AGAIN + name)), depth=list(inner.depth.names))
        if listed.cursor is not None and workspace.store.state(DEPTH + name) not in (None, listed.depth):
            listed.cursor, listed.relisted = None, True  # a depth that changed lists the source again from the start
        out.append(listed)
        result.step("check", "start", name)
        finished = _list_one(workspace, name, listed, result)
        if not finished:
            listed.full = ""  # a listing in full that stopped is not one: the next pass lists in full again
        if listed.again or listed.relisted:
            _taken_again(workspace, listed, name, result)
        _checked(workspace, name, connector, finished)
        result.step("check", "end", name, mark="done" if finished else "failed",
                    why=result.failed.get(f"sources/{name}", ""), total=result.listed.get(name, 0))
    return out


def _list_one(workspace: Cerebro, name: str, listed: _Listed, result: PassResult) -> bool:
    """List one source from `listed.cursor`, every page. False, with the reason on the pass, if it failed. A source
    that lists changes is listed for changes alone, and in full when `_full_due` says so. A cursor that does not read
    is dropped, with a notice: a source that lists changes is listed in full at once, any other from the start on the
    next pass."""
    connector = listed.connector
    inner = getattr(connector, "inner", connector)
    changes = inner.lists_changes
    full = changes and _full_due(workspace, name, listed.cursor)
    relisted = False  # listed again in full, in this pass, after its cursor was dropped
    while True:
        if listed.cursor is None:
            result.from_start.add(name)
        try:
            if relisted:
                listed.cursor = inner.cursor_for(None, full=True)
            else:
                result.listed[name] = 0
                listed.full = stamp(workspace.clock()) if full else ""
                if changes:
                    listed.cursor = inner.cursor_for(listed.cursor, full=full)
            _articles(workspace, connector, listed, name, result)
            return True
        except Exception as error:  # noqa: BLE001 - a pass reports each failure and goes on
            if relisted or not isinstance(error, CursorError):
                result.failed[f"sources/{name}"] = f"{type(error).__name__}: {error}"
                if not listed.records:
                    result.listed.pop(name, None)  # it listed nothing, and failed: say so once, as a failure
                return False
            update_state(workspace.store, f"cursor:{name}", lambda _: None)
            if not changes:
                listed.cursor, listed.moved = None, False
                result.notices.append(f"sources/{name}: its cursor did not read ({error}), so it was cleared: the "
                                      "next pass lists the source from the start")
                return False
            result.notices.append(f"sources/{name}: its cursor did not read ({error}), so it was dropped and the "
                                  "source was listed in full")
            listed.records, listed.removed, listed.cursor, listed.moved, listed.back = [], [], None, False, []
            listed.full, result.listed[name] = stamp(workspace.clock()), 0
            relisted = True


def _articles(workspace: Cerebro, connector: Connector, listed: _Listed, name: str, result: PassResult) -> None:
    """List one source every page from `listed.cursor`, adding what it gives to `listed`. Off a drawn screen, whose
    row for the source shows it under way, a listing that runs long says how far it is each minute."""
    more, told = True, workspace.clock()
    while more:
        since = listed.cursor
        listing = connector.list(since=since)
        listed.back = listed.back or ([since] if listing.again else [])
        result.listed[name] += len(listing.records)
        said = (f"sources/{name}: {line}" for line in listing.notices)  # a source may give each again on every page
        result.warnings += [line for line in dict.fromkeys(said) if line not in result.warnings]
        listed.records += listing.records
        listed.removed += listing.removed
        listed.cursor, listed.moved = listing.cursor, True
        more = listing.more and listing.cursor is not None
        if more and result.on is None and (now := workspace.clock()) >= told + SAID_EVERY:
            told = now
            result.tell(f"list      sources/{name}: {_n(result.listed[name], 'record')} listed so far")


def _taken_again(workspace: Cerebro, listed: _Listed, name: str, result: PassResult) -> None:
    """Of what a source listed again, from a cursor kept back or from the start once its depth changed, drop each
    record already taken in as it stands, as `_taken_as_it_is` tells. A record the listing gave twice is kept once, as
    it was given last. So none is fetched or extracted twice."""
    last = {r.id: r for r in listed.records}
    fresh = [r for r in last.values() if not _taken_as_it_is(workspace, listed.connector, r)]
    if name in result.listed:
        result.listed[name] -= len(listed.records) - len(fresh)
    listed.records = fresh


def _taken_as_it_is(workspace: Cerebro, connector: Connector, record: Record) -> bool:
    """Whether a listed record was last taken in as it stands: at the revision it gives, or, when it gives none,
    with the body it holds now, fetched whole and masked, as `revision_of` tells it. One the source cannot give now
    is not, so a pass fetches it again."""
    saved = saved_revision(workspace.store, connector.name, record.id)
    if not saved or record.revision:
        return bool(saved) and saved == record.revision
    try:
        return revision_of(connector.get(record.id)) == saved
    except Exception:  # noqa: BLE001 - extracting it fetches it again, and reports a failure there
        return False


def _keep_cursor(workspace: Cerebro, listed: _Listed, name: str) -> None:
    """Keep where a source's next listing starts: where the first page that left a record out for its id was listed
    from, so that record is listed again, or else where this listing ended."""
    if not listed.moved:
        return
    workspace.store.set_state(f"cursor:{name}", listed.back[0] if listed.back else listed.cursor)
    if workspace.store.state(DEPTH + name) != listed.depth:
        workspace.store.set_state(DEPTH + name, listed.depth)
    if bool(listed.back) != listed.again:
        workspace.store.set_state(AGAIN + name, True if listed.back else None)


def _take_ours(workspace: Cerebro, result: PassResult) -> None:
    """Tell the workspace's own side as its files give it now, to Cerebro and to every connector, so a domain or
    an address made its own, or no longer its own, holds from this pass on, under `serve` too, with no restart. A
    file that does not read keeps the side read before, with a notice, and the pass goes on."""
    try:
        ours = read_ours(workspace.root)
    except CerebroError as error:
        result.notices.append(f"{error}: who is on the workspace's own side stays as it was read before")
        return
    if ours != workspace.ours:
        workspace.ours = ours
        for connector in workspace.connectors.values():
            getattr(connector, "inner", connector).take_ours(ours)


def _own_names_follow(workspace: Cerebro, result: PassResult, only: str | None = None) -> None:
    """When the workspace's own side changed since a source's names were read, list that source in full and read
    them again, before any source is listed for the pass and before any curator runs, so a person named on a record
    listed before the change is weighed by it. Nothing else of the listing is kept. A source never listed has no
    names to read again. One that fails keeps the names it gave, and the next pass tries it alone again."""
    if workspace.extraction is None:
        return
    now = weighed(workspace.ours)
    for name, connector in workspace.connectors.items():
        if connector.lists_nothing or only is not None and name != only:
            continue
        was = workspace.store.state(f"{OWN_WEIGHED}:{name}")
        if was != now and (was is None or _reweigh(workspace, name, connector, result)):
            workspace.store.set_state(f"{OWN_WEIGHED}:{name}", now)


def _reweigh(workspace: Cerebro, name: str, connector: Connector, result: PassResult) -> bool:
    """List one source in full and read again who its records name as the workspace's own. False, with a notice,
    if it failed."""
    inner = getattr(connector, "inner", connector)
    records: list[Record] = []
    try:
        cursor, more = inner.cursor_for(None, full=True) if inner.lists_changes else None, True
        while more:
            listing = connector.list(since=cursor)
            records += listing.records
            cursor, more = listing.cursor, listing.more and listing.cursor is not None
    except Exception as error:  # noqa: BLE001 - a pass reports each failure and goes on
        result.notices.append(f"sources/{name}: the workspace's own side changed, and listing it in full to read who "
                              f"it names as its own failed ({type(error).__name__}: {error}): the next pass tries again")
        return False
    reweigh_own(workspace.store, name, records, workspace.ours)
    return True


# -- curate --------------------------------------------------------------------------------------------------------


def first_list(workspace: Cerebro, agent: str) -> list[str]:
    """The ids of the admits of a curator's first list that are awaiting review: what the curator `agent`, by its id,
    filed in proposal mode for a person into its own collection, as `curate.proposing` has it. Empty for a curator
    past its first run."""
    if not proposing(workspace.store, agent):
        return []
    own = workspace.agent(agent).target + "/"
    return [p.id for p in proposals(workspace.store, "waiting")
            if p.kind == "article.admit" and p.by.name == agent and p.target.startswith(own)]


def first_list_line(agent: str, waiting: int) -> str:
    """The line that says a curator's first list is awaiting review, and how to decide it."""
    rows = f"{waiting} admit proposal{'' if waiting == 1 else 's'}"
    return (f"the first list of {agent}: {rows} awaiting review, and only its articles wait: decide with cerebro "
            f"review --accept-from agents/{agent}.md, or run cerebro serve --once at a terminal")


def curators_due(workspace: Cerebro, result: PassResult, served: bool = False) -> list[tuple[Agent, str | None]]:
    """The curators a pass runs now, in order, each with the schedule word it runs for, or None for a change; why
    each other one waits goes on `result.skipped`. `served`, a pass under `serve`, holds one that new evidence alone
    wakes to its cooldown, as a writer is held. It takes each due one's lease, so `compile --dry-run` calls it on a
    store apart."""
    curators = curator_order([agent for agent in workspace.agents if agent.role == "curator"])
    listed = {agent.id: ids for agent in curators if (ids := first_list(workspace, agent.id))}
    for id, ids in listed.items():  # its list is decided first: running it again would cost a call and add nothing
        result.skipped[id] = "its " + first_list_line(id, len(ids)).removeprefix("the ")
    session = workspace.store.state(FIRST_RUN_KEY)
    cut = set(session.get("cut") or []) if isinstance(session, dict) and session.get("status") == "done" else set()
    for agent in curators:  # the first run's cap cut it: it runs when a person asks for it, never on its own
        if agent.id in cut and agent.id not in listed:
            listed[agent.id] = []
            result.skipped[agent.id] = (f"the first run's budget cut it before it ran: cerebro agents run {agent.id} "
                                        "asks it now")
    result.notices += close_moot(workspace.store, {agent.target for agent in curators})
    woken = {agent.id for agent in curators if _beat(workspace, agent).again or new_yes(workspace.store, agent)}
    now, zone = workspace.clock(), zone_of(workspace.settings)
    for agent in curators:  # a scheduled run does not wait, as a writer's does not
        word, _, held = _wake(agent, _beat(workspace, agent), bool(_older(workspace, agent)), now, zone)
        if agent.id in listed or word is not None or held:
            continue
        # new evidence alone waits out its cooldown, as a writer's does, and a caller's yes runs it at once
        if why := waits_after(workspace, agent, agent.target) or (
                "" if agent.id in woken else _hold(workspace, agent, agent.target, served)()):
            listed[agent.id] = []
            result.skipped[agent.id] = why
    return _due(workspace, [agent for agent in curators if agent.id not in listed], result, woken)


def _curate(workspace: Cerebro, result: PassResult, served: bool) -> None:
    _going(workspace)
    due = curators_due(workspace, result, served)
    if due:
        result.tell(f"stage     curate: {len(due)} curator{'' if len(due) == 1 else 's'} due, one at a time")
        result.step("agents", "open", total=len(due))
    with _holding(workspace, [agent for agent, _ in due], result.token):
        _curate_due(workspace, due, result)
    warned = [first_list_line(agent.id, len(ids)) for agent, _ in due if (ids := first_list(workspace, agent.id))]
    if warned:  # the line names review --accept-from, which takes what was shown by now
        from .first_run import stamp_shown  # imported here: the first run builds on this module

        stamp_shown(workspace)
    result.warnings += warned


def run_curators(workspace: Cerebro, agents: list[Agent], result: PassResult) -> None:
    """Run each curator of `agents` in turn, outside a pass's own choice of what is due, holding their leases, as the
    first run runs them, whether or not its evidence moved. Each turn
    is kept as a pass keeps it, its run on `result` and its heartbeat in the store, so a later pass does not run it
    again before it is due. A run that did not fail is its schedule's run of the period it began in, so a pass the
    same day does not run it again for its schedule."""
    with _holding(workspace, agents, result.token):
        _curate_due(workspace, [(agent, None) for agent in agents], result, changed_only=False, spends=True)


def _curate_due(workspace: Cerebro, due: list[tuple[Agent, str | None]], result: PassResult,
                changed_only: bool | None = None, spends: bool = False) -> None:
    """Run each due curator in turn, so each weighs what the ones before it admitted. `changed_only`, when given,
    says whether a curator whose evidence has not moved is skipped, in place of its schedule word saying so. With
    `spends`, a run that did not fail spends the period of its schedule as a scheduled run does."""
    for agent, word in due:
        curated, error, began = None, None, workspace.clock()
        result.step("agents", "start", agent.id)
        try:
            yes = _beat(workspace, agent).again or new_yes(workspace.store, agent)
            woken = word is None and yes
            # a yes to carry out runs it, though its evidence has not moved
            curated = workspace.curate(agent, changed_only=word is None and not woken if changed_only is None
                                       else changed_only,
                                       wake=word or "change",
                                       accepted=yes_left(workspace.store, agent.target) if yes else ())
        except Stopped:
            result.step("agents", "end", agent.id, mark="skipped", text="serve stopped before it ended")
            raise  # its heartbeat stands, so it is due again, and nothing after it runs
        except Exception as failed:  # noqa: BLE001 - a pass reports each failure and goes on
            error = failed
        run = curated.run if curated is not None else None
        broke = run is not None and run.status not in ("done", WROTE_NOTHING, "budget spent")
        # a run the runtime gave back as failed, a server error, a timeout or a dropped connection, fails as a raise does
        why = f"{type(error).__name__}: {error}" if error is not None else (run.note or "its run failed") if (
            broke and run is not None) else ""
        capped = run is not None and run.status == "budget spent" and budget_key(run) == "budget.compilation_daily_usd" \
            and not any(getattr(curated, kind) for kind in DECIDED)  # the day's cap stopped it with nothing decided
        if (error is not None or capped) and _paused(workspace, "compilation", result, error):
            why = "waits for the daily cap"
            result.waiting_runs.append(agent.id)
            result.runs += [run] if run is not None else []
            # no failure: a first run reads it here as a curator that did not finish
            result.held[agent.id] = str(error) if error is not None else run.note  # type: ignore[union-attr]
            result.tell(f"ran       {agent.id}: {why}, for the next pass")
            result.step("agents", "end", agent.id, mark="skipped", text=why)
            continue  # its heartbeat stands, so it is due again on the next pass
        stopped = _settle_curated(workspace, agent, curated, why, result)
        if why or (curated is not None and curated.run is not None):
            _waited(workspace, agent, agent.target, failed=bool(why), stopped=stopped)
        if curated is not None and curated.run is not None:
            _again(workspace, agent, curated)
        if word is None and spends and not why and curated is not None and curated.run is not None:
            word = next((w for w in agent.heartbeat if w in SCHEDULES), None)
        # a run that did not fail moves its mark, from which its cooldown counts; a skip that found nothing moved since
        # the last read its files as they are, and keeps the mark's time
        run = curated.run if curated else None
        _ran(workspace, agent, word, run, bool(why), began, [agent.target] if run is not None and not why else None)
        if run is None and not why:
            _read_on(workspace, agent, [agent.target])


def _again(workspace: Cerebro, agent: Agent, curated: Any) -> None:
    """Keep whether a curator runs again on the next pass: its run stopped at its budget once it carried out a yes,
    and accepted proposals of its collection are left."""
    again = curated.run.status == "budget spent" and bool(curated.carried) and bool(yes_left(workspace.store,
                                                                                              agent.target))
    beat = _beat(workspace, agent)
    if beat.again != again:
        workspace.store.set_state(f"heartbeat:{agent.id}", asdict(replace(beat, again=again)))


DECIDED = ("admitted", "archived", "merged", "split", "edited", "carried", "proposed")  # what a curator's run decides


def _settle_curated(workspace: Cerebro, agent: Agent, curated: Any, why: str, result: PassResult) -> str:
    """Say how a curator's run ended and keep it on `result`: failed for `why`, as it raised and left no `curated` or
    its run ended in an error, skipped, or what it decided and cost. Gives the budget key of a run that stopped at its
    budget with nothing decided, or empty."""
    if why:
        cost = "" if curated is None else f", {_usd(workspace, [curated.run])}"
        result.tell(f"ran       {agent.id}: failed{cost}")  # its failed line says why, once
        result.step("agents", "end", agent.id, mark="failed", why=why)
        result.failed[agent.id] = why
        if curated is not None:  # its run ended in an error
            result.runs.append(curated.run)
            result.warnings += [f"{agent.id}: {note}" for note in curated.notes]
        return ""
    if curated.skipped:
        result.tell(f"ran       {agent.id}: skipped, nothing it reads has moved")
        result.step("agents", "end", agent.id, mark="skipped", text="nothing it reads has moved")
        result.skipped[agent.id] = "nothing it reads has moved since its last run"
        result.due.pop(agent.id, None)
        return ""
    kinds = [kind for kind in DECIDED if getattr(curated, kind)]
    did = ", ".join(f"{kind.replace('carried', 'carried out')} {len(getattr(curated, kind))}" for kind in kinds)
    runs, said, stopped = ([curated.run] if curated.run is not None else []), did or "changed nothing", ""
    if not did and curated.run is not None and curated.run.status == "budget spent":  # a run that ran
        stopped = budget_key(curated.run)
        said = (f"stopped at its budget for {agent.target} collection with nothing decided, after reading "
                f"{curated.read} {'item' if curated.read == 1 else 'items'} of its evidence: raise {stopped} "
                f"in agents/{agent.id}.md")
        result.warnings.append(f"{agent.id}: {said}")
    result.tell(f"ran       {agent.id}: {said}, {_usd(workspace, runs)}")
    row = ", ".join(f"{kind} {len(getattr(curated, kind))}" for kind in kinds if kind != "carried") if did else said
    result.step("agents", "end", agent.id, mark="warning" if stopped else "done", text=row, cost=_usd(workspace, runs))
    if curated.run is not None:
        result.runs.append(curated.run)
        result.warnings += [f"{agent.id}: {note}" for note in curated.notes]
        if not curated.read:
            result.empty.append(agent.id)
    return stopped


# -- what a pass does with a record --------------------------------------------------------------------------------


TAKE, HOLD, NOTHING, REFUSE = "take", "hold", "nothing", "refuse"
READ, LEFT, WAITS, NOT_READ = "read", "left", "waits", "not read"  # how a record of the queue ends its turn


@dataclass(frozen=True)
class Decision:
    """What a pass does with one record, and why, in words a person reads. `act` is TAKE, get it and read it into
    facts; HOLD, keep it unread; NOTHING, read its fields alone, as its source extracts it into `records`; or REFUSE,
    the cap, which `error` is."""

    act: str
    why: str = ""
    error: BudgetSpent | None = field(default=None, compare=False)


def decide(workspace: Cerebro, record: Record, reach: Reach | None = None) -> Decision:
    """What a pass does with one record, changing nothing. With `reach`, a record listed or kept unread: held unread
    while nothing `reach` reads reaches it, its fields alone when its source extracts it into records, and got and read
    otherwise. With no `reach`, a record the pass got whole: its fields alone, refused at the extraction cap, or read
    into facts."""
    if reach is not None:
        if not reach.reads(record):
            return Decision(HOLD)
        return Decision(NOTHING, "its source extracts it into records") if record.extract == "records" else \
            Decision(TAKE)
    if record.extract == "records":
        return Decision(NOTHING, "its source extracts it into records")
    try:
        workspace.ledger.check("extraction", workspace.clock(), workspace.models["extraction"])
    except BudgetSpent as error:
        return Decision(REFUSE, f"{type(error).__name__}: {error}", error)
    return Decision(TAKE)


# -- extract and link ----------------------------------------------------------------------------------------------


class _AheadStopped(CerebroError):
    """The calls asked ahead of records' turns stop: the pass stops, or a cap is reached."""


class _Early:
    """The model calls of each record's extraction that read the record alone, asked ahead of its turn, for up to
    `compile.concurrency` records from the one at its turn on, while the records are extracted one at a time, in order:
    what lands, and in what order, is decided at each record's turn. The answers wait in the facts layer's
    call log, which the turn replays. Each record is got whole here, on the pass's own thread, and its turn reads the
    record got here. Each call ahead is checked against the ledger before it starts, and once a cap is met none
    starts; what it billed is a row of the ledger, under its record, the moment it ends, so every spender sees it. A
    pass can so end over a cap by the calls under way when the cap was met, as a cap is a soft limit."""

    def __init__(self, workspace: Cerebro) -> None:
        self.workspace = workspace
        self.handler = getattr(workspace.extraction, "prepare", None) and workspace.extraction
        self.model = workspace.models["extraction"]
        width = max(1, int((workspace.settings.get("compile") or {}).get("concurrency") or 8))
        self.lead = width if self.handler and width > 1 else 0
        self.pool = ThreadPoolExecutor(max_workers=self.lead) if self.lead else None
        self.started: dict[tuple[str, str], tuple[Record, Any]] = {}  # by source and id: the record, its calls ahead
        self.tried: set[tuple[str, str]] = set()
        self.stopped = False  # the pass stops, or a cap is met: no call goes ahead

    def ahead(self, upcoming: Collection[tuple[Record, _Listed]], reach: Reach) -> None:
        """Ask the calls of the `upcoming` records the pass will extract, up to the width, a record whose calls are
        done counting until its turn takes it."""
        if self.pool is None:
            return
        for record, listed in upcoming:
            if self.stopped or len(self.started) >= self.lead:
                return
            key = (listed.connector.name, record.id)
            if key in self.tried:
                continue
            self.tried.add(key)
            if record.extract == "records" or decide(self.workspace, record, reach).act != TAKE:
                continue
            try:
                whole = listed.connector.get(record.id)
            except Exception:  # noqa: BLE001, S112 - its turn gets it again, and says what failed
                continue
            if whole.extract == "records":
                continue
            hooks = _Hooks(self._check, self.workspace.ledger.billed(self.workspace.clock, self.model, record.id))
            self.started[key] = (whole, self.pool.submit(contextvars.copy_context().run, self.handler.prepare, whole,
                                                         hooks))

    def _check(self, _: dict[str, Any]) -> None:
        """Before a call ahead: none starts once the pass stops or a cap is met."""
        workspace = self.workspace
        if self.stopped or stopping(workspace.store):
            raise _AheadStopped("the calls asked ahead stop: each record is asked at its turn")
        try:
            workspace.ledger.check("extraction", workspace.clock(), self.model)
        except BudgetError as error:
            self.stopped = True
            raise _AheadStopped(str(error)) from error

    def take(self, source: str, id: str) -> Record | None:
        """The record got ahead of its turn, once its calls asked ahead are done, or None when none was."""
        found = self.started.get((source, id))
        if found is None:
            return None
        found[1].exception()  # waits for it: what it raised is asked, and said, at the turn
        return found[0]

    def done(self, source: str, id: str) -> None:
        """A record's turn passed: its calls asked ahead free their place, and `close` waits for them."""
        self.started.pop((source, id), None)

    def close(self) -> None:
        """Stop asking ahead, and wait for each record's calls under way, but for those a record's failed call left
        running in Factoid's pool, which end in it. Each keeps what it billed."""
        self.stopped = True
        if self.pool is not None:
            self.pool.shutdown(wait=True)
            self.started.clear()
            self.pool = None


def queue_of(workspace: Cerebro, sources: list[_Listed], reach: Reach) -> tuple[Iterator[tuple[Record, _Listed]],
                                                                                 dict[str, tuple[int, int]],
                                                                                 dict[str, set[str]]]:
    """Every source's records as one stream, newest first, an undated one last: those it listed and those kept unread
    since, but for those its listing says are gone and those older than its depth reaches. With how many records of
    each source `reach` reads, and how many of those are read with their text, and the ids of its rows past its
    depth."""
    now, streams, totals, aged = workspace.clock(), [], {}, {}
    for listed in sources:
        name, fresh = listed.connector.name, {record.id for record in listed.records} | set(listed.removed)
        if not listed.due:  # what failed waits for the source's next check, so a refusal is not asked again sooner
            fresh |= set(workspace.store.state(f"failed:{name}") or [])
        depth = getattr(listed.connector, "inner", listed.connector).depth
        start, aged[name], read = depth.reach(now)[0], set(), []  # whether each record read is read with its text
        since = None if start is None else (Span("depth", start, ONWARD),)  # read as reach reads a record's time
        for record in workspace.store.unread(name):
            if not inside(since, record.at, depth.zone) and not reach.owns(record):  # its own record, whatever its date
                aged[name].add(record.id)
            elif record.id not in fresh and reach.reads(record):
                read.append(record.extract != "records")
        read += [record.extract != "records" for record in listed.records if reach.reads(record)]
        totals[name] = (len(read), sum(read))
        streams += [_rows(workspace, listed, fresh | aged[name]),
                    sorted(((record, listed) for record in listed.records), key=_newest, reverse=True)]
    return heapq.merge(*streams, key=_newest, reverse=True), totals, aged


def _unlisted_own(workspace: Cerebro, sources: list[_Listed], reach: Reach, result: PassResult) -> None:
    """Add to each source's listing, in a first run's build, the record an article of the working set names by its
    own id that the source holds but did not list, as one past its depth: got by that id from each source the article's
    own writers read, whose records carry their own id under that key. A source that holds no record of that id is
    passed over."""
    wanted = sorted({(key, value) for who in working_set(workspace.store) for key, values in who.keys.items()
                     for value in values})
    for listed in sources:
        name, held, keyed = listed.connector.name, set(), set()
        reached = reach.owned.get(name, set())
        if not reached:
            continue
        for record in chain(listed.records, workspace.store.unread(name)):
            held.add(record.id)
            keyed |= {key for key, values in record.keys.items() if record.id in values}
        for key, value in wanted:
            if (key, value.strip().casefold()) not in reached or key not in keyed or value in held or \
                    saved_revision(workspace.store, name, value) or \
                    workspace.store.state(f"{SAVED}{name}/{value}{FIELDS}") is not None:
                continue
            try:
                listed.records.append(listed.connector.get(value))
            except RecordNotFound:
                continue
            except Exception as error:  # noqa: BLE001 - one record's failure is reported, and the rest go on
                result.failed[f"sources/{name}/{value}"] = f"{type(error).__name__}: {error}"


def _rows(workspace: Cerebro, listed: _Listed, skip: set[str]) -> Iterator[tuple[Record, _Listed]]:
    """A source's unread rows but those in `skip`, newest first, read a page at a time as the queue reaches them."""
    for record in workspace.store.unread(listed.connector.name):
        if record.id not in skip:
            yield record, listed


def _newest(pair: tuple[Record, _Listed]) -> str:
    """Where a record stands in the queue: by its own time, the newest first, and an undated one last."""
    return utc_text(pair[0].at)


SAID_EVERY = timedelta(minutes=1)  # how often a read under way says how far it is, as a plain line
DISTILLING = own_key("distilling")  # the record a read has at its turn, and what its model calls last did, for status


def stalled(quiet: float) -> bool:
    """Whether a read quiet for `quiet` seconds since the landing it kept stalled: no call landed for as long as one
    may take, `subscription.CALL_SECONDS`, past the `SAID_EVERY` a kept landing may lag behind the last."""
    return quiet >= subscription.CALL_SECONDS + SAID_EVERY.total_seconds()


def stall_line(provider: str, said: str | None) -> str:
    """What a read whose model calls stopped landing last heard of them: the provider's own words, or that none came."""
    label = PROVIDERS[provider].label if provider in PROVIDERS else provider
    heard = f'{label} replied "{said}"' if said is not None else f"no reply from {label}"
    return f"{heard}: wait, or switch models with cerebro init"


class _Heard:
    """What a read keeps under `DISTILLING` while it runs, and hands its screen: the record at its turn and since
    when, when a model call last landed, kept at most once each `SAID_EVERY`, and the provider and words of the last
    try that failed since, or the extraction model's provider with none. Its process's holder goes with it, so a
    serve that was killed leaves no row. A call the facts layer's pool runs on once the read ends tells it nothing."""

    def __init__(self, workspace: Cerebro, result: PassResult) -> None:
        self.workspace, self.result, self._lock = workspace, result, threading.Lock()
        self.provider, self.landed = workspace.models["extraction"].provider, workspace.clock()
        self.kept: dict[str, Any] = {"landed": stamp(self.landed), "provider": self.provider,
                                     "holder": _holder(workspace)}
        self.ended = False

    def turn(self, source: str, record: str) -> None:
        with self._lock:
            self.kept |= {"source": source, "record": record, "since": stamp(self.workspace.clock())}
            line = self._keep()
        self.result.step("distill", "heard", source, text=line, mark="moved")

    def __call__(self, model: str, said: str | None, landed: bool) -> None:
        with self._lock:
            now = self.workspace.clock()
            if self.ended or landed and "said" not in self.kept and now < self.landed + SAID_EVERY:
                return
            if landed:
                self.landed = now
                self.kept = {k: v for k, v in self.kept.items() if k != "said"} | {"landed": stamp(now),
                                                                                   "provider": self.provider}
            else:
                self.kept |= {"provider": model.partition("/")[0], "said": said}
            source, line = self.kept["source"], self._keep()
        self.result.step("distill", "heard", source, text=line, mark="moved" if landed else "")

    def _keep(self) -> str:
        """Keep what the read last did, and give the line a stall of it says."""
        self.workspace.store.set_state(DISTILLING, self.kept)
        return stall_line(self.kept["provider"], self.kept.get("said"))

    def close(self) -> None:
        with self._lock:
            self.ended = True
            self.workspace.store.set_state(DISTILLING, None)


def _extract_all(workspace: Cerebro, sources: list[_Listed], result: PassResult,
                 compiles: bool) -> list[tuple[Fact, Record]]:
    """Read every source's records as one queue, newest first, each as `decide` says, and keep each source's cursor and what is left unread: a record nothing the pass reads reaches, one that
    waits for the extraction cap, and one whose read failed, which goes on `failed:<source>` too. With `compiles`, as
    in a pass that compiles next, the read gives way to compile once it has run for `schedule.sources`, so articles
    refresh while a long read goes on: the rest waits unread, and the next pass reads on, its source due or not. A
    first run's build reads all its preview reaches before it compiles."""
    reach, landed = reach_of(workspace), []
    if reach.owned:
        _unlisted_own(workspace, sources, reach, result)
    result.step("distill", "open", total=len(sources))
    for listed in sources:
        result.step("distill", "start", listed.connector.name)
    queue, totals, aged = queue_of(workspace, sources, reach)
    names = [listed.connector.name for listed in sources]
    read: dict[str, set[str]] = {name: set() for name in names}
    failed: dict[str, list[str]] = {name: [] for name in names}
    failed_before = {name: set(workspace.store.state(f"failed:{name}") or []) for name in names}
    counts = {name: [0, *totals[name], 0, 0] for name in names}
    result.unread |= dict.fromkeys(names, 0)
    early = _Early(workspace)  # what is asked ahead is let go however the turns end
    upcoming = deque(islice(queue, early.lead + 1))
    ends = workspace.clock() + read_schedule(workspace.settings).sources if compiles and reach.preview is None else None
    gave_way, said, heard = False, workspace.clock(), _Heard(workspace, result)

    def row_ends(name: str, left: int = 0) -> None:  # once each record it reads has had its turn
        waiting, read_ = result.unread[name] + len(failed[name]), counts[name][3]
        records = f"{read_} of {_n(counts[name][1], 'record')}" if left else _n(read_, "record")
        result.step("distill", "end", name, mark="warning" if waiting else "skipped" if left else "done",
                    text=f"{records} • {_n(counts[name][4], 'fact')}",
                    why=f"{_n(waiting, 'record')} wait for another try" if waiting else "")

    for name in (name for name in names if not counts[name][1]):
        row_ends(name)
    try:
        while upcoming:
            if gave_way := ends is not None and workspace.clock() >= ends:
                break
            record, listed = upcoming.popleft()
            upcoming.extend(islice(queue, early.lead + 1 - len(upcoming)))
            name, before = listed.connector.name, (result.read, result.extracted)
            count = counts[name]  # done, total, with text, read and facts of its source, for its row while it runs
            failures = len(result.failed)
            if reads := reach.reads(record):
                if "extraction" not in result.stopped:  # one that waits for the cap takes no turn
                    heard.turn(name, record.id)
                if result.on is not None:
                    result.step("distill", "count", name, total=count[1], done=count[0],
                                text=f"{_n(count[4], 'fact')} • {count[2]:,} with text")
                count[0] += 1
            with hearing(heard):  # the calls it asks ahead hear it too
                ended = _read_one(workspace, record, listed, upcoming, reach, early, result, landed)
            early.done(name, record.id)
            if ended == READ:  # its row goes as its facts are kept, so sources check counts down as the read goes on
                read[name].add(record.id)
                workspace.store.keep_unread(name, [], [record.id])
                if record.id in failed_before[name]:  # read whole: a failure before it no longer stands
                    failed_before[name].discard(record.id)
                    update_state(workspace.store, f"failed:{name}",
                                 lambda now, id=record.id: [other for other in now or [] if other != id])
            if ended == NOT_READ:  # kept and said now, so a pass stopped or ended by a crash before its end loses neither
                failed[name].append(record.id)
                update_state(workspace.store, f"failed:{name}",
                             lambda now, id=record.id: list(dict.fromkeys([*(now or []), id])))
                for key, why in list(result.failed.items())[failures:]:
                    if result.say is not None:
                        result.told.add(key)
                        result.tell(f"failed    {key}: {why}")
            result.unread[name] += ended == WAITS
            count[3], count[4] = count[3] + result.read - before[0], count[4] + result.extracted - before[1]
            if reads and count[0] == count[1]:
                row_ends(name)
            if result.on is None and (now := workspace.clock()) >= said + SAID_EVERY:  # off a drawn screen, whose
                # rows count each source's records already, how far the read is
                said, (done, total, _, kept, facts) = now, map(sum, zip(*counts.values(), strict=True))
                result.tell(f"extract   {_n(kept, 'record')} read, {total - done} wait, {_n(facts, 'fact')} kept")
    finally:
        early.close()
        heard.close()
    left = {name: count[1] - count[0] for name, count in counts.items() if gave_way and count[1] > count[0]}
    if n := sum(left.values()):
        result.notices.append(f"extraction paused for article compilation: {_n(n, 'record')} "
                              f"{'waits' if n == 1 else 'wait'}")
    for name, listed in zip(names, sources, strict=True):
        _keep_extracted(workspace, listed, read[name], aged[name], failed[name])
        if counts[name][0] < counts[name][1]:
            row_ends(name, left.get(name, 0))
        result.unread[name] += left.get(name, 0)  # each waits for the next pass, as one the cap holds does
    return landed


def _read_one(workspace: Cerebro, record: Record, listed: _Listed, upcoming: Collection[tuple[Record, _Listed]],
              reach: Reach, early: _Early, result: PassResult, landed: list[tuple[Fact, Record]]) -> str:
    """Read one record of the queue as `decide` says, adding its facts to `landed`: READ; LEFT when no floor or line
    reaches it, or serve is stopping, so none is fetched or its read is cut off; WAITS when it waits for the extraction
    cap, as every record after it does; or NOT_READ when its read failed."""
    name = listed.connector.name
    decision = decide(workspace, record, reach)
    if decision.act == HOLD or stopping(workspace.store):
        return LEFT
    if _paused(workspace, "extraction", result, model=workspace.models["extraction"]):
        return WAITS
    _keep_ours(workspace, name, record)
    if decision.act == NOTHING:  # its text is read for nothing: its fields, as listed, still go
        done = _extract_fields(workspace, name, record, result, landed)
        result.read += done
    else:
        early.ahead([(record, listed), *upcoming], reach)  # this record first, so the records are got in turn
        done = _extract(workspace, listed.connector, record.id, result, landed, early)
    return READ if done else WAITS if "extraction" in result.stopped else LEFT if stopping(workspace.store) else NOT_READ


def _keep_extracted(workspace: Cerebro, listed: _Listed, read: set[str], aged: set[str], failed: list[str]) -> None:
    """Keep a source's cursor once its records were handed over, the records it listed and left unread, and those
    whose read failed, one whose last read failed and was left unread since included. A row read, gone or `aged` past
    its depth goes, and leaves the retry list, and what another pass added meanwhile stays."""
    name, gone = listed.connector.name, read | aged | set(listed.removed)
    with workspace.store.exclusive():
        _keep_cursor(workspace, listed, name)
        if listed.full:  # only once its records were taken in, as the cursor is
            workspace.store.set_state(FULL + name, {"at": listed.full})
        update_state(workspace.store, f"failed:{name}", lambda now: list(dict.fromkeys(
            [*(id for id in now or [] if id not in gone), *failed])))
        workspace.store.keep_unread(name, [replace(record, body=None) for record in listed.records
                                           if record.id not in read], gone)


def _extract(workspace: Cerebro, connector: Connector, id: str, result: PassResult,
             landed: list[tuple[Fact, Record]], early: _Early | None = None) -> bool:
    """Fetch one record whole and extract it, adding its facts to `landed`. False, with the reason on the pass, if it
    failed, or if it waits for the extraction cap."""
    try:
        record = (early.take(connector.name, id) if early is not None else None) or connector.get(id)
        return _extract_whole(workspace, record, result, landed, fields=True)
    except Stopped:
        return False
    except Exception as error:  # noqa: BLE001 - one record's failure is reported, and the rest go on
        if not _paused(workspace, "extraction", result, error):
            result.failed[f"sources/{connector.name}/{id}"] = f"{type(error).__name__}: {error}"
        return False


def _extract_whole(workspace: Cerebro, record: Record, result: PassResult, landed: list[tuple[Fact, Record]],
                   fields: bool = False) -> bool:
    """Extract one whole record, a source's or one an app kept, held to the extraction cap and its cost kept, and add
    its facts to `landed`, and with `fields`, as for a source's record, its fields too, as `_extract_fields` does.
    The revision it was taken in at, with its own time, is kept under `saved:<source>/<record>` once its facts are
    given, so a save that fails is tried again. Raises what the handler or the cap raises on its text. False when its
    fields failed, which it reports, so the record waits for the next pass with its text."""
    decision = decide(workspace, record)
    if decision.act == NOTHING:
        return _extract_fields(workspace, record.source, record, result, landed) if fields else True
    if decision.error is not None:
        raise decision.error
    model = workspace.models["extraction"]
    extracted = Extracted([])  # a handler that raises spent what its error reports, or nothing
    try:
        with workspace.ledger.held(model, workspace.clock, record.id):
            extracted = workspace.extraction.extract(record)  # type: ignore[union-attr]
    except ExtractionFailed as error:
        extracted = error.spent
        raise
    finally:
        workspace.ledger.record_extracted(workspace.clock(), model, extracted, record.id)
    if (revision := revision_of(record)) != saved_revision(workspace.store, record.source, record.id):
        workspace.store.set_state(f"{SAVED}{record.source}/{record.id}", {"revision": revision, "dated": record.at})
    result.extracted += len(extracted.facts)
    result.read += 1
    landed += [(fact, record) for fact in extracted.facts]
    _keep_ours(workspace, record.source, record)
    return _extract_fields(workspace, record.source, record, result, landed) if fields else True


def _extract_fields(workspace: Cerebro, name: str, record: Record, result: PassResult,
                    landed: list[tuple[Fact, Record]]) -> bool:
    """Hand the fields a source gives a record the pass reads to the facts layer, one fact a field, each value as the
    source gave it, held to the extraction cap and its cost kept, and add their facts to `landed`. False when it
    waits for the cap, or failed, which is reported: the record stays unread for the next pass, and the pass goes
    on."""
    if workspace.extraction is None:
        return True
    if not record.fields:  # nothing to say, and a field fact standing from before no longer holds: no model call
        try:
            workspace.extraction.extract_fields(record)
        except Exception as error:  # noqa: BLE001 - one record's failure is reported, and the rest go on
            result.failed[f"sources/{name}/{record.id}#fields"] = f"{type(error).__name__}: {error}"
            return False
        return True
    model, extracted = workspace.models["extraction"], Extracted([])
    try:
        workspace.ledger.check("extraction", workspace.clock(), model)
        with workspace.ledger.held(model, workspace.clock, record.id):
            extracted = workspace.extraction.extract_fields(record)
    except ExtractionFailed as error:
        extracted = error.spent
        result.failed[f"sources/{name}/{record.id}#fields"] = f"{type(error).__name__}: {error}"
        return False
    except Exception as error:  # noqa: BLE001 - one record's failure is reported, and the rest go on
        if not _paused(workspace, "extraction", result, error):
            result.failed[f"sources/{name}/{record.id}#fields"] = f"{type(error).__name__}: {error}"
        return False
    finally:
        workspace.ledger.record_extracted(workspace.clock(), model, extracted, record.id)
    if workspace.store.state(marker := f"{SAVED}{name}/{record.id}{FIELDS}") is None:  # the source a read by id finds
        workspace.store.set_state(marker, {})
    result.extracted += len(extracted.facts)
    landed += [(fact, record) for fact in extracted.facts]
    return True


KEPT_CURSOR, KEPT_FAILED = own_key("cursor", "kept"), own_key("failed", "kept")  # how far into the store's changes kept records were read


def _extract_kept(workspace: Cerebro, result: PassResult) -> list[tuple[Fact, Record]]:
    """Extract each record an app kept or revised since the last pass, and each that failed before, as a source's
    records are: held to the extraction cap, and tried again next pass when it fails. A revised record is handed over
    whole, so the facts layer marks what its earlier revision gave and this one does not as replaced. A revision a
    retract took back is never extracted, and what it gave while a retract landed, or what a pass that stopped
    before it checked left, is withdrawn."""
    landed: list[tuple[Fact, Record]] = []
    kinds = {kind for app in workspace.apps for kind in app.kinds}
    if not kinds or workspace.extraction is None:
        return landed
    changed, later = workspace.store.changed_since(workspace.store.state(KEPT_CURSOR) or 0)
    waiting, handled = [], set()
    fresh = [id for kind, id in changed if kind == "record"]
    result.tried[KEPT_FAILED] = list(workspace.store.state(KEPT_FAILED) or [])
    taken = retracted_records(workspace.store)
    for id in dict.fromkeys([*result.tried[KEPT_FAILED], *fresh]):
        handled.add(id)
        record = workspace.store.record(id)
        if record is None or record.source not in kinds:
            continue
        if was_retracted(record, taken):
            if not _withdraw_retracted(workspace, record, result):
                waiting.append(id)
            continue
        if record.extract != "records" and "extraction" in result.stopped:  # it checks the ledger
            _waits(result, KEPT_FAILED, id)
            waiting.append(id)
            continue
        try:
            _extract_whole(workspace, record, result, landed)
        except Exception as error:  # noqa: BLE001 - one record's failure is reported, and the rest go on
            if _paused(workspace, "extraction", result, error):
                _waits(result, KEPT_FAILED, id)
            else:
                result.failed[f"{record.source}/{id}"] = f"{type(error).__name__}: {error}"
            waiting.append(id)
    with workspace.store.exclusive():  # waits for a tell's or a decide's write, so a retract filed in it is read here
        late = retracted_records(workspace.store) if landed else {}
        overtaken = {r.id: r for _, r in landed if was_retracted(r, late)}  # a retract landed while it was read
        # only what this pass handled leaves the lists, and the cursor only moves on; one overtaken waits on the list
        # until its facts are taken back below
        update_state(workspace.store, KEPT_CURSOR, lambda now: max(now or 0, later))
        update_state(workspace.store, KEPT_FAILED, lambda now: list(dict.fromkeys(
            [*(id for id in now or [] if id not in handled), *waiting, *overtaken])))
    if taken_back := [id for id, record in overtaken.items() if _withdraw_retracted(workspace, record, result)]:
        update_state(workspace.store, KEPT_FAILED, lambda now: [id for id in now or [] if id not in taken_back])
    result.read -= len(overtaken)
    result.extracted -= sum(r.id in overtaken for _, r in landed)
    return [(f, r) for f, r in landed if r.id not in overtaken]


def _withdraw_retracted(workspace: Cerebro, record: Record, result: PassResult) -> bool:
    """Withdraw every fact a record a retract took back still has standing, as the retract's own sweep does, and say
    so: those a pass read as the retract landed, and those a pass that stopped before it checked left behind. A
    failure is reported and gives False, so the record waits for the next pass, and the pass goes on."""
    try:
        standing = workspace.extraction.facts(source=record.source, record=record.id,  # type: ignore[union-attr]
                                              latest=False)
        for fact in standing:
            workspace.extraction.retract(fact.id)  # type: ignore[union-attr]
    except Exception as error:  # noqa: BLE001 - one record's failure is reported, and the rest go on
        result.failed[f"{record.source}/{record.id}"] = f"{type(error).__name__}: {error}"
        return False
    if standing:
        result.retracted += len(standing)
        result.notices.append(_retracted_notice(record))
    return True


def _leave_no_retract_half_done(workspace: Cerebro, result: PassResult) -> None:
    """Finish each retract whose take-back stopped partway, and name each record or fact it took back."""
    withdrawn, failed = finish_retracts(workspace.store, workspace.extraction,  # type: ignore[arg-type]
                                        stamp(workspace.clock()))
    result.failed.update(failed)
    for id, facts in withdrawn.items():
        result.retracted += len(facts)
        record = workspace.store.record(id)  # a fact's retract names no record
        result.notices.append(_retracted_notice(record) if record is not None else
                              f"{id} is withdrawn now, as its retract asked")


def _retracted_notice(record: Record) -> str:
    return f"{record.source}/{record.id}: record {record.id} was retracted, so the facts read from it are withdrawn"


def _retry_told(workspace: Cerebro, result: PassResult) -> None:
    """Extract each told record whose facts did not come out when it was told, such as one the cap stopped. One
    that fails again waits for the next pass."""
    done, failed = set(), []
    result.tried[RETRY] = list(workspace.store.state(RETRY) or [])
    for id in result.tried[RETRY]:
        record = workspace.store.record(id)
        if record is None:
            done.add(id)
            continue
        if "extraction" in result.stopped:  # its extraction checks the ledger before any call
            _waits(result, RETRY, id)
            continue
        try:
            result.extracted += len(extract_told(workspace.store, workspace.lookup.extraction, record,  # type: ignore[arg-type]
                                                 stamp(workspace.clock()), clock=workspace.clock))
            result.read += 1
            done.add(id)
        except Claimed as held:  # its tell, or another process, extracts it now, and takes it off the list
            if held.until:
                result.skipped[f"tell/{id}"] = ("its tell or another pass extracts it now: this pass leaves it to "
                                                f"that, or to its claim to lapse at {held.until}")
            continue
        except Exception as error:  # noqa: BLE001 - one record's failure is reported, and the rest go on
            if _paused(workspace, "extraction", result, error):
                _waits(result, RETRY, id)
            else:
                result.failed[f"tell/{id}"] = f"{type(error).__name__}: {error}"
                failed.append(id)
    if done:  # only what this pass handled leaves the list: a tell that failed meanwhile stays on it
        update_state(workspace.store, RETRY, lambda now: [id for id in now or [] if id not in done])
    if failed:
        update_state(workspace.store, TRIED, lambda now: list(dict.fromkeys([*(now or []), *failed])))


def _retract(workspace: Cerebro, name: str, id: str, result: PassResult) -> None:
    """Withdraw a record its source removed: each fact no other record states is replaced, and one another record
    states stands. A record whose id holds a stored value is named without it."""
    mask = workspace.mask_every()
    hidden = mask(str(id)) != str(id)
    _keep_ours(workspace, name, id)
    try:
        result.retracted += len(workspace.extraction.withdraw(name, id))  # type: ignore[union-attr]
    except Exception as error:  # noqa: BLE001 - one record's failure is reported, and the rest go on
        if hidden:
            result.failed[f"sources/{name}: a removed record whose id holds a value the secrets store keeps"] = \
                f"{type(error).__name__}: {mask(str(error))}"
        else:
            result.failed[f"sources/{name}/{id}"] = f"{type(error).__name__}: {error}"


def _keep_ours(workspace: Cerebro, name: str, record: Record | str) -> None:
    """Keep who on a record just extracted is on the workspace's own side, as its source says, under `ours:<source>`,
    for the label its facts carry, or forget it of a record removed. A removed id that is not text, such as a number,
    is taken by its text, as the store keeps it."""
    if not isinstance(record, Record):
        gone = str(record)
        if gone in (workspace.store.state(f"ours:{name}") or {}):
            update_state(workspace.store, f"ours:{name}", lambda now: {k: v for k, v in (now or {}).items() if k != gone})
        return
    id = str(record.id)
    names = [str(n) for n in record.fields.get("ours") or [] if str(n).strip()]
    if (workspace.store.state(f"ours:{name}") or {}).get(id) != (names or None):
        update_state(workspace.store, f"ours:{name}", lambda now: {**{k: v for k, v in (now or {}).items()
                                                                 if k != id}, **({id: names} if names else {})})


# -- the order collections compile in ------------------------------------------------------------------------------


def _collection(article: str) -> str:
    """The collection an article is in: the folder it is directly in, "" for one in no folder."""
    return article.rpartition("/")[0]


def _link_path(value: Any) -> str:
    """The article a link value names, as `collection/name`, or "" when it is no path of that shape: a `../` and an
    `articles/` before it and a `.md` after it left out, and no space, tab or `@` in it."""
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return ""
    v = str(value).strip().removeprefix("../").removeprefix("articles/").removesuffix(".md")
    if not v or "/" not in v or any(c in v for c in " \t@") or posixpath.normpath(v) != v or v.startswith(("../", "/")):
        return ""
    return v


def _link_paths(article: Article, name: str) -> list[str]:
    """The articles a field of `article` links to, once each and in its order: `id` none, and any other field its
    value, or each item of a list."""
    if name.lower() == "id":
        return []
    held = fields(article)  # the field by its name, else in any case
    prop = held.get(name) or next((c for k, c in held.items() if k.lower() == name.lower()), None)
    value = prop.value if prop is not None else None
    raw = value if isinstance(value, list) else [value]
    return list(dict.fromkeys(p for v in raw if (p := _link_path(v))))


def _anchored(value: Any) -> str:
    """The field a value of an evidence line reaches through: its own for `this.<field>`, or "" for any other
    value, `this` in any case."""
    if not isinstance(value, str):
        return ""
    head, dot, name = value.strip().partition(".")
    return name.strip() if head.lower() == "this" and dot and name.strip() else ""


def _folder(value: str) -> str:
    """A collection an evidence line names by its path, such as `articles/lab/notes/`, without its marks."""
    return value.strip().removeprefix("articles/").strip("/")


def _named(agent: Agent) -> set[str]:
    """The collections `agent`'s evidence names by path: a `query` or `left` from one, and an `articles` line's
    folders and the collection of each article it names, nested ones whole."""
    named: set[str] = set()
    for line in agent.evidence:
        args = line.args
        if line.kind in ("query", "left") and isinstance(args, dict) and isinstance(args.get("from"), str):
            named.add(_folder(args["from"]))
        elif line.kind == "articles":
            for value in args if isinstance(args, list) else [args]:
                if isinstance(value, str) and not _anchored(value) and value.strip().lower() != "this":
                    folder = _folder(value)
                    named |= {folder, folder.rpartition("/")[0]}  # a folder, or an article of its parent's
    return named - {""}


def _link_fields(agent: Agent) -> tuple[set[str], set[str]]:
    """The fields `agent`'s evidence reaches other articles through: an `articles` line's `this.<field>`, such as
    `this.linked`, and a query filtered on one; with the collections such a query reads from, which it reaches too."""
    found, froms = set(), set()
    for line in agent.evidence:
        args = line.args
        if line.kind == "articles":
            found |= {f for v in (args if isinstance(args, list) else [args]) if (f := _anchored(v))}
        elif line.kind in ("query", "left") and isinstance(args, dict):
            reached = {f for key, v in args.items() if key != "from" for f in [_anchored(v)] if f}
            found |= reached
            if reached and isinstance(args.get("from"), str):
                froms.add(_folder(args["from"]))
    return found, froms


def _writes_in(agent: Agent) -> str:
    """The collection the articles `agent` writes are in."""
    return _collection(agent.target) if fixed(agent) else agent.target


@dataclass
class CollectionOrder:
    """The order a pass compiles the collections in, each group a collection alone or the collections of a cycle in
    path order, and whether any evidence declares one."""

    groups: list[list[str]]
    declared: bool = False

    def cycles(self) -> list[list[str]]:
        return [g for g in self.groups if len(g) > 1]

    def line(self) -> str:
        """What a pass and `status` say of the order, or "" when no evidence declares one:
        `compile order: ones <-> twos (compiled once per pass, in path order), alls`."""
        if not self.declared:
            return ""
        return "compile order: " + ", ".join(" <-> ".join(g) + (" (compiled once per pass, in path order)"
                                                                 if len(g) > 1 else "") for g in self.groups)


def collection_order(store: Store, agents: list[Agent], colls: list[str]) -> CollectionOrder:
    """`colls` in the order a pass compiles them: a collection whose writers reach into another compiles after it.
    A writer reaches into a collection through a link of `this`, read from the links of every article of
    its collection to an article that exists or a merge leads to, or a query filtered on one; and by naming it by its
    path, in a `query`, a `left` or an `articles` line, so a digest waits for what it reads. A single-article agent
    orders only by what it names, never by its links. A subagent's evidence counts for the agent that lists it.

    Collections that reach into each other run one after the other in path order, before any collection that reaches
    into one of them, and otherwise it is path order, never a name. Path order is the order of the collections'
    article paths: a collection sorts by its name and a slash, so `a-b` comes before `a`."""
    colls = sorted(set(colls), key=_path_key)
    writers = [a for a in agents if a.role in WRITERS]
    targeted = {_writes_in(a) for a in writers}
    deps: dict[str, set[str]] = {c: set() for c in colls}

    def add(source: str, to: str) -> None:
        if to != source and to in deps and to in targeted:
            deps[source].add(to)

    link_fields: dict[str, set[str]] = {c: set() for c in colls}
    for writer in writers:
        source = _writes_in(writer)
        if source not in deps:
            continue
        for one in [writer, *(a for a in agents if a.id in writer.subagent_ids)]:
            for to in _named(one):
                add(source, to)
            if fixed(writer):
                continue  # one file's agent: no link of it orders anything
            reached, froms = _link_fields(one)
            link_fields[source] |= reached
            for to in froms:
                add(source, to)
    moved = redirects(store)
    for source in colls:
        if not link_fields[source]:
            continue
        reach = len([c for c in colls if c != source and c in targeted])
        for found in store.query(source):
            if len(deps[source]) >= reach:
                break  # no further article can add a collection
            article = store.article(found.identity.id)
            if article is None:
                continue
            for name in sorted(link_fields[source]):
                for path in _link_paths(article, name):
                    if store.article(to := follow(path, moved)) is not None:
                        add(source, _collection(to))
    groups = _in_order(colls, deps)
    return CollectionOrder([[c for c in g if c in targeted] for g in groups if any(c in targeted for c in g)],
                           declared=any(deps.values()))


def compile_groups(store: Store, agents: list[Agent], plan: list[tuple[Agent, str | None, str]],
                   ordered: CollectionOrder | None = None) -> list[list[int]]:
    """The indexes of `plan`, each an agent and the article it compiles, in the groups a pass compiles them in, one
    group after another: the articles of one collection together, and the next collection once the one before is done,
    in the order `collection_order` gives, or `ordered` when the pass worked it out already, so it reads the articles
    once. Collections that read each other come one after the other in path order."""
    colls = sorted({_collection(article) for _, _, article in plan}, key=_path_key)
    by_coll = {c: [n for n, (_, _, article) in enumerate(plan) if _collection(article) == c] for c in colls}
    ordered = ordered or collection_order(store, agents, colls)
    placed = [c for g in ordered.groups for c in g]
    return [by_coll[c] for c in placed] + [by_coll[c] for c in colls if c not in placed]


def _path_key(collection: str) -> str:
    """A collection's place in path order: its articles' paths all start with its name and a slash."""
    return collection + "/"


def _in_order(colls: list[str], deps: dict[str, set[str]]) -> list[list[str]]:
    """`colls`, in path order, grouped so each group comes after every collection it reaches into: a collection
    alone, or the collections of a cycle, which reach into each other."""
    reach_of = {c: _reachable(c, deps) for c in colls}
    group = {c: min((d for d in colls if d == c or (d in reach_of[c] and c in reach_of[d])), key=_path_key)
             for c in colls}  # its cycle, by its first collection in path order
    done: set[str] = set()
    groups: list[list[str]] = []
    while sum(len(g) for g in groups) < len(colls):
        ready = next(c for c in colls if c not in done and all(
            group[d] == group[c] or d in done for member in colls if group[member] == group[c]
            for d in deps[member]))
        members = [c for c in colls if group[c] == group[ready]]
        groups.append(members)
        done |= set(members)
    return groups


def _reachable(start: str, deps: dict[str, set[str]]) -> set[str]:
    seen: set[str] = set()
    stack = list(deps[start])
    while stack:
        c = stack.pop()
        if c not in seen:
            seen.add(c)
            stack += deps[c]
    return seen


# -- compile -------------------------------------------------------------------------------------------------------


def writers_due(workspace: Cerebro, result: PassResult) -> list[tuple[Agent, str | None]]:
    """The writers a pass compiles now, each with the schedule word it runs for, or None for a change; why each other
    one waits goes on `result.skipped`, and the articles each must run on though nothing moved on `result.taken_back`.
    It takes each due one's lease, so `compile --dry-run` calls it on a store apart."""
    writers = [agent for agent in workspace.agents if agent.role != "curator"]
    taken: dict[str, datetime] = {}  # each id a caller took back, at the last time one did
    for p in proposals(workspace.store, ACCEPTED):
        if p.kind in RETRACTS and decided_by_caller(p):
            at = datetime.fromisoformat(p.decided_at or p.at)
            taken[p.target] = max(at, taken.get(p.target, at))
    result.taken_back = {agent.id: cited for agent in writers if taken and agent.role in WRITERS
                         and (cited := _citing_taken_back(workspace, agent, taken))}
    return _due(workspace, writers, result, set(result.taken_back))


def _citing_taken_back(workspace: Cerebro, agent: Agent, taken: dict[str, datetime]) -> list[str]:
    """Each article `agent` wrote and writes now that cites a fact, or a record, that a caller took back since the
    agent last ran there, in the same second too, `taken` giving when: it runs on the next pass, whatever its cooldown,
    unless its heartbeat is `manual`, though nothing it reads moved, so the cut takes the line out. Only a caller's
    retract wakes it, as only a caller's cuts a line."""
    writers, newest, out = (agent.id, *agent.subagent_ids), max(taken.values()), []
    for article, mark in (_beat(workspace, agent).articles or {}).items():
        since = _when(mark.get("ran"))
        found = workspace.store.article(article) if since is None or newest >= since else None
        cited = [taken[id] for part in (found.compilations if found is not None else []) if part.by in writers
                 for c in part.citations for id in (c.id, c.source) if id in taken]
        if cited and (since is None or max(cited) >= since):
            out.append(article)
    return _targeted(workspace, agent, out) if out else out


def _compile(workspace: Cerebro, result: PassResult, served: bool = False,
             articles: Collection[str] | None = None) -> None:
    """Compile each article each due writer writes, or each of `articles` alone, one job per article, side by side.
    `served`, a pass under `serve`, holds each rebuild that new evidence alone asks for to its cooldown; a pass at a
    person's hand runs everything due."""
    _going(workspace)
    due = writers_due(workspace, result)
    with _holding(workspace, [agent for agent, _ in due], result.token):
        _compile_due(workspace, due, result, served, articles, unread_keys(workspace) if due else {})


def _compile_due(workspace: Cerebro, due: list[tuple[Agent, str | None]], result: PassResult,
                 served: bool = False, articles: Collection[str] | None = None,
                 waiting: dict[str, set[tuple[str, str]]] | None = None) -> None:
    """Compile each article of each due writer, or each of `articles` alone, side by side, one collection at a time,
    then keep each writer's turn as its heartbeat. `served` hands each change's compile the cooldown's hold, as
    `_hold` gives it, and `waiting` is what waits unread, as `unread_keys` found it."""
    plan, changes = _plan(workspace, due, result, articles)
    for agent, _, article in plan:
        if fixed(agent) and workspace.store.article(article) is None:
            birth(workspace.store, agent, article, stamp(workspace.clock()))
    began = workspace.clock()  # when this pass's compile turns began, by the workspace's clock
    if plan:
        # due, not to write: whether each is written is known only once its compile has read what it reads
        result.tell(f"stage     compile: {len(plan)} article{'' if len(plan) == 1 else 's'} due, side by side")
        result.step("compile", "open", total=len(plan))
    outcomes: list[tuple[Any, BaseException | None]] = [(None, None)] * len(plan)
    ordered = collection_order(workspace.store, workspace.agents, [_collection(article) for _, _, article in plan])
    if ordered.cycles():  # said once a pass, naming every cycle
        result.warnings.append(ordered.line())
    for group in compile_groups(workspace.store, workspace.agents, plan, ordered):  # one collection at a time, as ordered
        jobs = []
        for agent, word, article in (plan[n] for n in group):
            change = word is None or (agent.id, article) in changes
            jobs.append(partial(_compile_one, workspace, result, agent, word, article, change=change, served=served,
                                waiting=waiting))
        for n, outcome in zip(group, side_by_side(workspace, jobs)):
            outcomes[n] = outcome
    turns: dict[str, _Turn] = {}
    for (agent, word, article), (compiled, error) in zip(plan, outcomes):
        _settle(workspace, turns.setdefault(agent.id, _Turn(agent, word)), article, compiled, error, result)
    for turn in turns.values():
        agent = turn.agent
        _read_on(workspace, agent, turn.read)
        if turn.skipped:
            if turn.waits != UNREAD_YET:  # each article it left for the next pass has a line of its own
                result.skipped[agent.id] = turn.waits or unmoved(workspace, agent,
                                                                 [p for a, _, p in plan if a.id == agent.id])
            del result.due[agent.id]
        if (turn.held or turn.waits or turn.stopped) and turn.run is None and not turn.failed:
            continue  # held, stopped, cooling down or backing off: no run, so its heartbeat stands and it is due again
        # A run of it held, waiting for a cap or failed leaves its period due for those articles alone: the next pass
        # runs what did not finish, and an article that was written is not run again in the period.
        _ran(workspace, agent, None if turn.stopped else turn.word, turn.run, turn.failed, began, turn.wrote,
             turn.left if turn.held or turn.failed else None)


def _key(agent: Agent, article: str) -> str:
    """How a pass names an agent's run on an article: by the agent alone when the article is its own target."""
    return agent.id if article == agent.target else f"{agent.id} on {article}"


def _plan(workspace: Cerebro, due: list[tuple[Agent, str | None]], result: PassResult,
          only: Collection[str] | None = None) -> tuple[list[tuple[Agent, str | None, str]], set[tuple[str, str]]]:
    """The articles a pass compiles, each with its agent and the schedule word it runs for, in path order, of `only`
    alone when given, and of a writer its changed files or a take-back alone woke only those `due_articles` gives; and
    those an agent runs for a change, its changed files or a take-back while its period is owed. Why a due writer runs on none goes on `result.skipped`, and one
    with none of `only` stays due, unsaid."""
    plan: list[tuple[Agent, str | None, str]] = []
    changes: set[tuple[str, str]] = set()
    for agent, word in due:
        try:
            articles = sorted(targets(agent, workspace.lookup))
        except Exception as error:  # noqa: BLE001 - a pass reports each failure and goes on
            result.failed[agent.id] = f"{type(error).__name__}: {error}"
            result.due.pop(agent.id, None)
            _ran(workspace, agent, word, None, True)
            continue
        if only is not None and not (articles := [article for article in articles if article in only]):
            del result.due[agent.id]
            continue
        if not articles:  # an archived article of its own is left alone, and nothing is wrong
            result.skipped[agent.id] = left_alone(agent, workspace.lookup) or \
                f"{agent.target} holds no article yet: its curator admits them"
            del result.due[agent.id]
            continue
        taken = result.taken_back.get(agent.id, [])
        articles = due_articles(workspace, agent, word, articles, taken)
        if (left := _left(workspace, agent, word)) is not None:  # what its period's run did not finish, alone
            owed = [article for article in articles if article in left]
            older, changing = _older(workspace, agent), "change" in agent.heartbeat
            rest = [article for article in articles if article not in left and (changing or article in older
                                                                                 or article in taken)]
            changes |= {(agent.id, article) for article in rest}  # pending narrows the schedule alone: a change still runs
            if not owed:
                _ran(workspace, agent, word, None, False)
                if not rest:
                    result.skipped[agent.id] = "the articles its scheduled run left to do are gone: its period is spent"
                    del result.due[agent.id]
                    continue
                word = None
            articles = [article for article in articles if article in left or article in rest]  # still in path order
        held = {article: why for article in articles if word is None and (why := waits_after(workspace, agent, article))}
        for article, why in held.items():
            result.skipped[_key(agent, article)] = why
        if len(held) == len(articles):
            del result.due[agent.id]
            continue
        plan += [(agent, word, article) for article in articles if article not in held]
    return plan, changes


def _compile_one(workspace: Cerebro, result: PassResult, agent: Agent, word: str | None, article: str, *, change: bool,
                 served: bool, waiting: dict[str, set[tuple[str, str]]] | None) -> Any:
    """Compile one article, counting what grounding does on it, and say how it ended. A run for a `change` is held to
    the cooldown."""
    key = _key(agent, article)
    result.step("compile", "start", article)
    try:
        taken = article in result.taken_back.get(agent.id, [])  # it runs at once, its cooldown or not
        compiled = workspace.compile(agent, this=article, scheduled=not change,
                                 hold=_hold(workspace, agent, article, served) if change and not taken else None,
                                 taken_back=taken, since="" if change else period_start(workspace, agent),
                                 waiting=waiting)
    except Stopped:
        result.step("compile", "end", article, mark="skipped", text="serve stopped before it ended")
        raise
    except Exception as error:
        if _capped(error):
            result.step("compile", "end", article, mark="skipped", text="waits for the daily cap")
            raise
        result.tell(f"ran       {key}: failed")  # no run: its failed line says why, once
        result.step("compile", "end", article, mark="failed", why=f"{agent.id}: {type(error).__name__}: {error}")
        raise
    result.tell(_compiled_line(workspace, key, compiled))
    cut = compiled.article is None and (run := _shown(compiled)) is not None and run.status == "budget spent" \
        and _paused(workspace, "compilation", result)  # cut at the daily cap: it waits, as a run the cap refused does
    result.step("compile", "end", article, **({"mark": "skipped", "text": "waits for the daily cap"} if cut else
                                              _compiled_step(agent, compiled)))
    # what grounding did and what landing dropped, as counts, under the article's row
    safe = could_not_show(compiled.lost) if compiled.lost else ""
    if said := ", ".join(n for n in (counted(compiled.grounding), safe) if n):
        result.step("compile", "note", article, text=said)
    return compiled


@dataclass
class _Turn:
    """What one due writer's compiles in a pass came to, which its heartbeat keeps once they all end."""

    agent: Agent
    word: str | None
    run: Run | None = None  # the first run any of its compiles made
    skipped: bool = True  # every compile of it skipped
    failed: bool = False
    held: bool = False  # a compile of it waiting for a cap, or leaving parts to run next
    stopped: bool = False  # a stop of serve cut it off: due again, with what ran recorded
    waits: str = ""  # why it skipped: its cooldown, or a back-off after failed runs
    wrote: list[str] = field(default_factory=list)  # the articles its runs wrote on, or ran on and wrote nothing
    left: dict[str, str] = field(default_factory=dict)  # the articles its run did not finish, and how each runs next
    read: list[str] = field(default_factory=list)  # the articles it read and had nothing to land on, nor to wait for


def _settle(workspace: Cerebro, turn: _Turn, article: str, compiled: Any, error: BaseException | None,
            result: PassResult) -> None:
    """Keep on `result` and on `turn` how one compile of `turn.agent` on `article` ended: stopped, waiting for a
    daily cap, failed, skipped, or ran."""
    key = _key(turn.agent, article)
    if isinstance(error, Stopped):
        turn.skipped, turn.stopped = False, True
        return
    if error is not None and _paused(workspace, "compilation", result, error):
        result.waiting_runs.append(key)  # no run started, so nothing was paid for: it waits
        turn.skipped, turn.held, turn.left[article] = False, True, "whole"
        return
    if error is not None:
        result.failed[key] = f"{type(error).__name__}: {error}"
        turn.skipped, turn.failed, turn.left[article] = False, True, "failed"
        return
    if compiled.skipped:
        if compiled.waiting == UNREAD_YET:  # its period stays due for it, as for a run a cap held
            result.unread_yet.append(article)
            result.skipped[article] = UNREAD_YET
            turn.held, turn.left[article] = True, "whole"
        if compiled.waiting:
            turn.waits = compiled.waiting
        else:
            turn.read.append(article)
        return
    _settle_ran(workspace, turn, article, compiled, result)
    if article not in turn.wrote and article not in turn.left:
        turn.read.append(article)


def _settle_ran(workspace: Cerebro, turn: _Turn, article: str, compiled: Any, result: PassResult) -> None:
    """Keep how a compile that ran ended: what it wrote, warned and cost, and whether it failed, ran and wrote nothing,
    or waits for a daily cap."""
    agent, key = turn.agent, _key(turn.agent, article)
    turn.skipped = False
    run, shown = compiled.run, _shown(compiled)
    if run is not None:  # a stop at its budget with nothing landed waits, as a failed run does in compile, a part's too
        stopped = next((one for one in [run, *compiled.runs] if one.id and one.status == "budget spent"
                        and (not one.result or compiled.article is None)), None)  # one the day's cap refused has no id
        _waited(workspace, agent, article, spent=budget_key(stopped) if stopped is not None else "")
    result.runs += compiled.runs or ([run] if run is not None else [])
    if compiled.article is not None or shown is not None and shown.status == WROTE_NOTHING:
        turn.wrote.append(article)  # its clock moves; a failed run keeps it
    turn.run = turn.run or run
    result.warnings += [f"{key}: {line}" for line in compiled.dropped]  # each line says what went and why
    # each line kept on its run's line, and counted for its end
    keep_grounding(workspace.store, run, None, compiled.cleaned)
    if compiled.grounding:
        result.grounding[key] = compiled.grounding
    if compiled.lost:
        result.lost[key] = compiled.lost
    result.warnings += [f"{key}: {note}" for note in compiled.notes]
    if compiled.warning:
        result.warnings.append(compiled.warning)
    if compiled.article is not None:
        result.compiled.append(compiled.article.identity.id)
    elif run is not None and run.status == "budget spent" and not run.result and _paused(
            workspace, "compilation", result):  # cut before any text while a daily cap holds: it waits, as refused
        result.waiting_runs.append(key)
        turn.held, turn.left[article] = True, "whole"
    elif shown is not None and shown.status == WROTE_NOTHING:  # its inputs are recorded, so it stays fresh
        result.ran[key] = shown.note or "it handed in nothing"
    elif shown is not None:
        result.failed[key] = failure(shown, agent.id)
        turn.failed, turn.left[article] = True, "failed"


def side_by_side(workspace: Cerebro, jobs: list[Callable[[], Any]]) -> Iterator[tuple[Any, BaseException | None]]:
    """Run each job from a thread pool, as wide as `compile.concurrency`, in the caller's context, and give each
    outcome in order, once it and those before it end. When the caller stops reading, as on Ctrl-C, a job not yet
    started never starts, and each under way is cancelled, as serve's stop cancels it, and ends before the caller
    goes on, so none lands once the caller's leases are given back."""
    if not jobs:
        return
    pool = ThreadPoolExecutor(max_workers=(workspace.settings.get("compile") or {}).get("concurrency", 8))
    futures: list[Future[Any]] = [Future() for _ in jobs]  # ours, so a Ctrl-C inside a submit loses none

    def run(future: Future[Any], job: Callable[[], Any]) -> None:
        if future.set_running_or_notify_cancel():
            try:
                future.set_result(job())
            except BaseException as error:  # noqa: BLE001 - the caller says it, or raises it
                future.set_exception(error)

    try:
        for future, job in zip(futures, jobs, strict=True):
            pool.submit(contextvars.copy_context().run, run, future, job)
        for future in futures:
            while not wait([future], WAKE).done:  # a Ctrl-C another thread took is raised here, not when the run ends
                pass
            try:
                yield future.result(), None
            except (Exception, Stopped) as error:  # noqa: BLE001 - a pass reports each failure and goes on
                if isinstance(error, StoreError) and not isinstance(error, StoreBusy):  # busy: that article alone
                    try:
                        workspace.store.cursor()
                    except StoreError:  # a store that doesn't open ends them all, in its own one line
                        for other in futures:  # with no stop, which would hold every later pass of this process:
                            other.cancel()  # those not started never start, and those under way end first
                        while wait(futures, WAKE).not_done:  # a Ctrl-C another thread took is raised here
                            pass
                        raise
                yield None, error
    finally:
        running = [future for future in futures if not future.cancel() and not future.done()]
        if running:
            stop_calls(workspace.store)
        pool.shutdown(wait=False, cancel_futures=True)
        wait(running)


def refusal(workspace: Cerebro, who: str) -> BudgetSpent | None:
    """Why a run of the agent `who` was refused before it started, asked of the ledger now with that agent's own
    model, or None when the ledger refuses it no more."""
    agent = next(agent for agent in workspace.agents if agent.id == who)  # it ran, or was refused, in this compile
    try:
        workspace.ledger.check("compilation", workspace.clock(), workspace.model_of(agent))
    except BudgetSpent as error:
        return error
    return None


def _usd(workspace: Cerebro, runs: list[Run], checks: float = 0.0) -> str:
    """What the runs cost on their agents' models, as a line says it, and once grounding's `checks` of their text
    cost anything, what the writing and the checks each cost, at places where the two add up to the whole. Dollars
    the writing and the checks all spent on a plan say so."""
    total, plan = 0.0, bool(runs)
    for run in runs:
        agent = workspace.agent(run.agent) if hasattr(workspace, "agent") else None
        spec = workspace.model_of(agent) if agent is not None else None
        if spec is not None:
            total += cost(spec.provider, spec.model, run.usage)
        plan = plan and spec is not None and bool(PROVIDERS[spec.provider].program)
    plan = plan and (not checks or bool(PROVIDERS[workspace.models["decision"].provider].program))
    if not checks:
        return f"${total:.4f}" + (f" ({INCLUDED})" if plan else "")
    digits = spend_digits(total + checks, [total, checks], least=4)
    return (f"${total + checks:.{digits}f} (writing ${total:.{digits}f}, checks ${checks:.{digits}f}"
            + (f", {INCLUDED})" if plan else ")"))


def _shown(compiled: Any) -> Run | None:
    """The run a compile that wrote no article is told by: the first of its runs that failed, as one that ended in an
    error or with nothing after its budget was spent, so a composer's run that added nothing never hides a subagent's
    failure, else the run it ended on. A composed article's run that failed or stopped as a whole, as a subagent's
    failure or cut stops it, is none of the runs the compile made, and is told by that, which names the subagent's
    run."""
    whole = compiled.run
    if whole is not None and whole.status in ("failed", "budget spent") and all(
            run is not whole for run in compiled.runs or []):
        return whole
    failed = (run for run in compiled.runs or [] if run.status == "failed"
              or run.status == "budget spent" and run.result is None)
    return next(failed, compiled.run)


def failure(run: Run, agent: str) -> str:
    """Why a compile failed, as its `failed` line says it: the run, its agent when that is not `agent`, and
    what it ended with; or for a composed article's run that failed as a whole, which has no run id of its own, why
    and the subagent's run that failed it."""
    if not run.id:
        return run.note
    return (f"run {run.id}" + (f" of {run.agent}" if run.agent != agent else "") + f": {run.status}"
            + (f": {run.note}" if run.note else ""))


def _compiled_line(workspace: Cerebro, key: str, compiled: Any) -> str:
    """The line said as one compile ends: what it wrote, or why not, and what its runs cost."""
    runs = compiled.runs or ([compiled.run] if compiled.run is not None else [])
    if compiled.skipped:
        return f"ran       {key}: skipped, {compiled.waiting or 'nothing it reads has moved'}"
    if compiled.article is not None:
        article = compiled.article.identity.id
        return f"ran       {key}: wrote articles/{article}.md, {_usd(workspace, runs, compiled.checks)}"
    run = _shown(compiled)
    if run is not None and run.status == WROTE_NOTHING:  # its status is what the line says already: why, once
        return (f"ran       {key}: wrote nothing: {run.note or 'it handed in nothing'}, "
                f"{_usd(workspace, runs, compiled.checks)}")
    said = "no run" if run is None else run.status  # why it ended so is said once, by the pass's failed line
    return f"ran       {key}: {said}, {_usd(workspace, runs, compiled.checks)}"


def _compiled_step(agent: Agent, compiled: Any) -> dict[str, str]:
    """What a compile's event says as it ends: the article it wrote, or why it wrote none."""
    if compiled.skipped:
        if not compiled.waiting:  # nothing it reads moved: fresh, which the screen gives no line
            return {"mark": "fresh", "text": "nothing it reads has moved"}
        return {"mark": "skipped", "text": compiled.waiting}
    if compiled.article is not None:
        return {"mark": "done", "text": f"articles/{compiled.article.identity.id}.md"}
    run = _shown(compiled)
    if run is not None and run.status == WROTE_NOTHING:  # its inputs are recorded: no failure
        return {"mark": "ran", "text": f"ran and wrote nothing: {run.note or 'it handed in nothing'}"}
    return {"mark": "failed", "why": f"{agent.id}: {'no run' if run is None else failure(run, agent.id)}"}


def _n(n: int, noun: str) -> str:
    return f"{n} {noun}" + ("" if n == 1 else "s")


def written(workspace: Cerebro, agent: Agent, article_id: str) -> bool:
    """Whether a run of `agent`, or of a subagent it lists, landed text on `article_id` that it holds now."""
    return holds_text_of(workspace.store.article(article_id), (agent.id, *agent.subagent_ids))


def unmoved(workspace: Cerebro, agent: Agent, articles: list[str]) -> str:
    """Why a due agent was skipped when nothing it reads has moved, with what rebuilds it now."""
    again = f"cerebro agents run {agent.id} runs it again now"
    if not any(written(workspace, agent, article) for article in articles):
        return f"nothing it reads has moved since its last run, which wrote nothing: {again}"
    return f"nothing it reads has moved since its last run: {again}, whether or not anything moved"


def _copies(workspace: Cerebro, result: PassResult) -> None:
    """Write each copy in `articles/` that did not write before, and take out the copy of each article out of the
    working set."""
    for article in workspace.store.state(UNMIRRORED) or []:  # a copy that did not write before, due or not, with no model
        _copy(workspace, article, result)
    folder = workspace.root / "articles"
    ids = [path.relative_to(folder).with_suffix("").as_posix() for path in sorted(folder.rglob("*.md"))] \
        if folder.is_dir() else []
    held = {a.identity.id: a for c in {_collection(id) for id in ids} for a in workspace.store.query(c)}
    for id in ids:  # the copy of one archived or merged since goes
        if id in held and not in_working_set(held[id].identity):
            mirror(held[id], workspace.root)


def _copy(workspace: Cerebro, article_id: str, result: PassResult) -> None:
    """Write `article_id`'s copy in `articles/`, and remember it until one writes when it does not."""
    article = workspace.store.article(article_id)
    if article is None:
        unmirrored(workspace.store, article_id, False)
        return
    writer = workspace.writer_of(article_id)
    try:
        mirror(article, workspace.root, facts=workspace.lookup.read(Caller("compile", "agent"), [article_id]).facts,
               zone=workspace.zone, retracted=partial(retracted_of, workspace.lookup),
               writer=writer.id if writer is not None else "")
    except OSError as error:
        unmirrored(workspace.store, article_id, True)
        line = (f"{article_id} is stored, and its copy articles/{article_id}.md was not written ({error.strerror or error}): "
                "fix the path, and the next pass writes it")
        if line not in result.warnings:
            result.warnings.append(line)
    else:
        unmirrored(workspace.store, article_id, False)


# -- a run by hand -------------------------------------------------------------------------------------------------


def ready_by_hand(workspace: Cerebro, agent: Agent, articles: list[str]) -> None:
    """Ready a run by hand as a pass readies a due one: birth a fixed agent's article."""
    for article in articles:
        if fixed(agent) and workspace.store.article(article) is None:
            birth(workspace.store, agent, article, stamp(workspace.clock()))


def left_by_hand(workspace: Cerebro, agent: Agent, article: str, compiled: Any, result: PassResult) -> None:
    """What a person's run of `agent` on `article` left unfinished, kept on `result` as a pass keeps it: each run that
    went and did not finish. Of those, one the budget cut before it handed in text waits while a daily cap holds, and
    with none reached fails on its own budget, naming the keys that set it; any other fails. One cut after it handed in
    text landed it. The article's own run that wrote nothing is its caller's line. Each line of what landing made safe
    is kept on its run's line."""
    keep_grounding(workspace.store, compiled.run, None, compiled.cleaned)
    broke = any(run.id and run.status == "failed" for run in compiled.runs)  # the article fails whole
    for run in compiled.runs:
        if not run.id or run.status in ("done", WROTE_NOTHING) or run.status == "budget spent" and run.result:
            continue
        if compiled.article is None and (run.status != "budget spent" or broke):
            continue  # nothing of the article landed: the article's own line says why
        key, note = f"{run.agent} on {article}", f": {run.note}" if run.note else ""
        if run.status == "budget spent" and _paused(workspace, "compilation", result):
            result.waiting_runs.append(key)
        elif run.status == "budget spent":  # no daily cap holds, so it spent its own budget
            result.failed[key] = (f"run {run.id} spent its own budget, not a daily cap, before it handed in text: "
                                  f"budget: {{ tokens_per_run, tool_calls }} in agents/{run.agent}.md sets it{note}")
        else:
            result.failed[key] = f"run {run.id} {run.status}{note}"


def ran_by_hand(workspace: Cerebro, agent: Agent, began: datetime, article: str = "") -> None:
    """Keep a person's run of a writer that left nothing unfinished, so none of the runs it finished counts as waiting
    for a daily cap. Its whole run, with no `article`, is its period's run: its period is spent and nothing is left
    pending. A run on one `article` of its collection takes that article alone off what its owed period runs, so the
    period runs the rest, and is spent once none is left. A run by hand that failed or left work waiting records
    nothing, so what its schedule owes stays owed."""
    beat, zone = _beat(workspace, agent), zone_of(workspace.settings)
    if not article:
        _ran(workspace, agent, next((word for word in agent.heartbeat if word in SCHEDULES), None), None, False, began)
    elif word := _wake(agent, beat, False, workspace.clock(), zone)[0]:  # its period is owed
        owed = _left(workspace, agent, word)
        rest = {id: how for id, how in (dict.fromkeys(targets(agent, workspace.lookup), "whole") if owed is None
                                        else owed).items() if id != article}
        beat.pending = {"period": stamp(_period(word, began.astimezone(zone))[0]), "articles": rest} if rest else None
        beat.scheduled, beat.retried = (beat.scheduled, beat.retried) if rest else (stamp(began), None)
        workspace.store.set_state(f"heartbeat:{agent.id}", asdict(beat))
    _keep_stop(workspace, PassResult(), runs=True, writer={agent.id, *agent.subagent_ids}, article=article)


def waits_by_hand(workspace: Cerebro, error: BaseException, runs: list[str], article: str = "") -> tuple[str, list[str]]:
    """For a run by hand that a daily cap stopped: why `runs`, the agent runs it did not start, wait, and the stop
    lines, kept for `status` as a pass keeps them, its records left as they stand. A run on one `article` keeps the
    other articles' waiting runs as they stand."""
    result = PassResult()
    _paused(workspace, getattr(error, "layer", "") or "compilation", result, error)
    result.waiting_runs = runs
    _keep_stop(workspace, result, runs=True, writer={run.split(" on ")[0] for run in runs}, article=article)
    return waits_for(error, "compilation"), [*map(str, workspace.gateway.stopped.values()), *result.stops]


# -- daily caps: what waits for one is no failure ------------------------------------------------------------------


STOPPED = own_key("stopped")  # what the last passes left waiting for a daily cap, for `status`


def _capped(error: BaseException) -> bool:
    """Whether `error` is a daily cap reached: a model with no price is not."""
    return isinstance(error, BudgetSpent) and not isinstance(error, UnpricedModel)


def _paused(workspace: Cerebro, layer: str, result: PassResult, error: BaseException | None = None,
            model: ModelSpec | None = None) -> bool:
    """Whether a daily cap the day's spend reached holds `layer`'s calls on `model`: with `error`, raised by a call,
    whether it is that cap's refusal; without, whether one stopped the layer earlier in the pass, or the ledger says
    so now. A model with no price is refused first, and is no cap reached. From the first time on, the pass starts no
    more of that layer's work, which waits for the next pass and is no failure. A host's refusal holds only the call it
    refused, which waits, and the layer's calls to other hosts go on."""
    if error is None and layer not in result.stopped:
        try:
            workspace.ledger.check(layer, workspace.clock(), model)
        except BudgetSpent as refused:
            error = refused
    if error is not None:
        if not _capped(error):
            return False
        if isinstance(error, CallRefused):
            return True
        if layer not in result.stopped:
            result.stopped[layer] = str(error)
            _crossed(workspace, layer, result)
    return layer in result.stopped


def _crossed(workspace: Cerebro, layer: str, result: PassResult) -> None:
    """Keep the crossing of the cap that holds `layer`, as the first refusal met it, so a pass that ends after
    midnight still names it."""
    if (crossing := next((c for c in workspace.ledger.today(workspace.clock()).reached() if c["layer"] == layer),
                         None)) is not None:
        result.crossed[layer] = crossing


def _waits(result: PassResult, kept: str, id: str) -> None:
    """Keep a record that waits for a daily cap on the pass, by the state key of the list it waits on."""
    result.waiting.setdefault(kept, []).append(id)  # each record comes once in a pass


def _keep_stop(workspace: Cerebro, result: PassResult, *, runs: bool, writer: set[str] | None = None,
               article: str = "") -> None:
    """Keep, for `status`, what waits for a daily cap, and give the pass its stop lines: for each cap whose refusal held
    work of this pass, at the crossing the first refusal met, the counts of what waits under it: every record on a retry
    list that waits for the cap, and with `runs`, the agent runs this pass did not start. Each cap holds one kind of
    work: records for extraction, agent runs for compilation. What waits is merged by list: a list this pass tried takes
    what waits on it now, and one it did not try keeps what an earlier pass left on it. A stop at a later crossing
    replaces the one kept, and `status` shows a count while its cap stands reached on that day. A record that waits
    is kept by id, and one whose last try truly failed before the cap stopped it is kept as such, so `status` names it
    as failed still. The agent runs that wait are kept by key too: a pass that ran agents takes its own, and a run by
    hand of `writer`, the agents of one writer, takes its own for them, on its one `article` when it names one, and
    keeps every other."""
    zone = workspace.ledger.zone
    layer_of = {"records": "extraction", "agent_runs": "compilation"}
    with workspace.store.exclusive():
        kept = workspace.store.state(STOPPED) or {}
        old_waiting, old_failed = kept.get("waiting") or {}, kept.get("failed") or {}
        unread = (kept.get("unread") or {}) | result.unread  # a source this pass read takes its own count
        waiting = {key: ids for key, ids in old_waiting.items() if key not in result.tried}
        failed = {key: ids for key, ids in old_failed.items() if key not in result.tried}
        for key, before in result.tried.items():
            hidden = set(old_waiting.get(key) or []) - set(old_failed.get(key) or [])
            ids = result.waiting.get(key) or []
            waiting[key] = ids
            failed[key] = [id for id in ids if id in before and id not in hidden]  # failed before the cap held it
        old_runs = [str(key) for key in kept.get("runs") or []]
        runs_waiting = ([key for key in old_runs if key.split(" on ")[0] not in writer
                         or article and key.split(" on ")[-1] != article] + result.waiting_runs
                        if writer is not None else result.waiting_runs if runs else old_runs)
        counts = {"records": sum(len(ids) for ids in waiting.values()) + sum(unread.values()),
                  "agent_runs": len(runs_waiting)}
        looked = {"records": bool(result.tried) or bool(result.unread) or counts["records"] > 0, "agent_runs": runs}
        refused = {"records": any(result.waiting.values()) or any(result.unread.values()),
                   "agent_runs": bool(result.waiting_runs)}
        stops: dict[str, dict[str, Any]] = {}
        entries = {str(entry["cap"]): dict(entry) for entry in kept.get("stops") or []}
        for kind, layer in layer_of.items():
            cap = f"{layer}_daily_usd"
            if refused[kind] and (crossing := result.crossed.get(layer)) is not None:
                stops[cap] = dict(crossing) | ({kind: counts[kind]} if looked[kind] else {})
                if entries.get(cap, {}).get("at") != crossing["at"]:  # a stop at another crossing replaces the one kept
                    entries[cap] = {"cap": cap, "at": crossing["at"]}
            if looked[kind] and cap in entries:
                if counts[kind] or cap in stops:
                    entries[cap][kind] = counts[kind]
                else:
                    entries[cap].pop(kind, None)
        result.stops = [stop_line(stop, zone) for stop in stops.values()]
        keep = {"stops": [entry for entry in entries.values() if any(entry.get(kind) is not None for kind in counts)],
                "waiting": {key: ids for key, ids in waiting.items() if ids},
                "unread": {name: n for name, n in unread.items() if n},
                "failed": {key: ids for key, ids in failed.items() if ids}, "runs": runs_waiting}
        if keep["stops"] or keep["waiting"] or keep["unread"] or keep["runs"]:
            workspace.store.set_state(STOPPED, keep)
        elif kept:
            workspace.store.set_state(STOPPED, None)


def _read_caps(workspace: Cerebro, kept: dict[str, Any], say: Callable[[str], None] | None) -> None:
    """Read the daily caps and the time zone in settings.yaml again at a wake of `serve`, so a cap a person raised or
    lowered, and the day a zone they set counts, hold from this pass on, and say each cap that was reached and is no
    longer. A cap or the `timezone` line taken out is taken once two wakes in a row read it so, so a file caught half
    written lifts no cap and moves no day. A file that does not read, is empty, or that the check every command runs
    refuses keeps the caps and the zone serve holds, said once until it changes. `kept` is the loop's."""
    try:
        if not (workspace.root / "settings.yaml").read_text(encoding="utf-8").strip("\ufeff \t\r\n"):
            raise BudgetError("settings.yaml is empty, as a save may leave it for a moment")
        settings = checked_settings(workspace.root)
        caps, zone = read_caps(settings), zone_of(settings)
    except Exception as error:  # noqa: BLE001 - a file that does not read keeps the caps, and the loop goes on
        line = f"settings: {' '.join(str(error).split())}, so serve keeps the caps it read before"
        if kept.get("error") != line and say is not None:
            say(line)
        kept["error"], kept["gone"] = line, None  # a cap taken out needs two reads in a row: the count restarts
        return
    kept.pop("error", None)
    held: tuple[Caps, tzinfo] = (workspace.ledger.caps, workspace.ledger.zone)
    gone = any(held[0].of(layer) is not None and caps.of(layer) is None for layer in LAYERS) or (
        settings.get("timezone") is None and held[1] != UTC)
    if (caps, zone) == held or gone and kept.get("gone") != (caps, zone):
        kept["gone"] = (caps, zone) if (caps, zone) != held else None
        return
    kept.pop("gone", None)
    workspace.ledger.zone = zone
    now = workspace.clock()
    was = {reached["cap"] for reached in workspace.ledger.today(now).reached()}
    workspace.ledger.caps = caps
    still = {reached["cap"] for reached in workspace.ledger.today(now).reached()}
    for layer in LAYERS:
        if f"{layer}_daily_usd" in was - still and say is not None:
            usd = caps.of(layer)
            say(f"Daily {layer} budget: {'the cap is removed' if usd is None else f'cap is now ${usd:,.2f}'}, so "
                f"{layer} calls resume")


# -- what went -----------------------------------------------------------------------------------------------------


KNOWN = own_key("known")  # the agents and sources the last pass knew, so the state of one that went is let go
AGENT_STATE = ("heartbeat:", "curated:", WAITS)
SOURCE_STATE = ("failed:",)  # its cursor and its records' keys stay: its facts do, and it may come back


def _forget_gone(workspace: Cerebro) -> None:
    """Let go of the state of each agent and each source the last pass knew that is gone now: an agent's heartbeat
    and what its curator read, and a source's unread records and those whose read failed."""
    files = {path.stem for path in (workspace.root / "sources").glob("*.yaml") if not path.name.startswith(".")}
    now = {"agents": sorted({a.id for a in workspace.agents} | refused_ids(workspace.refused)),
           "sources": sorted({*workspace.connectors, *files})}
    with workspace.store.exclusive():
        known = workspace.store.state(KNOWN) or {}
        if known == now:
            return
        for agent in sorted(set(known.get("agents", [])) - set(now["agents"])):  # what its subagents returned goes
            collection, _, name = agent.partition("/")
            articles = [a.identity.id for a in workspace.store.query(collection)] if name == "article" else [agent]
            drop_material(workspace.store, *articles)
        for prefixes, gone in ((AGENT_STATE, set(known.get("agents", [])) - set(now["agents"])),
                               (SOURCE_STATE, set(known.get("sources", [])) - set(now["sources"]))):
            for key in (prefix + name for name in sorted(gone) for prefix in prefixes):
                if workspace.store.state(key) is not None:
                    workspace.store.set_state(key, None)
        for name in sorted(set(known.get("sources", [])) - set(now["sources"])):
            workspace.store.keep_unread(name, [], [record.id for record in workspace.store.unread(name)])
        workspace.store.set_state(KNOWN, now)
