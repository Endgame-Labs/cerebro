"""The first run's state, and who on a source's records is the workspace's own side.

A record a source lists that no model reads yet is kept as a listing without a body under `held:<source>` in the
store's state, and tested again each pass. A record on the workspace's own side is one whose keys hold one of your
addresses or an address or domain at the workspace's own domains, as `profile.md` and `workspace.md` give them, or
that marks its own name as yours.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection, Iterable
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from . import clock
from .connector import Ours, Record
from .evidence import RECENT_DAYS
from .identity import OWN_WEIGHED
from .records import Proposal, proposals
from .store import Store, own_key, record_from, update_state

__all__ = [
    "FIRST_RUN_KEY",
    "FIRST_RUN_PASSED",
    "OWN_SIDE",
    "OWN_WEIGHED",
    "StandIn",
    "before_cut",
    "first_run_open",
    "first_run_since",
    "keep_own",
    "one_of_ours",
    "own_held",
    "own_names",
    "own_record",
    "own_side",
    "pass_first_run",
    "passed_first_run",
    "pinned",
    "reweigh_own",
    "same_name",
    "spoken",
    "stand_in",
    "stand_ins",
    "weighed",
]

OWN_SIDE = "of_this_workspaces_own_side"  # the mark of a name a record lists as the workspace's own
FIRST_RUN_KEY = own_key("first-run")  # the workspace's first run, as `first_run` keeps it: its status and its pile
# When a run went past the workspace's first run: kept apart from the session row,
# so a workspace that loses that row is still past it.
FIRST_RUN_PASSED = own_key("first-run-passed")
NAME_FIELDS = ("name", "title", "subject")  # where a listing names its record, when its keys do not
DOMAIN = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}")  # a key's value that is a domain, such as alder.example
STOPS = frozenset(" \t\n\r<>()[]{},;\"'")  # what ends an address written with a name
BRACKETS = re.compile(r"[<>()\[\]{}]")


@dataclass(frozen=True)
class StandIn:
    """A pending admit of a workspace's first run, which stands in for the article it would make until a person
    decides it, read beside the working set: the proposal's id, the collection
    and the article id it would make, its name and keys, the held record it came from as (source, id) or None, the
    curator that filed it."""

    id: str
    collection: str
    article: str
    name: str
    keys: dict[str, list[str]]
    record: tuple[str, str] | None
    by: str


def pass_first_run(store: Store, at: str) -> None:
    """Record, once, that a run went past the workspace's first run at `at`: a
    curator still in its own first run after it is late, and only its own admits wait for a person."""
    update_state(store, FIRST_RUN_PASSED, lambda kept: kept if kept is not None else {"passed_at": at})


def passed_first_run(store: Store) -> bool:
    """Whether a run went past the workspace's first run, as `pass_first_run` records it."""
    return store.state(FIRST_RUN_PASSED) is not None


def first_run_open(store: Store) -> bool:
    """Whether the workspace's first run has begun and is not decided yet."""
    session = store.state(FIRST_RUN_KEY)
    return isinstance(session, dict) and session.get("status") != "done"


def first_run_since(store: Store) -> str:
    """The first day the workspace's first run and its build read: `RECENT_DAYS` days before its session began, or ""
    with no session."""
    session = store.state(FIRST_RUN_KEY)
    began = session.get("at") if isinstance(session, dict) else None
    if not began:
        return ""
    return (clock.pinned(datetime.fromisoformat(began)) - timedelta(days=RECENT_DAYS)).date().isoformat()


def before_cut(at: str, since: str) -> bool:
    """Whether a record dated `at` is older than `since`, the first day a first run reads. An undated record never
    is, and with no `since` none is."""
    return bool(since and at and at[:10] < since)


def pinned(store: Store) -> set[str] | None:
    """The ids of the proposals that waited when the first run's round under way began, which every curator of that
    round reads, so all of them read the same queue; None when no round is under way, and everything waiting is read."""
    session = store.state(FIRST_RUN_KEY)
    if not isinstance(session, dict) or session.get("status") != "discovering":
        return None
    pin = session.get("pinned")
    return {str(id) for id in pin} if isinstance(pin, list) else None


def pinned_waiting(store: Store) -> list[Proposal]:
    """The proposals waiting, as the round under way pinned them, if one is."""
    pin = pinned(store)
    return [p for p in proposals(store, "waiting") if pin is None or p.id in pin]


def stand_in(proposal: Proposal) -> StandIn | None:
    """The stand-in a pending admit makes, or None for any other proposal."""
    if proposal.kind != "article.admit" or proposal.status != "waiting":
        return None
    payload = proposal.payload
    collection = str(payload.get("collection") or proposal.target.rpartition("/")[0])
    if not collection:
        return None
    slug = proposal.target.rpartition("/")[2]
    ref = payload.get("record")
    record = (str(ref["source"]), str(ref["id"])) if isinstance(ref, dict) and ref.get("source") and ref.get("id") \
        else None
    front = dict(payload.get("frontmatter") or {})
    keys = {str(k): [str(v) for v in vs] for k, vs in dict(front.get("identity") or {}).items() if isinstance(vs, list)}
    return StandIn(proposal.id, collection, f"{collection}/{slug}", str(front.get("title") or slug), keys, record,
                   proposal.by.name)


def stand_ins(store: Store) -> list[StandIn]:
    """The first run's stand-ins, oldest first: every pending admit while the first run is under way, none once it is
    decided or when it never began. Nothing is made until the person approves the list, so these are what curators
    weigh beside the working set. During a round of discovery, only those waiting when the round began: what a curator
    proposes in a round, the others weigh in the next."""
    if not first_run_open(store):
        return []
    return [found for p in pinned_waiting(store) if (found := stand_in(p)) is not None]


def _name(keys: dict[str, list[str]], fields: dict[str, Any]) -> str:
    for value in keys.get("name", []):
        if str(value).strip():
            return str(value).strip()
    for key in NAME_FIELDS:
        value = fields.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _folded(value: Any) -> str:
    return str(value).strip().lower().lstrip("@")


def _ours_domain(text: str, ours: Ours) -> bool:
    return any(text == d.strip().lower().lstrip("@") or text.endswith("." + d.strip().lower().lstrip("@"))
               for d in ours.domains if d.strip())


def spoken(text: Any) -> tuple[str, str]:
    """A name as written, and the address it is written with, as in `Kim Vale <kim@birch.example>`, `Kim Vale
    (kim@birch.example)` or the address alone, or ""."""
    text = str(text).strip()
    at = text.find("@")
    if at < 0:
        return text, ""
    start, end = at, at + 1  # out from the first @, so a long value is read once
    while start > 0 and text[start - 1] not in STOPS:
        start -= 1
    while end < len(text) and text[end] not in STOPS:
        end += 1
    rest = " ".join(BRACKETS.sub(" ", text[:start] + " " + text[end:]).split()).strip(" ,;:")
    found = text[start:end]
    return rest, found[7:] if found.lower().startswith("mailto:") else found


def _address(text: str) -> str:
    """A folded value, or the address it is written with as `Name <address>`."""
    return spoken(text)[1] or text


def own_value(value: Any, ours: Ours) -> bool:
    """Whether one key value is the workspace's own: one of your addresses or an address at the workspace's own domains,
    alone or written with a name as `Name <address>`, or one of those domains, or a host under one."""
    text = _address(_folded(value))
    if "@" in text:
        return ours.holds(text)
    return "." in text and " " not in text and _ours_domain(text, ours)


def own_side(keys: dict[str, list[Any]], ours: Ours) -> bool:
    """Whether keys are someone's on the workspace's own side: a value that is one of your addresses or an address at
    the workspace's own domains, or a domain of theirs, under any key."""
    return any(own_value(value, ours) for values in keys.values() for value in values)


def _addresses(keys: dict[str, list[Any]]) -> set[str]:
    return {text for values in keys.values() for value in values if "@" in (text := _address(_folded(value)))}


def _outside(keys: dict[str, list[Any]], ours: Ours) -> bool:
    """Whether keys hold an address or a domain of their own that is not on the workspace's side."""
    for values in keys.values():
        for value in values:
            text = _address(_folded(value))
            if "@" in text and not ours.holds(text):
                return True
            if DOMAIN.fullmatch(text) and not _ours_domain(text, ours):
                return True
    return False


def one_of_ours(keys: dict[str, list[Any]], ours: Ours) -> bool:
    """Whether keys are about one person on the workspace's side, as a source's record of one of your users is: one address, ours, and
    nothing outside. A meeting or a message that only includes one of your addresses is not."""
    found = _addresses(keys)
    return len(found) == 1 and own_side(keys, ours) and not _outside(keys, ours)


def _folded_name(name: Any) -> str:
    return " ".join(unicodedata.normalize("NFC", str(name)).casefold().split())


def _file_name(name: Any) -> str:
    """The file name a name makes: lower case, each run of letters or
    digits of any script kept and joined by one hyphen, at most 80 characters. Text with a slash is a path, so its
    last part counts, and a file name counts without `.md`. Its case is folded in
    full and its letters composed, so `Straße` is `strasse` and a letter written with a separate accent is the
    same letter."""
    text = unicodedata.normalize("NFC", str(name).strip()).rpartition("/")[2]
    text = text[:-3] if text.lower().endswith(".md") else text
    made: list[str] = []
    gap = False
    for char in text.casefold():
        if char.isalpha() or unicodedata.category(char) == "Nd":
            made += ["-", char] if gap and made else [char]
            gap = False
        else:
            gap = True
    return "".join(made)[:80].rstrip("-")


def same_name(name: str, mine: set[str]) -> bool:
    """Whether a name is one of `mine`, folded names: it folds to one, or makes the file name one makes, so a trailing
    mark or a hyphen in place of a space names the same one, in any
    script, and so does a path to their article."""
    made = _file_name(name)
    return _folded_name(name) in mine or bool(made) and made in {_file_name(n) for n in mine}


def _held(store: Store, sources: Iterable[str], only: Collection[tuple[str, str]] | None = None) \
        -> list[tuple[Any, dict[str, Any]]]:
    """Each record `sources` hold, with its row, or those of `only`, by source and id, read from no other row."""
    return [(record_from(row), row) for source in dict.fromkeys(sources) for row in store.state(f"held:{source}") or []
            if only is None or (row.get("source"), row.get("id")) in only]


def own_record(record: Record, ours: Ours) -> bool:
    """Whether a record is about someone on the workspace's own side: its keys hold one of your addresses or one at
    the workspace's own domains, or it marks its own name as yours under `ours`, as a 1:1 note named for one of
    your people does, whose own address its source keeps out of its keys."""
    keys = {str(k): [str(v) for v in vs] for k, vs in record.keys.items()}
    name = _folded_name(_name(keys, record.fields))
    return own_side(keys, ours) or bool(name) and name in own_of(record, ours)


def own_held(store: Store, sources: Iterable[str], ours: Ours) -> set[tuple[str, str]]:
    """The held records on the workspace's own side, as `own_record` tells them, by source and id."""
    return {(record.source, record.id) for record, _ in _held(store, sources) if own_record(record, ours)}


def own_of(record: Record, ours: Ours) -> list[str]:
    """The names, folded, a record gives as people on the workspace's own side: its own name when it is about one
    person on that side, and every name its source marks as the workspace's own under `ours`, such as the people
    of a note's attendees line whose addresses were ours. A meeting or a message that includes one of your
    addresses names nobody by its own name, since that is often the other side's."""
    keys = {str(k): [str(v) for v in vs] for k, vs in record.keys.items()}
    own = [_name(keys, record.fields)] if one_of_ours(keys, ours) else []
    marked = [str(n).partition(" <")[0] for n in record.fields.get("ours") or []]  # two of one name come with addresses
    return list(dict.fromkeys(n for n in map(_folded_name, [*own, *marked]) if n))


def keep_own(store: Store, source: str, records: Iterable[Record], ours: Ours, gone: Iterable[str] = ()) -> None:
    """Keep the names each record a source just listed gives as the workspace's own, under `own:<source>` by the
    record's id, and forget those of the records it removed. A pass calls this as soon as a source is listed,
    before any curator runs and before any record is held or read, so `own_names` holds them from the first
    pass on."""
    fresh = {record.id: own_of(record, ours) for record in records}
    drop = {*gone, *fresh}
    was = store.state(f"own:{source}") or {}
    now = {**{k: v for k, v in was.items() if k not in drop}, **{k: v for k, v in fresh.items() if v}}
    if now != was:
        update_state(store, f"own:{source}", lambda kept: {
            **{k: v for k, v in (kept or {}).items() if k not in drop}, **{k: v for k, v in fresh.items() if v}})


def weighed(ours: Ours) -> dict[str, list[str]]:
    """Who is on the workspace's own side, as `OWN_WEIGHED` keeps it: your addresses and its domains, sorted."""
    return {"addresses": sorted({a.strip().lower() for a in ours.addresses if a.strip()}),
            "domains": sorted({d.strip().lower().lstrip("@") for d in ours.domains if d.strip()})}


def reweigh_own(store: Store, source: str, records: Iterable[Record], ours: Ours) -> None:
    """Read again who each record of a source's listing in full names as the workspace's own, by `ours`: the names
    `keep_own` keeps, and those the record's held listing and its record read already keep, under `held:<source>`
    and `ours:<source>`. So a domain made the workspace's own, or no longer its own, reaches the names of a record
    listed before the change."""
    fresh = {record.id: record for record in records}
    keep_own(store, source, fresh.values(), ours)
    marked = {id: [str(n) for n in record.fields.get("ours") or [] if str(n).strip()] for id, record in fresh.items()}
    if set(store.state(f"ours:{source}") or {}) & set(fresh):
        update_state(store, f"ours:{source}", lambda now: {
            k: marked.get(k, v) for k, v in (now or {}).items() if k not in fresh or marked[k]})
    if any(row.get("id") in fresh for row in store.state(f"held:{source}") or []):
        update_state(store, f"held:{source}", lambda now: [
            asdict(replace(fresh[row["id"]], body=None)) | {"listed_at": row.get("listed_at") or ""}
            if row.get("id") in fresh else row for row in now or []])


def own_names(store: Store, sources: Iterable[str], ours: Ours) -> set[str]:
    """The names, folded, of the people on the workspace's own side, which their labels read, as `own_of` reads
    them from a record: from each record a source listed, which a pass keeps under
    `own:<source>` as soon as it lists and before any curator runs, from each held record, and from each record
    read already, whose marked names the runner keeps under `ours:<source>`. So the set is whole before the
    first curator of any pass, a first run's discovery among them, and before any fact exists."""
    out: set[str] = set()
    for record, _ in _held(store, sources):
        out |= set(own_of(record, ours))
    for source in dict.fromkeys(sources):
        for kept in (store.state(f"own:{source}") or {}, store.state(f"ours:{source}") or {}):
            for names in kept.values():
                out |= {folded for n in names or [] if (folded := _folded_name(n))}
    return out
