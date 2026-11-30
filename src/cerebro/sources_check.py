"""`cerebro sources check <name>`: list one source as the next pass would, with no model, and say what that pass
does with each record.

A check keeps nothing. It lists from the cursor the last pass kept, or with `whole` from none, by running the pass's
own `runner._list` over the workspace's store seen through `_Unkept`, which reads the store and keeps what the pass
would write in memory alone: the cursor it gets back, a cursor that does not read, the time of the check. The pass
moves a source's cursor only once its records are handed to the facts layer, so a check that moved it would take
records from the next pass. Each record, and each id the last pass left to try again, is put to `runner.decide`, the
function the pass decides it by, called through the module as the pass calls it, in the order the pass puts them;
the check gets only the records the pass gets, and puts each it got to `decide` again, as the pass does before it
reads one. It tests no record itself, and says nothing of a record no article reads. A source the pass refuses is refused
here in the line the workspace gave when it loaded, and a listing or a get that fails is named as a pass names it.
Every line, a refusal's included, comes through the workspace's mask of every value its secrets store holds, and a
record is shown by its id and what it extracts into, never its text.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from . import runner
from .connector import Record
from .errors import CerebroError
from .first_run import in_first_run
from .reach import kept_since, reach_of
from .runner import HOLD, NOTHING, REFUSE, Decision, PassResult, _Listed
from .source import SourceFile
from .store import LogRow
from .window import ALL, inside, utc_text

if TYPE_CHECKING:
    from .agent import Agent
    from .app import Cerebro
    from .store import Store

__all__ = ["CheckRefused", "Checked", "check"]


class CheckRefused(CerebroError):
    """A source a check cannot list, in the line the workspace gave for it."""


FACTS = "for the next pass"
TRIED = "for the next pass, which tries it again"
UNHELD = "for the next pass, which left it unread until now"
UNREAD = "for the next pass, which reads its fields alone, none of its text: "
GOT_NOTHING = "for the next pass, which gets it and takes in its fields alone: "
REFUSED = "for the next pass, which stops at the spending cap before it gets it: it and every record after it wait unread"


@dataclass
class Checked:
    """What one check found and what the next pass will do with each record. `failure` is the listing's failure, in
    the words a pass gives it; `failed` each get's, by the key a pass names it under. `rows` holds, by id, what the
    next pass does with each record the check names; `take` the ids it gets and reads into facts, `got` those of them
    the check got, `nothing` and `refused` those it gets and reads nothing of; `unread` the ids listed whose source
    reads them for nothing; `held` the ids it leaves unread, each with its decision. `first_run` says whether
    `serve --once` runs the workspace's first run instead of a pass. `opened` is the one line
    a check of a source that lists nothing by design gives, once the check opened it."""

    name: str
    since: str
    whole: bool = False
    cursor: bool = False
    listed: list[Record] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    rows: dict[Any, tuple[str, str]] = field(default_factory=dict)
    take: list[Any] = field(default_factory=list)
    got: list[str] = field(default_factory=list)
    nothing: list[str] = field(default_factory=list)
    refused: dict[str, str] = field(default_factory=dict)
    unread: list[Any] = field(default_factory=list)
    held: dict[str, Decision] = field(default_factory=dict)
    first_run: bool = False
    failed: dict[str, str] = field(default_factory=dict)
    left: int = 0
    limit: int = 0
    warnings: list[str] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)
    failure: str = ""
    opened: str = ""
    mask: Callable[[str], str] = field(default=lambda text: text, repr=False)

    def lines(self) -> list[str]:
        """The check as the command prints it, one labelled line each, as a pass prints its own, every line masked."""
        return [self.mask(line) for line in self._lines()]

    def _waiting(self) -> list[str]:
        """The ids the next pass reads into facts: those the check got and `decide` takes, and those past --limit."""
        prefix = f"sources/{self.name}/"
        out = {*map(str, self.nothing), *map(str, self.refused), *(key.removeprefix(prefix) for key in self.failed)}
        return [id for id in dict.fromkeys(self.take) if str(id) not in out]

    def _lines(self) -> list[str]:
        if self.opened:
            return [f"notice    {self.opened}"]
        mask = self.mask
        out = [f"notice    {line}" for line in self.notices]
        if not self.failure or self.listed:
            out.append(f"listed    {self.name}: {_count(len(self.listed), 'record')} {self.since}")
        shown = [(mask(str(id)), mask(kind), what) for id, (kind, what) in self.rows.items()
                 if id in self.got or id not in self.take]
        width = max((len(id) for id, _, _ in shown), default=0)
        kinds = max((len(kind) for _, kind, _ in shown), default=0)
        for id, kind, what in shown:
            out.append("  ".join(part for part in (f"record    {id:<{width}}", f"{kind:<{kinds}}" if kinds else "",
                                                   what) if part))
        out += [f"warning   {line}" for line in self.warnings]
        out += [f"failed    {key}: {why}" for key, why in self.failed.items()]
        if self.failure:
            out.append(f"failed    sources/{self.name}: {self.failure}")
        if self.removed:
            out.append(f"removed   {self.name}: {_count(len(self.removed), 'record')} the source says "
                       f"{'is' if len(self.removed) == 1 else 'are'} gone, whose facts the next pass takes back")
        if self.left:
            out.append(f"stopped   after {_count(self.limit, 'record')}, as --limit asks: "
                       f"{_count(self.left, 'record')} not fetched")
        if self.unread:
            out.append(f"unread    {_count(len(self.unread), 'record')}: the next pass reads none of "
                       f"{'its' if len(self.unread) == 1 else 'their'} text, only {'its' if len(self.unread) == 1 else 'their'} "
                       "fields, as its source extracts into records")
        if self.refused:
            one = len(self.refused) == 1
            out.append(f"stopped   at the spending cap: the next pass reads sources/{self.name} no further from the "
                       f"first record that needs the model, so {_count(len(self.refused), 'record')} "
                       f"{'waits' if one else 'wait'} unread: {next(iter(self.refused.values()))}")
        waiting = len(self._waiting())
        if self.whole and self.cursor:
            out.append(f"found     {_count(len(self.listed), 'record')} in the whole window, of which the next pass "
                       "takes in only what changed since the cursor it kept: check without --all to see those")
        elif waiting:
            one = waiting == 1
            them = "it" if one else "them"
            names = (f"cerebro distill --source {self.name} takes {them} in" if self.first_run else
                     f"cerebro serve --once or cerebro distill --source {self.name} takes {them} in")
            out.append(f"waiting   {_count(waiting, 'record')} {'waits' if one else 'wait'} for the next pass: {names}")
        elif not self.failure and not self.unread:
            out.append(f"waiting   none: the next pass has nothing of {self.name} to take in")
        if self.first_run and (waiting or self.unread or self.held) and not (self.whole and self.cursor):
            out.append("first run cerebro serve --once runs the workspace's first run instead, which reads only its "
                       "preview days until its list is decided")
        return out


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" + ("" if n == 1 else "s")


def _since(workspace: Cerebro, name: str, cursor: str | None) -> str:
    """How far the listing reached: from the cursor, or, from none, the ranges of the source's depth, with its floor
    and its default window as its file's keys give them, or from the start for a source handed in with no file."""
    inner = getattr(workspace.connectors[name], "inner", workspace.connectors[name])
    if cursor is not None:
        return "new or changed since the cursor the last pass kept"
    if not isinstance(getattr(inner, "source", None), SourceFile) or not inner.source.kind:
        return "from the start"

    def value(names: tuple[str, ...]) -> str:
        return names[0] if len(names) == 1 else f"[{', '.join(names)}]" if names else "none"

    *rest, last = inner.depth.names
    reach = "all of its history" if ALL in inner.depth.names else f"{', '.join(rest)} and {last}" if rest else last
    return (f"from {reach} (ingest: {value(inner.source.floor())}, default_window: "
            f"{value(inner.source.default())})")


def refusal(workspace: Cerebro, name: str) -> str:
    """Why `name` cannot be checked, in the line the workspace gave for it when it loaded, or "" when it can."""
    if name in workspace.connectors:
        return ""
    for line in [*workspace.refused, *workspace.notices]:
        if line.startswith((f"sources/{name}.yaml:", f"sources/{name}.yaml ", f"sources/{name}:")):
            return line
    return f"no source named {name}: sources/{name}.yaml does not exist"


def check(workspace: Cerebro, name: str, *, whole: bool = False, limit: int = 0) -> Checked:
    """List the source `name` from the cursor the last pass kept, or with `whole` from none, to its end, and say what
    the next pass does with each record, as `runner.decide` decides it. Get each record the pass would get, at most
    `limit` when it is above 0. Reads the store and keeps nothing. A source that lists nothing by design, a database
    source, is instead opened once, read only, by a query that reads none of its tables. Raises `CheckRefused`,
    masked, for a source the workspace refused or does not list, and the masked error of one that does not open."""
    workspace.refresh_mask()
    mask = workspace.mask_every()
    if why := refusal(workspace, name):
        raise CheckRefused(mask(why))
    connector = workspace.connectors[name]
    if connector.lists_nothing:
        connector.select("select 1")
        return Checked(name, "", mask=mask, opened=f"sources/{name}: the database opens, read only, and "
                       f"{connector.lists_nothing}")
    store = workspace.store
    result = Checked(name, "", whole=whole, cursor=store.state(f"cursor:{name}") is not None, limit=limit, mask=mask,
                     first_run=in_first_run(workspace))
    listed, kept = _list(workspace, name, whole, result)
    result.listed, result.removed = listed.records, listed.removed
    result.since = _since(workspace, name, kept)
    _plan(workspace, name, result, set(store.state(f"failed:{name}") or []))
    todo = list(dict.fromkeys(result.take))
    if limit > 0 and len(todo) > limit:
        result.left, todo = len(todo) - limit, todo[:limit]
    for id in todo:
        if result.refused:  # the pass reads the source no further once the cap stops it, as `runner._extract` does
            result.refused[id] = next(iter(result.refused.values()))
            continue
        try:
            got = connector.get(id)
        except Exception as error:  # noqa: BLE001 - one record's failure is said, and the rest go on
            result.failed[f"sources/{name}/{id}"] = f"{type(error).__name__}: {error}"
            continue
        result.got.append(id)
        _got(result, id, got, runner.decide(workspace, got))
    return result


class _Unkept:
    """The workspace's store as the pass's own code sees it in a check: a read comes from the store, unless the pass
    wrote that key in this check, and a write stays here, in memory, and goes with the check. It answers only what
    the pass's listing and its choice of curators ask of a store, so a call that would change anything else fails."""

    def __init__(self, store: Store) -> None:
        self._store, self.kept, self.appended = store, {}, []

    def state(self, key: str) -> Any:
        return self.kept[key] if key in self.kept else self._store.state(key)

    def set_state(self, key: str, value: Any) -> None:
        self.kept[key] = value

    def exclusive(self) -> AbstractContextManager[None]:
        return nullcontext()

    def unread(self, source: str) -> Iterator[Record]:
        return self._store.unread(source)

    def article(self, id: str) -> Any:
        return self._store.article(id)

    def rows(self, log: str, where: dict[str, Any] | None = None) -> list[LogRow]:
        """The log's rows, the store's and then those the pass added in this check, as the pass would read them."""
        return [r for r in [*self._store.rows(log), *(r for r in self.appended if r.log == log)]
                if all(r.data.get(k) == v for k, v in (where or {}).items())]

    def latest(self, log: str, key: str = "id", where: dict[str, Any] | None = None) -> list[LogRow]:
        newest: dict[str, LogRow] = {}
        for r in self.rows(log):
            if r.data.get(key) is not None:
                newest.pop(repr(r.data[key]), None)
                newest[repr(r.data[key])] = r
        return [r for r in newest.values() if all(r.data.get(k) == v for k, v in (where or {}).items())]

    def append(self, log: str, data: dict[str, Any]) -> None:
        """A row the pass would add, such as a yes it closes with nothing left to do: kept with the check alone."""
        seq = max((r.seq for r in self.rows(log)), default=0) + 1
        self.appended.append(LogRow(log, seq, dict(data)))


class _Ran(Exception):
    """A curator `serve --once` would run now, stopped before anything of its run starts."""


class _Unseen:
    """The workspace as the pass's own code sees it in a check: every attribute is the workspace's, but its store
    is `_Unkept`, and a curator the pass runs is refused before it starts, after `refused` keeps why its run would
    be refused, or "" when it would run."""

    def __init__(self, workspace: Cerebro) -> None:
        self._workspace, self.store, self.refused = workspace, _Unkept(workspace.store), {}

    def __getattr__(self, name: str) -> Any:
        return getattr(self._workspace, name)

    def curate(self, agent: Agent, **_: Any) -> Any:
        """Keep whether the curator's run would be refused before its model is asked, as `Cerebro.curate` refuses a
        run with no key and its run is refused at a spent cap, and stop it."""
        workspace, why = self._workspace, ""
        try:
            workspace.need_key(agent)
            workspace.ledger.check("compilation", workspace.clock(), workspace.model_of(agent))
        except CerebroError as error:
            why = f"{type(error).__name__}: {error}"
        self.refused[agent.id] = why
        raise _Ran


def _list(workspace: Cerebro, name: str, whole: bool, result: Checked) -> tuple[_Listed, str | None]:
    """List as the next pass lists, with the pass's own `runner._list`, over a store that keeps nothing, from no
    cursor with `whole`. Gives what was listed and the cursor it was listed from."""
    unseen = _Unseen(workspace)
    if whole:
        unseen.store.set_state(f"cursor:{name}", None)
    kept, seen = unseen.store.state(f"cursor:{name}"), PassResult()
    sources = runner._list(unseen, seen, only=name)  # type: ignore[arg-type]
    listed = sources[0] if sources else _Listed(workspace.connectors[name])
    lead = f"sources/{name}: its cursor did not read ("
    for line in seen.notices:  # the pass's own line says which way it went; a test ties each way to the pass
        if line.startswith(lead):
            why = line.removeprefix(lead).rpartition("), so ")[0]
            if line.endswith("listed in full"):
                kept = None
                result.notices.append(f"{lead}{why}), so the next pass drops it and lists the source in full, as "
                                      "the check did")
            else:
                result.notices.append(f"{lead}{why}), so the next pass clears it: the pass after lists the source "
                                      "from the start")
    result.failure = seen.failed.get(f"sources/{name}", "") or seen.skipped.get(f"sources/{name}", "")
    result.warnings = seen.warnings
    return listed, kept


def _plan(workspace: Cerebro, name: str, result: Checked, tried: set[str]) -> None:
    """Put each record left unread before and each listed to `decide`, newest first, as `runner._extract_all` puts
    them, and keep what it decides. A record the pass gets and reads is said so, since reading it spends model money;
    one whose read failed before is said to be tried again."""
    reach, depth = reach_of(workspace), getattr(workspace.connectors[name], "inner", workspace.connectors[name]).depth
    since, fresh = kept_since(depth, workspace.clock()), {record.id for record in result.listed}
    skip = fresh | set(result.removed)
    before = [record for record in workspace.store.unread(name)
              if record.id not in skip and inside(since, record.at, depth.zone)]
    for record in sorted([*before, *result.listed], key=lambda record: utc_text(record.at), reverse=True):
        decision = runner.decide(workspace, record, reach)
        if decision.act == HOLD:
            result.held[record.id] = decision
            continue
        if decision.act == NOTHING:
            result.unread.append(record.id)
            result.rows.setdefault(record.id, (record.extract, UNREAD + decision.why))
            continue
        result.take.append(record.id)
        result.rows.setdefault(record.id, (record.extract, TRIED if record.id in tried else FACTS
                                           if record.id in fresh else UNHELD))


def _got(result: Checked, id: Any, got: Record, decision: Decision) -> None:
    """Keep what the pass does with a record it got whole, as `decide` says of it."""
    kind, what = result.rows.get(id, ("", FACTS))
    if decision.act == NOTHING:
        result.nothing.append(id)
        what = GOT_NOTHING + decision.why
    elif decision.act == REFUSE:
        result.refused[id] = decision.why
        what = REFUSED
    result.rows[id] = (kind, what) if kind else (got.extract, what)
