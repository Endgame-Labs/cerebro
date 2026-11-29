"""Curation: which articles a collection holds, and so which records are in the working set.

The working set is every article whose status is `active`. A record is in scope, and so extracted, when one of its
keys binds it to an article in the working set, and held when it binds only to articles out of it. A record bound to
none is held when it names a collection a curator keeps, and extracted otherwise, so a workspace with no curator
extracts what it lists.

A curator, `<collection>/curator.md`, runs on its collection through `compile.run_agent`, held to the compilation cap
and recorded like any run. Its tools, on every run, are the five acts a caller has too, each naming its article by a
path in slug form and stating it as one `frontmatter` of title, identity, aliases, instructions and linked:
- `admit` puts an article in the working set, or brings an archived one back;
- `edit` changes an article that exists;
- `archive` takes an article out of the working set and keeps it, marked `archived`;
- `merge` folds one article into another behind a redirect, as it states the one that stays, or says two are distinct;
- `split` states what stays on an article and each new article it makes;
then `reject`, which turns down a proposal of another curator's on the collection, `fetch`, where one of the
workspace's sources answers questions, and every tool an app gives. An act on an article of another collection waits
there as a proposal, for that collection's curator.

Who decides: each act files a row of the `proposals` log. A caller's act lands at once, anywhere. A curator's lands
when its `authority` grants the kind, and `edit` always, and any other waits for a caller, whose yes applies it as
stated. A proposal a caller accepted that asks for judgment, a tell's or another curator's, is carried out by the
collection's curator on its next run: its act names the proposal by id and lands, whatever its authority, and the
yes stays that caller's one decision. `apply` makes the change, the one place articles change. Merges, redirects and
`distinct_from` pairs are rows of the `merges` log, and every write goes through the store's own methods.

A curator may not undo what a caller decided, yes or no, until something new about it arrives: `turned_down` refuses
the act, and its deferred list shows the admits a caller turned down. On the workspace's first run a curator runs in
proposal mode, as `proposing` says: every admit it makes, into its collection or another, waits for a caller, so what
it would admit is one list a caller decides.
"""

from __future__ import annotations

import functools
import json
import re
import uuid
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .agent import Agent, AgentFileError, Authority, load_agent
from .apps import bind
from .article import Article, Identity, Property, made_by_its_agent
from .budget import Ledger
from .caller import Caller
from .clock import Clock, stamp, system_clock
from .compile import agent_surface, drop_material, keep_judge, run_agent, unmirrored
from .connector import NOBODY, Connector, Ours, Record, masking, registrable, same_event
from .connectors import CONNECTORS
from .errors import CerebroError
from .evidence import Evidence, EvidenceError, Item, KeepJudge, Starter, _item, fingerprint, gather
from .expiry import KIND as EXPIRE
from .facts import SAVED, Extraction, record_name
from .fetch import askable, fetch_tool
from .held import (
    FIRST_RUN_KEY,
    OWN_SIDE,
    held_for,
    own_names,
    passed_first_run,
    pinned_waiting,
)
from .identity import ADMITTED_FROM, follow, naming_keys, reached, redirects, working, would_bind
from .lookup import LINKED, Lookup, OperationError
from .models import Decider, ModelSpec
from .project import read_ours
from .records import (
    APPLIES,
    Decision,
    Gone,
    Proposal,
    _proposal,
    _refuse_secret,
    _slug,
    proposals,
    propose,
)
from .run import WROTE_NOTHING, AgentRun, Run
from .store import Store, record_from, scrubbed, update_state
from .workspace import Workspace

if TYPE_CHECKING:
    from .app import Cerebro
    from .records import DecideResult

__all__ = [
    "APPLIES",
    "CurateError",
    "Curated",
    "address_form",
    "apply",
    "curator_order",
    "in_scope",
    "proposing",
    "run_curator",
    "unbuilt",
    "working_set",
]


COLLECTION = re.compile(r"[a-z0-9][a-z0-9-]*")  # a folder under articles/, as an admit's collection names it
MAX_PER_CALL = 500  # records one call admits or leaves out
LEFT_OUT = "left-out"  # the log of the candidates a curator weighed and did not admit, each with its reason


class CurateError(CerebroError, ValueError):
    """A curator's call cannot land as asked. Its tool replies with the line, and the run goes on."""


@dataclass
class Curated:
    """What one curator run did: articles admitted and archived, proposals filed for a person, by id, and its run.
    `merged` and `split` name the articles folded away and brought back, and `notes` what the run went without. With
    nothing it reads moved since its last run, `skipped` is true and there is no run."""

    admitted: list[str] = field(default_factory=list)
    archived: list[str] = field(default_factory=list)
    proposed: list[str] = field(default_factory=list)
    run: Run | None = None
    merged: list[str] = field(default_factory=list)
    split: list[str] = field(default_factory=list)
    edited: list[str] = field(default_factory=list)
    carried: list[str] = field(default_factory=list)  # the accepted proposals it carried out, by id
    notes: list[str] = field(default_factory=list)
    skipped: bool = False
    read: int = 0  # what its evidence returned, every line's items: none when it had nothing to read yet


# -- the working set, and the order curators run in --------------------------------------------------------------------

def working_set(store: Store) -> list[Identity]:
    """Every article in the working set, in any collection: those `identity.working` holds, the same test `in_scope`
    binds a record by, so what the app hands a connector as its bounds is what a pass extracts."""
    return [article.identity for collection in store.collections() for article in store.query(collection)
            if working(store, article.identity.id)]


def in_scope(store: Store, record: Record, *, curated: Collection[str] = ()) -> bool:
    """Whether a listed record is extracted. It is when a key binds it to an article in the working set, and not
    when it binds only to articles out of it. One bound to none is held when its collection, `into`, is one of
    `curated`, the collections a curator keeps, and extracted otherwise. A key the record only carries counts here,
    as the domain of a part's parties puts the part in scope with its parent, though it binds the part to nothing."""
    ids = reached(store, record)
    if ids:
        return any(working(store, id) for id in ids)
    return not (record.into and record.into in curated)


def unbuilt(agents: list[Agent]) -> list[str]:
    """A line for each thing an agent file asks for that the workspace skips, naming the file, so nothing is skipped
    in silence: a curator that declares no evidence, which reads no held record."""
    lines = []
    for agent in agents:
        name = f"agents/{agent.id}.md"
        if agent.role == "curator" and not agent.evidence:
            lines.append(f"{name} declares no evidence, so it reads no held record and runs on its "
                         "tools alone: add - held: {} under evidence: to read what its sources hold for "
                         f"{agent.target}")
    return lines


def _reads(agent: Agent) -> set[str]:
    """The collections an agent's evidence reads by name: a `query` or `left` from one, and an `articles` line's
    paths and folders, each by its first part."""
    read: set[str] = set()
    for line in agent.evidence:
        args = line.args if isinstance(line.args, dict) else {}
        if line.kind in ("query", "left") and isinstance(args.get("from"), str):
            read.add(args["from"].removeprefix("articles/"))
        elif line.kind == "articles":
            paths = line.args if isinstance(line.args, list) else [line.args]
            read |= {str(p).removeprefix("articles/").split("/")[0] for p in paths if isinstance(p, str)}
    return read


def curator_order(curators: list[Agent]) -> list[Agent]:
    """The order curators run in, one at a time, as a person reads it from the workspace's folder: a curator whose
    evidence reads another curator's collection runs after that curator, so it weighs what that one admitted in the
    same pass, and otherwise in the order of their files' paths. Curators that read each other run in path order."""
    left = sorted(curators, key=lambda agent: agent.id)
    by_collection = {agent.target: agent.id for agent in left}
    after = {agent.id: {by_collection[c] for c in _reads(agent) if c in by_collection} - {agent.id} for agent in left}
    order: list[Agent] = []
    while left:
        placed = {agent.id for agent in order}
        ready = next((agent for agent in left if after[agent.id] <= placed), None)
        if ready is None:  # a cycle: its first by path goes first, and the rest follow as they can
            ready = left[0]
        order.append(ready)
        left.remove(ready)
    return order


def nothing_to_weigh(agent: Agent, *, lookup: Lookup, store: Store, functions: dict[str, Callable[..., Any]],
                     workspace: Workspace | None, root: Path, clock: Clock, sources: Mapping[str, Connector],
                     ours: Any = None) -> bool:
    """Whether the curator `agent` has nothing to propose from: no source answers its questions, no other curator's
    proposal waits on its collection, its sources hold no record for its collection, whether or not its file reads
    them, and its other evidence lines gather nothing. A line that does not read is its run's to say, so the curator
    is asked."""
    if askable(sources) or _on_yours(store, agent):
        return False
    if held_for(store, agent.target, sorted(sources), ours=ours).total:
        return False
    lines = [line for line in agent.evidence if line.kind != "held"]
    try:
        gathered = gather(replace(agent, evidence=lines), lookup, functions, workspace, writers=[agent.id], root=root,
                          now=clock(), sources=sources)
    except Exception:  # noqa: BLE001 - the run says what the gather could not read
        return False
    return not any(entry.items or entry.files for entry in gathered)


# -- who decides: proposal mode, and what a person decided -------------------------------------------------------------

def proposing(store: Store, agent: str) -> bool:
    """Whether the curator `agent`, by its id, runs in proposal mode: each admit it makes waits for a person, whatever
    its authority says. That holds for every curator while the workspace's first run, as `first_run`
    keeps it, is undecided, and after it for a curator no admit of which a person has decided since it began. With no
    first run kept, a curator is in proposal mode while it is late: its own first run is not over
    (`in_own_first_run`), and the workspace's is, by `pass_first_run` or `left_first_run`. A workspace that never began
    a first run and that nothing went past has no proposal mode."""
    session = store.state(FIRST_RUN_KEY)
    if not isinstance(session, dict):
        return (passed_first_run(store) or left_first_run(store)) and in_own_first_run(store, agent)
    if session.get("status") != "done":
        return True
    since = str(session.get("at") or "")
    return not any(p.kind == "article.admit" and p.by.name == agent and p.status in ("accepted", "rejected")
                   and p.decided_by is not None and p.decided_by.kind == "person" and (p.decided_at or "") >= since
                   for p in proposals(store))


def for_a_person(store: Store, waiting: Iterable[Proposal]) -> set[str]:
    """The ids of the `waiting` proposals a person decides, whatever collection they are for, so no curator holds
    them: each a list showed a person who left it, as the first run's session keeps it offered, and each admit a
    curator in proposal mode filed, a row of its late list."""
    session = store.state(FIRST_RUN_KEY)
    offered = {str(id) for id in session.get("offered") or []} if isinstance(session, dict) else set()
    admits = [p for p in waiting if p.kind == "article.admit" and p.by.kind == "agent"]
    listing = {name for name in {p.by.name for p in admits} if name.endswith("/curator") and proposing(store, name)}
    return offered | {p.id for p in admits if p.by.name in listing}


def in_own_first_run(store: Store, agent: str) -> bool:
    """Whether the curator `agent`, by its id, is still in its own first run: no decided proposal
    ends it. One the curator filed ends it, whoever decided it, and so does an archive
    or a merge of an article of its collection, or an admit into it by a caller that is no agent, other than a
    person's own admit by hand. A correction or an instruction ends nothing."""
    collection = agent.split("/")[0] + "/"
    for p in proposals(store):
        if p.status == "waiting" or p.kind in ("fact.retract", "record.retract", "article.instruct"):
            continue
        if p.by.name == agent:
            return False
        if p.kind == "article.admit" and p.target.startswith(collection) and p.by.kind not in ("agent", "person"):
            return False
        if p.kind in ("article.archive", "article.merge") and p.target.startswith(collection):
            return False
    return True


def left_first_run(store: Store) -> bool:
    """Whether some curator's collection has left its first run, which puts the workspace past its own: a decided
    proposal of a curator's own, or a decided archive or merge."""
    return any(p.status != "waiting" and p.kind not in ("fact.retract", "record.retract", "article.instruct")
               and (p.by.kind == "agent" and p.by.name.endswith("/curator")
                    or p.kind in ("article.archive", "article.merge")) for p in proposals(store))


def renewed(store: Store, sources: Collection[str], article: str, payload: Mapping[str, Any], since: str) -> bool:
    """Whether something new names what a deferred admit of `article` named: a record one of `sources` holds, dated
    after `since`, that the admit's keys or name would bind. A deferral holds until then."""
    front = dict(payload.get("frontmatter") or payload)
    keys = {str(k): list(v) for k, v in dict(front.get("identity") or front.get("keys") or {}).items()
            if isinstance(v, list)}
    name = str(front.get("title") or front.get("name") or "")
    for source in sources:
        for row in store.state(f"held:{source}") or []:
            record = record_from(row)
            if record.at and since and record.at > since and would_bind(store, article, keys, name, record):
                return True
    return False


OPPOSITE = {"article.admit": "article.archive", "article.archive": "article.admit",
            "article.merge": "article.split", "article.split": "article.merge"}
KEEP = "article.keep"  # a merge that keeps its two articles apart, told from a merge


def _act(p: Proposal) -> str:
    return KEEP if p.kind == "article.merge" and p.payload.get("distinct") else p.kind


def _thing(moved: dict[str, str], kind: str, target: str, payload: Mapping[str, Any]) -> frozenset[str]:
    """What an act is of: a merge's or keep-apart's pair, in either order; a split's article, by the redirects
    `moved`, and the new articles it names; or the article a path leads to."""
    if kind in ("article.merge", KEEP):
        return frozenset({target, str(payload.get("with") or "")})
    into = [str(new.get("article")) for new in payload.get("into") or [] if isinstance(new, dict)]
    return frozenset({follow(target, moved), *(into if kind == "article.split" else [])})


def _alike(one: frozenset[str], other: frozenset[str]) -> bool:
    """Whether two acts are of one thing: what one is of holds what the other is of, so a split of an article is of
    the merge that made it, and a split asked of an article is of the split that answers it."""
    return one <= other or other <= one


def _when(p: Proposal) -> str:
    """When a caller's decision was made: for a yes carried out, when it was carried out."""
    return str(p.applied.get("at") or p.decided_at) if p.status == "accepted" else p.decided_at


def _latest(rows: Iterable[Proposal]) -> Proposal | None:
    """The latest decision of `rows`: of two at one time, the one the other names, which it carried out."""
    rows = list(rows)
    named = {id for p in rows for id in p.cites}
    return max(rows, key=lambda p: (_when(p), p.id in named), default=None)


def record_at(store: Store, source: str, id: str) -> str:
    """A record's own time, as its source or teller gave it, or "" when it gave none: a told record's, or what the
    facts layer kept when it took the record in."""
    if (told := store.record(id)) is not None:
        return told.at or ""
    return str((store.state(f"{SAVED}{source}/{id}") or {}).get("dated") or "")


def _news(store: Store, extraction: Extraction | None, sources: Collection[str], articles: Iterable[str],
          payload: Mapping[str, Any], since: str) -> bool:
    """Whether something new arrived about these articles after `since`: a fact tied to one whose record's own time
    is later, or a record held for its collection, dated later, that its keys or name would bind. A fact's tie time
    is no measure: a pass ties old facts again, and an admit brings old held records in."""
    ids = [f for a in articles for f in store.facts_of(a)]
    for fact in extraction.facts(ids=ids) if extraction is not None and ids else []:
        if (at := record_at(store, fact.source, fact.record)) and at > since:
            return True
    for a in articles:
        found = store.article(a)
        named = {"keys": found.identity.keys, "name": found.identity.title} if found is not None else payload
        if renewed(store, sources, a, named, since):
            return True
    return False


def _undoes(act: str, p: Proposal) -> bool:
    """Whether the act undoes the caller's decision `p` on the same thing: the opposite of what it accepted, or what
    it rejected. A merge undoes a keep-apart too."""
    if p.status == "rejected":
        return _act(p) == act
    return _act(p) == OPPOSITE.get(act) or act == "article.merge" and _act(p) == KEEP


def turned_down(store: Store, extraction: Extraction | None, sources: Collection[str], kind: str, target: str,
                payload: Mapping[str, Any], named: Iterable[Proposal] = ()) -> str:
    """Why a curator's admit, archive, merge or split would undo what a caller decided, or "": the caller's latest
    word on the act and its opposite for this thing, when the act would undo it and nothing new has arrived since.
    The accepted proposals the act carries out, `named`, are their caller's latest word on their own things, so they
    never refuse it."""
    if kind not in OPPOSITE:
        return ""
    named = list(named)
    act = KEEP if kind == "article.merge" and payload.get("distinct") else kind
    rows = [replace(p, target=str(p.applied.get("article") or p.target))  # a yes carried out is of the article it landed on
            for p in proposals(store) if p.decided_by is not None and p.decided_by.kind == "person"
            and p.status in ("accepted", "rejected") and p.kind in (kind, OPPOSITE[kind])
            and all(p.id != q.id for q in named)]
    moved = redirects(store)
    thing = _thing(moved, act, target, payload)
    if any(_alike(_thing(moved, _act(q), q.target, q.payload), thing) for q in named):
        return ""
    latest = _latest(p for p in rows if _alike(_thing(moved, _act(p), p.target, p.payload), thing))
    if latest is None or not _undoes(act, latest) or _news(store, extraction, sources, sorted(thing), payload,
                                                           _when(latest)):
        return ""
    asks = "" if not named else (f". The ask this act carries out, {', '.join(q.id for q in named)}, stays accepted "
                                 f"until then, or until a caller asks for {' and '.join(sorted(thing))} itself")
    return _refusal(store, latest, act) + asks


def _refusal(store: Store, p: Proposal, act: str) -> str:
    """The line that names the caller's decision an act would undo, its reason, and what lifts it. It says "a caller",
    never a name: a curator reads its own refusal."""
    told = next((r.body for id in p.cites if (r := store.record(id)) is not None), "")
    why = " ".join((p.decision_reason or p.reason or told).split())
    why = f": {why}" if why else ""
    pair = " and ".join(sorted(_thing({}, _act(p), p.target, p.payload)))
    if p.status == "rejected":
        verb = "keep-apart" if _act(p) == KEEP else p.kind.partition(".")[2]
        return (f"a caller rejected {verb} of {pair} in {p.id}{why}: it is not done again until a new fact or record "
                "about it arrives")
    did = {"article.admit": f"admitted {p.target}", "article.archive": f"archived {p.target}",
           "article.merge": f"merged {pair}", KEEP: f"kept {pair} apart", "article.split": f"split {pair}"}[_act(p)]
    undo = {"article.admit": "an admit of it", "article.archive": "an archive of it",
            "article.merge": "a merge of them", "article.split": "a split of them"}[act]
    return f"a caller {did} in {p.id}{why}: {undo} is not done until a new fact or record about it arrives"


def another_curators(p: Proposal, curator: str) -> bool:
    """Whether a curator other than `curator`, by its id, filed the row: never a caller's."""
    return p.by.kind == "agent" and p.by.name.count("/") == 1 and p.by.name.endswith("/curator") \
        and p.by.name != curator


def cited(rows: Iterable[Proposal]) -> set[str]:
    """The ids the waiting rows among `rows` name, and those not carried out yet: each waits, or is carried out, with
    the act that names it."""
    return {id for q in rows if q.status == "waiting" or not carried_out(q) for id in q.cites}


def carried_out(p: Proposal) -> bool:
    """Whether a row's act is done: any but an accepted admit, edit, archive, merge or split with `applied` empty,
    which its collection's curator carries out."""
    return not (p.status == "accepted" and p.kind in APPLIES and not p.applied)


def may_answer(agent: Agent, p: Proposal, named: Collection[str]) -> bool:
    """Whether the curator `agent` answers the row `p` of its collection: an accepted one not carried out yet, whoever
    filed it and whatever act names it, or a waiting one another curator filed that is not among `named`, the rows a
    waiting act names, as `cited` gives them."""
    if not p.target.startswith(agent.target + "/"):
        return False
    return not carried_out(p) or p.id not in named and p.status == "waiting" and another_curators(p, agent.id)


def repeated(store: Store, by: Caller, kind: str, target: str, payload: dict[str, Any]) -> str:
    """Why an ask is not filed, or "": the same asker's own ask of the same kind, target and payload waits already, so
    it says nothing new. One that differs in any of them is filed beside it."""
    same = next((p for p in proposals(store, "waiting") if p.by == by and p.kind == kind and p.target == target
                 and p.payload == payload), None)
    return f"{kind.partition('.')[2]} of {target} waits already, in {same.id}, with nothing new: it is not filed " \
        "again" if same is not None else ""


def moot_archive(store: Store, target: str) -> str:
    """Why an archive filed earlier has nothing left to do with the article as it stands, or "": it was merged away
    or archived since."""
    found = store.article(target)
    if found is None:
        return f"{target} is gone"
    article = found.identity
    if article.status == "merged":
        return f"{article.id} was merged into {redirects(store).get(article.id, 'another article')} since"
    if article.status == "archived":
        return f"{article.id} is archived already"
    return ""


def moot(store: Store, p: Proposal) -> str:
    """Why an accepted proposal not carried out yet has nothing left to do, or "": its target is gone, or its change
    is made already."""
    if p.kind == "article.admit":
        found = store.article(follow(p.target, redirects(store)))
        return f"{found.identity.id} is in the working set already" if found and found.identity.status == "active" \
            else ""
    if p.kind == "article.archive":
        return moot_archive(store, p.target)
    if p.kind == "article.merge":
        return next((why for id in (p.target, str(p.payload.get("with", ""))) if "merged into" in (
            why := moot_archive(store, id)) or why.endswith("is gone")), "")
    return "" if store.article(p.target) else f"{p.target} is gone"


def yes_left(store: Store, collection: str) -> list[str]:
    """The ids of the accepted proposals of `collection` its curator has not carried out yet, oldest first."""
    return [p.id for p in proposals(store, "accepted") if not carried_out(p) and p.target.startswith(collection + "/")]


def new_yes(store: Store, agent: Agent) -> bool:
    """Whether a proposal of the curator's collection was accepted since its last run, and waits to be carried
    out: a new yes is new work, whatever the curator's heartbeat."""
    since, left = store.state(f"told:{agent.id}") or 0, set(yes_left(store, agent.target))
    return any(row.seq > since and row.data.get("id") in left and row.data.get("status") == "accepted"
               for row in store.rows("proposals"))


def close_moot(store: Store, collections: Collection[str]) -> list[str]:
    """Withdraw each accepted proposal of `collections` not carried out yet that has nothing left to do, with why,
    so no curator's run is paid for it. Gives a line for each."""
    lines = []
    for p in proposals(store, "accepted"):
        if not carried_out(p) and p.target.split("/")[0] in collections and (why := moot(store, p)):
            propose(store, replace(p, status="withdrawn", decision_reason=f"{why}, so nothing is left to do"))
            lines.append(f"{p.id} {p.kind.partition('.')[2]} of {p.target}: withdrawn, as {why}")
    return lines


def brought_back(store: Store, a: str, b: str) -> str:
    """What a merge of `a` and `b` would undo, or "": an archive of one while the other is in the working set, as
    the merged article stays in it, with the row that archived it and who decided it."""
    found = [store.article(id) for id in (a, b)]
    status = [f.identity.status if f is not None else "" for f in found]
    if sorted(status) != ["active", "archived"]:
        return ""
    gone = (a, b)[status.index("archived")]
    row = next((p for p in reversed(proposals(store, "accepted")) if p.kind == "article.archive" and p.target == gone),
               None)
    by = f", archived in {row.id} by {row.decided_by.name if row.decided_by else row.by.name}" if row else ""
    return f"{gone} is archived{by}, and it comes back into the working set in the merged article"


# -- key weights, which the record binding of `identity` reads ----------------------------------------------

# How strong a key is as an identity, which tells two asks for an article apart: the engine's address keys here, and a key a source issues
# as its connector's `IDENTITY_KEYS`. A key nobody declares weighs 0.
ADDRESS_WEIGHTS = {"email": 100, "domain": 10}


class KeyWeightError(CerebroError):
    """Two connectors declare different weights for one key, so a merge could not tell which holds."""


def key_weights(connectors: Mapping[str, type[Connector]] | None = None) -> dict[str, int]:
    """The weight of each key: the engine's address keys, and each key a connector of `connectors` declares, by
    default every kind the app builds, whether or not a workspace has a source of it, since a key can arrive through
    another source. Two connectors that declare one key at different weights are refused."""
    connectors = CONNECTORS if connectors is None else connectors
    table = dict(ADDRESS_WEIGHTS)
    said: dict[str, str] = {key: "the engine's address keys" for key in table}
    for kind, built in sorted(connectors.items()):
        for key, weight in dict(getattr(built, "IDENTITY_KEYS", {}) or {}).items():
            key, weight, who = str(key), int(weight), f"{built.__name__} (kind {kind})"
            if key in table and table[key] != weight:
                raise KeyWeightError(f"the key {key} weighs {table[key]} by {said[key]} and {weight} by {who}: "
                                     "declare one weight for it, on the connector that issues it")
            table[key], said[key] = weight, said.get(key, who)
    return table


def workspace_weights(connectors: Iterable[Connector]) -> dict[str, int]:
    """The built-in table, and each key only a workspace's own connectors declare, at the weight they agree on. A
    built-in weight stands whatever a workspace's connector says of the key, so no source's name decides it."""
    built, said = key_weights(), dict[str, set[int]]()
    for connector in connectors:
        for key, weight in connector.IDENTITY_KEYS.items():
            said.setdefault(str(key), set()).add(int(weight))
    return {**{key: weights.pop() for key, weights in said.items() if len(weights) == 1}, **built}


def weights_of(store: Store) -> Mapping[str, int]:
    """How strong each key is as an identity in a workspace: as the app set it on the store from its sources, else
    the table every kind of source declares."""
    return store.weights if store.weights is not None else key_weights()


def address_form(keys: dict[str, list[Any]]) -> dict[str, list[str]]:
    """Keys as a connector's `address_keys` writes them, so an admit binds what a source lists: an `email` in lower
    case, and a `domain` as the part an organization registers, so `www.Alder.example` is `alder.example`."""
    out: dict[str, list[str]] = {}
    for key, values in keys.items():
        written = [str(v).strip() for v in values if str(v).strip()]
        if key == "email":
            written = [v.lower() for v in written]
        elif key == "domain":
            written = [registrable(v) for v in written]
        if written:
            out[str(key)] = list(dict.fromkeys(written))
    return out


def same_thing(one: Mapping[str, Iterable[Any]], other: Mapping[str, Iterable[Any]],
               weights: Mapping[str, int]) -> bool | None:
    """Whether two sets of keys name one thing, by the strongest key that names one thing, one `weights` puts above 0,
    which both carry: one when they share a value of it, as an event and its recording do, and two when they share
    none. None when they carry no such key in common. A weaker key shared, as a domain, makes no two things one.
    Values are read as an admit writes them, so `www.alder.example` is `alder.example`."""
    mine, theirs = ({k: _lower(vs) for k, vs in address_form({k: list(vs) for k, vs in keys.items()}).items()
                     if weights.get(k, 0) > 0} for keys in (one, other))
    if not (both := [k for k in mine if k in theirs]):
        return None
    top = max(weights[k] for k in both)
    return any(same_event(mine[k], theirs[k]) if k == "calendar_event_id" else bool(mine[k] & theirs[k])
               for k in both if weights[k] == top)



# -- keys and frontmatter, as an act gives them -----------------------------------------------------------------------

def word(name: str) -> str:
    """A key name folded for case and spacing, so `Thing Code` and `thing_code` read alike."""
    return "_".join(name.casefold().replace("_", " ").split())


def read_keys(given: Iterable[tuple[Any, list[Any]]], spellings: Sequence[str]) -> dict[str, list[Any]]:
    """Keys as a sender gives them, read as it means them. A name that is one of `spellings` is itself. Any other is
    read as the first of them that spells it in another case or spacing, so `Thing Code` is a source's `thing_code`,
    else as it was first given, so two spellings of one name are one key."""
    spelled: dict[str, str] = {}
    for name in spellings:
        spelled.setdefault(word(name), name)
    out: dict[str, list[Any]] = {}
    for name, values in given:
        name = str(name).strip()
        key = name if name in spellings else spelled.setdefault(word(name), name)
        out[key] = list(dict.fromkeys([*out.get(key, []), *values]))
    return out


FRONTMATTER = ("title", "identity", "aliases", "instructions", "linked")  # what an act states of an article


def frontmatter(given: Any, spellings: Sequence[str]) -> dict[str, Any]:
    """An act's `frontmatter` as it lands: `title` and `instructions` text, `identity` a map of each key to its
    values, its names read as `read_keys` reads them, and `aliases` and `linked` lists. A part left out is not in it.
    Refused, with the line that says what to give, for a part an act does not take, as an agent's field."""
    if given is None:
        return {}
    if not isinstance(given, dict):
        raise CurateError("frontmatter is a map: give { title, identity, aliases, instructions, linked }")
    if wrong := [str(k) for k in given if k not in FRONTMATTER]:
        raise CurateError(f"frontmatter takes {_either(list(FRONTMATTER), 'and')}, not {_either(wrong)}: an "
                          "article's agents set its other fields")
    out: dict[str, Any] = {}
    for part in ("title", "instructions"):
        if part in given:
            if not isinstance(given[part], str):
                raise CurateError(f"frontmatter {part} is text")
            out[part] = " ".join(given[part].split())
    if "identity" in given:
        if not isinstance(given["identity"], dict):
            raise CurateError('frontmatter identity maps each key to its values, as {"domain": ["alder.example"]}')
        out["identity"] = read_keys(((k, [str(v).strip() for v in _listed(vs) if str(v).strip()])
                                     for k, vs in given["identity"].items()), spellings)
    for part in ("aliases", "linked"):
        if part in given:
            values = (" ".join(str(v).split()) for v in _listed(given[part]))
            if part == "linked":
                values = (v.removeprefix("articles/").removesuffix(".md") for v in values)
            out[part] = list(dict.fromkeys(v for v in values if v))
    return out


def _listed(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [] if value is None else [value]


def slug_path(article: str, act: str) -> str:
    """The path an act names, refused unless it is in slug form, `<collection>/<slug>`, as `things/alder-works`, with
    the line that shows the form."""
    path = article.strip().removeprefix("articles/").removesuffix(".md")
    collection, _, name = path.rpartition("/")
    slug = f"{_slug(collection) or '<collection>'}/{_slug(name) or '<slug>'}"
    if path != slug or not COLLECTION.fullmatch(collection):
        title = f", titled {name.strip()}" if name.strip() and name.strip() != _slug(name) else ""
        raise CurateError(f"{act}: {article.strip() or 'the article'} is not a path in slug form: give {slug}"
                          f"{title}, a name in frontmatter's title")
    return path


def _parts(store: Store, id: str) -> list[str]:
    """What an article holds that an act carries or leaves: each value of its keys as `key value`, each alias as
    `alias <it>`, and each link as `link <id>`."""
    found = store.article(id)
    if found is None:
        return []
    who, links = found.identity, found.properties.get(LINKED)
    return [*(f"{key} {value}" for key, values in who.keys.items() for value in values),
            *(f"alias {alias}" for alias in who.aliases),
            *(f"link {link}" for link in (links.value if links is not None and isinstance(links.value, list) else []))]


# -- applying an act: the one place admit, edit, archive, merge and split change articles -----------------------------

def apply(store: Store, proposal: Proposal, at: str) -> tuple[dict[str, Any], str]:
    """Make the change an accepted admit, edit, archive, merge or split states, through the store's own methods, and
    give what it changed, for the row's `applied`, and one line that says so. Raises `Gone` when an article the row
    names is gone, and `CurateError` when the row cannot land as stated."""
    kind = proposal.kind
    if kind == "article.admit":
        return _admit(store, proposal, at)
    if kind == "article.edit":
        return _edit(store, proposal, at)
    if kind == "article.archive":
        return _archive(store, proposal.target, at)
    if kind == "article.merge":
        return _merge(store, proposal, at)
    if kind == "article.split":
        return _split(store, proposal, at)
    raise CurateError(f"proposal {proposal.id} has kind {kind!r}, which curate does not apply: use one of "
                      f"{', '.join(APPLIES)}")


def _restate(store: Store, article: Identity, front: Mapping[str, Any], by: Caller, at: str) -> list[str]:
    """Change an article as `front` states it: each key of `identity` takes the values given, `[]` drops it, and a key
    left out stays; `aliases` and `linked` given replace the list; a `title` replaces the title; `instructions` stand
    in place of `by`'s own note to its writers, as `note` does. Gives the parts it set."""
    set_ = []
    if front.get("title"):
        article.title, set_ = front["title"], ["title"]
    for key, values in (front.get("identity") or {}).items():
        article.keys = {k: vs for k, vs in {**article.keys, key: list(values)}.items() if vs}
        set_.append(f"identity:{key}")
    if "aliases" in front:
        article.aliases, set_ = list(front["aliases"]), [*set_, "aliases"]
    _refuse_secret(store, article.id, article.title, article.keys, CurateError)
    store.set_identity(article)
    if "linked" in front:
        found = store.article(article.id)
        if found is None or (found.properties.get(LINKED) or Property(None, by, at)).value != front["linked"]:
            store.set_field(article.id, LINKED, Property(list(front["linked"]), by, at))
        set_.append("linked")
    if "instructions" in front:
        note(store, article.id, front["instructions"], by, at)
        set_.append("instructions")
    return set_


def _free(store: Store, path: str) -> Article | None:
    """The article an admit's path holds, or the one a merge folded it into, refused when it is in the working set:
    an admit of one makes nothing."""
    found = store.article(path)
    if found is not None and found.identity.status == "merged":
        found = store.article(follow(path, redirects(store)))
    if found is not None and found.identity.status == "active":
        raise CurateError(f"admit: {found.identity.id} is in the working set already: edit changes it")
    return found


def _admit(store: Store, p: Proposal, at: str) -> tuple[dict[str, Any], str]:
    """Make the article an admit names, or bring an archived one back, as its frontmatter states it, and keep the
    record it was made of, if any."""
    held = store.article(follow(p.target, redirects(store)))
    if held is not None and held.identity.status == "active" and any(
            not carried_out(q) for q in proposals(store, "accepted") if q.id in p.cites):
        return {"at": at, "article": held.identity.id}, (f"{held.identity.id} is in the working set already: the "
                                                         "ask is answered, and nothing is admitted.")
    front, found = dict(p.payload.get("frontmatter") or {}), _free(store, p.target)
    if found is None:
        collection, _, slug = p.target.rpartition("/")
        article = Identity(p.target, collection, slug, {}, "active", p.by, at, p.reason.strip())
        _refuse_secret(store, p.target, front.get("title") or slug, front.get("identity"), CurateError)
        store.create(article)
        if p.target in redirects(store):  # a path a merge led elsewhere names this article from now on
            store.append("merges", {"at": at, "redirect": p.target, "path": p.target})
        line = f"{p.target} is a new article in the working set."
    else:
        article = found.identity
        article.status = "active"
        if not made_by_its_agent(article):  # one a one-article agent made stays its own, so a leftover is still named
            article.admitted_by, article.admitted_at, article.admitted_reason = p.by, at, p.reason.strip()
        line = f"{article.id} joins the working set again."
    set_ = _restate(store, article, front, p.by, at)
    unmirrored(store, article.id, True)  # its copy is written as the pass ends
    refs = [ref for ref in [p.payload.get("record"), *(p.payload.get("records") or [])] if isinstance(ref, dict)]
    if refs:  # `records` is the first run's: the records of the rows folded into this one
        update_state(store, ADMITTED_FROM, lambda kept: {**(kept or {}), **{
            f"{ref['source']}:{ref['id']}": article.id for ref in refs}})
    made = {"created": True} if found is None else {"back": True}
    return {"at": at, "article": article.id, **made} | ({"set": set_} if set_ else {}), line


def _edit(store: Store, p: Proposal, at: str) -> tuple[dict[str, Any], str]:
    article = _article_of(store, follow(p.target, redirects(store)))
    before = _parts(store, article.id)
    set_ = _restate(store, article, dict(p.payload.get("frontmatter") or {}), p.by, at)
    return _changed(store, article.id, at, set_, before, [article.id])


def _changed(store: Store, id: str, at: str, set_: list[str], before: list[str], kept: list[str],
             more: Mapping[str, Any] | None = None) -> tuple[dict[str, Any], str]:
    """An act's `applied` and its line: the parts it set, and what the articles held before that none of `kept`
    holds now, each value, alias or link now on none."""
    now = {part for article in kept for part in _parts(store, article)}
    gone = [part for part in dict.fromkeys(before) if part not in now]
    applied = {"at": at, "article": id, **(more or {})} | ({"set": set_} if set_ else {}) | ({"gone": gone} if gone
                                                                                          else {})
    said = f"{id}: {', '.join(p.replace('identity:', 'key ') for p in set_) or 'nothing'} set."
    return applied, said + (f" Gone: {', '.join(gone)}." if gone else "")


def _proposal_id() -> str:
    """A new row's id, random so two rows filed alike at one instant differ."""
    return f"p_{uuid.uuid4().hex[:12]}"


def standing(store: Store, article: str) -> Proposal | None:
    """The curator's instruction that stands on an article: its newest from an agent that no person's instruction
    took the place of."""
    agents = [p for p in proposals(store, "accepted") if p.kind == "article.instruct" and p.target == article
              and p.by.kind == "agent"]
    return agents[-1] if agents else None


def superseded(store: Store, article: str, text: str, by: Caller) -> bool:
    """Whether a caller's instruction took the place of these words of this curator on the article: a curator that
    repeats them never undoes a caller's word."""
    return any(p.kind == "article.instruct" and p.target == article and p.by == by and p.status == "withdrawn"
               and p.decided_by is not None and p.decided_by.kind == "person"
               and p.payload.get("text") == text for p in proposals(store))


def note(store: Store, article: str, text: str, by: Caller, at: str) -> str:
    """Stand `by`'s note to an article's writers, an accepted `article.instruct` row, in place of the one it gave
    before, or with "" take its own back. A caller's takes the place of a curator's, for good, and a curator's never
    takes the place of a caller's. Gives what became of it: `written`, `standing` when the same words stand already,
    `withdrawn`, or `superseded` when a caller's note took the place of these words."""
    if by.kind == "agent" and text and superseded(store, article, text, by):
        return "superseded"
    rows = [p for p in proposals(store, "accepted") if p.kind == "article.instruct" and p.target == article]
    if text and [p.payload.get("text") for p in rows if p.by == by][-1:] == [text]:
        return "standing"
    for p in rows:
        if p.by == by:
            propose(store, replace(p, status="withdrawn", decided_at=at, decision_reason="its writer gave other words"))
        elif by.kind == "person" and text and p.by.kind == "agent":
            propose(store, replace(p, status="withdrawn", decided_by=by, decided_at=at,
                                   decision_reason="a caller's instruction took its place"))
    if not text:
        return "withdrawn"
    propose(store, Proposal(id=_proposal_id(), kind="article.instruct", target=article, by=by, at=at,
                            payload={"text": text}, status="accepted", decided_by=by, decided_at=at))
    return "written"


def _archive(store: Store, target: str, at: str) -> tuple[dict[str, Any], str]:
    if why := moot_archive(store, target):
        raise Gone(f"{why}, so nothing is left to apply")
    article = _article_of(store, target)
    article.status = "archived"
    store.set_identity(article)
    drop_material(store, article.id)
    unmirrored(store, article.id, True)  # its copy says it is archived as the pass ends
    return {"at": at, "article": article.id}, (f"{article.id} is archived: out of the working set, queries leave it out, "
                                            "and a read by id still serves it.")


def _whole(article: Identity, front: Mapping[str, Any]) -> dict[str, Any]:
    """`front` with its `identity`, when it gives one, as the whole key set: each key the article holds that it leaves
    out dropped."""
    if "identity" not in front:
        return dict(front)
    return {**front, "identity": {**{key: [] for key in article.keys}, **front["identity"]}}


def _merge(store: Store, p: Proposal, at: str) -> tuple[dict[str, Any], str]:
    a, b = _article_of(store, p.target), _article_of(store, str(p.payload.get("with", "")))
    if a.id == b.id:
        raise CurateError(f"{a.id} and {b.id} are one article: name two articles")
    if "merged" in (a.status, b.status):
        raise Gone(f"{a.id if a.status == 'merged' else b.id} was merged away already, so nothing is left to apply")
    if p.payload.get("distinct"):
        store.append("merges", {"at": at, "distinct_from": [a.id, b.id], "by": p.by.name, "proposal": p.id,
                                "reason": p.reason})
        return {"at": at, "article": a.id, "distinct": [a.id, b.id]}, f"{a.id} and {b.id} are kept apart."
    back, before = brought_back(store, a.id, b.id), [*_parts(store, a.id), *_parts(store, b.id)]
    moved = [f for f in store.facts_of(b.id) if f not in store.facts_of(a.id)]
    shared = {f: [how for how in store.ties_of(f).get(b.id, []) if how not in store.ties_of(f).get(a.id, [])]
              for f in store.facts_of(b.id) if f not in moved}
    shared = {f: hows for f, hows in shared.items() if hows}
    store.append("merges", {"at": at, "merge": [a.id, b.id], "into": a.id, "by": p.by.name, "proposal": p.id,
                            "reason": p.reason})
    a.status = "active" if "active" in (a.status, b.status) else a.status
    set_ = _restate(store, a, _whole(a, p.payload.get("frontmatter") or {}), p.by, at)
    store.set_identity(Identity(b.id, b.collection, b.title, {}, "merged", b.admitted_by, b.admitted_at,
                                b.admitted_reason))
    for fact in [*moved, *shared]:
        for how in shared.get(fact) or store.ties_of(fact).get(b.id, []):
            store.link(fact, [a.id], at, how)
    store.append("merges", {"at": at, "redirect": b.id, "to": a.id, "path": b.id})
    drop_material(store, b.id, a.id)
    applied, line = _changed(store, a.id, at, set_, before, [a.id], {"merged": b.id})
    return applied, f"{b.id} is merged into {a.id}, and its path leads there. {line}" + (
        f" {back[0].upper()}{back[1:]}." if back else "")


def _split(store: Store, p: Proposal, at: str) -> tuple[dict[str, Any], str]:
    """Split an article as stated: what stays on it, and each new article at its path. A path a merge led elsewhere
    is taken back by the new article, and one any other article holds is refused."""
    article = _article_of(store, follow(p.target, redirects(store)))
    if article.status == "merged":
        raise Gone(f"{article.id} was merged away already, so nothing is left to apply")
    before, made, sets = _parts(store, article.id), [], {}
    set_ = _restate(store, article, _whole(article, p.payload.get("frontmatter") or {}), p.by, at)
    for new in p.payload.get("into") or []:
        path, found = str(new["article"]), store.article(str(new["article"]))
        if found is not None and found.identity.status != "merged":
            raise CurateError(f"split: {path} is an article already: give each new article a path no article has")
        collection, _, slug = path.rpartition("/")
        one = Identity(path, collection, slug, {}, "active", p.by, at, p.reason.strip())
        store.set_identity(one) if found is not None else store.create(one)
        if found is not None or path in redirects(store):  # a path a merge led elsewhere is this article's again
            store.append("merges", {"at": at, "redirect": path, "path": path})
        if parts := _restate(store, one, dict(new.get("frontmatter") or {}), p.by, at):
            sets[path] = parts
        unmirrored(store, path, True)
        made.append(path)
    drop_material(store, article.id)
    applied, line = _changed(store, article.id, at, set_, before, [article.id, *made],
                             {"into": made} | ({"set_into": sets} if sets else {}))
    return applied, f"{article.id} is split, into {_either(made, 'and')}. {line}"


def _lower(values: list[str]) -> set[str]:
    return {str(v).lower() for v in values}


def _article_of(store: Store, id: str) -> Identity:
    found = store.article(id.strip().removeprefix("articles/").removesuffix(".md"))
    if found is None:
        raise Gone(f"{id} is gone, so nothing is left to apply")
    return found.identity


# -- the acts, as a curator's run or a caller makes them ---------------------------------------------------------------

def _ref(ref: Any) -> tuple[str, str]:
    """The source and id a call names a record by, each trimmed, or two empty strings."""
    if not isinstance(ref, dict):
        return "", ""
    return str(ref.get("source", "")).strip(), str(ref.get("id", "")).strip()


def _refusing(call: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    """A tool's reply: what the call gives, or the line that says why it cannot land."""
    try:
        return call()
    except (CurateError, Gone) as error:
        return {"refused": str(error), "note": f"refused: {error}"}


ANSWERS = ("Name in `proposals` the ids this act answers or carries out: a waiting proposal of another curator waits "
           "with it or lands with it, and an accepted proposal is carried out by it.")
ARTICLE = ("Name the article by its path, as things/alder-works. A path in another collection makes the act a "
           "proposal there, for its curator.")
FRONT = ("frontmatter states the article: {title, identity, aliases, instructions, linked}. identity maps each key to "
         "its values, such as {\"domain\": [\"alder.example\"]}: the article reads the facts that carry them. aliases "
         "are its other names. instructions are your note to its writers: what to look for or weigh. linked lists the "
         "articles it goes with, by path.")


class _Curation:
    """The acts one sender makes, as its tools make them: a curator in its run, or a caller, with `agent` None."""

    def __init__(self, agent: Agent | None, store: Store, clock: Clock, done: Curated,
                 extraction: Extraction | None = None, caller: Caller | None = None):
        self.agent, self.store, self.clock, self.done = agent, store, clock, done
        self.extraction = extraction
        self.collection = agent.target if agent is not None else ""
        self.caller = Caller(agent.id, "agent") if agent is not None else caller or Caller("you", "person")
        self.authority = (agent.authority if agent is not None else None) or Authority()
        self.ours: Ours = NOBODY  # who is on the workspace's own side
        self.sources: list[str] = []  # the workspace's sources by name, whose listed records an admit names
        self.wake = "hand"  # first, a schedule word, change, or hand: what woke this run
        self.own: set[str] = set()  # the folded names of the people on that side, as `own_names` gives them
        self.measure: _Measure | None = None  # how each act of a run is measured as it lands
        self.lookup: Lookup | None = None  # what `reject` decides through
        self.answers: list[str] = []  # the proposals the act under way answers, which each row it files cites
        self.taken: list[str] = []  # those its act took

    # -- what every act shares

    def now(self) -> str:
        return stamp(self.clock())

    def file(self, kind: str, target: str, payload: dict[str, Any], reason: str, lands: bool) -> tuple[str, str]:
        """A row of the `proposals` log, and a line that says what it did. One that lands is accepted and applied at
        once, as the sender's own act, and a caller's yes it carries out stays that caller's one decision. Any other
        waits. A curator's act that would undo what a caller decided, with nothing new since, is refused."""
        named = [p for p in proposals(self.store) if p.id in self.answers]
        moved = redirects(self.store)
        if kind != "article.admit" and (off := [p.id for p in named if not _alike(
                _thing(moved, kind, p.target, p.payload), _thing(moved, kind, target, payload))]):
            raise CurateError(f"{_either(off, 'and')} {'asks' if len(off) == 1 else 'ask'} about another article than "
                              f"{target}: turn {'it' if len(off) == 1 else 'them'} down with a reason")
        yes = [p for p in named if p.status == "accepted"]
        if yes and not lands:  # a yes is carried out by an act that lands, never left to wait behind one
            raise CurateError(f"{_either([p.id for p in yes], 'and')} {'is' if len(yes) == 1 else 'are'} accepted by a "
                              f"caller: carry {'it' if len(yes) == 1 else 'them'} out with an act in {self.collection}")
        if self.agent is not None:
            if why := turned_down(self.store, self.extraction, self.sources, kind, target, payload, yes):
                raise CurateError(why)
            if not yes and (why := repeated(self.store, self.caller, kind, target, payload)):  # a yes is carried out
                raise CurateError(why)
        front = payload.get("frontmatter") or {}
        _refuse_secret(self.store, target, str(front.get("title") or ""), front.get("identity"), CurateError)
        at = self.now()
        proposal = Proposal(id=_proposal_id(), kind=kind, target=target, by=self.caller, at=at, payload=payload,
                            reason=reason, cites=list(self.answers))
        note = "it waits for a caller"
        if lands:
            proposal.applied, note = apply(self.store, proposal, at)
            proposal.status, proposal.decided_by, proposal.decided_at = "accepted", self.caller, at
            if yes and kind == "article.admit" and (proposal.applied.get("created") or proposal.applied.get("back")):
                # an article reads as admitted by whoever filed what it was made from: a caller's own ask first
                made = self.store.article(proposal.applied["article"]).identity  # type: ignore[union-attr]
                made.admitted_by = next((p.by for p in yes if p.by.kind == "person"), yes[0].by)
                self.store.set_identity(made)
        else:
            self.done.proposed.append(proposal.id)
        propose(self.store, proposal)
        if proposal.status == "accepted":
            self.done.carried += [p.id for p in yes]
            for p in named:
                kept = p.status == "accepted"
                propose(self.store, replace(p, status="accepted", decided_by=p.decided_by if kept else self.caller,
                                            decided_at=p.decided_at if kept else at,
                                            decision_reason=p.decision_reason if kept else reason,
                                            applied=proposal.applied))
            for p in [q for q in proposals(self.store, "accepted") if not carried_out(q)
                      and any(q.id in n.cites for n in yes)]:  # what a caller's yes accepted with it
                propose(self.store, replace(p, applied=proposal.applied))
        self.taken = self.answers
        return proposal.id, note

    def yes(self) -> list[Proposal]:
        """The proposals a caller accepted that the act under way names, and so carries out."""
        return [p for p in proposals(self.store, "accepted") if p.id in self.answers]

    def spellings(self, *articles: Identity) -> list[str]:
        """The key names a key given in another case or spacing is read as, each once, in the order that decides
        between two that fold alike: those of the records its sources listed, as a fact carries them, then those of
        `articles`."""
        listed = (key for source in self.sources for row in self.store.state(f"held:{source}") or []
                  for key in row.get("keys") or {})
        return list(dict.fromkeys([*listed, *(key for who in articles for key in who.keys)]))

    def answering(self, ids: list[str] | None, kind: str, act: Callable[[], dict[str, Any]],
                  distinct: bool = False) -> dict[str, Any]:
        """Run an act of `kind`, a keep-apart when `distinct`, that answers the proposals `ids`, each one this sender
        may answer that asks for the same act, checked before anything is filed: each row the act files cites them,
        and they are accepted with it or wait with it. The act reads the store as it lands, in one write. Its reply
        gives the ids it took."""
        with self.store.exclusive():
            rows = {p.id: p for p in proposals(self.store)}
            named = cited(rows.values())
            if wrong := [id for id in ids or [] if id not in rows or not self.may_answer(rows[id], named)]:
                raise CurateError(f"{_either(wrong, 'and')} {'is not one' if len(wrong) == 1 else 'are not ones'} you "
                                  "decide: answer the proposals that wait or that a caller accepted")
            if other := [id for id in ids or [] if rows[id].kind != kind
                         or bool(rows[id].payload.get("distinct")) != distinct]:
                raise CurateError(f"{_either(other, 'and')} {'asks' if len(other) == 1 else 'ask'} for another act "
                                  f"than {'keeping two apart' if distinct else kind.partition('.')[2]}: turn "
                                  f"{'it' if len(other) == 1 else 'them'} down with a reason")
            self.answers, self.taken = list(ids or []), []
            try:
                out = act()
            finally:
                self.answers = []
        status = {p.id: p.status for p in proposals(self.store) if p.id in self.taken}
        took = {"carried_out": [id for id in self.taken if status.get(id) == "accepted"],
                "waits_with_it": [id for id in self.taken if status.get(id) == "waiting"]}
        return out | {k: v for k, v in took.items() if v}

    def may_answer(self, p: Proposal, named: Collection[str]) -> bool:
        """Whether this sender answers the row `p`: a caller any that waits or that a caller accepted and is not
        carried out yet, and a curator those `may_answer` gives it."""
        if self.agent is None:
            return p.status == "waiting" or not carried_out(p)
        return may_answer(self.agent, p, named)

    def lands(self, kind: str) -> bool:
        """Whether an act of `kind` in the sender's own collection lands now: a caller's always, and a curator's that
        carries out a caller's yes, an edit, or an act its authority grants, but an admit in proposal mode, read as it
        lands."""
        if self.agent is None or self.yes() or kind == "article.edit":
            return True
        if kind == "article.admit" and proposing(self.store, self.agent.id):
            return False
        return bool(getattr(self.authority, kind.partition(".")[2]))

    def act(self, kind: str, target: str, payload: dict[str, Any], reason: str) -> dict[str, Any]:
        """File an act and land it, or leave it waiting: as a proposal for the curator of another collection than a
        curator's own, or for a caller where its authority grants none."""
        if not reason.strip():
            raise CurateError(f"{kind.partition('.')[2]} of {target} gives no reason: say in one line why")
        home = target.rpartition("/")[0]
        if self.agent is not None and home != self.collection:
            self.keeper(home)
            id, _ = self.file(kind, target, payload, reason.strip(), lands=False)
            return self.waits(id, {"article": target}, home)
        lands = self.lands(kind)
        id, note = self.file(kind, target, payload, reason.strip(), lands=lands)
        if not lands:
            return self.waits(id, {"article": target})
        applied = _proposal(self.store, id).applied  # type: ignore[union-attr]  # filed just above
        done = {"article.admit": self.done.admitted, "article.edit": self.done.edited,
                "article.archive": self.done.archived, "article.merge": self.done.merged,
                "article.split": self.done.split}[kind]
        if not applied.get("distinct") and (kind != "article.admit" or "created" in applied or "back" in applied):
            done.append(str(applied.get("merged") or applied["article"]))
        return {"article": applied["article"], **{k: applied[k] for k in ("into", "merged", "gone") if k in applied},
                "note": note}

    def waits(self, id: str, what: dict[str, Any], other: str = "") -> dict[str, Any]:
        """The reply to an act filed as a proposal, with whom it waits for: a caller, or the curator of `other`."""
        return {"proposed": id, **what, "note": f"waits for {f'the curator of {other}' if other else 'a caller'}, in {id}"}

    def at(self, article: str, act: str) -> Identity:
        """The article an act names by its path, one a merge folded away leading to the article it was merged into."""
        found = self.store.article(article.strip().removeprefix("articles/").removesuffix(".md"))
        if found is None:
            raise CurateError(f"{act}: {article.strip() or 'the article'} is no article: give its path, as find gives "
                              "it")
        if found.identity.status == "merged":
            found = self.store.article(follow(found.identity.id, redirects(self.store))) or found
        return found.identity

    def keeper(self, collection: str) -> Agent:
        """The curator of another collection of the workspace, which an act there waits for, or the line that says
        why there is none."""
        assert self.agent is not None  # only a curator's act waits for another collection's curator
        agents = self.agent.path.parent.parent
        if not (agents / collection).is_dir() and collection not in self.store.collections():
            raise CurateError(f"articles/{collection} is no collection of this workspace: name one it has, or act in "
                              f"{self.collection}")
        keeper, why, file = None, "", agents / collection / "curator.md"
        if file.is_file():
            try:
                keeper = load_agent(file, agents)
            except AgentFileError as error:
                why = f" ({error})"
        if keeper is None:
            raise CurateError(f"articles/{collection} has no curator, so it takes no proposal{why}: act in "
                              f"{self.collection}, or name a collection a curator keeps")
        return keeper

    # -- the five acts

    def admit(self, article: str, front: Any, reason: str, record: Any = None) -> dict[str, Any]:
        """Admit an article at a path in slug form, as its frontmatter states it, or bring an archived one back. With
        a record its source listed, the title is the record's name and the identity the keys that name it, unless
        the frontmatter gives them."""
        path = slug_path(article, "admit")
        stated = frontmatter(front, self.spellings())
        payload: dict[str, Any] = {}
        if record is not None:
            found = self.listed(record)
            payload["record"] = {"source": found.source, "id": found.id}
            stated = {"title": record_name(found), "identity": naming_keys(found)} | stated
        if not self.yes():  # an admit that carries out a caller's ask of an article there closes the ask
            _free(self.store, path)
        return self.act("article.admit", path, {"frontmatter": stated} | payload, reason)

    def listed(self, ref: Any) -> Record:
        """The record an admit names by its source and id, as its source's listing gave it."""
        source, id = _ref(ref)
        if not source or not id:
            raise CurateError('admit: a record names its source and its id, as {"source": "notes", "id": "n1"}')
        row = next((r for r in self.store.state(f"held:{source}") or [] if r.get("id") == id), None)
        if row is None:
            raise CurateError(f"admit: no record of {source} with id {id} is listed: give one fetch or your evidence "
                              "shows, or admit by path and identity")
        return record_from(row)

    def edit(self, article: str, front: Any, reason: str) -> dict[str, Any]:
        who = self.at(article, "edit")
        return self.act("article.edit", who.id, {"frontmatter": frontmatter(front, self.spellings(who))}, reason)

    def archive(self, article: str, reason: str) -> dict[str, Any]:
        who = self.at(article, "archive")
        if who.status == "archived":
            return {"article": who.id, "note": "archived already: nothing changed"}
        return self.act("article.archive", who.id, {}, reason)

    def merge(self, article: str, other: str, front: Any, reason: str, distinct: bool) -> dict[str, Any]:
        a, b = self.at(article, "merge"), self.at(other, "merge")
        if a.id == b.id:
            raise CurateError(f"{article} and {other} are one article, {a.id}: name two articles")
        if kept := next((p for p in self.yes() if {p.target, p.payload.get("with")} == {a.id, b.id}), None):
            a, b = (a, b) if kept.target == a.id else (b, a)  # the article the caller named first stays
        stated = frontmatter(front, self.spellings(a, b))
        payload = {"with": b.id} | ({"frontmatter": stated} if stated else {}) | ({"distinct": True} if distinct else {})
        return self.act("article.merge", a.id, payload, reason)

    def split(self, article: str, front: Any, into: Any, reason: str) -> dict[str, Any]:
        who = self.at(article, "split")
        if not isinstance(into, list) or not into or not all(isinstance(new, dict) for new in into):
            raise CurateError('split: into lists each new article, as [{"article": "things/part", "frontmatter": '
                              '{...}}]')
        made = [{"article": slug_path(str(new.get("article") or ""), "split"),
                 "frontmatter": frontmatter(new.get("frontmatter"), self.spellings(who))} for new in into]
        stated = frontmatter(front, self.spellings(who))
        return self.act("article.split", who.id, {"into": made} | ({"frontmatter": stated} if stated else {}), reason)

    # -- leave_out: a candidate weighed and not admitted, with its reason

    def leave_out(self, reason: str, name: str, keys: dict[str, list[str]], record: Any,
                  records: list[Any]) -> dict[str, Any]:
        """Keep a row of the `left-out` log for each candidate this run weighed and did not admit, with its reason,
        so a caller sees why and the curator's later runs show it again. It admits and defers nothing."""
        reason = " ".join(reason.split())
        if not reason:
            raise CurateError("leave_out: give a short reason, such as named once in one record")
        if records and (record or name.strip() or keys):
            raise CurateError("leave_out: give records alone, or one record or a name")
        if len(records) > MAX_PER_CALL:
            raise CurateError(f"leave_out: at most {MAX_PER_CALL} records in one call")
        refs = records or ([record] if record else [])
        rows, refused = [], {}
        for ref in refs:
            try:
                found = self.listed(ref)
            except CurateError as error:
                refused[":".join(_ref(ref))] = str(error).replace("admit:", "leave_out:", 1)
                continue
            rows.append({"name": record_name(found), "source": found.source, "id": found.id})
        if not refs:
            if not name.strip():
                raise CurateError("leave_out: name the candidate, or give a record your evidence shows")
            rows.append({"name": name.strip(), "keys": keys})
        at = self.now()
        for row in rows:
            said = [r.data for r in self.store.rows(LEFT_OUT, {"agent": self.caller.name, "name": row["name"]})
                    if r.data.get("source") == row.get("source") and r.data.get("id") == row.get("id")]
            if said and said[-1].get("reason") == reason:
                continue  # the reason it stands with already: a repeat writes no row
            self.store.append(LEFT_OUT, {"at": at, "agent": self.caller.name, "collection": self.collection, **row,
                                         "reason": reason})
        out: dict[str, Any] = {"left_out": [row["name"] for row in rows] if records else
                               (rows[0]["name"] if rows else ""),
                               "note": "done: listed again with its reason on your later runs"}
        if refused:
            out["refused"] = refused
        return out

    # -- reject: a curator's no to a proposal on its collection

    def reject(self, asked: list[Any]) -> dict[str, Any]:
        """Turn down proposals another curator filed on this collection, each by its id with a reason, as one decide
        with this curator as the caller."""
        rows = [(str(r.get("id", "")).strip(), " ".join(str(r.get("reason", "")).split()))
                for r in asked if isinstance(r, dict)]
        if not rows or len(rows) != len(asked) or not all(id for id, _ in rows):
            raise CurateError("reject: give each proposal as {id, reason}, by the ids your opening lists")
        if not all(reason for _, reason in rows):
            raise CurateError("reject: give each a reason: its proposer reads it")
        assert self.lookup is not None  # a run sets it
        result = self.lookup.decide(self.caller, reject=[Decision(id, reason) for id, reason in rows])
        status = {p.id: p.status for p in proposals(self.store)}
        out = {"rejected": [id for id, answer in result.answers.items() if answer == "decided"],
               "refused": {id: f"{id} is {status[id]} already" if answer == "already decided" else result.notes[id]
                           for id, answer in result.answers.items() if answer != "decided"}}
        return {k: v for k, v in out.items() if v}

    # -- the tools, as a model or a caller sees them

    def acts(self) -> dict[str, Callable[..., Any]]:
        """The five acts as tools, for a curator's run and for a caller alike."""

        def admit(article: str, reason: str, frontmatter: dict[str, Any] | None = None,
                  record: dict[str, str] | None = None, proposals: list[str] | None = None) -> dict[str, Any]:
            """Admit an article: give its path in slug form, as things/alder-works, and its name as frontmatter's
            title, else the title is the slug. An article that already holds the path in the working set is refused:
            edit changes it. An archived article at the path comes back, as the frontmatter states it. Give record,
            {"source", "id"} as fetch or your evidence shows it, to admit that record: the title is then its name and
            the identity the keys that name it, unless the frontmatter gives them. An article with no identity
            reads no facts by key: give its keys with edit once you can tell what it is. Give one line that says
            why."""
            return _refusing(lambda: self.answering(proposals, "article.admit",
                                                    lambda: self.admit(article, frontmatter, reason, record)))

        def edit(article: str, reason: str, frontmatter: dict[str, Any] | None = None,
                 proposals: list[str] | None = None) -> dict[str, Any]:
            """Change an article that exists, as frontmatter states it: each key of identity you give takes the
            values you give, [] drops it, and a key you leave out stays; aliases and linked you give replace the
            list, and [] empties it; title replaces the title, and the path never changes; instructions replace your
            own note to its writers, and "" takes it back. A curator's note never replaces a caller's. The reply
            lists each value, alias or link that went away. Give one line that says why."""
            return _refusing(lambda: self.answering(proposals, "article.edit",
                                                    lambda: self.edit(article, frontmatter, reason)))

        def archive(article: str, reason: str, proposals: list[str] | None = None) -> dict[str, Any]:
            """Take an article out of the working set, with one line that says why. It is kept, marked archived, and
            an admit of its path brings it back."""
            return _refusing(lambda: self.answering(proposals, "article.archive",
                                                    lambda: self.archive(article, reason)))

        def merge(article: str, other: str, reason: str, frontmatter: dict[str, Any] | None = None,
                  distinct: bool = False, proposals: list[str] | None = None) -> dict[str, Any]:
            """Say two articles are one thing, with one line that says why: the first article keeps its path, and
            the other's path leads to it. frontmatter states what the first holds after: identity, the whole key
            set, and each other part you give, replace its own, and a part you leave out stays its own. Nothing of
            the other carries over unless you list it, and the reply names what is gone. With distinct
            true, record that the two are different things instead."""
            return _refusing(lambda: self.answering(proposals, "article.merge", lambda: self.merge(
                article, other, frontmatter, reason, distinct), distinct))

        def split(article: str, into: list[dict[str, Any]], reason: str, frontmatter: dict[str, Any] | None = None,
                  proposals: list[str] | None = None) -> dict[str, Any]:
            """Say an article is several things, with one line that says why. frontmatter states what stays on it,
            as merge's does, and into lists each new article, [{"article": <path in slug form>, "frontmatter":
            {...}}]. Nothing carries over unless you list it, and the reply names what is gone."""
            return _refusing(lambda: self.answering(proposals, "article.split", lambda: self.split(
                article, frontmatter, into, reason)))

        out = {"admit": admit, "edit": edit, "archive": archive, "merge": merge, "split": split}
        for tool in out.values():
            tool.__doc__ = " ".join(f"{tool.__doc__} {ARTICLE} {FRONT} {ANSWERS}".split())
        archive.__doc__ = " ".join(f"{(archive.__doc__ or '').split(' frontmatter states')[0]} {ANSWERS}".split())
        return out

    def tools(self) -> dict[str, Callable[..., Any]]:
        def leave_out(reason: str, name: str = "", keys: dict[str, list[str]] | None = None,
                      record: dict[str, str] | None = None,
                      records: list[dict[str, str]] | None = None) -> dict[str, Any]:
            """List a candidate you weighed and did not admit, with a short reason such as named once in one record.
            Name a record your held list shows, by its source and id, or several in records, or give a name with its
            keys. Your later runs list it again with its reason."""
            return _refusing(lambda: self.leave_out(reason, name, dict(keys or {}), record, list(records or [])))

        def reject(proposals: list[dict[str, str]]) -> dict[str, Any]:
            """Turn down proposals waiting on your collection, by the ids your opening lists, each with a reason its
            proposer reads: [{"id": ..., "reason": ...}]."""
            return _refusing(lambda: self.reject(list(proposals or [])))

        out: dict[str, Callable[..., Any]] = {**self.acts(), "leave_out": leave_out, "reject": reject}
        for tool in out.values():  # the decisions: each runs whatever room or calls the run has left
            tool.decides = True  # type: ignore[attr-defined]
        if self.measure is None:
            return out

        def measured(tool: Callable[..., Any], measure: _Measure = self.measure) -> Callable[..., Any]:
            @functools.wraps(tool)
            def act(*args: Any, **kwargs: Any) -> Any:
                return measure(lambda: tool(*args, **kwargs))
            return act

        return {name: measured(tool) for name, tool in out.items()}


def _either(keys: list[str], conj: str = "or") -> str:
    return keys[0] if len(keys) == 1 else f"{', '.join(keys[:-1])} {conj} {keys[-1]}"


# -- what a curator's run is told --------------------------------------------------------------------------------------

WOKE = "What woke this run"


def _woke(wake: str, accepted: Collection[str] = (), news: bool = True) -> list[Evidence]:
    """What woke a curator's run, the first lines of its opening: the accepted proposals that woke it, if any, then
    the schedule, the change or the hand that ran it, unless the accepted ones alone woke it."""
    line = {"first": "What woke this run: the first run. Propose what clearly matters, then stop: the runs after "
                     "this one fill in the rest.",
            "hand": "What woke this run: a run you asked for with agents run.",
            "change": "What woke this run: a change wake: your evidence moved since your last run. Weigh by your "
                      "mandate what is new in it, each held record and proposal, and nothing more."}.get(
        wake, f"What woke this run: the {wake} schedule.")
    lines = [f"What woke this run: a proposal was accepted for your collection: {', '.join(accepted)}"] if accepted \
        else []
    if not accepted or wake != "change" or news:
        lines.append(line)
    return [Evidence(WOKE, lines, spelled="woke")]


ON_YOURS = "Proposals waiting on your collection"
ACCEPTED = "Accepted proposals for your collection"
LEFT_BY_NAME = "Candidates you left out"
DEFERRED = "Your deferred list"
DECISIONS = "Decisions on your proposals"
UNLINKED = "Names with no article"
MAX_UNLINKED = 25  # names with no article a run is shown
WAITING_LIST = "Waiting for a caller"
ALSO_WAITING_LIST = "Also waiting for a caller"
MAX_WAITING = 50  # rows of each waiting list a run is shown
NOTE_CAP = 300  # characters of a told proposal's words a list shows


def _unlinked(store: Store, extraction: Extraction | None, own: set[str]) -> list[Evidence]:
    """The subjects of current facts that no article claims, by its title or an alias, each once whatever its case
    and spacing, with how many facts and records name it and the day of the latest: the most facts first, then the
    latest. A name on the workspace's own side, folded in `own`, is marked so."""
    tally: dict[str, dict[str, Any]] = {}
    for fact in extraction.facts() if extraction is not None else []:
        key = " ".join(fact.subject.casefold().split())
        if not key or store.named(fact.subject.strip()):
            continue
        seen = tally.setdefault(key, {"name": "", "facts": 0, "records": set(), "last": "", "own": key in own})
        seen["facts"] += 1
        seen["records"].add((fact.source, fact.record))
        if fact.at >= seen["last"]:
            seen["name"], seen["last"] = " ".join(fact.subject.split()), fact.at
    ranked = sorted(tally.values(), key=lambda t: (-t["facts"], _negated(t["last"]), t["name"].lower()))
    items = []
    for t in ranked[:MAX_UNLINKED]:
        facts, records = t["facts"], len(t["records"])
        line = (f"- {t['name']}{f' ({OWN_SIDE})' if t['own'] else ''}: {facts} fact{'' if facts == 1 else 's'} from "
                f"{records} record"
                f"{'' if records == 1 else 's'}" + (f", latest {t['last'][:10]}" if t["last"] else ""))
        items.append(Item(f"unlinked:{t['name']}", line))
    if not items:
        return []
    intro = ("The subjects of facts that no article claims, each with how many facts and records name it and the day "
             "of the latest. Your instructions say when one is an admit signal.")
    return [Evidence(UNLINKED, [intro, *(item.text for item in items)], items=items, spelled="names with no article")]


def _negated(at: str) -> tuple[int, ...]:
    """A time as a key that sorts the latest first."""
    return tuple(-ord(c) for c in at)


def _deferred(store: Store, agent: Agent, extraction: Extraction | None, sources: Collection[str]) -> list[Evidence]:
    """The admits of this curator's collection a caller rejected that an admit would still be refused, as one
    evidence entry, each with when and why."""
    mine = agent.target + "/"
    items = []
    for p in proposals(store, "rejected"):
        if p.kind != "article.admit" or not p.target.startswith(mine) or p.decided_by is None or \
                p.decided_by.kind != "person" or not turned_down(store, extraction, sources, p.kind, p.target,
                                                                   p.payload):
            continue
        name = str((p.payload.get("frontmatter") or {}).get("title") or p.payload.get("title")
                   or p.target.rpartition("/")[2])
        why = f": {p.decision_reason}" if p.decision_reason.strip() else ""
        items.append(Item(f"deferred:{p.id}", f"- {name} ({p.target}), deferred by {p.decided_by.name} on "
                                              f"{p.decided_at[:10]}{why}"))
    if not items:
        return []
    return [Evidence(DEFERRED, [item.text for item in items], items=items, spelled="deferred")]


def _left_by_name(store: Store, agent: Agent) -> list[Evidence]:
    """The candidates this collection's curator left out by name, with no record, newest first, each once at its
    latest reason."""
    latest: dict[str, dict[str, Any]] = {}
    for row in reversed(store.rows(LEFT_OUT, {"collection": agent.target})):
        if not row.data.get("id") and (name := " ".join(str(row.data.get("name") or "").split())):
            latest.setdefault(name.casefold(), row.data | {"name": name})
    rows = list(latest.values())
    if not rows:
        return []
    lines = ["Candidates you left out by name, newest first, each with its keys, your reason and the day.", ""]
    for d in rows[:MAX_WAITING]:
        keys = d.get("keys") if isinstance(d.get("keys"), dict) else {}
        said = "".join(f", {k} {' '.join(map(str, v))}" for k, v in sorted(keys.items()) if v)
        lines.append(f"- {d['name']}{said}: {d.get('reason', '')}, {str(d.get('at', ''))[:10]}")
    if len(rows) > MAX_WAITING:
        lines.append(f"(and {len(rows) - MAX_WAITING} more left out, not listed)")
    return [Evidence(LEFT_BY_NAME, lines, spelled="left out by name", counted=[])]


def waiting_rows(store: Store, agent: Agent) -> tuple[list[Proposal], list[Proposal]]:
    """What waits for a person that a curator's run is shown, newest first:
    the admits it filed itself, into its collection or proposed for another, and the archives and merges of the
    articles of its collection, whoever filed them, but those it may answer itself."""
    mine, others = [], []
    waiting = proposals(store, "waiting")
    named = cited(waiting)
    for p in waiting:
        if p.kind == "article.admit" and p.by.name == agent.id and p.by.kind == "agent":
            mine.append(p)
        elif p.kind in ("article.archive", "article.merge", "article.split") \
                and p.target.startswith(agent.target + "/") and not may_answer(agent, p, named):
            others.append(p)
    return mine[::-1], others[::-1]


def _claim_line(p: Proposal) -> str:
    """An admit as a line of the opening: its name, then each of its keys with its values, and its record."""
    front = p.payload.get("frontmatter") if isinstance(p.payload.get("frontmatter"), dict) else {}
    keys = front.get("identity") if isinstance(front.get("identity"), dict) else {}
    line = f"- {front.get('title') or p.payload.get('title') or p.target}"
    for key in sorted(keys):
        if isinstance(keys[key], list) and keys[key]:
            line += f", {key} {' '.join(map(str, keys[key]))}"
    if isinstance(ref := p.payload.get("record"), dict) and ref.get("id"):
        line += f", record {ref.get('source')}:{ref.get('id')}"
    return line


def _waiting(mine: list[Proposal], others: list[Proposal]) -> list[Evidence]:
    """What waits for the person, as a curator is told after its first run: its own admits, then the archives and
    merges of its collection."""
    out = []
    if mine:
        lines = [("Admits you filed as proposals that no caller has decided yet, each on the day it was filed. "
                  "Admit one again only to add to it: a caller decides the asks of one article as one."), ""]
        for p in mine[:MAX_WAITING]:
            into = p.target.rpartition("/")[0]
            elsewhere = f", into {into}" if into != p.by.name.rpartition("/")[0] else ""
            lines.append(f"{_claim_line(p)}{elsewhere}, filed {p.at[:10]}")
        if len(mine) > MAX_WAITING:
            lines.append(f"(and {len(mine) - MAX_WAITING} more waiting, not listed)")
        out.append(Evidence(WAITING_LIST, lines, spelled="waiting", counted=[]))
    if others:
        lines = [("Archives, merges and splits of articles of your collection, each with its id, who filed it, its "
                  "reason and the day it was filed."), ""]
        lines += [f"- {p.id} {_asks(p)}, by {p.by.name}: {p.reason}, {p.at[:10]}" for p in others[:MAX_WAITING]]
        if len(others) > MAX_WAITING:
            lines.append(f"(and {len(others) - MAX_WAITING} more waiting, not listed)")
        out.append(Evidence(ALSO_WAITING_LIST, lines, spelled="also waiting", counted=[]))
    return out


def _asks(p: Proposal) -> str:
    """What a waiting row asks, in a few words."""
    if p.kind == "article.admit":
        if set(p.payload) == {"title"}:  # a caller's bare name: which thing it names is the curator's to find
            return f"admit what a caller named {p.payload['title']}"
        return f"admit {_claim_line(p)[2:]} at {p.target}"
    if p.payload.get("distinct"):
        return f"keep {p.target} apart from {p.payload.get('with', '')}"
    said = p.payload
    return f"{p.kind.partition('.')[2]} {p.target}" + (f" {json.dumps(said, sort_keys=True)}" if said else "")


def _on_yours(store: Store, agent: Agent) -> list[Evidence]:
    """The waiting proposals other curators filed on this curator's collection that it may answer, oldest first, as
    the first run's discovery pinned them when it began."""
    named = cited(proposals(store)) | for_a_person(store, proposals(store, "waiting"))
    rows = [p for p in pinned_waiting(store) if may_answer(agent, p, named)]
    items = [Item(f"proposal:{p.id}", f"- {p.id} {_asks(p)}, by {p.by.name}: {_why(store, p)}, {p.at[:10]}")
             for p in rows[:MAX_WAITING]]
    if not items:
        return []
    lines = [("Proposals other curators filed for your collection, oldest first, each with its id, what it asks, who "
              "filed it, their reason and the day. Answer one by naming its id in your act of the same kind on the "
              "same thing, or turn it down with reject."), *(item.text for item in items)]
    if len(rows) > MAX_WAITING:
        lines.append(f"(and {len(rows) - MAX_WAITING} more waiting, not listed)")
    return [Evidence(ON_YOURS, lines, items=items, spelled="proposals waiting on your collection")]


def _accepted(store: Store, agent: Agent) -> list[Evidence]:
    """The proposals of this curator's collection a caller accepted that it has not carried out yet, oldest first."""
    every = proposals(store)
    named = cited(every)
    rows = [p for p in every if not carried_out(p) and may_answer(agent, p, named)]
    items = [Item(f"proposal:{p.id}", f"- {p.id} {_asks(p)}, filed by {p.by.name}, accepted by "
                  f"{p.decided_by.name if p.decided_by else 'a caller'}: "
                  f"{' '.join(scrubbed(p.decision_reason, store.scrubbing()).split())[:NOTE_CAP] or _why(store, p)}, "
                  f"{p.at[:10]}")
             for p in rows[:MAX_WAITING]]
    if not items:
        return []
    lines = [("Proposals a caller accepted for your collection that are not carried out yet, oldest first, each with "
              "its id, what it asks, who filed it, who accepted it and their reason. Carry each out by naming its id "
              "in the act that does it."), *(item.text for item in items)]
    if len(rows) > MAX_WAITING:
        lines.append(f"(and {len(rows) - MAX_WAITING} more accepted, not listed)")
    return [Evidence(ACCEPTED, lines, items=items, spelled=ACCEPTED.lower())]


def _why(store: Store, p: Proposal) -> str:
    """A proposal's reason, or the words of the tell it was filed from, masked as the store masks now before the cut:
    a row kept before a secret was saved holds it in the clear."""
    told = next((r.body for id in p.cites if (r := store.record(id)) is not None), "")
    return " ".join(scrubbed(p.reason or told, store.scrubbing()).split())[:NOTE_CAP]


def _decisions(store: Store, agent: Agent) -> tuple[list[Evidence], int]:
    """What another decided of this curator's proposals since its last run that finished began: each rejection with
    the reason its decider gave, one with no reason not told, and each proposal of its own, on any collection, made
    under another path than it asked. A decision is told once, though its row is written again. Gives too where the
    proposals log stands now, which the run keeps as where its next run starts once it finishes."""
    since = store.state(f"told:{agent.id}")
    if since is None:
        runs = store.rows("agent-runs", {"agent": agent.id, "status": "done"})
        since = runs[-1].seq if runs else 0
    first: dict[tuple[Any, ...], int] = {}
    top = 0
    for row in store.rows("proposals"):
        top = row.seq
        made = (row.data.get("applied") or {}).get("article") if isinstance(row.data.get("applied"), dict) else None
        first.setdefault((row.data.get("id"), row.data.get("status"), row.data.get("decided_at"), made), row.seq)
    items = []
    for p in proposals(store):
        if p.by.name != agent.id or first.get((p.id, p.status, p.decided_at, p.applied.get("article")), 0) <= since:
            continue
        if p.status == "accepted" and p.applied.get("article") not in (None, p.target):
            items.append(Item(f"decision:{p.id}", f"- your proposal for {p.target} was made as "
                                                  f"{p.applied['article']}"))
        elif p.status == "rejected" and p.decided_by is not None and p.decided_by.name != agent.id \
                and p.decision_reason.strip():
            items.append(Item(f"decision:{p.id}", f"- {p.id}, {p.kind.partition('.')[2]} of {p.target}: "
                                                  f"{_decided(p)}"))
    if not items:
        return [], top
    return [Evidence(DECISIONS, [("These were decided since your last run. Weigh a rejection's reason before you "
                                  "propose the same again, and when a proposal of yours was made under another path, "
                                  "update your links that point at the path you proposed, with edit."), "",
                                 *(item.text for item in items)], items=items, spelled="decisions")], top


def _decided(p: Proposal) -> str:
    """How a proposal was decided, and by whom, with its decider's reason."""
    who = "a caller" if p.decided_by is None or p.decided_by.kind == "person" else p.decided_by.name
    return f"{p.status} by {who}: {p.decision_reason.strip()}"


def _beside(curation: _Curation) -> list[Evidence]:
    """What a curator reads beside its file's evidence lines, from the store. It is in the digest a run by change
    compares, as far as each entry counts."""
    agent, store, extraction = curation.agent, curation.store, curation.extraction
    evidence = _accepted(store, agent) + _on_yours(store, agent)
    if any(line.kind == "query" and isinstance(line.args, dict) and line.args.get("from") == "facts"
           for line in agent.evidence):  # a curator that reads no fact is not woken by one
        evidence += _unlinked(store, extraction, curation.own)
    return evidence


# -- running a curator -------------------------------------------------------------------------------------------------

def _curator_tools(curation: _Curation, lookup: Lookup, agent_tools: dict[str, Callable[..., Any]],
                   workspace: Workspace | None, sources: Mapping[str, Connector]) -> list[Callable[..., Any]]:
    """The tools a curator's run is given: `query`, `read`, every curator tool, `fetch` where one of `sources` answers
    questions, and every tool an app gives agents."""
    own = curation.tools()
    tools = agent_surface(lookup, curation.caller) + list(own.values())
    tools += [fetch_tool(sources, curation.store)] if askable(sources) else []
    return tools + [bind(tool, curation.caller, workspace) for tool in agent_tools.values()]


# -- what a curator has seen: carrying out a decision is never news to the curator that weighed it ---------------

def _view(curation: _Curation, agent: Agent, lookup: Lookup, functions: dict[str, Callable[..., Any]],
          workspace: Workspace | None, root: Path, starter: Starter | None, sources: Mapping[str, Connector] | None,
          judge: KeepJudge | None) -> list[Evidence]:
    return gather(agent, lookup, functions, workspace, writers=[agent.id], root=root, now=curation.clock(),
                  starter=starter, sources=sources, judge=judge) + _beside(curation)


UNSEEN = " unseen"  # on an item stored as read that the budget cut before the run saw it, so it reads new when shown
NEW = "[new] "  # what marks an item added or changed since the curator last read it


def has_news(store: Store, agent: Agent, view: list[Evidence], but: str = "") -> bool:
    """Whether a curator woken by change has news: its view, but the entry spelled `but`, is not the one stored as
    seen."""
    stored, printed = store.state(f"curated:{agent.id}"), fingerprint(agent, view)
    if not isinstance(stored, dict):
        return True
    def kept(view: dict[str, Any]) -> dict[str, str]:
        return {key: str(value).removesuffix(UNSEEN) for key, value in view.items()
                if not but or key.partition("\0")[0] != but}
    return kept(stored) != kept(printed)


def _counted_items(evidence: list[Evidence]) -> Iterable[tuple[str, Item]]:
    for entry in evidence:
        for item in entry.items if entry.counted is None else entry.counted:
            yield f"{entry.spelled or entry.heading}\0{item.key}", item


def seen(agent: Agent, evidence: list[Evidence]) -> dict[str, str]:
    """The view as a run stores it read: its fingerprint, with each item the budget cut marked unseen."""
    printed, shown = fingerprint(agent, evidence), {line for entry in evidence for line in entry.lines}
    for key, item in _counted_items(evidence):
        if key in printed and item.text not in shown:
            printed[key] += UNSEEN
    return printed


def mark_new(agent: Agent, evidence: list[Evidence], stored: Any) -> None:
    """Mark each item shown that is new since the view `stored` as read, or none on a curator's first run."""
    if not isinstance(stored, dict):
        return
    printed = fingerprint(agent, evidence)
    new = {item.text for key, item in _counted_items(evidence) if stored.get(key) != printed.get(key)}
    for entry in evidence:
        entry.lines = [(f"- {NEW}{line[2:]}" if line.startswith("- ") else NEW + line) if line in new else line
                       for line in entry.lines]


class _Measure:
    """A curator's acts, each landed in one write with the curator's view read just before and just after it. An
    item that changed is taken in as seen only when the act's own store write explains it. A view that cannot be
    read leaves the act unmeasured: the curator's next run reads the same line, and says why it cannot."""

    def __init__(self, store: Store, agent: Agent, read: Callable[[], list[Evidence]],
                 facts: Extraction | None) -> None:
        self.store, self.agent, self.read, self.facts = store, agent, read, facts
        self.stored: dict[str, str] = {}  # the view stored as seen, with each act's own change taken in as it lands
        self.held: list[str] = []  # the held records its acts took off the list

    def _read(self) -> _Read | None:
        """The view, and the store's side of each fact in it by item key, its ties and the expires of its record, with
        the fact's text as the view read it."""
        try:
            view = self.read()
        except (OperationError, EvidenceError):
            return None
        expires: dict[str, list[tuple[str, str]]] = {}
        for p in proposals(self.store):
            if p.kind == EXPIRE:
                expires.setdefault(p.target, []).append((p.id, p.status))
        side = {i.key: (repr((self.store.ties_of(i.key.removeprefix("fact:")), sorted(expires.get(i.left, [])))),
                        i.text)
                for e in view for i in (e.items if e.counted is None else e.counted) if i.key.startswith("fact:")}
        return _Read(fingerprint(self.agent, view), side)

    def __call__(self, act: Callable[[], Any]) -> Any:
        with self.store.exclusive():
            start = self.store.cursor()
            before = self._read()
            out = act()
            after = self._read() if before is not None else None
            if before is not None and after is not None:
                wrote = {id for kind, id in self.store.changed_since(start)[0] if kind == "article"}
                for key in before.view.keys() | after.view.keys():
                    if before.view.get(key) == after.view.get(key) or self.stored.get(key) != before.view.get(key) or \
                            not self._explained(key, before, after, wrote):
                        continue  # unchanged, already news, or not the act's own
                    if key in after.view:
                        self.stored[key] = after.view[key]
                    else:
                        del self.stored[key]
                        self.held += [item] if (item := key.partition("\0")[2]).startswith("held:") else []
        return out

    def _explained(self, key: str, before: _Read, after: _Read, wrote: set[str]) -> bool:
        """Whether the act's own store write explains a change of one item, the one rule of what is taken in. An item
        read from the store alone always is, as nothing else writes the store inside the act. An item that also reads
        what lies outside it is only by its store side: a fact when its ties or the expires of its record moved and
        the facts layer says the same of it, and a name with no article when it left as an article the act wrote came
        to claim it. The agent's own file is never, nor any line a measure does not read."""
        item = key.partition("\0")[2]
        if not key:
            return False
        if item.startswith("fact:"):
            if key not in before.view or key not in after.view or before.side[item][0] == after.side[item][0]:
                return False
            with masking(self.store.scrubbing() or (lambda text: text)):  # as `gather` holds it for the view's line
                said = [_item(f).text for f in self.facts.facts(ids=[item.removeprefix("fact:")])] if self.facts else []
            return bool(said) and (before.side[item][1] + "\n").startswith((said[0] + "\n", said[0] + " ["))
        if item.startswith("unlinked:"):
            return key not in after.view and bool(set(self.store.named(item.removeprefix("unlinked:"))) & wrote)
        return True

    def keep(self, own: list[str]) -> None:
        """Store the view as seen, and add the held records its acts took off the list to `own`, so their facts are
        taken in as seen when they land."""
        self.store.set_state(f"own:{self.agent.id}", [*own, *self.held] or None)
        self.store.set_state(f"curated:{self.agent.id}", self.stored)


@dataclass
class _Read:
    """One measured read of a curator's view: the view as `fingerprint` gives it, and by each fact's item key the store's
    side of the fact and its text."""

    view: dict[str, str]
    side: dict[str, tuple[str, str]]


STORE_ONLY = ("query", "facts", "articles", "left", "held")  # the lines a measure reads: what reads the store alone


def store_lines(agent: Agent, functions: Mapping[str, Any]) -> Agent:
    """The agent with only the lines a measure reads: those that read the store alone, and no app's function."""
    return replace(agent, evidence=[line for line in agent.evidence
                                    if line.kind in STORE_ONLY and line.kind not in functions])


def _measure(curation: _Curation, lookup: Lookup, functions: dict[str, Callable[..., Any]],
             workspace: Workspace | None, root: Path, starter: Starter | None,
             sources: Mapping[str, Connector] | None) -> _Measure:
    """A measure of a curator's acts. Its reads ask no keep judge and read no line outside the store, so nothing but
    the store is read inside a write."""
    agent, inside = curation.agent, store_lines(curation.agent, functions)
    return _Measure(curation.store, agent,
                    lambda: _view(curation, inside, lookup, {}, workspace, root, starter, sources, None),
                    curation.extraction)


def _measure_of(agent: Agent, workspace: Cerebro) -> _Measure:
    """A measure of a curator's view outside its run."""
    curation = _Curation(agent, workspace.store, workspace.clock, Curated(), workspace.lookup.extraction)
    curation.own = own_names(workspace.store, workspace.connectors, read_ours(workspace.root))
    return _measure(curation, workspace.lookup, workspace.exposed.evidence, workspace.handle, workspace.root,
                    workspace.start_script, workspace.connectors)


def own_facts(workspace: Cerebro, landed: list[tuple[Any, Record]]) -> None:
    """Take the facts that landed from a record a curator's acts took off its held list, at the revision it was held
    at, into the view that curator has seen, once, with each entry they came into, and let the record go at any
    revision: their landing is no news to it. Anything else that moved, and any change of them after, is."""
    records = {f"held:{record.source}:{record.id}" for _, record in landed}
    for agent in workspace.agents:
        own = workspace.store.state(f"own:{agent.id}") or [] if agent.role == "curator" else []
        mine = {f"fact:{fact.id}": key for fact, record in landed
                if (key := f"held:{record.source}:{record.id}:{record.revision}") in own}
        if (left := [h for h in own if not any(h.startswith(r + ":") for r in records)]) == own:
            continue
        with workspace.store.exclusive():
            if mine and (read := _measure_of(agent, workspace)._read()) and isinstance(
                    stored := workspace.store.state(f"curated:{agent.id}"), dict):
                into = {k.partition("\0")[0] for k in read.view if k.partition("\0")[2] in mine}
                workspace.store.set_state(f"curated:{agent.id}", stored | {
                    k: v for k, v in read.view.items() if (k.partition("\0")[2] in mine and k not in stored) or k in into})
            workspace.store.set_state(f"own:{agent.id}", left or None)


def decided(agent: Agent, workspace: Cerebro, caller: Caller, accept: list[str | Decision] | None,
            reject: list[str | Decision] | None) -> DecideResult:
    """Land a decision on proposals that `agent` alone filed, as one act of that curator's, measured as it lands."""
    measure = _measure_of(agent, workspace)
    if not isinstance(stored := workspace.store.state(f"curated:{agent.id}"), dict):  # one that never ran is due anyway
        return workspace.lookup.decide(caller, accept, reject)
    measure.stored = stored
    out = workspace.lookup.decide(caller, accept, reject, measure=measure)
    measure.keep(workspace.store.state(f"own:{agent.id}") or [])
    return out


def run_curator(agent: Agent, *, lookup: Lookup, store: Store, agent_run: AgentRun, root: Path,
                functions: dict[str, Callable[..., Any]], agent_tools: dict[str, Callable[..., Any]],
                workspace: Workspace | None = None, ledger: Ledger | None = None, model: ModelSpec | None = None,
                clock: Clock = system_clock, changed_only: bool = False, starter: Starter | None = None,
                sources: Mapping[str, Connector] | None = None,
                decider: Decider | None = None, decision: ModelSpec | None = None, wake: str = "hand",
                accepted: Collection[str] = ()) -> Curated:
    """Run a curator on its collection: gather its evidence, run it through `run_agent` with the tools
    `_curator_tools` gives, `fetch` over `sources`, the workspace's sources by name, when one of them answers
    questions, and land its acts as its authority says.

    `changed_only` skips the run when the digest of its evidence is the one its last run that finished read, kept
    under `curated:<agent id>` in the store's state, as a pass does for a curator woken by a change. With a `decider`,
    an `articles` line with `keep` is cut by the keep judge on it, as a compile's is, priced on `decision`. `wake`
    is what woke the run: a schedule word, `change`, or `hand`, and a curator that never finished a run has its
    first; the run is told which, after the ids of the accepted proposals that woke it, `accepted`."""
    if agent.role != "curator":
        raise CurateError(f"agents/{agent.id}.md curates no collection: a curator is a collection's curator.md")
    done = Curated()
    curation = _Curation(agent, store, clock, done, getattr(lookup, "extraction", None))
    curation.ours = read_ours(root)
    curation.sources = list(sources or {})
    first = not store.rows("agent-runs", {"agent": agent.id, "status": "done"})
    curation.wake = "first" if first else wake
    curation.own = own_names(store, sources or {}, curation.ours)
    curation.measure = _measure(curation, lookup, functions, workspace, root, starter, sources)
    curation.lookup = lookup
    tools = _curator_tools(curation, lookup, agent_tools, workspace, sources or {})
    judge = keep_judge(decider, store, clock, ledger, decision, root)
    evidence = _view(curation, agent, lookup, functions, workspace, root, starter, sources, judge)
    curation.measure.stored = seen(agent, evidence)  # as it read it: its file is read now, not at the end
    done.read = sum(len(entry.items) for entry in evidence)
    if changed_only and not has_news(store, agent, evidence):
        return Curated(skipped=True)
    mark_new(agent, evidence, store.state(f"curated:{agent.id}"))
    # after the digest: what woke a run, what was decided since the last, the admits a caller turned down, what it
    # left out by name and what it filed that waits, is no change of what it reads
    decided, told = _decisions(store, agent)
    waiting: list[Evidence] = []
    if not proposing(store, agent.id):  # a curator in its own first run is shown nothing waiting
        waiting = _waiting(*waiting_rows(store, agent))
    news = has_news(store, agent, evidence, but=ACCEPTED.lower())
    evidence = (_woke(curation.wake, accepted, news) + decided
                + _deferred(store, agent, curation.extraction, curation.sources) + evidence
                + _left_by_name(store, agent) + waiting)
    done.run = run_agent(agent, evidence, tools, agent_run=agent_run, store=store, ledger=ledger, model=model,
                         clock=clock)
    # a run that ended, normally or spent or cut, is fresh until an input moves: what it decided landed as it decided,
    # and an empty verdict is no failure
    if done.run.status in ("done", WROTE_NOTHING, "budget spent"):
        curation.measure.keep(store.state(f"own:{agent.id}") or [])
        store.set_state(f"told:{agent.id}", told)
    return done
