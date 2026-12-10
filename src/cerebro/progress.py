"""A pass's live progress on a terminal.

The region is drawn again whole, in place, on every event of the pass and as the spinner turns. It holds three groups
in a fixed order, Distilling, Compiling and Agents. Each group shows under its header once it has a row: the work that
ended, in the order it ended, then the work in flight with its spinner and its time. Under the groups come the line
of the sources being checked and a footer. The footer counts what is complete of the stage under way and what is in
flight, then the time since the pass started. A failure threads under the row of the work it is about, muted, wrapped
at its spaces. A distill pass under way counts the records it is done with of those it reads, and once no model
call of its read landed for as long as one may take, says under its record's source how long, and what was last heard
of its calls. A line said to the person goes under the groups. When the pass ends, the region is drawn a last time,
whole, with nothing in flight, and a blank line, so it stays above the summary.

A first run shows its discovery on live steps: `FirstRunScreen` lists the sources on a step whose
sub-lines count what each source listed, gives each curator a step of its own, queued, then reviewing,
then resolved to what it proposed or why it failed, records the approval on a step, and draws the build in the
region.

The screen gets the pass's events and nothing else: it never reads the workspace. Off a terminal, with `--plain` or
with `NO_COLOR`, it is not used at all: the pass prints its plain lines. Every word that came from a
source or a model goes through `shown`.
"""

from __future__ import annotations

import contextlib
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from .output import (
    SPIN_EVERY,
    Mark,
    Printer,
    Step,
    _climb,
    accent_commands,
    cut,
    fold,
    hide_cursor,
    show_cursor,
    spinner,
    visible_width,
)
from .runner import stalled
from .shown import shown

GROUPS = (("distill", "Distilling", ""), ("compile", "Compiling", ""), ("agents", "Agents", ""))  # stage, title, muted
CHECKING = "Checking     "  # the live line of the sources checked, padded so what follows lines up
MARKS = {"done": Mark.DONE, "failed": Mark.FAILED, "warning": Mark.WARNING, "skipped": Mark.QUIET, "ran": Mark.QUIET}
NAME_CAP = 120  # a key or a line's words past this many characters are cut, with a note of how long they were
THREAD = "    "  # what went wrong sits under its row's name, past its mark
GAP = "    "  # between a row's columns
THREAD_CAP = 3  # the most lines a row's thread shows, the rest counted in a line of their own


@dataclass
class _Row:
    """One piece of work: started, and once it ends, its mark, its words and what went wrong."""

    stage: str
    key: str
    started: float
    ended: float | None = None
    mark: str = ""
    text: str = ""
    why: str = ""
    done: int = 0  # a distill pass's records done, of `total`, its facts so far and how many it reads with text
    total: int = 0
    facts: str = ""
    notes: list[str] = field(default_factory=list)  # what the pass warned of its work, threaded under it at its end
    cost: str = ""


def elapsed(seconds: float) -> str:
    """A time in whole seconds, as the footer reads it: 0s, 12s, 3m 12s or 1h 4m."""
    whole = int(max(seconds, 0.0))
    if whole < 60:
        return f"{whole}s"
    if whole < 3600:
        return f"{whole // 60}m {whole % 60}s"
    return f"{whole // 3600}h {whole // 60 % 60}m"


def minutes(seconds: float) -> str:
    """A row's time in whole minutes and seconds, as every block's time column reads it: 0m 50s or 66m 40s."""
    whole = int(max(seconds, 0.0))
    return f"{whole // 60}m {whole % 60}s"


def _pad(text: str, width: int) -> str:
    return text + " " * (width - visible_width(text))


def thousands(n: int) -> str:
    """n with commas between groups of three digits, as 8,652."""
    return f"{n:,}"


class LiveProgress:
    """The region, fed one `Progress` event at a time from the pass's threads. `now` stands in for the clock,
    `height` for the terminal's rows, and `ticking=False` keeps the spinner still, as a test's frames are."""

    def __init__(self, printer: Printer, *, now: Callable[[], float] | None = None, limit: int = 8,
                 height: Callable[[], int] | None = None, ticking: bool = True, above: bool = False) -> None:
        self.p = printer
        self.above = above  # lines stand above the region, which a blank line parts it from
        self.now = now or time.monotonic
        self.limit = max(limit, 1)
        self._height = height
        self.ticking = ticking
        self.start = self.now()
        self.rows: list[_Row] = []  # in the order the work started
        self.order: list[_Row] = []  # the work that ended, in the order it ended
        self.checks: dict[str, float] = {}  # the sources being checked, and when each check started
        self.totals: dict[str, tuple[int, int]] = {}  # each stage's count as it opened, and its work complete by then
        self.counting = ""  # the stage the footer counts: the one opened last
        self.said: list[str] = []  # the lines said to the person amid the progress
        self.fresh: dict[str, int] = {}  # by stage, the work done with nothing moved, which shows no line
        self.reading = ""  # the source of the record a distill pass has at its turn
        self.moved = self.start  # when its turn began, or a model call of its read last landed
        self.heard = ""  # what a stall of the read says, as the pass words it
        self._lock = threading.RLock()
        self._drawn: list[int] = []
        self._drawn_at = 0  # the width the region was last drawn at
        self._open = False
        self._stop = threading.Event()
        self._ticker: threading.Thread | None = None
        self.groups = list(GROUPS)  # each group's stage and its header's words, in the order they show

    # -- the pass's events

    def __call__(self, event: Any) -> None:
        with self._lock:
            now = self.now()
            if event.stage == "check":
                if event.kind == "start":
                    self.checks[event.key] = now
                elif event.kind == "end":
                    began = self.checks.pop(event.key, now)
                    if event.mark == "failed":  # a source whose check failed has a row of its own under Distilling
                        row = _Row("distill", event.key, began, now, "failed", "check failed", event.why)
                        self.rows.append(row)
                        self.order.append(row)
            elif event.kind == "open":
                self.totals[event.stage] = (event.total, self._complete(event.stage))
                self.counting = event.stage
                if event.stage == "distill":  # what an earlier read heard is not this one's
                    self.moved, self.heard = now, ""
            elif event.kind == "start":
                self.rows.append(_Row(event.stage, event.key, now))
            elif event.kind == "count":  # how far a distill pass is through its records
                row = next((r for r in self.rows if r.stage == event.stage and r.key == event.key and r.ended is None),
                           None)
                if row is not None:
                    row.done, row.total, row.facts = event.done, event.total, event.text
            elif event.kind == "heard":  # a record's turn began, a model call of the read landed, or a try failed
                self.reading, self.heard = event.key, event.text
                if event.mark == "moved":
                    self.moved = now
            elif event.kind == "note":  # what grounding did, as counts, on the row of the work that ended
                row = next((r for r in reversed(self.order) if r.stage == event.stage and r.key == event.key), None)
                if row is not None:
                    row.notes.insert(0, event.text)
            elif event.kind == "end":
                row = next((r for r in self.rows if r.stage == event.stage and r.key == event.key and r.ended is None),
                           None)
                if row is None:
                    row = _Row(event.stage, event.key, now)
                    self.rows.append(row)
                row.ended, row.mark, row.text, row.why = now, event.mark, event.text, event.why
                row.cost = event.cost
                if event.mark == "fresh":  # nothing it reads moved: done, with no line
                    self.fresh[event.stage] = self.fresh.get(event.stage, 0) + 1
                else:
                    self.order.append(row)
            if event.kind not in ("count", "heard") or not self.ticking:  # a record's count shows as the clock
                self._redraw()                                              # turns: the region draws on its tick

    # -- the region

    def frame(self) -> list[str]:
        """The region as it stands, one string per line, styled as the printer styles."""
        with self._lock:
            return self._frame(self.now(), final=False)

    def _frame(self, now: float, final: bool) -> list[str]:
        width = self.p.width()
        out: list[str] = []
        for stage, header, muted in self.groups:
            done = [row for row in self.order if row.stage == stage]
            flying = [] if final else [row for row in self.rows if row.stage == stage and row.ended is None]
            if not done and not flying:
                continue
            if out:
                out.append("")
            out.append(self.p.label(header) + (" " + self.p.dim(muted) if muted else ""))
            rows = [*done, *flying[:self.limit]]
            cells = [[shown(cell, NAME_CAP) for cell in [row.key, *self._cells(row)]] for row in rows]
            took = [minutes((now if row.ended is None else row.ended) - row.started) for row in rows]
            columns = [max((visible_width(c[i]) for c in cells if i < len(c)), default=0)
                       for i in range(max(map(len, cells)))]
            start = 3 + visible_width(self.p.mark(Mark.DONE))  # its indent, its mark and a space, as wide as `[ok]`
            gaps = len(GAP) * sum(1 for n in columns if n)
            columns = _narrowed(columns, width - 1 - start - gaps - max(map(visible_width, took)))
            for row, row_cells, row_took in zip(rows, cells, took, strict=True):
                out.append(self._row(row, row_cells, columns, row_took, now, width))
                if row.ended is not None:
                    out += self._threads(row, width)
                elif stage == "distill" and row.key == self.reading and stalled(now - self.moved):
                    said = f"stalled {elapsed(now - self.moved)} • {shown(self.heard, None)}"
                    out.append(cut(THREAD + self.p.dim(said), width - 1))
            if len(flying) > self.limit:
                out.append(self.p.dim(f"  … and {len(flying) - self.limit} more"))
        for line in self.said:
            out += [""] if out else []
            out.append(line)
        if self.checks and not final:
            began = min(self.checks.values())
            names = ", ".join(shown(name, NAME_CAP) for name in self.checks)
            out += [""] if out else []
            out.append(cut(f"{self._spin(now - began)} {CHECKING}{names}   {self.p.dim(elapsed(now - began))}",
                           width - 1))
        elif not out and not self.counting:  # no count has opened: the sources are checked, or nothing is due
            out.append(f"{CHECKING}nothing to run" if final else
                       f"{self._spin(now - self.start)} {CHECKING}sources   {self.p.dim(elapsed(now - self.start))}")
        if self.counting:
            out += ["", *self._footer(now, final, width)]
        return out

    def _spin(self, took: float) -> str:
        return self.p.key(spinner(took))

    def _cells(self, row: _Row) -> list[str]:
        """A row's words after its name, a column each: a distill pass's records then its facts, as it runs and as
        it ends, or what an agent did and spent. An article's row has none: what it says threads under it."""
        if row.stage == "compile":
            return []
        if row.ended is None:
            counted = f"{thousands(row.done)} of {thousands(row.total)} records"
            return [counted, *row.facts.split(" • ")] if row.total else []
        return [*row.text.split(" • "), row.cost]

    def _threads(self, row: _Row, width: int) -> list[str]:
        """A row's thread: why it failed, then what the pass warned of its work, as many as THREAD_CAP, then how many
        more there are."""
        said = [row.text] if row.stage == "compile" and row.mark in ("skipped", "ran") else []
        lines = [*([row.why] if row.why else []), *said, *row.notes]
        out = [piece for line in lines[:THREAD_CAP] for piece in self._thread(line, width)]
        if len(lines) > THREAD_CAP:
            out.append(THREAD + self.p.dim(f"and {len(lines) - THREAD_CAP} more"))
        return out

    def thread(self, lines: list[str]) -> set[str]:
        """Thread each of `lines` the pass ended with that is about an article or an agent's run with a row here,
        `<key>: <what>` or `<agent> on <key>: <what>`, under that row, after why it failed, and give the lines that
        show within the row's cap, which need not be said again. One past the cap only counts in the row's line of
        the rest, and is said after the region, so a failure past the cap that no file keeps is still seen."""
        shown: set[str] = set()
        with self._lock:
            rows = [row for row in self.order if row.stage in ("compile", "agents")]
            for line in lines:
                for row in rows:
                    rest = _about(line, row.key)
                    if rest is None:
                        continue
                    if row.why.endswith(rest) or rest in row.text:  # said already, as why it failed or ran
                        shown.add(line)
                        break
                    row.notes.append(rest)
                    if len(row.notes) + bool(row.why) <= THREAD_CAP:
                        shown.add(line)
                    break
        return shown

    def _thread(self, why: str, width: int) -> list[str]:
        """What went wrong, muted under its row's name, wrapped at its spaces to the width."""
        if not why:
            return []
        room = max(width - 1 - len(THREAD), 1)
        return [THREAD + self.p.dim(piece) for piece in _words(shown(why, None), room, cut_long=True)]

    def _row(self, row: _Row, cells: list[str], columns: list[int], took: str, now: float, width: int) -> str:
        """A row in its block's columns, each cell cut to its column: its name, its words, and how long it took, or
        work in flight its spinner and its clock in the time column."""
        mark = self._spin(now - row.started) if row.ended is None else self.p.mark(MARKS.get(row.mark, Mark.DONE))
        cells = [_pad(cut(cell, n), n) for cell, n in zip([*cells, *[""] * (len(columns) - len(cells))], columns,
                                                          strict=True) if n]
        out = [cells[0], *(self.p.dim(cell) if cell.strip() else cell for cell in cells[1:])]
        return cut(f"  {mark} {GAP.join(out)}{GAP}{self.p.dim(took)}", width - 1)

    def _complete(self, stage: str) -> int:
        return sum(1 for row in self.order if row.stage == stage) + self.fresh.get(stage, 0)

    def _footer(self, now: float, final: bool, width: int) -> list[str]:
        total, before = self.totals[self.counting]
        complete = self._complete(self.counting) - before  # what the stage did before it opened is not of its count
        flying = 0 if final else sum(1 for row in self.rows if row.ended is None) + len(self.checks)
        parts = [f"{thousands(complete)} of {thousands(total)} complete",
                 f"{flying} in flight", elapsed(now - self.start)]
        lines, line = [], ""
        for part in parts:  # the footer fits the width, or breaks between its parts and then at a word
            joined = f"{line}    {part}" if line else part
            if visible_width(joined) <= width - 1 or not line:
                line = joined
                continue
            lines.append(line)
            line = part
        lines.append(line)
        return [self.p.dim(piece) for line in lines for piece in _words(line, width - 1)]

    # -- drawing

    def say(self, line: str) -> None:
        """Say a line to the person amid the progress, such as a lock taken over: it goes under the
        groups, which go on growing above it."""
        with self._lock:
            self.said.append(shown(line, None))
            self._redraw()

    def begin(self) -> None:
        """Draw the region's first frame, which says the sources are checked, and start the spinner's clock. Lines
        above it stand apart from it by a blank line."""
        with self._lock:
            if self.above:
                self.p.out.write("\n")
            hide_cursor(self.p.out)
            self._open = True
            self._redraw()
        if self.ticking:
            self._ticker = threading.Thread(target=self._tick, name="cerebro-progress", daemon=True)
            self._ticker.start()

    def finish(self) -> None:
        """Draw the region a last time, whole, with nothing in flight, and leave it above what prints next."""
        self._stop.set()
        if self._ticker is not None:
            self._ticker.join(1)
        with self._lock:
            if not self._open:
                return
            whole = self._frame(self.now(), final=True)
            self.p.out.write(self._unlive() + "\n".join(whole) + "\n\n")
            self.p._tail = "\n\n"  # it ends with a blank line, which what the printer says next does not double
            self.p.out.flush()
            self._open, self._drawn = False, []
            show_cursor()

    def _tick(self) -> None:
        while not self._stop.wait(SPIN_EVERY):
            try:
                with self._lock:
                    self._redraw()
            except Exception:  # noqa: BLE001 - a fault of the drawing stops the clock, never the run
                return

    def _rows(self) -> int:
        if self._height is not None:
            return self._height()
        try:
            return os.get_terminal_size(self.p.out.fileno()).lines or 24
        except (OSError, ValueError, AttributeError):
            return 24

    def _redraw(self) -> None:
        if not self._open:
            return
        rows = self._frame(self.now(), final=False)
        room = max(self._rows() - 1, 1)
        rows = rows[-room:]  # a region taller than the screen shows its tail: the footer and the rows that fit
        self.p.out.write(self._unlive() + "\n".join(rows))
        self.p.out.flush()
        self._drawn, self._drawn_at = [visible_width(row) for row in rows], self.p.width()

    def _unlive(self) -> str:
        if not self._drawn:
            return ""
        return "\r\x1b[K" + "\x1b[A\x1b[K" * max(_climb(self._drawn, self._drawn_at, self.p.width()) - 1, 0)


def _narrowed(columns: list[int], room: int) -> list[int]:
    """columns narrowed, the widest first, so they fit in room, as far as each keeps two characters: a row's time
    shows however long its name or its words."""
    while sum(columns) > room and max(columns) > 2:
        widest = max(columns)
        columns = [min(n, widest - 1) for n in columns]
    return columns


def _about(line: str, key: str) -> str | None:
    """What line says of the work `key` names, past `<key>: ` or `<agent> on <key>: `, or None when it is about other
    work."""
    if line.startswith(f"{key}: "):
        return line[len(key) + 2:]
    head, on, rest = line.partition(f" on {key}: ")
    if on and " " not in head:
        return rest
    head, on, rest = line.partition(": ")
    if on and head.startswith(f"{key} on ") and " " not in head[len(key) + 4:]:
        return rest
    return None


def _words(line: str, width: int, cut_long: bool = False) -> list[str]:
    """line broken at a word so each piece fits width columns; a single word wider than that stands alone, or with
    `cut_long` is cut to fit, with an ellipsis."""
    if visible_width(line) <= width:
        return [line]
    if cut_long:
        return [cut(piece, width) for piece in _words(line, width)]
    pieces, piece = [], ""
    for word in line.split(" "):
        joined = f"{piece} {word}" if piece else word
        if piece and visible_width(joined) > width:
            pieces.append(piece)
            piece = word
        else:
            piece = joined
    return [*pieces, piece]


# ---- a first run -----------------------------------------------------------------------------------------------------

# The lines of a first run's `say` the screen shows in their own place, on a step or in the region: what the pass and
# discovery say as each step happens. Any other line is said as it comes.
SHOWN_ON_STEPS = ("stage ", "listed ", "read ", "proposed ", "failed ", "stopped ", "ran ")


def _records(n: int) -> str:
    return f"{thousands(n)} record{'' if n == 1 else 's'}"


def _sources(n: int) -> str:
    return f"{thousands(n)} source{'' if n == 1 else 's'}"


class FirstRunScreen:
    """A first run on a terminal, fed the first run's events.

    The sources are listed on the step `Listing sources`, with a sub-line for each source in name order that counts
    what it listed, 0 until it lists, which resolves to `Listed 239 records from 3 sources`, or with the warning mark
    and what failed. Discovery is a block in the region's Agents format, headed Discovery and then Discovery round 2:
    a row a curator by its id, its spinner and clock while it runs, then what it proposed, `proposed 18` or `proposed
    nothing`, what it spent and how long it took, or `budget reached`, or `did not finish` with why under it. The
    list is arranged on `Reviewing 12 proposals`, which resolves to `Reviewed 12 proposals`. An approval is recorded
    on `Recording 6 approvals`, which resolves to what it admitted.
    The build is the pass's region. `sources` are the workspace's sources,
    each counted from the start."""

    def __init__(self, printer: Printer, *, sources: list[str] | tuple[str, ...] = (), limit: int = 8,
                 now: Callable[[], float] | None = None, height: Callable[[], int] | None = None,
                 ticking: bool = True) -> None:
        self.p = printer
        self.sources = list(sources)
        self.limit = limit
        self._now, self._height, self._ticking = now, height, ticking
        self._lock = threading.RLock()
        self.reading: Step | None = None
        self.listed: dict[str, int] = {}  # what each source listed, as the listing goes
        self.failed: dict[str, str] = {}  # by source, the line of each whose check failed, with why
        self.read = 0  # the sources whose check ended done
        self.discovery: LiveProgress | None = None  # discovery's block, a group a round
        self.rounds = 0
        self.ended = False  # a curator's step resolved: what follows stands apart from them
        self.recording: Step | None = None
        self.arranging: Step | None = None
        self.region: LiveProgress | None = None
        self.building = False
        self.said: set[str] = set()  # the curators whose failure a step said
        self.lines_said: set[str] = set()  # and each such failure as the run's lines say it
        self.broken = ""  # why the live display stopped, after a fault of its own: the rest prints plain
        self.erased = False  # the list was drawn and left no line, so the screen stands as the printer left it
        self.handled: set[str] = set()  # the warnings a build's own region took, and those it showed
        self.threaded: set[str] = set()

    # -- the first run's events

    def __call__(self, event: Any) -> None:
        """Take one event of the first run. A fault of the drawing never reaches the run: the live display stops,
        says so once, and the run's lines print plain from then on."""
        if self.broken:
            return
        try:
            self._take(event)
        except Exception as error:  # noqa: BLE001 - the run goes on whatever the screen does
            self._break(error)

    def _break(self, error: BaseException) -> None:
        """Stop the live display after a fault of its own: no step or region draws again, and one line says so."""
        with self._lock:
            if self.broken:
                return
            self.broken = f"{type(error).__name__}: {error}"
            for step in (s for s in (self.reading, self.recording, self.arranging) if s is not None):
                step._stop()
            for region in (r for r in (self.discovery, self.region) if r is not None):
                region._stop.set()
                region._open = False
            self.p._steps, self.p._open = [], False
            show_cursor(True)
            self.reading, self.recording, self.arranging, self.region, self.discovery = None, None, None, None, None
        with contextlib.suppress(Exception):
            self.p.out.write(f"\nThe live display stopped ({shown(self.broken, NAME_CAP)}); the rest prints as plain "
                             "lines.\n")
            self.p.out.flush()

    def _take(self, event: Any) -> None:
        with self._lock:
            if event.stage == "build":
                self._build(event.kind == "start", event.why)
            elif self.building and event.stage in ("check", "distill", "compile", "agents"):
                self._region()(event)
            elif event.stage in ("read", "check"):
                self._read(event)
            elif event.stage == "discover":
                self._discover(event)
            elif event.stage == "approve":
                self._approve(event)
            elif event.stage == "arrange":
                self._arrange(event)

    def _read(self, event: Any) -> None:
        if event.stage == "read" and event.kind == "start":
            self.listed, self.failed, self.read = dict.fromkeys(self.sources, 0), {}, 0
            self.reading = self.p.step("Listing sources")
            self._counts()
        elif event.stage == "check" and self.reading is not None:
            if event.kind == "start":
                self.listed.setdefault(event.key, 0)
            elif event.kind == "count":  # what it has listed so far, after each page
                self.listed[event.key] = event.total
            elif event.kind == "end":
                self.listed[event.key] = event.total
                if event.mark == "failed":
                    self.failed[event.key] = f"{shown(event.key, NAME_CAP)}: {shown(event.why)}"
                else:
                    self.read += 1
            self._counts()
        elif event.stage == "read" and event.kind == "end" and self.reading is not None:
            step, self.reading = self.reading, None
            line = f"Listed {_records(event.total)} from {_sources(self.read)}"
            if self.failed:
                step.collapse(Mark.WARNING, self._fit(f"{line}; {'; '.join(self.failed.values())}"))
            elif event.total > 0:
                step.collapse(Mark.DONE, self._fit(line))
            else:
                step.clear()

    def _counts(self) -> None:
        if self.reading is not None:  # each line whole, wrapped at its spaces, as a failed source's can be long
            room = self.p.width() - 5  # past a sub-line's four spaces in, and the column a live line leaves free
            self.reading.lines(*(row for name, n in sorted(self.listed.items())
                                 for row in fold(self.failed.get(name) or f"{shown(name, NAME_CAP)}: {_records(n)}",
                                                 room, "  ")))

    def _discover(self, event: Any) -> None:
        if event.kind == "open":  # a round: its block under the last, headed Discovery, then Discovery round 2
            self.rounds += 1
            if self.discovery is None:
                self.discovery = LiveProgress(self.p, now=self._now, limit=self.limit, height=self._height,
                                              ticking=self._ticking, above=self.read > 0)
                self.discovery.groups = []
            muted = f"round {self.rounds}" if self.rounds > 1 else ""
            self.discovery.groups.append((self._round(), "Discovery", muted))
        elif event.kind == "start" and self.discovery is not None:
            self.discovery(replace(event, stage=self._round()))
            if not self.discovery._open:  # its first frame holds the row that opened it
                self.discovery.begin()
        elif event.kind == "end" and self.discovery is not None:
            mark = {"budget": "warning", "nothing": "done"}.get(event.mark, event.mark)
            text = {"budget": "budget reached", "failed": "did not finish"}.get(event.mark, event.text)
            self.discovery(replace(event, stage=self._round(), mark=mark, text=text))
            if event.mark == "failed":  # why sits under its row, muted and wrapped at its spaces
                self.said.add(event.key)
                self.lines_said.add(f"{event.text}: {event.why}")
            self.ended = True

    def _round(self) -> str:
        return "discover" if self.rounds <= 1 else f"discover {self.rounds}"

    def _fit(self, text: str) -> str:
        """A step's resolved words, which the step breaks at a space where they would pass the terminal's width."""
        return text

    def _approve(self, event: Any) -> None:
        if event.kind == "start":
            self.settle()
            self.p.line("")  # a blank line parts the approval from what stands above it, one, never two
            n = event.total
            self.recording = self.p.step("Recording your answer" if n == 0 else
                                         f"Recording {thousands(n)} approval{'' if n == 1 else 's'}")
        elif event.kind == "set aside":  # what the curators set aside, under the approval
            self.p.line(self.p.mark(Mark.QUIET) + " " + accent_commands(self.p.key, event.text))
        elif event.kind == "end" and self.recording is not None:
            step, self.recording = self.recording, None
            if event.mark != "done":  # nothing approved: the line that says so comes after
                step.clear()
                return
            step.lines(*(event.why.split("\n") if event.why else []))
            step.done(self._fit(shown(event.text, NAME_CAP)))

    def _arrange(self, event: Any) -> None:
        n = f"{thousands(event.total)} proposal{'' if event.total == 1 else 's'}"
        if event.kind == "start":
            self.settle()  # discovery's block ends above it
            self.arranging = self.p.step(f"Reviewing {n}")
        elif self.arranging is not None:
            step, self.arranging = self.arranging, None
            step.done(f"Reviewed {n}")

    def _build(self, start: bool, said: str = "") -> None:
        if start:
            self.settle()
            self.building = True
            self._region()
            return
        self.building = False  # the region stays, to take the pass's warnings under their rows as the run ends
        if said and self.region is not None:  # this build's own warnings go under its own rows, once: a later
            lines = said.split("\n")         # build's region, or the run's end, does not take them again
            self.threaded |= self.region.thread([line for line in lines if line not in self.handled])
            self.handled.update(lines)

    def list_shown(self) -> None:
        """A list or a question was shown: what it left stands past the printer, so the printer's blank line is said
        afresh. A drawn list leaves nothing."""
        if not self.erased:
            self.p._tail = ""
        self.erased = False

    def _region(self) -> LiveProgress:
        """The build's region, opened as its first event comes, or again after a question took the screen."""
        if self.region is None:
            self.region = LiveProgress(self.p, now=self._now, limit=self.limit, height=self._height,
                                       ticking=self._ticking, above=True)
            self.region.begin()
        return self.region

    def _close(self) -> None:
        if self.region is not None:
            self.region.finish()
            self.region = None

    # -- the lines said, and questions

    def say(self, line: str) -> None:
        """A line the first run says: one a step or the region shows in its place goes there; any other is said
        now, in the region while the build runs, or above the live steps."""
        if self.broken:  # the live display stopped: every line prints plain, as it lands
            print(line, file=self.p.out, flush=True)
            return
        if line.startswith(SHOWN_ON_STEPS):
            return
        try:
            with self._lock:
                if (region := self.region or self.discovery) is not None and region._open:
                    region.say(line)
                else:
                    self.p.line(line)
        except Exception as error:  # noqa: BLE001 - the run goes on whatever the screen does
            self._break(error)
            print(line, file=self.p.out, flush=True)

    def settle(self) -> None:
        if self.broken:
            return
        try:
            self._settle()
        except Exception as error:  # noqa: BLE001 - the run goes on whatever the screen does
            self._break(error)

    def _settle(self) -> None:
        """Leave the screen to a question, the list or a line of its own: each step still live goes, with no line,
        and the region is drawn a last time. What comes next stands apart from the curators' steps by a blank line."""
        with self._lock:
            for step in (s for s in (self.reading, self.recording, self.arranging) if s is not None):
                step.clear()
            self.reading, self.recording, self.arranging = None, None, None
            if self.discovery is not None:
                self.discovery.finish()
                self.discovery = None
            self._close()
            if self.ended:
                self.p.line("")
                self.ended = False

    def finish(self) -> None:
        """End the first run's screen: whatever is still live goes, as `settle` leaves it."""
        self.settle()
        self.building = False

    def shown_keys(self) -> set[str]:
        """The work whose failure the screen said on its own line: each curator a step said failed."""
        return set(self.said)

    def close(self, lines: list[str]) -> set[str]:
        """End the screen as the run ends, `lines` the pass's warnings, threaded under their rows in the region's
        last frame; give those the screen showed, which need not be said again."""
        try:
            with self._lock:
                new = [line for line in lines if line not in self.handled]
                threaded = self.region.thread(new) if self.region is not None else set()
            self.finish()
            return threaded | self.threaded
        except Exception as error:  # noqa: BLE001 - the run goes on whatever the screen does
            self._break(error)
            return set()
