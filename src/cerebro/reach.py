"""What a pass reads: each source's floor, and the records the facts lines of agent files reach, and nothing else.

A source's floor is its `ingest:`: every record it lists whose own time falls in one of those ranges is read, with
no agent and no article. A facts line, `- facts:` or a query from facts, in any agent file, a curator's too, due or
not, reaches the records of its `source:`, or of every source when it names none, that fall in its `window:`, or in
each source's `default_window:` when it names none. Among those it reaches what its `about:` names, as `lookup.named`
reads it: every record when it names nothing, else each one that carries one of the keys it names. Each line reaches
for itself, and an article's keys reach a record only through a line that names them. A record with no time of its
own is inside every range. While the workspace's first run is undecided, a pass reads nothing until its build, so
its curators propose from what they look up. Its build reads only what the working set's articles reach through the
lines of their own writers: what a line reaches through those of its keys an article holds, inside the preview's days,
and whatever its date, each record whose own id, the key value equal to its id, is a key of an article whose own
writers read its source.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta, tzinfo
from typing import TYPE_CHECKING, Any

from .agent import Agent
from .article import Article
from .clock import pinned
from .compile import targets
from .connector import Connector, Record
from .held import BUILDING, FIRST_RUN_KEY, PREVIEW_DAYS, first_run_open
from .lookup import named
from .project import fiscal_now, zone_of
from .source import SourceFile
from .window import ALL, FISCAL, Depth, Span, inside, is_window, ranges

if TYPE_CHECKING:
    from .app import Cerebro

__all__ = ["ONWARD", "Line", "Reach", "depth_of", "keyed", "lines_of", "reach_of", "reads_line", "reads_of",
           "source_of", "unread_first", "unread_keys", "wide"]

ONWARD = datetime.max.replace(tzinfo=UTC)  # the end of a range open ahead: what is dated after its start is in it


def source_of(connector: Connector) -> SourceFile:
    """The source file a connector reads, or one of no kind, which takes the defaults, for a connector handed in."""
    found = getattr(getattr(connector, "inner", connector), "source", None)
    return found if isinstance(found, SourceFile) else SourceFile(connector.name, "")


@dataclass(frozen=True)
class Line:
    """One facts line of an agent file, as it reaches records: the sources it names, empty for every source; the
    window it names, empty for each source's default; and its `about:`, None when it names nothing."""

    agent: Agent
    sources: tuple[str, ...]
    window: str
    about: Any

    def reaches(self, source: str) -> bool:
        return not self.sources or source in self.sources


def lines_of(agents: list[Agent]) -> Iterator[Line]:
    """Every facts line of `agents`: each `- facts:` line and each query from facts."""
    for agent in agents:
        for line in agent.evidence:
            args = line.args if isinstance(line.args, dict) else {}
            if line.kind == "facts" or (line.kind == "query" and args.get("from") == "facts"):
                given, window = args.get("source"), args.get("window")
                window = window.strip().lower() if isinstance(window, str) else ""  # as `span` reads a window
                yield Line(agent, tuple(given if isinstance(given, list) else [given] if given else []),
                           window if window == ALL or is_window(window) else "", args.get("about"))


def wide(workspace: Cerebro, name: str) -> bool:
    """Whether a source is read wide, so it lists everything in its depth: its floor reads something, or a line that
    names nothing reaches it."""
    return bool(source_of(workspace.connectors[name]).floor()) or any(
        line.about is None and line.reaches(name) for line in lines_of(workspace.agents))


def keyed(workspace: Cerebro, name: str, key: str) -> list[str]:
    """The values of `key` a source read narrow lists by: those of the working set's keys and those its lines name."""
    from .curate import working_set  # curate reads the pass's own modules

    found = [value for who in working_set(workspace.store) for value in who.keys.get(key, [])]
    for line in lines_of(workspace.agents):
        if line.about is not None and line.reaches(name):
            found += named(workspace.store, line.about, own_articles(workspace, line.agent)).keys.get(key, [])
    return sorted(set(found))


def own_articles(workspace: Cerebro, agent: Agent) -> list[Article]:
    """The articles `this` names for an agent: those it writes, as `compile.targets` gives them, its composer's for a
    subagent, and none for a curator, which writes none, or for a subagent whose composer did not load. Each of their
    collections is read in one query, not each article on its own."""
    writer = next((a for a in workspace.agents if agent.id in a.subagent_ids), None) if agent.role == "subagent" \
        else None if agent.role == "curator" else agent
    if writer is None:
        return []
    ids = targets(writer, workspace.lookup)
    held = {a.identity.id: a for c in {id.rpartition("/")[0] for id in ids} for a in workspace.store.query(c)}
    return [held[id] for id in ids if id in held]


@dataclass
class Reach:
    """What one pass reads, as `reads` tests a record: by source, its floor as spans, and each line that reaches it,
    with the keys it names, None for every record, and its window's spans; and while a first run is undecided, its
    preview as spans, and once its build began, by source, the keys of the working set's articles whose own writers
    read it."""

    floors: dict[str, tuple[Span, ...] | None] = field(default_factory=dict)
    lines: dict[str, list[tuple[set[tuple[str, str]] | None, tuple[Span, ...] | None]]] = field(default_factory=dict)
    zone: tzinfo | None = None
    preview: tuple[Span, ...] | None = None
    owned: dict[str, set[tuple[str, str]]] = field(default_factory=dict)

    def reads(self, record: Record) -> bool:
        """Whether a pass reads a record: its time falls in its source's floor, or a line reaches it. While there is
        a first run's preview, one the build reads by its own id is read whatever its date, and any other only inside
        the preview."""
        if self.preview is not None:
            if self.owns(record):
                return True
            if not inside(self.preview, record.at, self.zone):
                return False
        carried = _carried(record)
        if (spans := self.floors.get(record.source, ())) != () and inside(spans, record.at, self.zone):
            return True
        return any((keys is None or keys & carried) and inside(spans, record.at, self.zone)
                   for keys, spans in self.lines.get(record.source, []))

    def owns(self, record: Record) -> bool:
        """Whether a first run's build reads a record by its own id: the value of one of its keys equal to its id is
        that key of an article of the working set whose own writers read the record's source."""
        own = str(record.id).strip().casefold()
        return any((key, own) in self.owned.get(record.source, ()) for key, values in record.keys.items()
                   if own in {str(value).strip().casefold() for value in values})


def reach_of(workspace: Cerebro) -> Reach:
    """What a pass over `workspace` reads now, read once before it decides any record."""
    now, zone, fiscal = workspace.clock(), zone_of(workspace.settings), fiscal_now(workspace.root)[0]
    sources = {name: source_of(c) for name, c in workspace.connectors.items()}
    session, preview, working = workspace.store.state(FIRST_RUN_KEY), None, set()
    from .curate import working_set  # curate reads the pass's own modules
    from .first_run import in_first_run  # the first run reads what a pass reads

    if in_first_run(workspace):  # the days before the first run began, or before one that begins now, and since
        began, days = (datetime.fromisoformat(session["at"]), session["days"]) if first_run_open(workspace.store) \
            else (now, PREVIEW_DAYS)
        preview = (Span("preview", pinned(began.astimezone(zone)) - timedelta(days=days), ONWARD),)
        if isinstance(session, dict) and session.get("status") == BUILDING:
            working = {(key, value.strip().casefold()) for who in working_set(workspace.store)
                       for key, values in who.keys.items() for value in values}
    reach = Reach({} if preview else {name: ranges(s.floor(), now, zone, fiscal) for name, s in sources.items()}, {},
                  zone, preview)
    for line in _readable(workspace, fiscal):
        own = own_articles(workspace, line.agent) if preview or line.about is not None else []
        if preview:  # a first run reads only through the lines of an article's own writers
            mine = {(key, value.strip().casefold()) for article in own for key, values in article.identity.keys.items()
                    for value in values} & working
            for name in sources:
                if mine and line.reaches(name):
                    reach.owned.setdefault(name, set()).update(mine)
            if line.about is None or not own:
                continue
        keys = None if line.about is None else {
            (key, value.strip().casefold()) for key, values in named(workspace.store, line.about, own).keys.items()
            for value in values if not preview or (key, value.strip().casefold()) in working}
        if preview and not keys:
            continue
        for name, source in sources.items():
            if line.reaches(name):
                spans = ranges([line.window] if line.window else source.default(), now, zone, fiscal)
                reach.lines.setdefault(name, []).append((keys, spans))
    return reach


def unread_keys(workspace: Cerebro) -> dict[str, set[tuple[str, str]]]:
    """By source, the keys carried by the records a pass reads that wait unread, but for one whose last read failed,
    each value folded: a source with no such record is left out. One scan of the unread rows, which a pass and its dry
    run each make once."""
    reach, waiting = reach_of(workspace), {}
    for name in workspace.connectors:
        failed = set(workspace.store.state(f"failed:{name}") or [])
        for record in workspace.store.unread(name):
            if record.id not in failed and reach.reads(record):
                waiting.setdefault(name, set()).update(_carried(record))
    return waiting


def unread_first(workspace: Cerebro, agent: Agent, article: str, waiting: dict[str, set[tuple[str, str]]]) -> bool:
    """Whether no agent wrote `article` yet and a record `waiting` holds is one a facts line of `agent` or its
    subagents reaches on it: by a key the line names on it, or any record of its source for a line that names none."""
    current = workspace.store.article(article) if waiting else None
    if current is None or current.compilations:
        return False
    writers = {agent.id, *agent.subagent_ids}
    for line in _readable(workspace, fiscal_now(workspace.root)[0]):
        if line.agent.id in writers:
            keys = None if line.about is None else {(key, value.strip().casefold()) for key, values in named(
                workspace.store, line.about, [current]).keys.items() for value in values}
            if any(line.reaches(name) and (keys is None or keys & carried) for name, carried in waiting.items()):
                return True
    return False


def _carried(record: Record) -> set[tuple[str, str]]:
    """The keys a record carries, each value folded as a line's keys are."""
    return {(key, str(value).strip().casefold()) for key, values in record.keys.items() for value in values}


def _readable(workspace: Cerebro, fiscal: int | None) -> Iterator[Line]:
    """The lines whose window can be read now: one with a fiscal window reaches nothing until workspace.md says when
    the fiscal year starts, as its agent's run says."""
    return (line for line in lines_of(workspace.agents) if fiscal is not None or line.window not in FISCAL)


def _windows(workspace: Cerebro, name: str, fiscal: int | None) -> list[str]:
    """The window of each line that reaches the source `name`, and can be read now."""
    return [line.window for line in _readable(workspace, fiscal) if line.window and line.reaches(name)]


def depth_of(workspace: Cerebro, connector: Connector) -> Depth:
    """How far back and ahead a source lists: as far as the longest of its floor, its default window and the window
    of each line that reaches it, read in the workspace's zone."""
    source, fiscal = source_of(connector), fiscal_now(workspace.root)[0]
    windows = _windows(workspace, connector.name, fiscal)
    return replace(source.depth(), names=tuple(dict.fromkeys([*source.depth().names, *windows])),
                   zone=zone_of(workspace.settings), fiscal_start=fiscal)


def reads_of(workspace: Cerebro, connector: Connector) -> dict[str, str]:
    """What a source reads, by the first day of each, `all` for all of it: `floor`, what it reads unasked, left out
    for `ingest: none`, and `evidence`, how far back agent evidence reaches on it, its default window and the window
    of each line that reaches it."""
    source, zone, fiscal = source_of(connector), zone_of(workspace.settings), fiscal_now(workspace.root)[0]
    windows = _windows(workspace, connector.name, fiscal)

    def since(names: tuple[str, ...]) -> str:
        start = Depth(names, zone, fiscal).reach(workspace.clock())[0]
        return start.astimezone(zone).date().isoformat() if start is not None else "all"

    out = {"evidence": since(tuple(dict.fromkeys([*source.default(), *windows])))}
    return {"floor": since(source.floor()), **out} if source.floor() else out


def reads_line(name: str, reads: dict[str, str]) -> str:
    """The line `status` gives a source, from `reads_of`: everything since its floor's first day, and what agent
    evidence reaches when that reaches further back."""
    floor, evidence = reads.get("floor"), reads["evidence"]
    reaches = "what agent evidence reaches" + ("" if evidence == "all" else f" since {evidence}")
    if floor == "all":
        return f"{name}: everything"
    if floor is None:
        return f"{name}: {reaches}"
    if evidence != "all" and evidence >= floor:
        return f"{name}: everything since {floor}"
    return f"{name}: everything since {floor}, and {reaches}"
