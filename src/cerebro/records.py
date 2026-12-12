"""First-party records: what people tell the workspace, the proposals agents and people file, and how both are decided.

A tell is kept whole as a record, since it has no other copy, and then gives facts, proposals, both, or neither, each
citing it. It writes no article and no front matter: inputs are append-only, and only a run writes an article.

- **Sorting.** A tell sent with no `as` and no `kind` is sorted sentence by sentence through the decision model, its
  words handed over as data: what states something becomes facts, and what asks for a change becomes a proposal. A
  sentence the sort cannot place, or a tell with no decision model to sort it, writes nothing, and the reply asks for
  it again with `as`, `kind` and `target`.
- **Facts.** The facts layer draws a told record's facts once the tell has answered, which the tell's target reads, so its next run is due. The record waits on `RETRY` until its facts land, under a claim that keeps two processes from extracting it.
- **The proposals log.** A proposal is a row of the store's `proposals` log, and its state is its latest row by id: a
  decision is a new row, never an edit. A caller's is accepted as it is filed, and any other waits for a caller.
- **Applying.** An accepted admit, edit, archive, merge or split is applied at once, through `curate.apply`, the
  one place articles change, when its collection's curator filed it, so it states the act in full. Any other asks for
  judgment, as a tell's does: its collection's curator carries it out on its next run, and it reads `applied` empty
  until then. A retract
  takes back a fact or a record here. An instruction, and an expire marking a document out of date, are the accepted
  row alone, which the writers and `expiry` read.
- **Taking back.** `retract` withdraws a told record or a fact, with the record's facts and the rows that cite it and
  were not applied, or an accepted proposal not carried out yet. An applied row stands, and the reply says what
  undoes it. The record itself stays kept.
- **Who is asking.** A caller decides any waiting row and takes back anything, and a source only what it said itself.
  An agent tells no fact and gives no instruction, and decides only the rows its file gives it. An app decides none,
  and neither takes back what a caller said. A source tells nothing. Each refusal is one line.
"""

from __future__ import annotations

import json
import logging
import os
import re
import socket
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import prompts
from .article import Article, Identity, fields, made_by_its_agent
from .budget import Stopped, under
from .caller import KIND_WORDS, Caller, check_caller, describe
from .clock import Clock, stamp, system_clock
from .connector import Record
from .errors import CerebroError
from .identity import follow, redirects
from .models import DECISION_MAX_BYTES, DEFAULTS, Answer, Choice, Decider, DecisionError, ModelSpec, Question, YesNo
from .store import Store, StoreBusy, StoreError, own_key

if TYPE_CHECKING:
    from collections.abc import Callable

    from .budget import Ledger
    from .facts import Extraction, Fact

__all__ = [
    "CLAIMED",
    "KINDS",
    "MAX_DECIDE",
    "RETRY",
    "SORT_LAYER",
    "TOLD",
    "TRIED",
    "Claimed",
    "DecideResult",
    "Decision",
    "Gone",
    "InputError",
    "NotAllowed",
    "NothingStands",
    "Proposal",
    "RetractResult",
    "Review",
    "TellResult",
    "decide",
    "decided_by_caller",
    "extract_told",
    "finish_retracts",
    "instructions_on",
    "proposal_from",
    "proposals",
    "propose",
    "retract",
    "retracted_records",
    "review",
    "sentences",
    "set_by",
    "settle_told",
    "tell",
    "told_extracting",
    "told_landed",
    "told_waiting",
    "was_retracted",
]

KINDS = ("article.instruct", "article.admit", "article.edit", "article.archive", "article.merge", "article.split",
         "fact.retract", "record.retract", "record.expire")
RETRACTS = ("fact.retract", "record.retract")
APPLIES = ("article.admit", "article.edit", "article.archive", "article.merge",
           "article.split")  # rows that change articles, through `curate.apply`
WAITING, ACCEPTED, REJECTED, WITHDRAWN = "waiting", "accepted", "rejected", "withdrawn"
TOLD = "tell"  # the source a told record is kept under


class InputError(CerebroError, ValueError):
    """A tell, a decide, or a retract that cannot be answered as given. The message says what to send instead."""


class NotAllowed(CerebroError, PermissionError):
    """The caller may not do what it asked: an agent telling a fact, or taking back what a person said."""


class NothingStands(InputError):
    """A retract of something already taken back. Nothing is written."""


class Claimed(CerebroError):
    """A told record's extraction is under way in a process that lives: another must not start it again. `until` is
    when its claim lapses, or "" when the record waits for no extraction now."""

    def __init__(self, message: str, until: str = "") -> None:
        super().__init__(message)
        self.until = until


class Gone(CerebroError, LookupError):
    """An article an accepted row names is gone, so nothing is left to apply and the row is withdrawn."""


@dataclass
class Proposal:
    """An ask that lands or waits for its owner: an admit, an archive, a merge, an instruction, and the like.

    `payload` holds what the ask needs, such as the keys of an admit or the article a merge folds in (`with`). `cites`
    names what it rests on, a told record first. The
    decision, once made, is `status` with who decided, when, and why, and `applied` says what an accept changed.
    """

    id: str
    kind: str
    target: str
    by: Caller
    at: str
    payload: dict[str, Any] = field(default_factory=dict)
    cites: list[str] = field(default_factory=list)
    reason: str = ""
    status: str = WAITING
    decided_by: Caller | None = None
    decided_at: str = ""
    decision_reason: str = ""
    applied: dict[str, Any] = field(default_factory=dict)


@dataclass
class Decision:
    """One entry of a `decide`: a proposal's id, and the reason, if one is given."""

    id: str
    reason: str = ""


@dataclass
class TellResult:
    """What a tell kept and gave: its record's id, the proposals it filed, the parts handed back, and a line for each
    thing worth saying, such as what an accepted proposal changed. Its facts come out after it answers."""

    record: str | None
    proposals: list[str] = field(default_factory=list)
    returned: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class DecideResult:
    """Each id's answer: `decided`, `already decided`, `unknown`, `not yours to decide`, `failed`, or `not decided`
    when another id of the call was not, and a line for each that says what happened."""

    answers: dict[str, str] = field(default_factory=dict)
    notes: dict[str, str] = field(default_factory=dict)


@dataclass
class RetractResult:
    """What a retract took back: the id asked for, what it withdrew, the kind of row it filed and that row's id, a
    line for each applied row that stands, with what undoes it, and a line for each other thing worth saying."""

    id: str
    withdrew: list[str] = field(default_factory=list)
    kind: str = ""
    proposal: str = ""
    stands: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class Review:
    """One proposal waiting for a person: the row, what accepting it would change, and why it was asked."""

    proposal: Proposal
    change: str
    why: str
    title: str = ""  # the plain name of the record an expire names
    answered: list[str] = field(default_factory=list)  # the proposals that cite it
    resolves: list[Proposal] = field(default_factory=list)  # the waiting proposals it cites, which its yes settles


# -- the proposals log ----------------------------------------------------------------------------------------------

def _who(value: Any) -> Caller | None:
    if isinstance(value, dict) and "name" in value:
        return Caller(str(value["name"]), str(value.get("kind", "agent")))
    if isinstance(value, str) and value:
        return Caller(value, "person" if value == "you" else "agent")
    return None


def _kind(kind: str) -> str:
    """A kind as the log keeps it: `admit` is `article.admit`, `expire` is `record.expire`, and an unknown kind stays
    as written."""
    plain = kind.strip().lower()
    if plain == "expire":
        return "record.expire"
    return f"article.{plain}" if f"article.{plain}" in KINDS else plain


def _kind_of(data: dict[str, Any]) -> str:
    return _kind(str(data.get("kind", "")))


def _status_of(data: dict[str, Any]) -> str:
    return str(data.get("status") or WAITING)


def proposal_from(data: dict[str, Any]) -> Proposal:
    """A proposal from its latest row, which may hold fewer fields."""
    by = _who(data.get("by")) or Caller("", "agent")
    return Proposal(id=str(data["id"]), kind=_kind_of(data), target=str(data.get("target", "")),
                    by=by, at=str(data.get("at", "")), payload=dict(data.get("payload") or {}),
                    cites=[str(c) for c in data.get("cites") or []],
                    reason=str(data.get("reason", "")), status=_status_of(data),
                    decided_by=_who(data.get("decided_by")), decided_at=str(data.get("decided_at", "")),
                    decision_reason=str(data.get("decision_reason", "")),
                    applied=dict(data.get("applied") or {}))


def proposals(store: Store, status: str | None = None, kind: str | None = None) -> list[Proposal]:
    """Every proposal at its latest row, oldest first, or those of one status, or of one kind: a row is read as a
    proposal only once it is kept."""
    return [proposal_from(row.data) for row in store.latest("proposals")
            if (status is None or _status_of(row.data) == status) and (kind is None or _kind_of(row.data) == kind)]


def propose(store: Store, proposal: Proposal) -> Proposal:
    """File a proposal as it stands, or record its new state: either way one new row of the `proposals` log. Gives
    the proposal as the row keeps it."""
    return proposal_from(store.append("proposals", asdict(proposal)).data)


def _proposal(store: Store, id: str) -> Proposal | None:
    """The proposal `id` at its latest row, or None."""
    return next((p for p in proposals(store) if p.id == id), None)


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _path(id: str) -> str:
    return id.strip().removeprefix("articles/").removesuffix(".md")


SLUG_MOST = 80  # the longest file name a slug gives


def _slug(name: str) -> str:
    """The file name a name gives: its letters of any script and its
    digits, in lower case, each run of anything else one dash, at most 80 long. Each letter is lowered on its own,
    one letter for one, so `İ` is `i`."""
    return _form(name)[:SLUG_MOST].rstrip("-")


def _form(name: str) -> str:
    out, dash = [], False
    for c in (letter.lower()[:1] for letter in name):
        if c.isalpha() or c.isdecimal():
            if dash and out:
                out.append("-")
            out.append(c)
            dash = False
        else:
            dash = True
    return "".join(out)


def _article(store: Store, target: str | None) -> Article | None:
    """The article a target names: by id or path, else by a title only one article has."""
    if not target or not target.strip():
        return None
    found = store.article(_path(target))
    if found is None and len(named := store.named(target.strip())) == 1:
        found = store.article(named[0])
    return found


def _admitted(target: str, payload: dict[str, Any]) -> tuple[str, str, str]:
    """The id, collection, and title an admit names: `things/a-thing`, or `things/A Thing` by its name."""
    collection, _, name = _path(target).rpartition("/")
    slug, collection = _slug(name), "/".join(_slug(part) for part in collection.split("/"))
    if not collection or not slug or "" in collection.split("/"):
        raise InputError(f"admit of {target!r} names no article: give its collection and name, as things/a-thing")
    title = str(payload.get("title") or (name if name != slug else ""))
    return f"{collection}/{slug}", collection, title


def _refuse_secret(store: Store, id: str, name: str = "", keys: dict[str, list[str]] | None = None,
                   error: type[CerebroError] = InputError) -> None:
    """Refuse, as `error`, an admit of a new article whose id would hold a value the secrets store keeps, or whose
    `name` holds one or the mark a mask left of one, and an admit or an edit with such `keys`, as
    `_refuse_secret_key` reads them: the store keeps such a name masked, and two names that mask alike would be one
    article's."""
    from .secrets import MARK  # here: the secrets module reads source files, which load this one

    mask = store.masks() if store.masks is not None else None
    if mask is not None and (store.masks(slug=_slug)(id) != id or MARK in mask(name)) and store.article(id) is None:
        raise error(f"admit into {id.rpartition('/')[0]}: its name holds a value the secrets store keeps, which "
                    "its article's id would hold, so nothing is admitted: give a name without the value, or "
                    "change the stored value")
    _refuse_secret_key(store, id.rpartition("/")[0], keys, error)


def _refuse_secret_key(store: Store, collection: str, keys: dict[str, list[str]] | None,
                       error: type[CerebroError]) -> None:
    """Refuse, as `error`, `keys` of `collection` one of which holds a value the secrets store keeps or the mark a
    mask left of one, as a curator's call or a held record gives it: the store keeps such a key masked, and two keys
    that mask alike would bind one article, so this comes before anything a key binds is looked for."""
    from .secrets import MARK  # here: the secrets module reads source files, which load this one

    mask = store.masks() if store.masks is not None else None
    if mask is not None and (key := next((k for k, vs in (keys or {}).items()
                                          if any(MARK in mask(v) for v in vs or [])), "")):
        raise error(f"{collection}: its {key} key holds a value the secrets store keeps, which its article's keys "
                    "would hold, so nothing of it lands: change the stored value")


# -- who may do what ------------------------------------------------------------------------------------------------

OWNER = Caller("you", "person")  # the workspace's owner at its terminal: no token may take this name


def _may_decide(store: Store, caller: Caller, proposal: Proposal, root: Path | None = None) -> bool:
    """A caller decides any waiting row, and a curator, by its file under the workspace's `root`, the rows of its
    collection `curate.may_answer` gives it: an app and a source decide nothing."""
    if caller.kind != "agent" or root is None:
        return caller.kind == "person"
    from .agent import AgentFileError, load_agent  # imported here: agent files are read only for this
    from .curate import cited, for_a_person, may_answer

    try:
        agent = load_agent(root / "agents" / f"{caller.name}.md", root / "agents")
    except (AgentFileError, OSError):
        return False
    waiting = proposals(store, WAITING)
    return agent.role == "curator" and may_answer(agent, proposal, cited(waiting) | for_a_person(store, waiting))


def _reaches(caller: Caller, by: Caller | None) -> bool:
    """Whether a caller may take back what `by` said: a caller anything, a source only what it said itself, and an
    agent or an app nothing a caller said."""
    if caller.kind == "person":
        return True
    if caller.kind == "source":
        return by == caller
    return by is None or by.kind != "person"


def _may_tell(caller: Caller, lane: str, kind: str | None) -> None:
    """Refuse what a caller may not tell, one part at a time: an agent tells no fact, and only a caller gives an
    instruction."""
    if lane == FACT and caller.kind == "agent":
        raise NotAllowed(f"tell: {caller.name} is an agent, and an agent's tell files proposals only: send as: "
                         "proposal with a kind, and cite the fact")
    if kind == "article.instruct" and caller.kind != "person":
        raise NotAllowed("instruct is for a caller: say what you want changed in prose and cite the fact")


def _may_take_back(store: Store, extraction: Extraction | None, caller: Caller, id: str, verb: str) -> Said:
    """What `id` names, as `_said_by` gives it, once the caller may take it back: `retract` and a told retract refuse
    alike, each in its own `verb`'s name."""
    found = _said_by(store, extraction, id)
    what, by, _ = found
    if what and not _reaches(caller, by):
        said = describe(by) if by is not None else "a source"
        raise NotAllowed(f"{verb}: {caller.name} is {KIND_WORDS.get(caller.kind, caller.kind)}, and {id} was said "
                         f"by {said}: only a caller, or the one that said it, can take it back")
    return found


# -- applying an accepted row ---------------------------------------------------------------------------------------

def instructions_on(store: Store, article: str) -> list[Proposal]:
    """The instructions that stand on an article for its writers, oldest first: each accepted one a person or an
    outside agent gave it, and the one a curator's admit gave it, which a person's takes the place of."""
    return [p for p in proposals(store, ACCEPTED, "article.instruct") if p.target == article]


def set_by(store: Store, article: str) -> list[str]:
    """Who set each part of an article, and when, as its curator is shown it: its title, each key, its aliases, its
    links and each instruction that stands, from the newest accepted act that set it, a caller first when the act
    carried out a caller's ask."""
    rows = proposals(store, ACCEPTED)
    by_id, said = {p.id: p for p in rows}, {}
    for p in rows:
        parts = p.applied.get("set") if p.applied.get("article") == article else (
            p.applied.get("set_into") or {}).get(article)
        if p.kind in APPLIES and parts:
            who = p.by if p.by.kind == "person" else next(
                (q.by for id in p.cites if (q := by_id.get(id)) is not None and q.by.kind == "person"), p.by)
            for part in parts:
                if part != "instructions":
                    said[part] = f"{who.name}, {str(p.applied.get('at') or p.decided_at)[:10]}"
    lines = [f"{part.replace('identity:', 'key ')} set by {who}" for part, who in said.items()]
    return lines + [f"instructions set by {p.by.name}, {p.decided_at[:10]}" for p in instructions_on(store, article)]


def _apply(store: Store, extraction: Extraction | None, proposal: Proposal, at: str) -> tuple[dict[str, Any], str]:
    """Make the change an accepted row asks for, and say what it did. An admit, an archive, a merge or a split goes
    to `curate.apply`, the one place articles change, and a retract takes back what it names."""
    from .curate import apply  # imported here: curate runs its agents through compile and lookup, which reach here

    kind, target = proposal.kind, proposal.target
    if kind in APPLIES:
        return apply(store, proposal, at)
    if kind in RETRACTS:
        withdrew, _ = _take_back(store, extraction, proposal, _said_by(store, extraction, target))
        return {"at": at, "withdrew": withdrew}, f"Withdrew {', '.join(withdrew)}."
    if kind == "article.instruct":
        if proposal.by.kind == "person":
            for row in proposals(store, ACCEPTED, "article.instruct"):  # a caller's word takes a curator's place
                if row.target == target and row.by.kind == "agent":
                    propose(store, replace(row, status=WITHDRAWN, decided_by=proposal.by, decided_at=at,
                                           decision_reason=f"{proposal.id}, a caller's instruction, took its "
                                                           "place"))
        return {}, f"{target} carries the instruction for its writers from their next run."
    if kind == "record.expire":
        from .expiry import snapshot  # imported here: expiry reads the proposals log through this module

        covered = snapshot(store, extraction, proposal)
        if covered.get("stood_down"):
            return covered, (f"{target} changed after the expire and the facts it cited no longer hold, so accepting "
                             "it changes nothing.")
        proposal.payload = {**proposal.payload, "revision": covered["revision"]}
        return covered, (f"{target} is marked out of date as it stands: its facts are shown marked to every reader "
                         "until it changes, and retract with this id takes the mark back.")
    raise InputError(f"proposal {proposal.id} has kind {kind!r}, which is not one of {', '.join(KINDS)}: reject it")


# -- taking back ----------------------------------------------------------------------------------------------------

UNDO = {"article.admit": "archive it to take it out of the working set again",
        "article.edit": "edit it to put back what it changed",
        "article.archive": "admit it to bring it back",
        "article.merge": "split the article merged away to bring it back",
        "article.split": "merge the two articles again"}


def decided_by_caller(proposal: Proposal) -> bool:
    """Whether a caller decided `proposal`, and not a curator, an agent or an app."""
    return (proposal.decided_by or proposal.by).kind == "person"


def retracted_records(store: Store) -> dict[str, tuple[str, str]]:
    """When the latest accepted `record.retract` of each record it names was decided, and when the latest a caller
    decided was, or "" when no caller decided one, by record id."""
    found: dict[str, tuple[str, str]] = {}
    for p in proposals(store, ACCEPTED, "record.retract"):
        latest, by_caller = found.get(p.target, ("", ""))
        found[p.target] = (max(latest, p.decided_at), max(by_caller, p.decided_at if decided_by_caller(p) else ""))
    return found


def _taken_back(by: Caller, kept: str, latest: str, by_caller: str) -> bool:
    """Whether a record's retracts take back what `by` kept at `kept`: what was kept at or before the latest of them,
    and, once a caller retracted the record, all that no caller made, since a caller's decision outranks an app's or
    an agent's. Times go to the second, so what is kept in a retract's own second is taken back."""
    return kept <= latest or (bool(by_caller) and by.kind != "person")


def was_retracted(record: Record, retracted: dict[str, tuple[str, str]]) -> bool:
    """Whether the retracts `retracted_records` gives took back this revision of `record`, as `_taken_back` says."""
    return record.id in retracted and _taken_back(record.by, record.at, *retracted[record.id])  # type: ignore[arg-type]


Said = tuple[str, Caller | None, "Record | Fact | None"]  # what an id names, who said it, and the thing


def _said_by(store: Store, extraction: Extraction | None, id: str) -> Said:
    """What an id names, `record` or `fact`, who said it, and the record or the fact, or ("", None, None) for
    nothing."""
    if (record := store.record(id)) is not None:
        return "record", record.by, record
    found = extraction.facts(ids=[id]) if extraction is not None else []
    if found:
        record = store.record(found[0].record)
        return "fact", record.by if record is not None else None, found[0]
    return "", None, None


def _take_back(store: Store, extraction: Extraction | None, proposal: Proposal,
               said: Said) -> tuple[list[str], list[str]]:
    """Withdraw the record or the fact an accepted retract names, as `_said_by` read it, and give what was withdrawn
    and a line for each applied row that stands. A record's facts, and its unapplied rows that cite it, go with it.
    Raises `NothingStands` when nothing is left."""
    id, at = proposal.target, proposal.decided_at
    what, by, thing = said
    if what == "fact":
        fact = thing
        if fact is None or fact.status == "retracted":  # type: ignore[union-attr]
            raise NothingStands(f"retract: fact {id} is retracted already: query facts for those that stand")
        extraction.retract(id)  # type: ignore[union-attr]
        return [id], []
    if what != "record":
        raise InputError(f"retract: nothing has the id {id!r}: pass a fact's fact_ id, a record's "
                         "r_ id as tell gave it, or an accepted proposal's p_ id")
    if id in (store.state(RETRY) or []):  # taken back before its facts came out: no pass extracts it now
        with store.exclusive():
            store.set_state(RETRY, [w for w in store.state(RETRY) or [] if w != id])
            if id in (tried := store.state(TRIED) or []):
                store.set_state(TRIED, [w for w in tried if w != id] or None)
            claims = store.state(CLAIMED) or {}
            if id in claims and not _lives(claims[id], datetime.fromisoformat(at)):  # its facts are retracted below
                store.set_state(CLAIMED, {k: v for k, v in claims.items() if k != id})
    withdrew: list[str] = []
    taken, kept = retracted_records(store), thing
    first_by_caller = decided_by_caller(proposal) and not taken.get(id, ("", ""))[1]  # it holds back later saves
    if first_by_caller or not was_retracted(kept, taken):  # type: ignore[arg-type]
        propose(store, proposal)  # filed before its facts are read: a pass that saves them later sees it as it checks
        withdrew.append(id)
    if extraction is not None and kept.source == TOLD:  # type: ignore[union-attr]
        withdrew += _revoke(extraction, id)
    elif extraction is not None:
        for fact in extraction.facts(source=kept.source, record=id, latest=False):  # type: ignore[union-attr]
            if _taken_back(by, fact.at, at, at if decided_by_caller(proposal) else ""):  # type: ignore[arg-type]
                extraction.retract(fact.id)
                withdrew.append(fact.id)
    stands: list[str] = []
    for row in proposals(store):
        if id not in row.cites or row.status in (REJECTED, WITHDRAWN) or row.kind in RETRACTS:
            continue
        if row.applied and row.kind in APPLIES:
            stands.append(f"{row.id} {row.kind.partition('.')[2]} of {row.target} was applied and stands: "
                          f"{UNDO[row.kind]}")
            continue
        propose(store, replace(row, status=WITHDRAWN, decided_at=at, decision_reason=f"its record {id} was retracted"))
        withdrew.append(row.id)
    if not withdrew:
        raise NothingStands(f"retract: nothing stands on {id}: it is taken back already")
    return withdrew, stands


def retract(store: Store, extraction: Extraction | None, caller: Caller, id: str, reason: str = "", *,
            clock: Clock = system_clock) -> RetractResult:
    """Take back a told record, a fact, an accepted expire, or an accepted proposal its curator has not carried out
    yet, by its id, with a reason, and say what was withdrawn.
    The row that records it, a `record.retract` or a `fact.retract`, is filed accepted in the caller's name."""
    check_caller(caller)
    id = (id or "").strip()
    if not id:
        raise InputError("retract needs an id: pass a fact's fact_ id, a record's r_ id, or an accepted proposal's p_ id")
    told_landed(store, record=id)  # its facts under way here come out first, so it withdraws them whatever the timing
    row = _proposal(store, id)
    if row is not None and row.kind == "record.expire":
        return _take_back_expire(store, caller, row, reason, stamp(clock()))
    if row is not None and row.kind in APPLIES:
        return _take_back_accepted(store, caller, row, reason, stamp(clock()))
    said = _may_take_back(store, extraction, caller, id, "retract")
    what = said[0]
    at = stamp(clock())
    row = Proposal(_new_id("p"), "record.retract" if what == "record" else "fact.retract", id, caller, at,
                   cites=[id] if what == "record" else [], reason=reason, status=ACCEPTED, decided_by=caller,
                   decided_at=at, decision_reason=reason)
    try:
        withdrew, stands = _take_back(store, extraction, row, said)
    except Exception as error:
        if _proposal(store, row.id) is not None:
            raise CerebroError(_partway(id, row.kind, error)) from error
        if what == "fact" and not isinstance(error, NothingStands):  # the facts layer's own error: nothing was filed
            raise CerebroError(f"retract: {id} still stands: withdrawing it failed ({error}). Retract it "
                               "again.") from error
        raise
    propose(store, replace(row, applied={"at": at, "withdrew": withdrew}))
    return RetractResult(id, withdrew, row.kind, row.id, stands)


def _partway(id: str, kind: str, error: BaseException) -> str:
    """What a caller is told of a retract that is filed but whose take-back stopped, which the next pass finishes."""
    if kind == "fact.retract":
        return f"retract: {id} is retracted, but withdrawing it failed ({error}). The next pass withdraws it."
    return f"retract: {id} is retracted, but withdrawing what it gave stopped partway ({error}). The next pass " \
           "withdraws the rest."


def finish_retracts(store: Store, extraction: Extraction, at: str) -> tuple[dict[str, list[str]], dict[str, str]]:
    """Finish each accepted retract of a record or a fact whose take-back stopped partway, as one whose withdrawal
    raised or whose process ended before it filed what it withdrew: withdraw what still stands of what it took back,
    and file its row as applied, so no retract stays half done. Gives the facts withdrawn, by the id each retract
    names, and a line for each whose retract failed again, which the next pass tries again."""
    withdrawn: dict[str, list[str]] = {}
    failed: dict[str, str] = {}
    for row in proposals(store, ACCEPTED):
        if row.kind not in RETRACTS or row.applied:
            continue
        try:
            kept = store.record(row.target)  # None for a fact's retract
            standing = {f.id for f in extraction.facts(source=kept.source, record=row.target, latest=False)} \
                if kept is not None else {row.target}
            withdrew, _ = _take_back(store, extraction, row, _said_by(store, extraction, row.target))
        except NothingStands:
            withdrew = []
        except Exception as error:  # noqa: BLE001 - its row stays unapplied, and the rest go on
            failed[f"retract of {row.target}"] = f"{type(error).__name__}: {error}. The next pass tries again."
            continue
        propose(store, replace(row, applied={"at": at, "withdrew": withdrew}))
        if gone := [id for id in withdrew if id in standing]:
            withdrawn[row.target] = gone
    return withdrawn, failed


def _take_back_accepted(store: Store, caller: Caller, row: Proposal, reason: str, at: str) -> RetractResult:
    """Take back an accepted admit, edit, archive, merge or split its curator has not carried out yet: its row again,
    withdrawn. One carried out stands, and the refusal says what undoes it."""
    if caller.kind != "person":
        raise NotAllowed(f"retract: {caller.name} is {KIND_WORDS.get(caller.kind, caller.kind)}, and {row.id} is "
                         "accepted: only a caller can take back a yes")
    with store.exclusive():
        row = next(p for p in proposals(store) if p.id == row.id)
        if row.status == WAITING:
            raise InputError(f"retract: {row.id} waits for a caller: reject it with decide, or cerebro review")
        if row.status != ACCEPTED:
            raise NothingStands(f"retract: {row.id} is {row.status}, so nothing stands to take back")
        if row.applied:
            raise InputError(f"retract: {row.id} was carried out and stands: {UNDO[row.kind]}")
        propose(store, replace(row, status=WITHDRAWN, decided_by=caller, decided_at=at,
                               decision_reason=reason.strip() or f"taken back by {caller.name}"))
    return RetractResult(row.id, [row.id], row.kind, row.id,
                         notes=[f"Took back {row.id}: its curator does not carry it out."])


def _take_back_expire(store: Store, caller: Caller, row: Proposal, reason: str, at: str) -> RetractResult:
    """Take back an accepted expire: its row again, withdrawn, so its document's facts count as before. A caller
    decides an expire, so only a caller takes one back."""
    if caller.kind != "person":
        raise NotAllowed(f"retract: {caller.name} is {KIND_WORDS.get(caller.kind, caller.kind)}, and {row.id} is an "
                         "expire, which a caller decides: ask a caller to take it back")
    with store.exclusive():
        row = next(p for p in proposals(store) if p.id == row.id)
        if row.status == WAITING:
            raise InputError(f"retract: {row.id} waits for a caller: reject it with decide, or cerebro review")
        if row.status != ACCEPTED:
            raise NothingStands(f"retract: {row.id} is {row.status}, so no mark stands to take back")
        propose(store, replace(row, status=WITHDRAWN, decided_by=caller, decided_at=at,
                               decision_reason=reason.strip() or f"taken back by {caller.name}",
                               applied={**row.applied, "taken_back": at}))
    return RetractResult(row.id, [row.id], row.kind, row.id,
                         notes=[f"Took back {row.id}: {row.target} counts as current again."])


# -- sorting a tell into what it states and what it asks ------------------------------------------------------------

# The sorting of a tell sent with no `as` and no `kind`. A sentence is a fact part when the decision model gives its
# yes at FACT_LINE or above, and a proposal part when it picks a change at ASK_LINE or above: both, when both. An
# answer from UNSURE up to its line hands the sentence back whole, so none is half guessed, but for an unsure fact
# beside a sure ask, where the ask wins. Under UNSURE an answer counts as no. A sort reads at most `MAX_PARTS`
# sentences, a few decision calls, and hands the rest back.
MAX_PARTS = 100
SORT_LAYER = "extraction"  # the ledger layer a sort's calls count toward: it decides which words become facts
FACT_LINE, ASK_LINE, UNSURE = 0.6, 0.6, 0.4
FACT, SEVERAL, OTHER, NONE = "fact", "several", "other", "none"
ASKS = {  # the changes a sorted sentence may ask for, each with what it means; the retracts go through retract
    "article.instruct": "asks how this article reads from now on: what to leave out, what to call someone, what to lead "
                        "with, including when it names a part of the article",
    "article.admit": "asks to bring this article into the wiki's working set, or back into it",
    "article.edit": "asks to add, fix or take off a key of this article, or a link between it and another article",
    "article.archive": "asks to close or retire this article now",
    "article.merge": "asks to treat this article and another it names as one thing, now",
    "article.split": "asks to undo a merge of this article, now",
    SEVERAL: "asks for two or more different changes in the one sentence",
    OTHER: "asks for a change to an article other than this one",
    NONE: "asks for no change, as when it only describes",
}
FACT_QUESTION = "Sentence {}: does it describe the world, something that happened or is so?"
ASK_QUESTION = "Sentence {}: what change to the wiki does it ask for, if any?"
SENTENCE_END = re.compile(r"\n|[.!?][\"')\]]*(?=\s|$)")


@dataclass
class _Part:
    """A sentence of a sorted tell, where it sits in the text, and what it became: a fact, a kind of proposal, or
    nothing, with the line that hands it back."""

    start: int
    end: int
    text: str
    kind: str = ""
    line: str = ""


class _Unsorted(CerebroError):
    """A tell the sort did not read: its cap is spent, or its call failed. Nothing of it is kept, and the reply asks
    for it again with `as`."""


def sentences(text: str) -> list[tuple[int, int]]:
    """Cut text into sentences, each `text[start:end]` with no white space at either end. One ends at a line break,
    or at a period, an exclamation or a question mark before white space or the end, with any closing quote or
    bracket after it. A period after an abbreviation or an initial ends nothing."""
    from .ground import abbreviated  # grounding imports this module through gather: its rule loads here
    out: list[tuple[int, int]] = []
    start = 0
    for match in SENTENCE_END.finditer(text):
        if match[0].startswith(".") and abbreviated(text[start:match.start()]):
            continue
        _trimmed(out, text, start, match.start() if match[0] == "\n" else match.end())
        start = match.end()
    _trimmed(out, text, start, len(text))
    return out


def _trimmed(out: list[tuple[int, int]], text: str, start: int, end: int) -> None:
    piece = text[start:end]
    if piece.strip():
        out.append((start + len(piece) - len(piece.lstrip()), start + len(piece.rstrip())))


def _material(contract: str, article: Article | None, collection: str, said: dict[str, str]) -> dict[str, Any]:
    """The `state` of a sort's request: the contract, what the tell is about, and its sentences by id. The tell's
    words sit in `sentences` alone, as data: no question's instructions ever hold them."""
    state: dict[str, Any] = {"contract": contract}
    if collection:
        state["collection"] = collection
    if article is not None:
        state["article"] = article.identity.title or article.identity.id
        state["fields"] = sorted(fields(article))  # as the system reads them: no writer's value of a protected field
    state["sentences"] = [{"id": id, "text": words} for id, words in said.items()]
    return state


def _questions(ids: list[str]) -> dict[str, Question]:
    """Two questions for each sentence, which name it by its id alone: does it describe the world, and what change
    does it ask for."""
    asked: dict[str, Question] = {}
    for id in ids:
        asked[f"{id}.fact"] = YesNo(FACT_QUESTION.format(id))
        asked[f"{id}.ask"] = Choice.of(ASK_QUESTION.format(id), ASKS)
    return asked


def _size(model: ModelSpec, state: dict[str, Any], questions: dict[str, Question]) -> int:
    """The bytes of the request `HttpDecider` sends for these, which the decision model bounds."""
    wire = {q.key(): q.wire() for q in questions.values()}
    return len(json.dumps({"model": model.wire_id, "state": state, "questions": wire}).encode())


def _batches(costs: list[int], base: int, most: int) -> tuple[list[list[int]], list[int]]:
    """The sentences, by index, in requests that each fit `DECISION_MAX_BYTES` and hold at most `most` sentences, and
    those too large to ask about even alone. `base` is the bytes of a request with no sentence, and each cost what
    one sentence adds, its two questions with it. JSON parts each item of a list or a map from the next with two
    bytes, so a request of k sentences, with 2k questions, weighs `base + sum(costs) + 6k - 4`."""
    batches: list[list[int]] = []
    alone: list[int] = []
    batch: list[int] = []
    total = 0
    for i, cost in enumerate(costs):
        if base + cost + 2 > DECISION_MAX_BYTES:
            alone.append(i)
            continue
        if batch and (len(batch) >= most or base + total + cost + 6 * (len(batch) + 1) - 4 > DECISION_MAX_BYTES):
            batches.append(batch)
            batch, total = [], 0
        batch.append(i)
        total += cost
    return [*batches, batch] if batch else batches, alone


def _read(fact: Answer | None, ask: Answer | None) -> list[str]:
    """What one sentence's two answers make of it: a fact, a kind of proposal, both, `several`, a change to another
    article handed back beside any fact it states, or nothing, which hands it back."""
    if fact is None or ask is None or fact.yes is None:
        return []
    sure = ask.confidence or 0.0
    choice = ask.choice if ask.choice in ASKS and sure >= UNSURE else NONE
    if choice == SEVERAL:
        return [SEVERAL]
    if choice == OTHER and sure >= ASK_LINE:
        return ([FACT] if fact.yes >= FACT_LINE else []) + [OTHER]
    asks = choice != NONE
    if asks and sure < ASK_LINE or not asks and UNSURE <= fact.yes < FACT_LINE:
        return []
    return ([FACT] if fact.yes >= FACT_LINE else []) + ([choice] if asks else [])


def _neither(fact: Answer | None, ask: Answer | None) -> bool:
    """Whether the sort is sure one sentence neither says something of the world nor asks for a change: then there
    is nothing in it to take in, which no `as` would change."""
    return fact is not None and ask is not None and fact.yes is not None and fact.yes < UNSURE and \
        ask.choice == NONE and (ask.confidence or 0.0) >= ASK_LINE


ASK_BACK = ("send it again with as: fact to put it on the record, or as: proposal with a kind to ask for a change, "
            "and a target to name the article it is about")


def _quoted(text: str) -> str:
    return json.dumps(text if len(text) <= 160 else text[:157] + "...", ensure_ascii=False)


def _sort(decider: Decider, ledger: Ledger | None, model: ModelSpec, text: str, article: Article | None,
          collection: str, run: str, clock: Clock, root: Path | None = None) -> list[_Part]:
    """Sort a tell sentence by sentence through the decision model, in as few requests as its bounds allow, each
    held to the ledger's `SORT_LAYER` as `budget.Held` holds it. Writes nothing to the store. Raises `_Unsorted` when
    the cap is spent or a call fails. A workspace at `root` that ejected the `tell-sort` prompt sorts by its own copy."""
    from .budget import BudgetSpent, Held  # imported here: the ledger reaches the facts layer, which this module names

    found = [_Part(start, end, text[start:end]) for start, end in sentences(text)]
    unread = found[MAX_PARTS:]
    found = found[:MAX_PARTS]
    for part in unread:
        part.line = (f"Sorted the first {MAX_PARTS} sentences of this tell and handed the other {len(unread)} back "
                     "unread: send them in another tell.")
    ids = [f"s{i + 1}" for i in range(len(found))]
    contract = prompts.load("tell-sort", root)

    def state(batch: list[int]) -> dict[str, Any]:
        return _material(contract, article, collection, {ids[i]: found[i].text for i in batch})

    def size(batch: list[int]) -> int:
        return _size(model, state(batch), _questions([ids[i] for i in batch]))

    base = size([])
    limit = getattr(decider, "max_questions", None)
    most = (limit() if callable(limit) else 0) // 2 or len(found)
    batches, alone = _batches([size([i]) - base - 2 for i in range(len(found))], base, max(most, 1))
    decider = decider if ledger is None else Held(decider, ledger, SORT_LAYER, model, clock, run)
    answers: dict[str, Answer] = {}
    for batch in batches:
        try:
            decision = decider.decide(state(batch), _questions([ids[i] for i in batch]))
        except (BudgetSpent, DecisionError) as error:
            raise _Unsorted(str(error)) from error
        answers.update(decision.answers)
    parts: list[_Part] = []
    for i, part in enumerate(found):
        kinds = [] if i in alone else _read(answers.get(f"{ids[i]}.fact"), answers.get(f"{ids[i]}.ask"))
        if i in alone:
            part.line = (f"Filed nothing for {_quoted(part.text)}: alone it is over the {DECISION_MAX_BYTES}-byte bound "
                         f"of one decision, so {ASK_BACK}.")
        elif kinds == [SEVERAL]:
            part.line = (f"Filed nothing for {_quoted(part.text)}: it asks for more than one change, so say them as "
                         "two sentences.")
        elif OTHER in kinds:
            back = replace(part, line=f"Handed back the change in {_quoted(part.text)}: it asks for a change to another "
                                      "article, so tell it again with that article as the target.")
            parts += [replace(part, kind=FACT)] if FACT in kinds else []
            parts.append(back)
            continue
        elif not kinds and _neither(answers.get(f"{ids[i]}.fact"), answers.get(f"{ids[i]}.ask")):
            part.line = (f"Took in nothing of {_quoted(part.text)}: it says nothing of the world and asks for no "
                         "change.")
        elif not kinds:
            part.line = f"Didn't know what to do with {_quoted(part.text)}: {ASK_BACK}."
        parts += [replace(part, kind=kind) for kind in kinds if kind != SEVERAL] or [part]
    return parts + unread


# -- a told record's facts, extracted under a claim -----------------------------------------------------------------

RETRY = own_key("failed", "tell")  # the state key of told records whose facts did not come out yet, which each pass tries again
TRIED = own_key("tried", "tell")  # the told records whose extraction a pass tried and that failed: status's failed ones
CLAIMED = own_key("extracting", "tell")  # the told records whose extraction is under way: by whom, and until when
CLAIM_LAPSE = 1800  # seconds a claim holds past its last renewal, as a pass's lease does
CLAIM_RENEW = 300.0  # seconds between two renewals of a claim, while its holder extracts
_HELD: set[str] = set()  # the claims this process holds


def _fact_words(record: Record) -> str:
    """The words of a told record that go to the facts layer: the whole of it, or, when a sort cut it into parts, its
    fact parts in their order, each kept apart from the next as the text had it, by a blank line, a line or a space."""
    body = record.body or ""
    if "parts" not in record.fields:
        return body
    out: list[str] = []
    last = -1
    for part in record.fields.get("parts") or []:
        if part.get("kind") != FACT:
            continue
        start, end = int(part["start"]), int(part["end"])
        if last >= 0:
            gap = body[last:start]
            out.append("\n\n" if "\n\n" in gap else "\n" if "\n" in gap else " ")
        out.append(body[start:end])
        last = end
    return "".join(out)


def _holder(token: str, now: datetime) -> dict[str, Any]:
    """A claim of `token`'s, renewed at `now`. Its time is kept to the second, rounded up, so it never lapses before
    `CLAIM_LAPSE` has passed."""
    until = now + timedelta(seconds=CLAIM_LAPSE)
    if until.microsecond:
        until = until.replace(microsecond=0) + timedelta(seconds=1)
    return {"by": token, "host": socket.gethostname(), "pid": os.getpid(), "until": stamp(until)}


def _lives(claim: Any, now: datetime) -> bool:
    """Whether the process that took a claim may still be extracting: while it renews the claim, so until the claim
    lapses. This process holds a claim exactly while it extracts. One on this machine whose pid is gone has ended,
    so its claim is taken over at once; a pid that answers proves nothing, since another program may hold it now."""
    try:
        if claim.get("host") == socket.gethostname() and os.name == "posix":
            if claim.get("pid") == os.getpid():
                return claim.get("by") in _HELD
            try:
                os.kill(int(claim["pid"]), 0)
            except ProcessLookupError:
                return False
            except PermissionError:  # a process of another user holds the pid: the lapse decides
                pass
        return datetime.fromisoformat(str(claim["until"])) > now
    except (AttributeError, KeyError, TypeError, ValueError, OSError):
        return False


@contextmanager
def _renewing(store: Store, id: str, token: str, clock: Clock) -> Iterator[None]:
    """Renew the claim `token` holds on a told record every `CLAIM_RENEW` seconds while the block runs, by `clock`, so
    it lapses only once its holder stops."""
    stop = threading.Event()

    def renew() -> None:
        while not stop.wait(CLAIM_RENEW):
            try:
                with store.exclusive():
                    claims = store.state(CLAIMED) or {}
                    if (claims.get(id) or {}).get("by") == token:
                        store.set_state(CLAIMED, {**claims, id: _holder(token, clock())})
            except StoreBusy:  # another process is writing: the claim outlasts a missed renewal
                pass
            except Exception as error:  # noqa: BLE001 - said in one line, and the next renewal goes on
                said = (store.scrubbing() or str)(str(error))
                logging.getLogger(__name__).error("renewing the claim on a told record failed: %s", said)

    keeper = threading.Thread(target=renew, name="cerebro-tell-claim", daemon=True)
    keeper.start()
    try:
        yield
    finally:
        stop.set()
        keeper.join(timeout=5)


def _take(store: Store, id: str, now: datetime) -> str:
    """Claim the extraction of a told record for this process and give the claim, or raise `Claimed` when a process
    that lives holds it, or when the record no longer waits, as when its facts landed since the list was read. A
    claim whose process is gone is taken over."""
    token = uuid.uuid4().hex
    with store.exclusive():
        if id not in (store.state(RETRY) or []):
            raise Claimed(f"{id} waits for no extraction now")
        claims = store.state(CLAIMED) or {}
        if id in claims and _lives(claims[id], now):
            raise Claimed(f"{id} is being extracted by another process now", str(claims[id].get("until") or ""))
        _HELD.add(token)
        store.set_state(CLAIMED, {**claims, id: _holder(token, now)})
    return token


def _let_go(store: Store, id: str, token: str) -> None:
    """Give back a claim this process holds, in the write the caller is in, if any."""
    with store.exclusive():
        claims = store.state(CLAIMED) or {}
        if (claims.get(id) or {}).get("by") == token:
            store.set_state(CLAIMED, {k: v for k, v in claims.items() if k != id})
    _HELD.discard(token)


def _holds(store: Store, id: str, token: str) -> None:
    """Raise `Claimed` unless the claim on a told record is still `token`'s."""
    if ((store.state(CLAIMED) or {}).get(id) or {}).get("by") != token:
        raise Claimed(f"{id} was taken over by another process, as this one's claim lapsed while it extracted")


def _revoke(extraction: Extraction, id: str) -> list[str]:
    """Take back a told record: withdraw it, so a fact another record also states stands, then retract each fact only
    it stated, as a caller took it back, which a take-back cut partway left replaced and not yet retracted. Gives
    their ids."""
    extraction.withdraw(TOLD, id)
    # a held write reads before its withdraws land, so the told records it took back already count as gone too
    read = {f.id: {f.record, *(q.record for q in f.quotes if q.record)}
            for f in extraction.facts(source=TOLD, record=id, latest=False) if f.status != "retracted"}
    held = extraction if isinstance(extraction, _HeldFacts) else None
    if held is not None:
        held.seen.update(read)
        read = held.seen
    gone = {r for s, r in held.records if s == TOLD} if held is not None else {id}
    taken = [f for f, records in read.items() if records <= gone and (held is None or f not in held.withdrawn)]
    for fact_id in taken:
        extraction.retract(fact_id)
    return taken


def _drop_own(extraction: Extraction, id: str, facts: list[Fact], theirs: bool) -> None:
    """Retract the facts a holder's own extraction gave once its claim was taken over, as one stopped or asleep past
    its lapse. Once the new holder settled the record, `theirs`, facts that are all the record holds are the ones it
    gave too, as a layer that gives an unchanged record's facts back gives them, and stand. A fact another record
    states stands too, since a retract takes it back for every record."""
    mine = {f.id for f in facts}
    if theirs and {f.id for f in extraction.facts(source=TOLD, record=id)} <= mine:
        return
    for fact in extraction.facts(ids=sorted(mine)) if mine else []:
        if fact.status != "retracted" and {fact.record, *(q.record for q in fact.quotes if q.record)} == {id}:
            extraction.retract(fact.id)


def extract_told(store: Store, extraction: Extraction, record: Record, at: str,
                 clock: Clock = system_clock) -> list[str]:
    """Turn a told record into facts, which its target reads, and give their ids. A sorted record gives facts of its
    fact parts alone, so what it asked for is never read as something it stated.

    The record waits on `RETRY` from the write that kept it, and leaves it in the write that settles it, so a
    process that ends at any step between leaves it for a later pass. Its extraction is claimed for the process first,
    so no two extract it at once: `Claimed` when another holds it or it waits no more. The claim is renewed by `clock`
    while the extraction runs. A holder whose claim lapsed, as one stopped or asleep, pays for no extraction once it
    knows, and one that learns it after its extraction retracts the facts that extraction gave and raises `Claimed`:
    the record is the new holder's, or taken back. Whether the claim is still its own and whether the record still
    waits are read in the one write that settles it, so no takeover lands between.
    Only a retract takes a claimed record off `RETRY`: its facts are retracted before its claim is given back, so a
    process cut between leaves the claim for `settle_told`."""
    token, settled, taken_back = _take(store, record.id, datetime.fromisoformat(at)), False, False
    try:
        words = _fact_words(record)
        with _renewing(store, record.id, token, clock):
            _holds(store, record.id, token)
            facts = extraction.extract(record if words == record.body else replace(record, body=words)).facts
        with store.exclusive():
            lost = ((store.state(CLAIMED) or {}).get(record.id) or {}).get("by") != token
            waits = record.id in (store.state(RETRY) or [])
            taken_back = not lost and not waits  # a retract that came since
            theirs = lost and not waits and not was_retracted(record, retracted_records(store))
            if not lost and not taken_back:
                store.set_state(RETRY, [w for w in store.state(RETRY) or [] if w != record.id])
                if record.id in (tried := store.state(TRIED) or []):  # whichever process brought its facts in
                    store.set_state(TRIED, [w for w in tried if w != record.id] or None)
                _let_go(store, record.id, token)
                settled = True
        if lost:
            _drop_own(extraction, record.id, facts, theirs)
            raise Claimed(f"{record.id} was taken over by another process, as this one's claim lapsed while it "
                          "extracted")
        if taken_back:
            _revoke(extraction, record.id)
            _let_go(store, record.id, token)
            settled = True
    finally:
        if not settled and record.id in (store.state(RETRY) or []):
            try:
                with store.brief_wait():
                    _let_go(store, record.id, token)
            except StoreBusy:
                pass  # a claim not in `_HELD` is taken over at once, so a busy store need not hold up the process
        _HELD.discard(token)
    return [] if taken_back else [fact.id for fact in facts]


def settle_told(store: Store, extraction: Extraction, now: datetime) -> dict[str, str]:
    """Finish what a process cut while it extracted a record taken back left: retract the facts of the record and
    give back the claim. A holder that lives finishes it itself. Gives a line for each that failed."""
    failed = {}
    for id, claim in (store.state(CLAIMED) or {}).items():
        if id in (store.state(RETRY) or []) or _lives(claim, now):
            continue
        try:
            _revoke(extraction, id)
            with store.exclusive():
                claims = store.state(CLAIMED) or {}
                if claims.get(id) == claim:
                    store.set_state(CLAIMED, {k: v for k, v in claims.items() if k != id})
        except Exception as error:  # noqa: BLE001 - one record's failure is reported, and the rest go on
            failed[f"tell/{id}"] = f"{type(error).__name__}: {error}"
    return failed


def told_extracting(claims: Any, now: datetime) -> set[str]:
    """The told records a live process extracts now, by the claims on them, which no pass need try again."""
    return {str(id) for id, claim in (claims or {}).items() if _lives(claim, now)}


def told_waiting(store: Store) -> list[str]:
    """The ids of the told records that wait for a pass to extract their facts: those whose extraction failed, was
    cut, or is under way now."""
    return [str(id) for id in store.state(RETRY) or []]


def _keep(store: Store, record: Record, filed: Callable[[], None] | None = None) -> None:
    """Keep a told record with the proposals `filed` writes of it, and when it has words to extract, its place on
    `RETRY`, all in one write, so no end of the process leaves it kept and unread, and a tell refused as busy left
    nothing and sent again is filed once."""
    with store.exclusive():
        store.keep(record)
        if filed is not None:
            filed()
        if record.extract == "facts":
            store.set_state(RETRY, [*(store.state(RETRY) or []), record.id])


_AFTER: dict[threading.Thread, tuple[Store, str]] = {}  # the extractions of the tells this process answered, under
# way, with their store and record
_AFTER_LOCK = threading.Lock()


def _extract_after(store: Store, extraction: Extraction | None, record: Record, result: TellResult,
                   clock: Clock) -> None:
    """Extract a told record's facts once its tell has answered, on a thread `told_landed` waits for, under the
    workspace's stop, so no model call starts once serve stops or a Ctrl-C ends the wait. One that fails or is cut
    leaves the record on `RETRY`, which `status` names and the next pass extracts. What holds the extraction back
    before the reply, as no facts layer or a spent cap, the reply says."""
    why = "this workspace has no facts layer" if extraction is None else extraction.held_back()
    if extraction is None or why:
        result.notes.append(f"Kept {record.id}; its facts did not come out yet ({why}), and a later pass extracts them.")
        return

    def extract() -> None:
        try:
            with under(store):
                extract_told(store, extraction, record, record.at, clock)
        except (Exception, Stopped):  # noqa: BLE001, S110 - the record waits on RETRY for the next pass
            pass
        finally:
            with _AFTER_LOCK:
                _AFTER.pop(threading.current_thread(), None)

    thread = threading.Thread(target=extract, name="cerebro-tell-facts")
    with _AFTER_LOCK:
        _AFTER[thread] = (store, record.id)
    thread.start()


def told_landed(store: Store, within: float | None = None, record: str | None = None) -> bool:
    """Wait for the facts of the tells this process answered on `store`, or of its one told `record`, to come out,
    `within` seconds at most, and give whether they all did."""
    with _AFTER_LOCK:
        threads = [thread for thread, (kept, id) in _AFTER.items() if kept is store and record in (None, id)]
    ends = None if within is None else time.monotonic() + within
    for thread in threads:
        thread.join(None if ends is None else max(0.0, ends - time.monotonic()))
    return not any(thread.is_alive() for thread in threads)


# -- tell -----------------------------------------------------------------------------------------------------------

# A tell holds a long note, such as a meeting's notes, at about 8,000 words; anything longer is a document, which the
# files source reads.
MAX_TELL_CHARS = 50_000
MERGE_WORDS = re.compile(r"^(?:please\s+)?merge\s+(?:this|it)\s+(?:with|into)\s+", re.IGNORECASE)


CURATED = {"article.admit": "admitted", "article.edit": "edited", "article.archive": "archived",
           "article.merge": "merged", "article.split": "split"}  # the acts a collection's curator carries out


def _curated(root: Path | None, collection: str, kind: str) -> None:
    """Refuse an act into a collection of the workspace at `root` that no curator keeps, since none would carry it
    out. With no `root`, the store alone, nothing is refused."""
    if not _kept(root, collection):
        raise InputError(f"tell: articles/{collection} has no curator, so nothing is {CURATED[kind]} there")


def _kept(root: Path | None, collection: str) -> bool:
    """Whether a curator keeps `collection` of the workspace at `root`, or with no `root` may."""
    return root is None or (root / "agents" / collection / "curator.md").is_file()


def _at_once(caller: Caller, kind: str, article: Identity, leftover: Callable[[Identity], bool] | None) -> bool:
    """Whether a caller's `kind` on `article` is carried out at once where no curator keeps its collection: the
    article a one-article agent made is archived once `leftover` says no agent writes it, and admitted back."""
    return caller.kind == "person" and (kind == "article.admit" and made_by_its_agent(article) or
                                        kind == "article.archive" and leftover is not None and leftover(article))


def _planned(store: Store, caller: Caller, kind: str, target: str | None, text: str, extraction: Extraction | None,
             root: Path | None, leftover: Callable[[Identity], bool] | None) -> tuple[str, dict[str, Any]]:
    """The target and payload of a proposal a tell files, checked before anything is written."""
    target = (target or "").strip()
    if kind == "article.instruct":
        article = _article(store, target)
        if not target:
            raise InputError("tell: an instruction needs a target: name the article it is for, or a collection")
        if article is None and target not in store.collections():
            raise InputError(f"tell: target {target} is no article or collection: find the article first")
        return (article.identity.id if article else target), {"text": text}
    if not target:
        raise InputError(f"tell: {kind} needs a target: name the article, or the record or fact it is about")
    if kind == "article.admit":
        article = _article(store, target)
        if article is not None:
            if not _at_once(caller, kind, article.identity, leftover):
                _curated(root, article.identity.collection, kind)
            return article.identity.id, {}
        id, collection, title = _admitted(target, {})
        _curated(root, collection, kind)
        _refuse_secret(store, id)
        return id, {"title": title} if title else {}
    if kind in ("article.archive", "article.merge", "article.split", "article.edit"):
        article = _article(store, target)
        if article is None:
            raise InputError(f"tell: target {target} is no article: find it first")
        if not _at_once(caller, kind, article.identity, leftover):
            _curated(root, article.identity.collection, kind)
        if kind in ("article.edit", "article.split"):
            return article.identity.id, {"text": text}
        if kind == "article.merge":
            other = _other(store, article, text)
            return article.identity.id, {"with": other}
        return article.identity.id, {}
    if kind == "record.expire":
        from .expiry import named, revision

        record = target if store.record(target) is not None else named(extraction, target)
        if not record:
            raise InputError(f"tell: an expire names a document as its facts name it in record, and no fact names "
                             f"{target}: query facts for the record")
        return record, {"text": text, "revision": revision(store, extraction, record)}
    return target, {"text": text}


def _other(store: Store, article: Article, text: str) -> str:
    """The article a merge folds into `article`: an id or path its words give, else a title one article of its
    collection holds, as in "merge this with Alder Works"."""
    for word in re.findall(r"[a-z0-9][a-z0-9_-]*/[^\s,;]+", text):
        if (other := store.article(_path(word.rstrip(".")))) is not None and other.identity.id != article.identity.id:
            return other.identity.id
    name = MERGE_WORDS.sub("", text.strip()).rstrip(".")
    same = [id for id in store.named(name) if id != article.identity.id and id.startswith(article.identity.collection + "/")]
    if len(same) == 1:
        return same[0]
    if same:
        raise InputError(f"tell: {name!r} names {' and '.join(same)}: give one by its path")
    raise InputError(f"tell: no other article of {article.identity.collection} is named {name!r}: give the article to merge "
                     "by its path")


def _file(store: Store, extraction: Extraction | None, caller: Caller, kind: str, planned: tuple[str, dict[str, Any]],
          record: Record, at: str, result: TellResult, root: Path | None = None) -> None:
    """File one proposal a tell gives, citing its record. A caller's is accepted as it is sent: its admit, edit,
    archive, merge or split is carried out by the collection's curator on its next run, and anything else, or one in a
    collection of the workspace at `root` no curator keeps, which only `_at_once` lets through, is applied at once. An
    agent's or an app's waits for a caller."""
    proposal = Proposal(_new_id("p"), kind, planned[0], caller, at, planned[1], [record.id])
    if caller.kind != "person":
        result.notes.append(f"Filed {proposal.id}, {kind} of {proposal.target}: awaiting review by a caller.")
    elif kind in APPLIES and _kept(root, planned[0].rpartition("/")[0]):
        proposal = replace(proposal, status=ACCEPTED, decided_by=caller, decided_at=at)
        result.notes.append(f"Accepted {proposal.id}, {kind.partition('.')[2]} of {proposal.target}: its curator "
                            "carries it out on its next run.")
    else:
        proposal = replace(proposal, status=ACCEPTED, decided_by=caller, decided_at=at)
        proposal.applied, note = _apply(store, extraction, proposal, at)
        result.notes.append(f"Filed and accepted {proposal.id}. {note}")
    propose(store, _landing(extraction, proposal))
    result.proposals.append(proposal.id)


def tell(store: Store, extraction: Extraction | None, caller: Caller, text: str, target: str | None = None,
         as_: str | None = None, kind: str | None = None, *, clock: Clock = system_clock,
         decider: Decider | None = None, ledger: Ledger | None = None,
         decision_model: ModelSpec | None = None, root: Path | None = None,
         leftover: Callable[[Identity], bool] | None = None) -> TellResult:
    """Tell the workspace something. It becomes a first-party record, then facts, proposals, or both, and edits no
    article.

    `as_` is `fact` or `proposal`, and a `kind` alone makes it a proposal: the caller's word stands, and nothing is
    sorted. With neither, the decision model sorts the tell sentence by sentence (`decider`, priced on
    `decision_model` and held by `ledger` to `SORT_LAYER`): what describes the world becomes facts, as a fact tell's
    words do, and what asks for a change becomes a proposal, and one sentence may be both. Who may tell what applies
    to each part, and a part refused, or one the sort was unsure of, is handed back in `returned` with a line. A tell
    holds at most `MAX_TELL_CHARS` characters, and a sort reads its first `MAX_PARTS` sentences. With
    no decider, its cap spent, or its call failed, nothing is kept, and the reply asks for it again with `as`. `root` is
    the workspace's folder, where an ejected `tell-sort` prompt takes the bundled one's place.

    A fact's record goes to the facts layer, and its facts link to `target`. A proposal files one row of `kind`, `article.instruct` when none is
    given, and a caller's is accepted as it is sent, or carried out at once as `_at_once` says, `leftover` naming the
    articles a one-article agent left behind. Everything is checked before the record is written, so a
    refused tell leaves nothing behind.
    """
    check_caller(caller)
    text = (text or "").strip()
    if not text:
        raise InputError("tell needs text: say what the wiki should know, or what to change")
    if len(text) > MAX_TELL_CHARS:
        raise InputError(f"tell: the text is {len(text)} characters, past the {MAX_TELL_CHARS} a tell takes: split it "
                         "into several tells, or put a long document where the files source reads it")
    if as_ and as_ not in (FACT, "proposal"):
        raise InputError(f"tell: as is {as_!r}: pass fact or proposal, or leave it out")
    if caller.kind == "source":
        raise NotAllowed(f"tell: {caller.name} is a source, and a source speaks through its connector: list the "
                         "record there")
    if as_ or kind:
        return _tell_as(store, extraction, caller, text, target, as_ or "proposal", kind, clock, root, leftover)
    why = "this workspace has no decision model to sort a tell into facts and proposals"
    if decider is not None:
        article = _article(store, target)
        collection = article.identity.collection if article else (target or "").strip()
        collection = collection if collection in store.collections() else ""
        record = _new_id("r")
        try:
            parts = _sort(decider, ledger, decision_model or DEFAULTS["decision"], text, article, collection, record,
                          clock, root)
        except _Unsorted as error:
            why = f"the sort did not run: {error}"
        else:
            return _tell_sorted(store, extraction, caller, text, target, parts, record, clock, root, leftover)
    return TellResult(None, returned=[text], notes=[f"Kept nothing, since {why}: {ASK_BACK}."])


def _tell_as(store: Store, extraction: Extraction | None, caller: Caller, text: str, target: str | None, lane: str,
             kind: str | None, clock: Clock, root: Path | None,
             leftover: Callable[[Identity], bool] | None) -> TellResult:
    """A tell whose lane is given: a fact, or one proposal of `kind`."""
    _may_tell(caller, lane, None)
    if lane == FACT and kind:
        raise InputError(f"tell: kind {kind} names a proposal, and as is fact: send as: proposal, or leave kind out")
    article: Article | None = None
    planned: tuple[str, dict[str, Any]] = ("", {})
    if lane == "proposal":
        kind = _kind(kind or "article.instruct")
        if kind not in KINDS:
            raise InputError(f"tell: kind {kind} is not one of {', '.join(KINDS)}: pass one of those")
        _may_tell(caller, lane, kind)
        planned = _planned(store, caller, kind, target, text, extraction, root, leftover)
        if kind in RETRACTS:
            _may_take_back(store, extraction, caller, planned[0], "tell")
    elif target:
        article = _article(store, target)
        if article is None:
            raise InputError(f"tell: target {target} is no article: find it first, or leave target out")
    at = stamp(clock())
    fields: dict[str, Any] = {"target": article.identity.id if article else planned[0] or (target or ""), "as": lane}
    if lane == "proposal":
        fields["kind"] = kind
    if article is not None and article.identity.title:
        fields["subject"] = article.identity.title
    record = Record(id=_new_id("r"), source=TOLD, revision="1", at=at, body=text, by=caller, fields=fields,
                    extract="facts" if lane == FACT else "", **_targets_keys(article))
    result = TellResult(record.id)
    if lane == FACT:
        _keep(store, record)
        _extract_after(store, extraction, record, result, clock)
    else:
        held = _HeldFacts(extraction) if extraction is not None else None
        _keep(store, record, lambda: _file(store, held, caller, str(kind), planned, record, at, result, root))
        _released(store, held)
    return result


def _targets_keys(article: Article | None) -> dict[str, Any]:
    """The keys a tell carries: its target article's, as the article holds them when told, so its facts reach what
    they reach. A tell with no target carries none."""
    return {"keys": {key: list(values) for key, values in (article.identity.keys if article is not None else {}).items()}}


def _count(n: int) -> str:
    return "no sentence" if n == 0 else "1 sentence" if n == 1 else f"{n} sentences"


def _tell_sorted(store: Store, extraction: Extraction | None, caller: Caller, text: str, target: str | None,
                 parts: list[_Part], id: str, clock: Clock, root: Path | None,
                 leftover: Callable[[Identity], bool] | None) -> TellResult:
    """File what a sort made of a tell, each part checked as a tell of its own lane would be, before anything is
    written. A part refused is handed back with its line, and the record is kept whole when any part stands. When
    none does, nothing is written."""
    article = _article(store, target)
    stated: list[_Part] = []
    asked: list[tuple[_Part, tuple[str, dict[str, Any]]]] = []
    for part in parts:
        if part.line:
            continue
        try:
            _may_tell(caller, part.kind, part.kind)
            if part.kind == FACT:
                if target and article is None:
                    raise InputError(f"tell: target {target} is no article: find it first, or leave target out")
                stated.append(part)
            else:
                planned = _planned(store, caller, part.kind, target, part.text, extraction, root, leftover)
                if part.kind in RETRACTS:
                    _may_take_back(store, extraction, caller, planned[0], "tell")
                asked.append((part, planned))
        except (InputError, NotAllowed) as error:
            part.line = f"Filed nothing for {_quoted(part.text)}: {str(error).removeprefix('tell: ')}."
    back = [p for p in parts if p.line]
    returned = list(dict.fromkeys(p.text for p in back))
    lines = list(dict.fromkeys(p.line for p in back))
    if not stated and not asked:
        return TellResult(None, returned=returned, notes=["Kept nothing: no sentence of it could be filed.", *lines])
    at = stamp(clock())
    fields: dict[str, Any] = {
        "target": article.identity.id if article else asked[0][1][0] if asked else (target or "").strip(), "as": "sorted",
        "parts": [{"start": p.start, "end": p.end, "kind": p.kind} for p in parts if not p.line]}
    if article is not None and article.identity.title:
        fields["subject"] = article.identity.title
    record = Record(id=id, source=TOLD, revision="1", at=at, body=text, by=caller, fields=fields,
                    extract="facts" if stated else "", **_targets_keys(article))
    result = TellResult(record.id, returned=returned)
    result.notes.append(f"Sorted {record.id} sentence by sentence: {_count(len(stated))} to facts, "
                        f"{_count(len(asked))} to proposals, {_count(len(returned))} handed back.")

    held = _HeldFacts(extraction) if extraction is not None else None

    def filed() -> None:
        for part, planned in asked:
            _file(store, held, caller, part.kind, planned, record, at, result, root)

    _keep(store, record, filed)
    result.notes += lines
    _released(store, held)  # a take-back lands before the facts the same tell states
    if stated:
        _extract_after(store, extraction, record, result, clock)
    return result


# -- decide ---------------------------------------------------------------------------------------------------------

MAX_DECIDE = 500


class _NotApplied(CerebroError):
    """An accept whose change could not be made: nothing of it is written."""


class _HeldFacts:
    """The facts layer as a decide or a tell sees it while its write lands: reads go to `inner`, and a fact it
    withdraws reads as withdrawn and is held in `withdrawn`, and a record it withdraws in `records`, as (source, id),
    to be withdrawn once the store has kept the whole write, the records first, since the store's undo does not reach
    the facts layer and no other writer waits on the facts layer's writes. `rows` holds each retract the write filed,
    as it is filed once its facts are withdrawn."""

    def __init__(self, inner: Any):
        self.inner = inner
        self.withdrawn: list[str] = []
        self.records: list[tuple[str, str]] = []
        self.rows: list[Proposal] = []
        self.seen: dict[str, set[str]] = {}  # the records of each fact a take-back in the write read

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)

    def facts(self, *, ids: list[str] | None = None, **filters: Any) -> list[Any]:
        found = self.inner.facts(ids=ids, **filters)
        if ids is None:
            return [f for f in found if f.id not in self.withdrawn]
        return [replace(f, status="retracted") if f.id in self.withdrawn else f for f in found]

    def retract(self, fact_id: str) -> None:
        self.withdrawn.append(fact_id)

    def withdraw(self, source: str, record: str) -> list[str]:
        self.records.append((source, record))
        return []


def _landing(extraction: Any, row: Proposal) -> Proposal:
    """`row` as a write files it: an accepted retract whose facts are held goes in without `applied`, which `_release`
    files once they are withdrawn, so a pass finishes one that stops between the two."""
    if isinstance(extraction, _HeldFacts) and row.kind in RETRACTS and row.status == ACCEPTED:
        extraction.rows.append(row)
        return replace(row, applied={})
    return row


def _release(store: Store, held: _HeldFacts) -> dict[str, Exception]:
    """Withdraw the facts `held` holds, now the store has kept the write, and file as applied each retract whose facts
    all went. Gives each fact the facts layer kept, with its error: its retract waits for a pass to finish."""
    kept: dict[str, Exception] = {}
    for source, record in held.records:
        try:
            held.inner.withdraw(source, record)
        except Exception as error:  # noqa: BLE001 - the store kept the write: the rest go on
            kept[record] = error
    for fact in held.withdrawn:
        try:
            held.inner.retract(fact)
        except Exception as error:  # noqa: BLE001 - the store kept the write: the rest go on
            kept[fact] = error
    for row in held.rows:
        if not kept.keys() & {row.target, *row.applied.get("withdrew", [])}:
            propose(store, row)
    return kept


def _released(store: Store, held: _HeldFacts | None) -> None:
    """`_release` for a tell, which says so when a fact stayed, as `retract` does."""
    kept = _release(store, held) if held is not None else {}
    for fact, error in kept.items():
        row = next(r for r in held.rows if fact in {r.target, *r.applied.get("withdrew", [])})  # type: ignore[union-attr]
        raise CerebroError(_partway(row.target, row.kind, error)) from error


def _fault(store: Store, caller: Caller, id: str, row: Proposal | None, root: Path | None,
           accepting: bool) -> tuple[str, str] | None:
    """Why `caller` may not decide `row` now, as an answer and its line, or None."""
    if row is None:
        return "unknown", f"there is no proposal {id!r}: query proposals for ids"
    if row.status != WAITING:
        return "already decided", f"{id} is already {row.status}"
    if not _may_decide(store, caller, row, root) or accepting and caller.kind == "agent":  # a curator only rejects
        return "not yours to decide", (
            f"{id} is not one you decide: answer the proposals your opening lists under Proposals waiting on your "
            "collection" if caller.kind == "agent" else f"{id} waits for a caller to decide it")
    return None


def stated(store: Store, row: Proposal) -> bool:
    """Whether a row states its act in full, so a yes applies it as it stands: one of a curator's acts, never a tell,
    which is words and cites its record, filed by its own collection's curator. Any other admit, edit, archive,
    merge or split asks for judgment, which the collection's curator gives."""
    return row.by.name == f"{row.target.rpartition('/')[0]}/curator" and row.by.kind == "agent" and not any(
        store.record(id) is not None for id in row.cites)


def _accept(store: Store, extraction: Extraction | None, caller: Caller, decision: Decision, row: Proposal,
            at: str) -> str:
    """Accept one row, with the waiting rows it cites, and say what it did. An ask, an admit, edit, archive, merge or
    split that does not state itself, is left for its collection's curator to carry out, its `applied` empty, and
    anything else is applied now."""
    decided = replace(row, status=ACCEPTED, decided_by=caller, decided_at=at, decision_reason=decision.reason)
    note = "its curator carries it out on its next run."
    if row.kind not in APPLIES or stated(store, row):
        try:
            decided.applied, note = _apply(store, extraction, decided, at)
        except CerebroError as error:
            raise _NotApplied(str(error)) from error
    propose(store, _landing(extraction, decided))
    for p in _cited(store, row):
        propose(store, replace(p, status=ACCEPTED, decided_by=caller, decided_at=at,
                               decision_reason=decision.reason or row.reason, applied=decided.applied))
    return f"Accepted {row.id}. {note}" if decided.applied else f"Accepted {row.id}: {note}"


def _reject(store: Store, extraction: Extraction | None, caller: Caller, decision: Decision, row: Proposal,
            at: str) -> str:
    """Reject one row, and say what it did."""
    id = decision.id
    decided = replace(row, status=REJECTED, decided_by=caller, decided_at=at, decision_reason=decision.reason)
    if row.kind == "record.expire":
        from .expiry import snapshot

        covered = snapshot(store, extraction, row)
        if covered.get("stood_down"):
            decided.applied = covered
            note = (f"Rejected {id}. It had stood down: the document changed after it and the facts it cited no "
                    "longer hold, so nothing is held back.")
        else:  # what it ruled on, kept as an accept keeps it, so the newest decision of the document is this one
            decided.payload, decided.applied = {**row.payload, "revision": covered["revision"]}, covered
            note = (f"Rejected {id}. This revision of {row.target} is not marked, and a later change to it can be "
                    "flagged.")
    elif row.kind == "article.merge" and not row.payload.get("distinct"):  # kept apart in either order
        other = str(row.payload.get("with", ""))
        store.append("merges", {"at": at, "distinct_from": [row.target, other], "by": caller.name, "proposal": id,
                                "reason": decision.reason})
        note = f"Rejected {id}. The proposer will not raise it again until something new about them arrives."
    else:
        note = f"Rejected {id}. The proposer will not raise it again."
    propose(store, decided)
    for p in _cited(store, row) if caller.kind != "agent" else []:
        propose(store, replace(p, status=REJECTED, decided_by=caller, decided_at=at, decision_reason=decision.reason))
    return note


def _cited(store: Store, row: Proposal) -> list[Proposal]:
    """The waiting proposals a curator's act names, which wait with it and are decided with it."""
    return [p for p in proposals(store, WAITING) if p.id in row.cites]


def _decided(store: Store, extraction: Extraction | None, caller: Caller, entries: list[tuple[Decision, bool]],
             at: str, root: Path | None) -> DecideResult:
    """Decide each entry in turn, on the store as the ones before it leave it, and give each id's answer: each lands
    or fails on its own, and one that fails leaves nothing of itself written."""
    result = DecideResult()
    start = {p.id: p for p in proposals(store)}
    for decision, yes in entries:
        id = decision.id
        row, was = _proposal(store, id), start.get(id)
        if was is not None and was.status == WAITING and row is not None and row.status != WAITING:
            result.answers[id], result.notes[id] = "already decided", (
                f"{id} is already {row.status}, by an earlier decision of this decide: {row.decision_reason}")
            continue
        if fault := _fault(store, caller, id, row, root, yes):
            result.answers[id], result.notes[id] = fault
            continue
        held = (len(extraction.withdrawn), len(extraction.rows), len(extraction.records)) \
            if isinstance(extraction, _HeldFacts) else None
        try:
            with store.exclusive():
                note = _accept(store, extraction, caller, decision, row, at) if yes else \
                    _reject(store, extraction, caller, decision, row, at)  # type: ignore[arg-type]
        except _NotApplied as error:
            if held is not None:  # what it would have withdrawn from the facts layer goes with it
                del extraction.withdrawn[held[0]:], extraction.rows[held[1]:], extraction.records[held[2]:]  # type: ignore[union-attr]
            now = store.article(follow(row.target, redirects(store)))  # type: ignore[union-attr]
            result.answers[id], result.notes[id] = (  # an admit of an article in the working set fails on that alone
                ("already decided", f"{id} admits {now.identity.id}, which is in the working set already")
                if row.kind == "article.admit" and now is not None and now.identity.status == "active"  # type: ignore[union-attr]
                else ("failed", f"{id} was not decided: {error}"))
            continue
        if decision.reason.strip():
            note += " Your reason is on the row, for the proposer to read on its next run."
        result.answers[id], result.notes[id] = "decided", note
    return result


def _land(store: Store, extraction: Extraction | None, caller: Caller, entries: list[tuple[Decision, bool]],
          clock: Clock, curators: Path | None) -> DecideResult:
    """Decide `entries`, each landing or failing on its own, in one write, then withdraw the facts its retracts took
    back."""
    at = stamp(clock())
    held = _HeldFacts(extraction) if extraction is not None else None
    try:
        with store.exclusive():
            result = _decided(store, held, caller, entries, at, curators)  # type: ignore[arg-type]
    except Exception as error:
        if isinstance(error, CerebroError) and not isinstance(error, StoreError):
            raise
        cause = error  # a failed undo of SQLite's raises over the error that ended the write
        while isinstance(cause.__context__, Exception):
            cause = cause.__context__
        raise CerebroError(f"decide stopped as it landed, and the store kept none of it: {cause}. Nothing was "
                           "applied.") from error
    for fact, error in (_release(store, held) if held is not None else {}).items():  # say what the facts layer kept
        by = next((id for id, note in result.notes.items() if result.answers[id] == "decided" and fact in note),
                  next(iter(result.notes)))
        said = result.notes[by].replace(f", {fact}", "").replace(f"Withdrew {fact}, ", "Withdrew ")
        result.notes[by] = said.replace(f" Withdrew {fact}.", "") + (
            f" Withdrawing {fact} failed ({error}), so it still stands, though {by} is accepted: the next pass "
            "withdraws it.")
    return result


def decide(store: Store, caller: Caller, accept: list[str | Decision] | None = None,
           reject: list[str | Decision] | None = None, *, extraction: Extraction | None = None,
           clock: Clock = system_clock, root: Path | None = None, curators: Path | None = None) -> DecideResult:
    """Accept or reject proposals, each by its id or by a `Decision` with a reason: each lands or fails on its own,
    and the answers say which and why. An id that stands already as asked changes nothing. Each decision is a new row of the `proposals` log for
    that id. An accepted admit, edit, archive, merge or split that asks for judgment is carried out by its
    collection's curator on its next run, and any other is applied now. An id in both lists, or more than 500 ids, refuses the whole call before
    anything is written. Which rows a curator decides is read from the curator files under `curators`, the
    workspace's root, or `root` when it is not given, as `_may_decide` reads them."""
    check_caller(caller)
    entries = [(d if isinstance(d, Decision) else Decision(str(d)), True) for d in accept or []]
    entries += [(d if isinstance(d, Decision) else Decision(str(d)), False) for d in reject or []]
    entries = list({(d.id.strip(), yes): (replace(d, id=d.id.strip()), yes) for d, yes in entries}.values())
    if not entries:
        raise InputError("decide needs an id in accept or reject, such as p_0a1f")
    if len(entries) > MAX_DECIDE:
        raise InputError(f"decide takes at most {MAX_DECIDE} ids a call, and this one has {len(entries)}: decide "
                         "them in more than one call")
    accepted = {d.id for d, yes in entries if yes}
    both = list(dict.fromkeys(d.id for d, yes in entries if not yes and d.id and d.id in accepted))
    if both:
        raise InputError(f"decide: {', '.join(both)} is in both accept and reject, so nothing was decided: put each "
                         "id in one list")
    return _land(store, extraction, caller, entries, clock, curators or root)


# -- review ---------------------------------------------------------------------------------------------------------

def _stated(p: Proposal) -> str:
    """What a row states of its article, as accepting it writes it."""
    front = p.payload.get("frontmatter")
    return f", as {json.dumps(front, ensure_ascii=False, sort_keys=True)}" if front else ""


def _change(store: Store, extraction: Extraction | None, p: Proposal) -> str:
    """What accepting a proposal would change, in one line."""
    if p.kind == "article.admit":
        try:
            id = _admitted(p.target, p.payload)[0]
        except InputError as error:
            return str(error)
        found, into = store.article(id), follow(id, redirects(store))
        if found is not None and found.identity.status == "merged" or found is None and into != id:
            now = store.article(into)  # it leads where the merge, or the list that grouped it, does
            said = (f"{id} was merged into {into}, " if found is not None else f"{id} leads to {into}, ") + (
                "which is in the working set already" if now is not None and now.identity.status == "active" else
                f"so {into} joins the working set again" if now is not None else
                f"so {into} becomes a new article in the working set")
        else:
            said = (f"{id} is in the working set already" if found and found.identity.status == "active" else
                    f"{id} joins the working set again" if found else f"{id} becomes a new article in the working set")
        return said
    if p.kind == "article.archive":
        from .curate import moot_archive  # imported here, as in `_apply`

        if why := moot_archive(store, p.target, store.article(p.target)):
            return f"nothing: {why}, so accepting closes this row"
        return f"{p.target} leaves the working set: its status becomes archived, and a read by id still serves it"
    if p.kind == "article.merge":
        from .curate import brought_back, moot_archive  # imported here, as in `_apply`

        ids = (p.target, str(p.payload.get("with", "")))
        both = [store.article(id) for id in ids]
        gone = next((why for why in (moot_archive(store, id, f) for id, f in zip(ids, both))
                     if "merged into" in why or why.endswith("is gone")), "")
        if gone:
            return f"nothing: {gone}, so accepting closes this row"
        if p.payload.get("distinct"):
            return (f"{p.target} and {p.payload.get('with', '?')} are kept apart: neither is merged into the other until "
                    "something new about them arrives")
        back = brought_back(store, *both)
        return (f"{p.target} and {p.payload.get('with', '?')} become one article: {p.target}, the first named, stays, "
                "and the other's path leads there" + (f"; {back}" if back else "") + _stated(p))
    if p.kind in ("article.edit", "article.split") and p.payload.get("text"):
        return f'{p.target}: its curator works out the change from "{p.payload["text"]}"'
    if p.kind == "article.edit":
        return f"{p.target} changes{_stated(p)}"
    if p.kind == "article.split":
        into = [str(new.get("article")) for new in p.payload.get("into") or [] if isinstance(new, dict)]
        return f"{p.target} is split, into {', '.join(into) or 'nothing new'}{_stated(p)}"
    if p.kind == "article.instruct":
        return f'{p.target} gets an instruction for its writers: "{p.payload.get("text", "")}"'
    if p.kind == "fact.retract":
        found = extraction.facts(ids=[p.target]) if extraction is not None else []
        return f'fact {p.target} is withdrawn: "{found[0].text}"' if found else f"{p.target} is withdrawn"
    if p.kind == "record.retract":
        return f"record {p.target} is withdrawn, with every fact it gave"
    if p.kind == "record.expire":
        from .expiry import record_title, stood_down

        if stood_down(store, extraction, p):
            return (f"nothing: {p.target} changed after this expire and the facts it cited no longer hold, so it "
                    "stood down")
        return (f'"{record_title(store, p.target)}" ({p.target}) is marked out of date: its facts are shown marked to '
                "every reader, and writers leave them out of what holds today, until it changes")
    return f"{p.kind} of {p.target}, a kind this workspace does not apply"


def review(store: Store, caller: Caller | None = None, *, extraction: Extraction | None = None,
           root: Path | None = None) -> list[Review]:
    """The proposals waiting for `caller` to decide, a person when none is given, oldest first: each row, what
    accepting it would change, and why it was asked, with who asked and what it cites. A waiting row another waiting
    row cites is no item of its own: it shows under that row, as what it resolves. With the workspace's `root`, a
    curator is given the rows `_may_decide` reads its file to give it."""
    deciding = caller or OWNER
    found, answered = [], {}
    for q in proposals(store):
        for id in q.cites:
            answered.setdefault(id, []).append(q.id)
    waiting = {p.id: p for p in proposals(store, WAITING)}
    resolved = {id for q in waiting.values() for id in q.cites if id in waiting}
    for p in waiting.values():
        if p.id in resolved or not _may_decide(store, deciding, p, root):
            continue
        why = f"{p.by.name or 'unknown'} ({p.by.kind}) asks: {p.reason or 'no reason given'}"
        if p.cites:
            why += f"; cites {', '.join(p.cites)}"
        title = ""
        if p.kind == "record.expire":
            from .expiry import record_title

            title = record_title(store, p.target)
        found.append(Review(p, _change(store, extraction, p), why, title, answered.get(p.id, []),
                            [waiting[id] for id in p.cites if id in waiting]))
    return found
