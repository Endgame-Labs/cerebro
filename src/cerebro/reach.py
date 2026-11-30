"""What a pass reads: each source's floor, and the records the lines of agent files reach.

A source's floor is its `ingest:`: every record it lists whose own time falls in one of those ranges is read, with
no agent and no article. A record with no time of its own is inside every range. While the workspace's first run is
undecided, a pass reads only the records of its preview days, and an undated one, until a person approves its list.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, tzinfo
from typing import TYPE_CHECKING

from .connector import Connector, Record
from .curate import in_scope
from .held import first_run_open, preview_since
from .project import fiscal_now, zone_of
from .source import SourceFile
from .window import Depth, Span, inside, ranges, read_time

if TYPE_CHECKING:
    from .app import Cerebro

__all__ = ["Reach", "aged_out", "depth_of", "reach_of", "source_of"]


def source_of(connector: Connector) -> SourceFile:
    """The source file a connector reads, or one of no kind, which takes the defaults, for a connector handed in."""
    found = getattr(getattr(connector, "inner", connector), "source", None)
    return found if isinstance(found, SourceFile) else SourceFile(connector.name, "")


@dataclass
class Reach:
    """What one pass reads, as `reads` tests a record: each source's floor as spans, by name, and the first day a
    first run's preview reads, "" past it."""

    workspace: Cerebro
    floors: dict[str, tuple[Span, ...] | None] = field(default_factory=dict)
    zone: tzinfo | None = None
    preview: str = ""

    def reads(self, record: Record) -> str:
        """Why a pass reads a record: `floor` when its time falls in its source's floor, `line` when an article's keys
        reach it, or "" when nothing does, or the first run's preview holds it."""
        if self.preview and record.at and record.at[:10] < self.preview:
            return ""
        if (spans := self.floors.get(record.source, ())) != () and inside(spans, record.at, self.zone):
            return "floor"
        return "line" if in_scope(self.workspace.store, record) else ""


def reach_of(workspace: Cerebro) -> Reach:
    """What a pass over `workspace` reads now, read once before it decides any record."""
    now, zone = workspace.clock(), zone_of(workspace.settings)
    fiscal = fiscal_now(workspace.root)[0]
    floors = {name: ranges(source_of(c).floor(), now, zone, fiscal) for name, c in workspace.connectors.items()}
    return Reach(workspace, floors, zone, preview_since(workspace.store) if first_run_open(workspace.store) else "")


def depth_of(workspace: Cerebro, connector: Connector) -> Depth:
    """How far back and ahead a source lists: its floor and its default window, read in the workspace's zone."""
    return replace(source_of(connector).depth(), zone=zone_of(workspace.settings),
                   fiscal_start=fiscal_now(workspace.root)[0])


def aged_out(record: Record, depth: Depth, now: datetime, zone: tzinfo) -> bool:
    """Whether a record is older than its source's depth reaches at `now`, so its unread row goes: an undated one
    never is."""
    start, read = depth.reach(now)[0], read_time(record.at, zone)
    if start is None or read is None:
        return False
    moment, whole = read
    return moment + timedelta(days=1) <= start if whole else moment < start
