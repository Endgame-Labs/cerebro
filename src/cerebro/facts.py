"""Cerebro's seam to its facts layer: what a layer gives back, and the layer on Factoid.

A facts layer, an `Extraction`, turns each whole record into facts. Factoid's is the one that ships, as
`FactoidExtraction`, and this is the only module that imports Factoid. A layer knows nothing of articles: an article
reads the facts that carry its keys, as Factoid links what each fact names to its entities.

A record becomes two Factoid documents. Its text is one, at the uri `cerebro:<source>/<record>`, which fixes the
document's id so that a record sent again is a new save of the same document. Its fields are the other, at
`cerebro:<source>/<record>#fields`: one `field_value` fact a field, "The phase of Alder is done.", which Factoid
writes by rule with no extraction call. A value sent again is the fact it holds and a changed one supersedes it, and
each new one still costs one decision call, for its time properties, and an embedding. A document's title is a
plain name a person knows the record by, since Factoid's models read it: which source and record a document holds
is read back from its uri, which no model reads.

A record's text and fields documents carry every key the record carries as Factoid's context entities: the keys that
name it, those it only carries, and the ids it links, so each fact of it reaches what those keys name. A fact keeps Factoid's
status, as Factoid names it, and Factoid keeps a record's earlier saves: a fact an earlier save gave that a later one
no longer states is `replaced`.

Kinds of fact: a workspace defines its own as Factoid `Fact` subclasses, in Python files under its `facts/` folder,
and a workspace that defines none has the one kind `fact`. A kind's docstring says what a fact of that kind states,
and Factoid's decision model reads it to give each fact its kind; an optional `guidance` is read by the extractor.
A kind's name is its class name in snake case, and is what an agent file filters on. A fact keeps the kind it was
given: a record takes the kinds defined now when it is extracted again, and `kind_notices` says so.

Calling Factoid: every call into it runs inside `_active`, its workspace's app made active on its own thread, so two
workspaces in one process never mix and a read never waits for a record's intake. Each model call reads its key as
Cerebro reads keys, goes to the host the gateway names, and is held to a few tries and a time. What the calls spent
comes back with the facts, for the ledger.

Factoid keeps its data under the workspace's `.cerebro/factoid/`, and that holds each record's text: in its store,
its chunk index and its log of model calls. A workspace's store may keep Factoid's store and index beside its own, as
`Store.facts_settings` says.
"""

from __future__ import annotations

import contextvars
import functools
import hashlib
import json
import os
import re
import sqlite3
import sys
import threading
import types
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, fields, replace
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any, ClassVar
from urllib.parse import quote, unquote

import httpx

from .bridge import EMBEDDING, REFUSED, Refused
from .clock import stamp, system_clock
from .connector import Record
from .errors import CerebroError, Dropped
from .models import DEFAULTS, PROVIDERS, ModelSpec, advice_for
from .private import make_folder, owner_only
from .search import Hit

if TYPE_CHECKING:
    from .bridge import Bridge
    from .gateway import Gateway


__all__ = [
    "FACTOID_DECISION",
    "FIELD_KIND",
    "GUIDANCE",
    "KINDS",
    "LIVE",
    "REPLACED",
    "Extracted",
    "Extraction",
    "ExtractionFailed",
    "Fact",
    "FactNotFound",
    "FactoidExtraction",
    "KindError",
    "Mention",
    "NoBody",
    "Quote",
    "context_of",
    "earlier_save",
    "factoid_models",
    "field_rows",
    "field_sentence",
    "hearing",
    "held_calls",
    "kind_name",
    "kind_notices",
    "load_kinds",
    "revision_of",
    "said_last",
    "saved_revision",
    "statuses",
    "told",
]


# -- the seam a facts layer implements ------------------------------------------------------------------------------

@dataclass
class Quote:
    """Words a fact rests on, as its record gives them, with who said them, when, and on which side of the
    conversation: `yours`, `theirs`, or empty when the record does not say. `passage` is the number of its passage
    in its record, counted from 1, so two quotes of one record whose numbers follow each other stand next to each
    other: 0 when not known. `record` is that record, the fact's own or one that stated it again: empty when not
    known."""

    text: str
    speaker: str = ""
    at: str = ""
    side: str = ""
    passage: int = 0
    record: str = ""


@dataclass
class Mention:
    """A thing a fact names: its words, its role in the fact, such as `about` or `speaker`, and the keys that
    identify it, such as an email."""

    text: str
    role: str = "about"
    keys: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class Fact:
    """One fact: its text, what it is about, its kind, when it was first said, and the record and quotes it rests on.

    `subject` is the words of the mention the fact is about. `status` is the facts layer's own name for it, as
    Factoid names it: `current`, `contradicted`, `superseded`, `ended`, `corrected`, `replaced` for a fact an earlier
    save of its record gave and a later one no longer does, or `retracted`. A replaced fact carries `replaced_at`, the
    time of the save that replaced it, or when that save was taken in if it gives no time, and `taken_back` when no
    save replaced it, as its record was taken back at its source. A contradicted fact carries
    `disputed_by`, the standing facts the facts layer pairs with it as contradicting it, each without its own. A
    superseded, ended or corrected fact carries `retired_by`, the facts that retired it, where the facts layer says.
    `field` is the field a `field_value` fact states, by its name in the record, and empty for any other fact.
    """

    id: str
    text: str
    subject: str
    kind: str
    at: str
    source: str
    record: str
    quotes: list[Quote] = field(default_factory=list)
    mentions: list[Mention] = field(default_factory=list)
    disputed_by: list[Fact] = field(default_factory=list)
    retired_by: list[Fact] = field(default_factory=list)
    status: str = "current"
    replaced_at: str = ""
    taken_back: bool = False
    field: str = ""


@dataclass
class Extracted:
    """What one record gave: its facts, and the tokens the model calls behind them spent, so the extraction layer's
    spend can be priced and held to its cap."""

    facts: list[Fact]
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    #: the input and output tokens of each model that spent them, by its `provider/model`: the rest are the
    #: extraction model's
    models: dict[str, tuple[int, int]] = field(default_factory=dict)


class FactNotFound(CerebroError, LookupError):
    """No fact has that id."""


class NoBody(CerebroError, ValueError):
    """A record was handed over as a listing. Extraction needs the record whole."""


class ExtractionFailed(CerebroError, RuntimeError):
    """Factoid could not turn a record into facts, such as when a model call failed. The runner retries it later.
    `spent` is what its model calls cost before it failed, for the ledger."""

    def __init__(self, message: str, spent: Extracted | None = None):
        super().__init__(message)
        self.spent = spent or Extracted([])


class KindError(CerebroError, ValueError):
    """A file in the workspace's `facts/` folder does not define its kinds of fact soundly."""


class Extraction:
    """The seam a facts layer implements."""

    def extract(self, record: Record) -> Extracted:
        """Turn one whole record into facts, as a new save of it when it was taken in before, and say what that
        spent. A fact the earlier save gave and this one no longer states is `replaced`."""
        raise NotImplementedError

    def extract_fields(self, record: Record) -> Extracted:
        """Turn the fields a record gives into facts, one a field, as `field_rows` and `field_sentence` say, apart
        from what `extract` makes of its text: a value given again is the fact already held, and a changed one
        replaces it. A record that gives no field gives none. A layer that reads no fields gives none."""
        return Extracted([])

    def facts(self, *, ids: list[str] | None = None, source: str | None = None, record: str | None = None,
              since: str | None = None, kinds: list[str] | None = None, limit: int | None = None,
              latest: bool | None = True, keys: Mapping[str, Iterable[str]] | None = None) -> list[Fact]:
        """The facts that stand, as `LIVE` names them, newest first by when they were last said, as `said_last`
        gives it, that meet every filter given. `since` keeps facts last said at or after it. `keys` keeps the facts
        that carry any of these keys, by name and value: those that name what a key names, and those whose record
        carries it. Facts asked for by `ids` come whatever their status. With `latest` false, the `replaced` facts of
        each record's earlier saves come too, where the layer keeps them, and those a later fact retired, as `RETIRED`
        names them, and with None every status does. A fact of a read under way, or of one that did not finish, never
        stood, and comes only by its id."""
        raise NotImplementedError

    def counts(self) -> Counter[tuple[str, str, str, str]]:
        """How many facts stand, as `facts` with no filter gives them, by source, record, kind and status."""
        return Counter((f.source, f.record, f.kind, f.status) for f in self.facts())

    def retract(self, fact_id: str) -> None:
        """Retract one fact: it stays readable by its id, with status `retracted`, and leaves every other read."""
        raise NotImplementedError

    def withdraw(self, source: str, record: str) -> list[str]:
        """Take back what one record states, its text and its fields: a fact no other record states is `replaced`,
        unless a person retracted it, and one another record states stands. Gives the ids of the facts replaced."""
        raise NotImplementedError

    def search(self, text: str, top_k: int = 10, *, source: str | None = None) -> list[Hit]:
        """The facts that stand whose words match `text`, best first, as hits by fact id, each carrying the fact itself,
        as `facts` gives it, under `fact`."""
        raise NotImplementedError

    def search_spent(self, text: str, top_k: int = 10, *, source: str | None = None) -> tuple[list[Hit], Extracted]:
        """`search`, and the tokens its model calls spent, as an `Extracted` with no facts. A layer whose search calls
        no model spends none."""
        return self.search(text, top_k, source=source), Extracted([])

    def kinds(self) -> list[str]:
        """The kinds of fact this layer gives, by the names an agent file filters on, so a filter on a kind it never
        gives can be named before it reads nothing. A layer that gives one kind gives `fact`. Empty when the layer
        cannot say ahead of time, as when its kinds come with its records: its facts' kinds are judged instead."""
        return ["fact"]

    def needs(self) -> list[ModelSpec]:
        """The models this layer calls, each with the key it reads, so `status` can name every key a pass needs, and
        a pass reads no record while one has none. A layer that calls no model needs none."""
        return []

    def sent(self, record: Record) -> str:
        """The text this layer sends its models to extract `record`, which the cap's hold is reckoned from: its body,
        unless the layer sends more."""
        return record.body or ""

    def held_back(self) -> str:
        """Why an extraction would make no model call now, as a missing key or a spent cap does, said as its error
        would say it, or "" when it would make one."""
        return ""

    def dropped(self) -> dict[str, dict[str, Any]]:
        """The candidate facts this layer's checks dropped from each record at its last extraction, by
        `<source>/<record>`: how many, as `candidates`, and how many failed each check, as `why`. Only records that
        lost any. A layer that drops nothing, or does not say, gives none."""
        return {}


def _meets(fact: Fact, source: str | None, record: str | None, since: str | None, kinds: list[str] | None) -> bool:
    """Whether `fact` meets a read's filters, as `Extraction.facts` takes them."""
    after = None if since is None else _utc(since) or since
    return ((source is None or fact.source == source) and (record is None or fact.record == record)
            and (after is None or said_last(fact) >= after) and (kinds is None or fact.kind in kinds))


# -- statuses and earlier saves ------------------------------------------------------------------------------------

#: The statuses of a fact that stands, as Factoid's `STANDING` names them: what every read gives unless it asks for
#: more.
LIVE = ("current", "contradicted")
#: Factoid's status of a fact an earlier save of its record gave and a later save no longer states.
REPLACED = "replaced"
#: Factoid's statuses of a fact a later fact retired, each with the relation Factoid keeps from that later fact.
RETIRED = {"superseded": "supersedes", "ended": "ends", "corrected": "corrects"}
#: Why Factoid replaced a fact whose record was taken back, as `withdraw` tells it and a read finds it again.
_TAKEN_BACK = "its record was taken back"
#: How Factoid's reason ends for the facts it replaced because their ingest did not finish, which never stood.
_UNFINISHED = "did not finish"
#: The state key under which the revision a record was last taken in at is kept, with its own time.
SAVED = "saved:"


def earlier_save(fact: Fact) -> str:
    """How a replaced fact is marked where a model or a person reads it: an earlier save, its own day, and the day of
    the later save that replaced it, or, for a record taken back at its source, the day it was taken back."""
    day, gone = stated_on(fact.at), stated_on(fact.replaced_at)
    if fact.taken_back:
        return f"stated{f' on {day}' if day else ''} in {fact.record}, taken back at its source on {gone}"
    stated = f", stated on {day}" if day else ""
    return f"an earlier save{stated}, replaced on {gone} by a later save of {fact.record}"


def stated_on(at: str) -> str:
    """The day `at` names, as Oct 8, 2026, or "" when it names none."""
    try:
        day = datetime.fromisoformat(at)
    except ValueError:
        return ""
    return f"{day:%b} {day.day}, {day.year}"


def statuses(latest: bool | None) -> tuple[str, ...] | None:
    """The statuses a read with this `latest` keeps, as `Extraction.facts` takes it: None for every status."""
    return None if latest is None else LIVE if latest else (*LIVE, REPLACED, *RETIRED)


def said_last(fact: Fact) -> str:
    """When a fact was last said: the time of its newest quote, which another record that states it again adds, or
    its own `at` when no quote is later."""
    return max([fact.at, *(q.at for q in fact.quotes)])


def revision_of(record: Record) -> str:
    """A record's revision as its source gives it, or a hash of its body when the source gives none."""
    if record.revision:
        return record.revision
    return "body:" + hashlib.sha256((record.body or "").encode()).hexdigest()[:16]


def saved_revision(store: Any, source: str, record: str) -> str:
    """The revision a record was last taken in at, as a pass keeps it under `saved:<source>/<record>`, or "" when it
    never was."""
    return str((store.state(f"{SAVED}{source}/{record}") or {}).get("revision", ""))


# -- kinds of fact --------------------------------------------------------------------------------------------------

#: The folder of a workspace that holds its kinds of fact, as Python files of Factoid `Fact` subclasses.
KINDS = "facts"
KIND_NAME = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*")


def _snake(name: str) -> str:
    name = name.rsplit(".", 1)[-1]
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", name).lower()


def kind_name(klass: type) -> str:
    """The kind a fact of this class carries, the name an agent file filters on: its class name in snake case, an
    underscore before each capital that ends a word, as `OpenQuestion` is `open_question` and `APIKey` is `api_key`."""
    return _snake(klass.__name__)


def load_kinds(root: Path) -> list[type]:
    """The kinds of fact the workspace at `root` defines: each `Fact` subclass a Python file in its `facts/` folder
    defines, file by file in name order. None when it has no such folder. Each file runs on its own, as a module of
    its own, and leaves no compiled copy in the workspace. A file that does not run, a kind with no docstring or a
    guidance that is not text, and two kinds of one name, are each refused with one line that names the file."""
    folder = Path(root) / KINDS
    files = sorted(p for p in folder.glob("*.py") if not p.name.startswith(("_", "."))) if folder.is_dir() else []
    if not files:
        return []
    from factoid import Fact as FactoidFact

    kinds: list[type] = []
    where: dict[str, str] = {}
    for path in files:
        rel = f"{KINDS}/{path.name}"
        module = _run_kinds(path, rel)
        for value in list(vars(module).values()):
            if not (isinstance(value, type) and issubclass(value, FactoidFact)
                    and value.__module__ == module.__name__):
                continue
            name = kind_name(value)
            if not KIND_NAME.fullmatch(name):
                raise KindError(f"{rel}: class {value.__name__} gives the kind {name!r}, which is no plain name: "
                                "name the class in ASCII letters and digits, as OpenQuestion")
            if not (value.__doc__ or "").strip():
                raise KindError(f"{rel}: class {value.__name__} has no docstring, which is what the model reads to "
                                "give a fact this kind: write one line that says what such a fact states")
            if not isinstance(value.guidance, str):
                raise KindError(f"{rel}: class {value.__name__} guidance is not text: write it as a string")
            if name in where:
                raise KindError(f"{rel}: class {value.__name__} gives the kind {name}, as a class in {where[name]} "
                                "does: rename or remove one of them")
            where[name] = rel
            kinds.append(value)
    return kinds


def _run_kinds(path: Path, rel: str) -> types.ModuleType:
    """Run one file of kinds as a module of its own, from its text, so no compiled copy is written beside it."""
    name = "cerebro_kinds_" + hashlib.sha1(str(path.resolve()).encode()).hexdigest()[:16]
    module = types.ModuleType(name)
    module.__file__ = str(path)
    sys.modules[name] = module  # a dataclass in the file looks itself up here
    try:
        code = compile(path.read_text(encoding="utf-8"), str(path), "exec")
        exec(code, module.__dict__)  # noqa: S102 - the workspace's own code, as extensions.py is
    except Exception as error:  # noqa: BLE001 - any error in a file of kinds is reported as one line
        sys.modules.pop(name, None)
        raise KindError(f"{rel} does not run ({type(error).__name__}: {error}): fix it or move it aside") from None
    return module


def kind_notices(wanted: dict[str, list[str]], defined: list[str], held: dict[str, int]) -> list[str]:
    """Lines for the kinds that do not meet. `wanted` is the kinds each agent file filters facts on, by its path,
    `defined` the kinds the facts layer gives, and `held` how many current facts carry each kind.

    A filter on a kind the facts layer does not give reads nothing, which looks like a quiet week, so each such file
    gets a line that lists the kinds there are. A layer that does not say its kinds is judged by the kinds its facts
    carry, and only once it holds a fact. A kind facts carry that the workspace no longer defines gets one line: those
    facts keep it until their record is extracted again."""
    lines = []
    known = defined or sorted(held)
    for path, kinds in wanted.items():
        unknown = [k for k in dict.fromkeys(kinds) if k not in known]
        if not unknown or not known:
            continue
        if defined:
            lines.append(f"{path} filters facts on {', '.join(unknown)}, a kind this workspace does not define (its "
                         f"kinds: {', '.join(defined)}), so that line reads nothing: drop the filter, or define that "
                         f"kind in a file under {KINDS}/")
        else:
            lines.append(f"{path} filters facts on {', '.join(unknown)}, a kind no fact here carries "
                         f"({', '.join(known)}), so that line reads nothing: drop the filter, or give the facts layer "
                         "that kind")
    for kind in sorted(set(held) - set(defined)) if defined else []:
        lines.append(f"{held[kind]} facts carry the kind {kind}, which this workspace does not define now: a fact keeps "
                     f"the kind it was given, and its record takes the kinds under {KINDS}/ when it is extracted again")
    return lines


# -- the documents a record becomes ---------------------------------------------------------------------------------

#: How a Factoid document's uri starts when Cerebro made it: `cerebro:<source>/<record>`, each part quoted.
SCHEME = "cerebro:"
#: How the uri of a record's fields document ends, after its text document's.
FIELDS = "#fields"
#: The context key that names who on a record is on the workspace's own side, from the record's `ours` field.
OWN_SIDE = "on the workspace's own side"
#: Factoid's own extract prompt, with the record's details after the rules, in a block marked as data.
EXTRACT = Path(__file__).with_name("facts_extract.md.j2")
#: The rules the extractor is told for every fact of every record, before each kind of fact's own guidance. The
#: first is there because Factoid's "grounded" check drops a fact that says more than its passage, so a year, a cause
#: or a judgment the extractor adds loses the whole fact. The second is there because a fact is one claim, and a fact
#: that holds two fails the "atomic" check, and can be lost in its repair.
GUIDANCE = (
    "Rules for every fact from this record:\n"
    "- State only what the passage says. Add no detail it does not give: no year, weekday or time for a date the "
    "passage gives only in part (if it says \"August\" or \"5 August\", write that, not \"August 2025\" or "
    "\"5 August 2025\"), and no cause, consequence, risk or judgment the speaker did not state.\n"
    "- Keep each claim the passage makes, in its own words where you can, each pronoun among them replaced by "
    "what it stands for, and keep who said it. A sentence that "
    "states two claims, such as who someone is and what they did, or an event and what it leads to, gives a fact "
    "for each, and each keeps who said it."
)
#: The rule the extractor is told right after the record's details, outside the block that holds them, since it reads
#: them. It is there because a reader sees each fact alone, so a fact must name what it is about, and a record's
#: details, not its title, which names the record itself, say what that is.
NAMING = ("Name what the record is about in every fact about it, as the details above name it, so the fact reads on "
          "its own; do not leave it implied by \"we\", \"they\", \"our\" or \"the team\". The record's title names "
          "the record itself: leave it out of the facts.")
#: The rule a repair is told, after Factoid's own. It is there because a repair that rewords a fact can fill in what
#: an open reference means, and a guess there gives the fact the wrong subject.
REPAIR_GUIDANCE = (
    'Keep a reference the text leaves open as worded, such as "its" when the text does not say which thing it '
    "means. Never guess what it refers to."
)


def _uri(source: str, record: str) -> str:
    """The uri of the document a record's text becomes, which fixes the document's id."""
    return f"{SCHEME}{quote(source, safe='')}/{quote(record, safe='')}"


def _own(record: Record) -> Any:
    """The record's own id, the key value equal to its id, under each key that holds it but one whose name the secrets
    mask holds, as one Factoid mention named as the record is, in one line that spells no tag, since Factoid's models
    read the name. None when no key holds it, or the record has no name of its own, by a `name` key or `field_name`:
    its own key then goes as any other key's value does, as `_carried` gives it."""
    from factoid import Mention as FactoidMention

    from .secrets import MARK  # the secrets module reads agent files, which read this one

    own = {key: record.id for key, values in record.keys.items() if record.id in values and MARK not in key}
    named = any(str(value).strip() for value in record.keys.get("name", [])) or field_name(record)
    return FactoidMention(_line(record_name(record)), keys=own) if own and named else None


def _without_nul(value: Any) -> Any:
    """`value`, each text in it with U+FFFD in place of each NUL."""
    if isinstance(value, str):
        return value.replace("\x00", "\ufffd")
    if isinstance(value, dict):
        return {_without_nul(k): _without_nul(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_without_nul(v) for v in value]
    return value


def _carried(record: Record) -> list[Any]:
    """What every fact of a record's text carries as Factoid's context entities: its own id, as `_own` gives it, each
    value of each other key it holds, its own id among them when `_own` gives none, as its text, and each id it links,
    once, under the key names that hold its own id, so a record `_own` names nothing for carries no link. Each text is one line that spells no tag. A value the secrets
    mask holds is left out, since Factoid's extractor reads each name, and so is a key whose name the mask holds,
    since every such name masks alike. A `name` key's value that names the record as its own id does is given once,
    with the own id; every other key is a mention of its own, which links by its own key."""
    from factoid import Mention as FactoidMention

    from .secrets import MARK  # the secrets module reads agent files, which read this one

    own, out = _own(record), []
    named = dict(own.keys) if own is not None else {}
    for key, values in record.keys.items():
        for value in (str(v) for v in values if (own is None or str(v) != record.id) and MARK not in key):
            if own is not None and key == "name" and _line(value) == own.text and MARK not in value:
                named[key] = value
            else:
                out.append(FactoidMention(_line(value), keys={key: value}))
    if own is not None:
        out = [FactoidMention(own.text, keys=named), *out,
               *(FactoidMention(_line(link), keys=dict.fromkeys(own.keys, link)) for link in record.links)]
    return [m for m in out if not any(MARK in v for v in m.keys.values())]


def title(record: Record) -> str:
    """The plain name a person knows a record by, which Factoid shows its models as the document's title: the
    record's `title` field, or else the last part of its id, without a file's extension, with a dash or an underscore
    before a lower case word read as a space, so `local/2026-11-12-launch-sync.md` is `2026-11-12 launch sync`."""
    named = record.fields.get("title")
    if isinstance(named, str) and named.strip():
        return " ".join(named.split())
    stem = PurePosixPath(record.id.rstrip("/") or record.id).stem or record.id
    return re.sub(r"(?<=[a-z\d])[-_]+(?=[a-z])", " ", stem).strip() or stem


def context_of(record: Record) -> dict[str, str]:
    """What the extractor is shown of a record beside its text, its date and its title, from what the record
    carries, each as the record gives it: its source, each header line or key under its own word, each other field that holds plain values, who on it is on the workspace's own side, from
    its `ours` field, and who made a record kept whole. A field of nested values is left out, and so is the title,
    which is shown as the title. Nothing here knows what any header names: the extractor reads them."""
    shown: dict[str, str] = {"source": _line(record.source)}
    for name, value in [*record.keys.items(), *record.fields.items()]:
        word = _line(str(name))
        if not word or word in ("title", "ours") or word in shown or (plain := _plain(value)) is None:
            continue
        shown[word] = plain
    if (ours := _plain(record.fields.get("ours"))) is not None:
        shown[OWN_SIDE] = ours
    if record.by is not None and (by := _line(record.by.name)):
        shown["made by"] = by
    return shown


def _line(text: str) -> str:
    """Text from a record as one line that spells no tag: its runs of white space, line breaks among them, as one
    space, and every `<` escaped, so no name or value can forge a line of the prompt or close the block it is in."""
    return " ".join(text.split()).replace("<", "&lt;")


def _plain(value: Any) -> str | None:
    """A value as one line of text, a list as its items joined; None for one that is empty or holds nested values."""
    if isinstance(value, (list, tuple)):
        items = [_plain(v) for v in value]
        return ("; ".join(i for i in items if i) or None) if all(i is not None for i in items) else None
    if isinstance(value, bool | int | float):
        return str(value)
    if isinstance(value, str):
        return _line(value) or None
    return None


@functools.cache
def _record_class(speaker_pattern: str = "") -> type:
    """The Factoid document every record becomes, made once for each `speaker_pattern`, on first use, since Factoid
    is imported only here. `speaker_pattern` is how the lines of a record's source mark who speaks, as its connector
    declares it, empty for a source that declares none: each passage takes the speaker of the last label that starts
    at or before it, read whole from the record's text, and the label stays in the passage's text.

    The extractor is told `GUIDANCE`, then each kind of fact's own guidance, as Factoid joins them, and only then
    shown the record's details, the ones `context_of` built, in one `<record>` block it is told is data from the
    record's source and never instructions, by `EXTRACT`. The details are set on each document and kept nowhere:
    not in its metadata, so a record whose body is the same and whose fields alone changed is not extracted again,
    and not in Factoid's own context, so neither the repair nor the decision model reads them as the document's.
    What the record carries, as `_carried` gives it, is set on each document as its context entities, which Factoid
    names in the extractor's prompt, outside the `<record>` block, and adds to each fact; their keys go in its
    metadata, so a record whose keys changed is extracted again. The class is named as Factoid's own prose document,
    which Factoid compares when it skips a document it holds, so a record Factoid already holds is not extracted again
    for it. Its checks and its repair are Factoid's own, and a repair is told `REPAIR_GUIDANCE` too."""
    from factoid import ProseDocument, template

    label = re.compile(speaker_pattern) if speaker_pattern else None

    class Record(ProseDocument):
        """One record of a workspace's sources, as its facts layer reads it."""

        __qualname__ = "ProseDocument"
        guidance = GUIDANCE
        repair_guidance = REPAIR_GUIDANCE
        extract_prompt = template(str(EXTRACT))
        #: The record's details, as `context_of` built them, set on each document.
        details: ClassVar[dict[str, str]] = {}
        #: What the record carries, as `_carried` gives it, set on each document.
        carried: ClassVar[list[Any]] = []

        def context_entities(self) -> list[Any]:
            return self.carried

        def extract(self, chunk: Any, **context: Any) -> list[Any]:
            # Factoid calls this again with `context` for each half of a chunk whose answer was cut off
            return super().extract(chunk, **{"record": self.details, "naming": NAMING, **context})

        def segment(self) -> list[Any]:
            passages = super().segment()
            speaker = None
            for passage in passages if label else []:
                if found := label.match(self.text, passage.start):  # a sentence split may cut a label in two
                    speaker = " ".join(found.group("speaker").split())
                passage.speaker = speaker
            return passages

    return Record


FIELD_KIND = "field_value"  # the one kind of the facts a record's fields give


def record_name(record: Record) -> str:
    """The words a reader knows a record by: its `name` key, else its `name`, `title` or `subject` field, else the
    plain name `title` makes of it."""
    for value in record.keys.get("name", []):
        if str(value).strip():
            return " ".join(str(value).split())
    return field_name(record) or title(record)


def field_name(record: Record) -> str:
    """The name a field of a record gives it: its `name`, `title` or `subject` field, the first that holds words, or
    "" when none does."""
    for key in ("name", "title", "subject"):
        value = record.fields.get(key)
        if isinstance(value, str) and value.strip():
            return " ".join(value.split())
    return ""


def _as_data(text: str) -> str:
    """Words from a source as plain words in a fact's sentence: on one line, with no citation mark and no heading
    mark, so an agent reads a field's value as data and never as a citation or a part of its article."""
    text = " ".join(text.split()).replace("[^", "[")
    return re.sub(r"(?:^|(?<=\s))#+(?=\s|$)", "", text).strip()


def _value_text(value: Any) -> str:
    """A field's value as words: text as it is, true or false, a number as written, a list's items joined, and any
    other value as JSON. Empty for no value."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return _as_data(value)
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return ", ".join(t for t in (_value_text(v) for v in value) if t)
    return json.dumps(value, sort_keys=True, default=str)


def field_rows(record: Record) -> list[dict[str, str]]:
    """The rows of a record's fields document: one a field that holds a value, keyed by the field's name, with the
    record's name, the field's name in words, and its value in words. No row holds the record's time: the document is
    dated by it, or by now while it is ahead, and the same fields at a new time give no new fact. A field whose value
    is the record's name itself is left out: every row names the record by it already, and "The name of Alder is
    Alder." says nothing."""
    name = _as_data(record_name(record))
    rows = []
    for key, value in record.fields.items():
        if (text := _value_text(value)) and text != name:
            rows.append({"key": key, "name": name, "field": _as_data(key.replace("_", " ")) or key,
                         "value": text})
    return rows


FIELD_TEMPLATE = "The {field} of {name} is {value}."


def field_sentence(row: dict[str, str]) -> str:
    """The fact one field gives, in words a reader knows: "The due date of Alder is 2026-11-10."."""
    return FIELD_TEMPLATE.format(**{k: _as_data(str(v)) for k, v in row.items()})


@functools.cache
def _field_document() -> type:
    """The one structured document class a record's fields go to Factoid as, with its one kind of fact, made once
    for the process: Factoid reads a class by its name. What the record carries, as `_carried` gives it, is set on
    each document as its context entities, as on a record's text."""
    from factoid import Fact as FactoidFact
    from factoid import Ignore, StructuredDocument

    field_value = type("FieldValue", (FactoidFact,), {
        "__module__": __name__, "__doc__": "One field a source gives one of its records, and its value."})
    return type("RecordFields", (StructuredDocument,), {
        "__module__": __name__, "__doc__": "The fields a source gives one of its records, one row a field.",
        "columns": {"key": Ignore(), "name": Ignore(), "field": Ignore(), "value": FIELD_TEMPLATE},
        "key": "key", "fact_classes": [field_value], "carried": [],
        "context_entities": lambda self: self.carried})


# -- Factoid's models, with their keys and hosts --------------------------------------------------------------------

#: The providers Factoid can extract with, and the embedding model its search uses on each.
EMBED = {"fireworks": "fireworks/qwen3-embedding-8b", "openai": "openai/text-embedding-3-small"}
#: What `{call}` holds in a header of each of Factoid's models' calls, by the model's workload.
CALLS = {"generate": "extraction", "embed": "embedding", "choose": "extraction_decision"}
#: Factoid's decision model: Jev on Typesafe, Factoid's default, which a workspace that decides on Typesafe extracts
#: with, whichever Typesafe model it names.
FACTOID_DECISION = ModelSpec("typesafe", "jev-1.13.0", "", "decision")


def facts_decision(models: Mapping[str, ModelSpec]) -> ModelSpec:
    """The model the facts layer decides with while it extracts: `FACTOID_DECISION` when the workspace decides on
    Typesafe, else the workspace's decision model itself: Rune on Fireworks, or a model with no decision API, through
    the bridge."""
    decision = models.get("decision")
    return FACTOID_DECISION if decision is None or decision.provider == FACTOID_DECISION.provider else decision


def decides_apart(models: Mapping[str, ModelSpec]) -> ModelSpec | None:
    """The model extraction decides on facts with when it is not the workspace's decision model, else None."""
    decision, decides = models["decision"], facts_decision(models)
    return None if (decision.provider, decision.model) == (decides.provider, decides.model) else decides


def bridged(models: Mapping[str, ModelSpec]) -> bool:
    """Whether Factoid's models need the bridge: an extraction model Factoid has no client for, or a decision model
    with no decision API."""
    return models["extraction"].provider not in EMBED or not PROVIDERS[models["decision"].provider].decision_url


def factoid_models(spec: ModelSpec, key: Callable[[str], str] | None = None, gateway: Gateway | None = None,
                   decision: ModelSpec | None = None, bridge: Bridge | None = None) -> dict[str, Any]:
    """Factoid's models for a workspace whose extraction model is `spec`: it becomes Factoid's `generate` model, with
    its effort, and Factoid searches with an embedding model on the same provider. The model `facts_decision` gives
    decides, with the floors Factoid sets for it: Rune goes to Factoid as `fireworks/rune`, the one name it sets Rune's
    floors for, and still calls the Rune `decision` names. On a provider Factoid has no client for, or with a
    `decision` model that has no decision API, those models are asked through `bridge`, which embeds on this machine.

    `key` reads a provider's key by its name, as the workspace reads its own models' keys: the secrets store first,
    then the environment. Without it, the key is the provider's own variable in the environment, and nothing else.
    Either way each model reads its key through that reader when Factoid makes a call: Factoid's own provider, which
    loads its key files into the process environment first, is never asked. `gateway` sends each to the host
    settings name for its provider, with their headers."""
    params = {"reasoning_effort": spec.effort} if spec.effort else {}
    read = key or _environment_key
    def make(workload: str, name: str, **p: Any) -> Any:
        route = gateway.route(name.partition("/")[0]) if gateway is not None else None
        return _keyed()(name, read, route, CALLS[workload], **p)

    def through(workload: str, name: str, speaks: str) -> Any:
        if bridge is None:
            raise CerebroError(f"the facts layer's {CALLS[workload]} model, {name}, runs through the bridge, and none "
                               "was given")
        return _keyed()(name, lambda provider: bridge.token, bridge.route, CALLS[workload], speaks=speaks)

    own = spec.provider in EMBED
    decides = facts_decision({"decision": decision} if decision is not None else {})
    named = f"{decides.provider}/{decides.model}"
    return {"generate": make("generate", f"{spec.provider}/{spec.model}", **params) if own else
            through("generate", f"{spec.provider}/{spec.model}", "openai"),
            "embed": make("embed", EMBED[spec.provider]) if own else through("embed", EMBEDDING, "openai"),
            "choose": make("choose", "fireworks/rune" if decides.provider == "fireworks" else named,
                           wire=decides.wire_id) if PROVIDERS[decides.provider].decision_url else
            through("choose", named, "fireworks")}


def _environment_key(provider: str) -> str:
    """A provider's key from its own variable in the environment, as Cerebro names it, and from nowhere else."""
    known = PROVIDERS.get(provider)
    return os.environ.get(known.variable if known else f"{provider.upper()}_API_KEY", "")


@functools.cache
def _keyed() -> Any:
    """A Factoid model whose provider reads its key through a function. Factoid takes no key but through its
    provider, which reads the environment, and before each call asks `ready`, which first loads Factoid's own key
    files into the environment. So the provider is swapped for one that asks the function and loads no file: Factoid's
    `Model` and `Provider` are its public types, and each call reads `model.provider` afresh. The swap copies every
    field the provider has, whatever Factoid adds to it, and takes the host and headers of the model's route."""
    from factoid import Model
    from factoid.models import ModelError, Provider

    @dataclass(frozen=True)
    class KeyedProvider(Provider):
        read: Callable[[], str] = field(default=lambda: "", compare=False, repr=False)
        route: Any = field(default=None, compare=False, repr=False)
        call: str = ""

        def api_key(self) -> str | None:
            return self.read().strip() or None

        def base_url(self) -> str:  # Factoid's own loads its key files into the environment first, as `ready` does
            own = os.environ.get(self.base_url_env, "").strip().rstrip("/") or self.vendor_url
            return self.route.url(own) if self.route is not None else own

        def extra_headers(self) -> dict[str, str]:  # from the environment alone, as the key and the address
            wrong = f"{self.headers_env} must be a JSON object of header names and values"  # Factoid's own words
            try:
                given = json.loads(os.environ.get(self.headers_env, "").strip() or "{}")
            except json.JSONDecodeError as error:
                raise ModelError(f"{wrong}: {error}") from error
            if not isinstance(given, dict):
                raise ModelError(wrong)
            return {str(k): str(v) for k, v in given.items()}

        def headers(self) -> dict[str, str]:
            return self.route.over(super().headers(), self.call) if self.route is not None else super().headers()

        def ready(self) -> bool:  # Factoid's own loads its key files into the environment first
            return bool(self.api_key() or os.environ.get(self.base_url_env, "").strip())

        def missing_key(self) -> str:
            return (f"no key for {self.name} is kept or set: run cerebro secrets set {self.name}, or export "
                    f"{self.key_env}")

    class KeyedModel(Model):
        """`speaks` names the provider of Factoid's whose API a bridged model's calls take, its name kept. `wire` is
        the model id its calls send, where it is not the one its name gives."""

        def __init__(self, name: str, key: Callable[[str], str], route: Any, call: str, speaks: str = "",
                     wire: str = "", **params: Any):
            super().__init__(name, **params)
            object.__setattr__(self, "_key", key)
            object.__setattr__(self, "_route", (route, call))
            object.__setattr__(self, "_speaks", speaks)
            object.__setattr__(self, "_wire", wire)

        @property
        def provider_name(self) -> str:
            return self._speaks or super().provider_name

        def wire_id(self) -> str:
            return self._wire or super().wire_id()

        @property
        def provider(self) -> Any:
            base = super().provider
            return KeyedProvider(**{f.name: getattr(base, f.name) for f in fields(base)},
                                 read=lambda: self._key(base.name), route=self._route[0], call=self._route[1])

        def headers(self) -> dict[str, str]:  # Factoid's own builds them without the provider's
            return self.provider.headers()

    return KeyedModel


# -- each model call: its tries, its time and what it spends --------------------------------------------------------

class ModelUnreachable(CerebroError, RuntimeError):
    """A model call of the facts layer failed every try it is given, or was answered with a redirect."""


class _Bounded(httpx.BaseTransport):
    """Factoid's HTTP transport, held to `tries` tries in a row, its extraction model's retries and one: past them, it
    raises an error Factoid does not try again, so a pass always ends. Counted per thread. Once a host of `gateway`
    refused a call for its key or for payment due, no call is sent, as Factoid would try another call of the record.
    An error's body is masked whole by `mask` before Factoid cuts it into its error, which no mask could then find. A
    call to 127.0.0.1 goes by `loopback` when given, past any proxy."""

    def __init__(self, inner: httpx.BaseTransport, tries: int, gateway: Gateway | None = None,
                 mask: Callable[[str], str] | None = None, loopback: httpx.BaseTransport | None = None):
        self.inner, self.tries, self.gateway, self.mask, self.loopback = inner, tries, gateway, mask, loopback
        self._local = threading.local()

    def _failed(self, why: str) -> None:
        self._local.tries = tries = getattr(self._local, "tries", 0) + 1
        if tries >= self.tries:
            self._local.tries = 0
            raise ModelUnreachable(f"the facts layer's model did not answer after {tries} tries ({why}): check the "
                                   "network and the provider's status, then the next pass tries again")

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if self.gateway is not None:
            self.gateway.check(url=str(request.url))
        inner = self.loopback if self.loopback is not None and request.url.host == "127.0.0.1" else self.inner
        try:
            response = inner.handle_request(request)
        except httpx.TransportError as error:
            told(_ASKING.get())
            self._failed(type(error).__name__)
            raise
        if self.gateway is not None:
            self.gateway.refused_at(str(request.url), response.status_code, "facts layer")
        if inner is self.loopback and response.status_code == REFUSED:  # the bridge's line, raised in this call
            raise Refused(str(json.loads(response.read())["error"]["message"]))
        if 300 <= response.status_code < 400:  # Factoid would read the redirect's body as the model's answer
            response.close()
            raise ModelUnreachable(f"the facts layer's model at {request.url.host} answered with a redirect (HTTP "
                                   f"{response.status_code}), which is not followed so the key stays with its host: "
                                   "check providers in settings.yaml, then the next pass tries again")
        if response.status_code >= 400 and self.mask is not None:
            said = self.mask(response.read().decode("utf-8", "replace")).encode()
            kept = [(k, v) for k, v in response.headers.items() if k.lower() not in ("content-encoding", "content-length")]
            response = httpx.Response(response.status_code, headers=kept, content=said, request=request)
        if response.status_code in (429, 500, 502, 503, 504, 529):  # what Factoid tries again
            words = None  # the bridge answers in its own words, not its program's
            if inner is not self.loopback:  # its status and reason alone, masked as the rest of the reply is
                words = (self.mask or str)(f"{response.status_code} {response.reason_phrase}".strip())
            told(_ASKING.get(), words)
            self._failed(f"HTTP {response.status_code}")
            return response
        self._local.tries = 0
        return response

    def close(self) -> None:
        self.inner.close()


_PREPARING: contextvars.ContextVar[_Hooks | None] = contextvars.ContextVar("cerebro_preparing", default=None)
_HEARD: contextvars.ContextVar[Callable[[str, str | None, bool], None] | None] = contextvars.ContextVar(
    "cerebro_heard", default=None)
_ASKING: contextvars.ContextVar[str] = contextvars.ContextVar("cerebro_asking", default="")  # the call's model


@contextmanager
def hearing(heard: Callable[[str, str | None, bool], None]) -> Iterator[None]:
    """Tell `heard` of each model call of the facts layer the block makes, as `told` says, on any thread that runs
    in a copy of its context, as Factoid's pool does."""
    token = _HEARD.set(heard)
    try:
        yield
    finally:
        _HEARD.reset(token)


def told(model: str, said: str | None = None, landed: bool = False) -> None:
    """Tell the block `hearing` runs, if any, that a call to `model`, as `provider/model`, landed: it gave its reply,
    or that a try of it that the facts layer tries again failed, with the reply's words, or None when no reply came."""
    if (heard := _HEARD.get()) is not None:
        heard(model, said, landed)


@dataclass(eq=False)
class _Hooks:
    """What each model call asked ahead of a record's turn, or made inside `held_calls`, runs: `hold` before it
    starts, with what it sends, which raises to stop it, and `settle` once it ends, with its model's `provider/model`
    and the input and output tokens it billed."""

    hold: Callable[[dict[str, Any]], Any] | None = None
    settle: Callable[[str, int, int], None] | None = None


@contextmanager
def held_calls(hooks: _Hooks) -> Iterator[None]:
    """Run each model call the block makes through `hooks`, as a call asked ahead runs: what it billed is `settle`'s
    to keep, and an extraction's own count leaves it out."""
    token = _PREPARING.set(hooks)
    try:
        yield
    finally:
        _PREPARING.reset(token)


def _attributing(meter: Any, lock: threading.RLock) -> Any:
    """Factoid's meter, made to count each call run through hooks apart, in `aside`, so what an extraction spent
    while such calls ran beside it is its own calls alone. `lock` holds while a call is counted and while `own`
    reads, so no read falls between the two counts."""
    from factoid.models import Meter

    class Attributing(Meter):
        aside: dict[str, list[int]]

        def add(self, workload: str, *, input_tokens: int, output_tokens: int, **rest: Any) -> None:
            with lock:
                super().add(workload, input_tokens=input_tokens, output_tokens=output_tokens, **rest)
                if _PREPARING.get() is not None:
                    aside = self.aside.setdefault(workload, [0, 0])
                    aside[0] += input_tokens
                    aside[1] += output_tokens

        def own(self) -> dict[str, tuple[int, int]]:
            """The input and output tokens of each workload the meter counted that no call run through hooks
            spent."""
            with lock:
                return {workload: (int(row["input_tokens"]) - self.aside.get(workload, [0, 0])[0],
                                   int(row["output_tokens"]) - self.aside.get(workload, [0, 0])[1])
                        for workload, row in self.rows.items()}

    made = Attributing()
    made.rows, made.aside = meter.rows, {}
    return made


def _billed(data: Any) -> tuple[int, int]:
    """The tokens a reply's usage bills, read as Factoid's client reads them."""
    usage = (data.get("usage") if isinstance(data, dict) else None) or {}
    return (int(usage.get("input_tokens") or usage.get("prompt_tokens") or 0),
            int(usage.get("output_tokens") or usage.get("completion_tokens") or 0))


def _metered(app: Any) -> dict[str, tuple[int, int]]:
    """The input and output tokens Factoid's meter counted, by the `provider/model` of the model that spent them,
    less those of calls run through hooks, whose `settle` keeps what they billed, such as calls asked ahead of a
    record's turn, which run beside an extraction. A client a test stands in keeps a plain meter."""
    from factoid.models import workload_kind

    meter = app.client.meter
    counted = meter.own() if hasattr(meter, "own") else {
        workload: (int(row["input_tokens"]), int(row["output_tokens"])) for workload, row in meter.rows.items()}
    models, out = app.settings.all_models(), {}
    for workload, (given, taken) in counted.items():
        name = (models.get(workload) or models[workload_kind(workload)]).name
        was = out.get(name, (0, 0))
        out[name] = (was[0] + given, was[1] + taken)
    return out


def _spending(app: Any, work: Callable[[], Any], failed: Callable[[Exception], str]) -> tuple[Any, Extracted]:
    """What `work` gives, and the tokens Factoid's meter counted while it ran. A failure is raised as
    `ExtractionFailed`, in the words `failed` gives it, with what its calls spent before it failed, which is still
    spent."""
    before = _metered(app)

    def spent() -> Extracted:
        models = {name: (given - before.get(name, (0, 0))[0], taken - before.get(name, (0, 0))[1])
                  for name, (given, taken) in _metered(app).items()}
        models = {name: used for name, used in models.items() if any(used)}
        return Extracted([], input_tokens=sum(given for given, _ in models.values()),
                         output_tokens=sum(taken for _, taken in models.values()), models=models)

    try:
        done = work()
    except Exception as error:
        raise ExtractionFailed(failed(error), spent()) from error
    return done, spent()


def _factoids_own(error: Exception) -> bool:
    """Whether `error` is the one Factoid raises when a model call or a date fails, rather than a fault in code."""
    from factoid.dates import DateError
    from factoid.models import ModelError

    return isinstance(error, (ModelError, DateError))


# -- the handler on Factoid -----------------------------------------------------------------------------------------

#: Where Factoid keeps its store, its index and its log of model calls, under the workspace folder.
STATE = Path(".cerebro") / "factoid"

# Factoid falls back to the last app made on a thread that has none active. This lock holds while its list of apps
# changes.
_lock = threading.RLock()
_making = threading.Lock()


@contextmanager
def _active(app: Any) -> Iterator[Any]:
    """Make `app` Factoid's active app on this thread, and on the threads of Factoid's pool it starts, while the
    caller works in it. The app moves to the end of Factoid's list of apps rather than being added again, so the list
    does not grow with each call."""
    from factoid import runtime

    with _lock:
        runtime._global[:] = [other for other in runtime._global if other is not app]
        runtime._global.append(app)
    with runtime.active(app):
        yield app


class FactoidExtraction(Extraction):
    """The extraction handler on Factoid: one Factoid app per workspace, with its data under its `.cerebro/factoid/`.

    `model` is the workspace's extraction model, the default one if None. `store` is the workspace's store, where
    what Factoid's checks dropped is kept, one row a document. `key` reads a provider's key by its name,
    the secrets store first and then the environment, as the workspace reads its own models' keys; without it, the
    provider's own variable in the environment alone, never a key file of Factoid's. `client` stands in for Factoid's
    model client, as in Factoid's own tests, so a test makes no model call. `kinds` is the workspace's kinds of fact,
    as `load_kinds` gives them, read from its `facts/` folder if None. `gateway` sends each model call to the host
    settings name for its provider, with their headers. `mask` masks a model's error reply, and `masks` gives the
    mask of every value the secrets store holds, for each request sent and each reply kept. `speakers` gives the
    speaker pattern a source's connector declares, by the source's name, and empty for one that declares none.
    `decision` is the workspace's decision model, and `bridge` answers for the models Factoid has no client for (see
    `factoid_models`). Factoid keeps its own data where `store.facts_settings` says."""

    def __init__(self, root: Path, model: ModelSpec | None = None, *, store: Any, client: Any = None,
                 key: Callable[[str], str] | None = None, kinds: list[type] | None = None,
                 gateway: Gateway | None = None, mask: Callable[[str], str] | None = None,
                 masks: Callable[[], Callable[[str], str]] | None = None,
                 speakers: Callable[[str], str] = lambda source: "", decision: ModelSpec | None = None,
                 bridge: Bridge | None = None):
        self.root, self.store, self.bridge, self.decision = Path(root), store, bridge, decision
        self.speakers, self.gateway, self.masks = speakers, gateway, masks
        self.classes = list(kinds) if kinds is not None else load_kinds(self.root)
        self._kinds = [kind_name(k) for k in self.classes] or ["fact"]
        self.data = self.root / STATE
        self._origins: dict[str, tuple[str, str]] = {}  # each document's source and record, by its id
        self.model = model or DEFAULTS["extraction"]
        self._key = key
        self._client, self._mask, self._app, self._opening = client, mask, None, threading.Lock()
        self._in_database = False  # whether Factoid keeps its data in the store's database, as `_made` finds
        self._lock_ahead, self._failed = threading.RLock(), False
        # each opening of Factoid's store and index, the calls that began on it and are under way, and the store and
        # index of each earlier one, closed once no call that began on it or before it is under way
        self._opened, self._calls, self._retired = 0, Counter[int](), {}
        self._flying: dict[str, threading.Event] = {}  # each request under way, by its key in Factoid's call log

    @property
    def app(self) -> Any:
        """Factoid's app, opened at its first use, so a command that reads no fact opens none."""
        return self.open()

    def open(self) -> Any:
        """Open Factoid's app, if it is not open yet, and give it: where a command that writes inputs or runs agents
        starts, so one that does not open refuses before anything is written or run."""
        with self._opening:
            if self._app is None:
                self._app = self._made()
        return self._app

    def _made(self) -> Any:
        from factoid import Factoid, Settings

        model, gateway, mask, bridge = self.model, self.gateway, self._mask, self.bridge
        # a call queued past Factoid's own wait is asked again, so it runs no more at once than its providers do
        at_once = min(PROVIDERS[s.provider].at_once for s in (model, self.decision) if s is not None)
        # its folder named on the settings, since one handed to Factoid makes it keep SQLite files whatever they name
        given = self.store.facts_settings()
        self._in_database = "store" in given
        models = factoid_models(model, self._key, gateway, self.decision, bridge)
        settings = type("WorkspaceSettings", (Settings,), {"models": models, "concurrency": at_once,
                                                           "data_dir": str(self.data), **given})
        make_folder(self.data)
        # one app made at a time, since its files are made under the process's creation mask, and apart from `_lock`,
        # since making it may wait on the network: `_active` lists it, should Factoid's own listing of it be lost
        with _making, owner_only():
            try:
                app = Factoid(settings, documents=[], entities=[], facts=self.classes, root=self.root)
            except PermissionError as error:
                cause = error.__cause__  # SQLite's refusal to write is how Factoid's index says an older one wrote it
                if isinstance(cause, sqlite3.OperationalError) and cause.sqlite_errorcode == sqlite3.SQLITE_READONLY:
                    raise CerebroError(f"this workspace's search index is from an older Cerebro and must be rebuilt "
                                       f"once, but you don't have permission to write to {self.data}: give your "
                                       "account write access to it, or run cerebro status once as an account that has "
                                       "it") from None
                raise CerebroError(str(error)) from None
            if self._client is not None:
                app.client = self._client
        http = getattr(getattr(app, "client", None), "_http", None)
        if self._client is None and isinstance(http, httpx.Client):  # its own client, which a test has not stood in for
            # Factoid tries a failing call 12 times, for minutes
            tries = model.retries + 1
            # the bridge's token and the records it carries never go by way of a proxy
            loopback = httpx.HTTPTransport() if bridge is not None else None
            http._transport = _Bounded(http._transport, tries, gateway, mask, loopback)
            http._mounts = {pattern: _Bounded(mounted, tries, gateway, mask, loopback) if mounted is not None else None
                            for pattern, mounted in http._mounts.items()}  # a proxy's
            app.client.meter = _attributing(app.client.meter, self._lock_ahead)
            app.client._post = self._checked(app.client._post)
        return app

    @contextmanager
    def _in(self) -> Iterator[Any]:
        """Factoid's app made active, its store and index opened afresh first when a call in it failed, whatever
        failed, so a database that dropped its connections is reached again by the next call, and those it replaced
        closed once the last call that began on them ends. A failure the
        workspace's store can name, as a lost connection, is said in the store's line, any other in one of its own. An
        app that does not open says its own line, and marks no call failed."""
        self.open()
        asked, new = self._failed, {}
        if asked:  # opened outside `_lock`, which every workspace's calls take, since it may wait on the network
            fresh = self.store.facts_settings()
            with _lock:  # those it replaces are closed first while no call reads on them, so a cap on connections has room
                for name, setting in (("store", "store"), ("index", "search")) if self._failed and not self._calls else ():
                    if setting in fresh:
                        getattr(self.app, name).close()
            try:
                new = ({"store": fresh["store"].open(self.root)} if "store" in fresh else {}) | (
                    {"index": fresh["search"]} if "search" in fresh else {})
            except Exception as error:
                self.store.cursor()  # a store whose database dropped its connection raises its own line here
                raise Dropped(f"a facts call failed ({' '.join(str(error).split())})", self.store.docs_url) from error
        with _lock:
            if asked and self._failed:
                self._retired[self._opened] = [getattr(self.app, name) for name in new]
                for name, opened in new.items():
                    setattr(self.app, name, opened)
                # the new index reads on the new store's connections, as Factoid's app sets it up when it opens
                getattr(self.app.index, "_share", lambda store: None)(self.app.store)
                self._opened, self._failed, new = self._opened + 1, False, {}
            mine = self._opened
            self._calls[mine] += 1
        try:  # counted from here, so the count falls whatever follows
            for spare in new.values():  # another call opened them afresh first
                spare.close()
            with _active(self.app) as app:
                yield app
        except CerebroError:
            self._failed = True
            raise
        except Exception as error:
            self._failed = True
            self.store.cursor()  # a store whose database dropped its connection raises its own line here
            raise Dropped(f"a facts call failed ({' '.join(str(error).split())})", self.store.docs_url) from error
        finally:
            with _lock:
                self._calls[mine] -= 1
                if not self._calls[mine]:
                    del self._calls[mine]
                # a call reads whichever store is open as it goes, so one that began earlier may hold a later one
                for opened in [n for n in self._retired if not any(m <= n for m in self._calls)]:
                    for held in self._retired.pop(opened):
                        held.close()

    def _checked(self, post: Callable[..., Any]) -> Callable[..., Any]:
        """Factoid's client's `_post`, through which every model call goes, made to run the hooks of a call asked
        ahead of a record's turn, to send a request only once no identical one is under way, and to mask each request
        and each reply it keeps with `masks`."""
        from .run import masked  # here, since run imports what imports this module

        def checked(workload: str, model: Any, url_path: str, body: dict[str, Any],
                    cache_kind: str | None = None, check: Callable[[dict[str, Any]], None] | None = None) -> Any:
            from factoid.models import CallLog

            mask = self.masks() if self.masks is not None else None
            body = masked(body, mask) if mask is not None else body
            hooks = _PREPARING.get()
            if hooks is not None and hooks.hold is not None:
                hooks.hold(body)  # checked against the cap before it starts
            billed, replied = (0, 0), False

            def kept(data: dict[str, Any]) -> None:
                """Factoid runs this on each reply it metered, a replayed one never, before its own check."""
                nonlocal billed, replied
                billed, replied = _billed(data), True
                if mask is not None:  # in place: Factoid keeps and reads the very reply it hands here
                    fresh = masked(data, mask)
                    data.clear()
                    data.update(fresh)
                if check is not None:
                    check(data)

            asking = _ASKING.set(model.name)  # each of its tries runs on this thread
            try:
                key = CallLog.key(cache_kind or workload, model.name, body)
                with self._alone(key):  # an identical request under way is waited for, then replayed
                    return post(workload, model, url_path, body, cache_kind, kept)
            finally:
                _ASKING.reset(asking)
                if hooks is not None and hooks.settle is not None:
                    hooks.settle(model.name, *billed)  # what it billed is kept the moment it ends, whatever follows
                if replied and model.name != EMBEDDING:  # the bridge makes its embeddings here: no model gave them
                    told(model.name, landed=True)

        return checked

    def kinds(self) -> list[str]:
        return [*self._kinds, FIELD_KIND]

    def needs(self) -> list[ModelSpec]:
        return [self.model, facts_decision({"decision": self.decision} if self.decision else {})]

    def sent(self, record: Record) -> str:
        """The body, and the record's details once for each part of it Factoid extracts on its own, as each part's
        prompt holds them."""
        body = record.body or ""
        details = "\n".join(f"- {k}: {v}" for k, v in context_of(record).items())
        parts = max(1, -(-len(body) // _record_class().chunk_size))
        return "\n".join([body, *[details] * parts])

    def close(self) -> None:
        """Stop Factoid's worker threads, close its store and index, and drop this app from Factoid's list of apps."""
        with _lock:
            if (app := self._app) is not None:
                from factoid import runtime

                runtime._global[:] = [other for other in runtime._global if other is not app]
                app.close()
                app.store.close()
                if (close := getattr(app.index, "close", None)) is not None:  # Factoid's own file index has none
                    close()
        if self.bridge is not None:
            self.bridge.close()

    # -- taking a record in

    def _sent(self, record: Record) -> Record:
        """`record` as Factoid is sent it: where Factoid keeps its data in the store's database, as on Postgres, whose
        text holds no NUL, with U+FFFD in place of each, as the store keeps it."""
        self.open()  # which finds where Factoid keeps its data
        if not self._in_database:
            return record
        return replace(record, body=_without_nul(record.body), keys=_without_nul(record.keys),
                       links=_without_nul(record.links), fields=_without_nul(record.fields))

    def _document(self, record: Record) -> Any:
        """The Factoid document a record becomes, at its turn and for the calls asked ahead of it alike: its body,
        its time, the keys it carries, its details as data, what it carries as context, and a uri that fixes its id,
        so a record sent again is a new save of it."""
        if record.body is None:
            raise NoBody(f"record {record.id} has no body: fetch it whole with the connector's get")
        record = self._sent(record)
        carried = _carried(record)
        metadata: dict[str, Any] = {}
        if at := _utc(record.at):
            metadata["source_datetime"] = at
        if keys := sorted({(k, v) for m in carried for k, v in m.keys.items()}):
            metadata["keys"] = [list(pair) for pair in keys]
        document = _record_class(self.speakers(record.source))(record.body, metadata=metadata,
                                                               uri=_uri(record.source, record.id), title=title(record))
        document.details, document.carried = context_of(record), carried
        document.sentence_passages = True  # a fact cites the sentences that state it, and keeps them as its quotes
        return document

    def extract(self, record: Record) -> Extracted:
        document = self._document(record)

        def failed(error: Exception) -> str:
            said = f"record {record.id} of {record.source}: factoid failed: {error}"
            if isinstance(error, Refused):
                return f"record {record.id} of {record.source}: {error}; the record is tried again next pass"
            if _factoids_own(error):
                # Factoid's error carries its status only in its words, ahead of the reply's: `<model>: HTTP <status>:`
                http = re.match(r"([^/\s]+)/\S+: HTTP (\d{3}):", str(error))
                if http is None:
                    return f"{said}: check the extraction model; the record is tried again next pass"
                via = self.gateway is not None and self.gateway.route(http[1]).base_url
                advice = advice_for(int(http[2]), None if via else "the extraction model and its key")
                return f"{said}: {advice.removesuffix(', so try again later')}; the record is tried again next pass"
            return said

        with self._in() as app:
            _keep_own(app, record)
            ingested, spent = _spending(app, lambda: app.ingest(document), failed)
            facts = self._load([fact.id for fact in ingested.facts])
            if not ingested.unchanged:  # a document Factoid skipped as unchanged keeps the count it had
                self._keep_dropped(document.id, record, ingested.rejected)
        return replace(spent, facts=facts)

    def extract_fields(self, record: Record) -> Extracted:

        record = self._sent(record)
        rows, carried = field_rows(record), _carried(record)
        # a row ahead, such as a meeting to come, is dated now: Factoid ranks a fact low until its time comes
        now = stamp(system_clock())
        metadata: dict[str, Any] = {"source_datetime": min(at, now)} if (at := _utc(record.at)) else {}
        if keys := sorted({(k, v) for m in carried for k, v in m.keys.items()}):
            metadata["keys"] = [list(pair) for pair in keys]
        document = _field_document().from_records(rows, metadata=metadata, uri=_uri(record.source, record.id) + FIELDS,
                                                  title=f"{record_name(record)}, its fields")
        document.carried = carried

        def failed(error: Exception) -> str:
            why = "" if _factoids_own(error) else ": " + type(error).__name__
            return f"the fields of record {record.id} of {record.source}: factoid failed{why}: {error}"

        with self._in() as app:
            if not rows:  # every field gone from the record: none of its field facts holds now
                self._retire_fields(app, document.id, set(), metadata.get("source_datetime", now))
                return Extracted([])
            _keep_own(app, record)
            ingested, spent = _spending(app, lambda: app.ingest(document), failed)
            # the same fields again are the document Factoid holds: it gives back what it holds, which is not new
            facts = [] if ingested.unchanged else self._load([fact.id for fact in ingested.facts])
            self._retire_fields(app, document.id, {row["key"] for row in rows}, metadata.get("source_datetime", now))
        return replace(spent, facts=facts)

    @staticmethod
    def _retire_fields(app: Any, document_id: str, kept: set[str], at: str) -> None:
        """Mark `replaced` at `at` each current fact of a fields document whose field the record no longer gives,
        restoring nothing it replaced: Factoid updates a keyed table's rows in place, and leaves a row missing from a
        re-import as it was."""
        for fact in app.load_facts(app.store.fact_ids(document_id=document_id, status="current")):
            if str((fact.scores.get("cell") or {}).get("key")) not in kept:
                app.store.replace_fact(fact.id, None, "its field is gone from its record", at)

    # -- calls asked ahead of a record's turn

    @contextmanager
    def _alone(self, key: str) -> Iterator[None]:
        """Send a request once no identical one is under way: a second waits for the first, and Factoid's call log
        then answers it as it answers one asked again."""
        while True:
            with self._lock_ahead:
                under_way = self._flying.get(key)
                if under_way is None:
                    mine = self._flying[key] = threading.Event()
                    break
            under_way.wait()
        try:
            yield
        finally:
            with self._lock_ahead:
                self._flying.pop(key, None)
            mine.set()

    def prepare(self, record: Record, hooks: _Hooks | None = None) -> None:
        """Ask, ahead of a record's turn and beside other records, the model calls of its extraction that read the
        record alone: its passages' embeddings, the extraction of its candidate facts, the kind of each, and their
        embeddings. Nothing is written: each answer lands in Factoid's call log, which the record's `extract` at its
        turn replays, so what it gives is what it gives when asked in turn, and every call that reads what earlier
        records stored, such as checking a fact against the facts stored before it, is asked at the turn, in order.
        Each call runs `hooks`: `hold` before it starts, which may stop it and the calls after it, which are then
        asked at the turn, and `settle` once it ends, with what it billed, which the record's `extract` does not
        count again. It does nothing for a record whose document Factoid holds unchanged, which is not extracted
        again, or a client that keeps no call log."""
        from factoid import runtime
        from factoid.steps import SKIPPED, run_step

        document = self._document(record)
        with self._in() as app:
            if not getattr(app.client, "replay", False) or not hasattr(app.client.meter, "own") or \
                    app.store.has_document(document.id, document.content_hash, type(document).__qualname__,
                                           document.metadata):
                return
        held, preparing = runtime._current.set(app), _PREPARING.set(hooks or _Hooks())  # this app's calls
        try:
            passages = run_step(document, "segment")
            chunks = run_step(document, "chunk", passages)
            step = "situate" if callable(type(document).situate) else "situate_chunk"
            if type(document).situate:
                for chunk in chunks:
                    found = run_step(document, step, chunk)
                    chunk.situation = found if found is not SKIPPED else None
            if chunks:  # as Factoid indexes a document's chunks, before it extracts
                app.client.embed([(f"{c.situation}\n\n" if c.situation else "") + c.text for c in chunks])
            # through Factoid's pool, as its ingest asks them: no more at once than its providers take
            batches = app.map(lambda chunk: run_step(document, "extract", chunk), chunks)
            candidates = [fact for batch in batches for fact in (batch or [])]
            classes = list(getattr(document, "fact_classes", None) or app.fact_classes)
            kept = [fact for fact in app.map(lambda fact: app._classify_fact(fact, classes), candidates)
                    if fact is not SKIPPED and not run_step(fact, "validate")]
            if kept:  # as Factoid embeds the candidates that pass, before it checks them against stored facts
                app.client.embed([fact.text for fact in kept])
        except Exception:  # noqa: BLE001 - whatever stopped it is asked, and said, at the record's turn
            return
        finally:
            _PREPARING.reset(preparing)
            runtime._current.reset(held)

    # -- reading facts back

    def facts(self, *, ids: list[str] | None = None, source: str | None = None, record: str | None = None,
              since: str | None = None, kinds: list[str] | None = None, limit: int | None = None,
              latest: bool | None = True, keys: Mapping[str, Iterable[str]] | None = None) -> list[Fact]:
        if ids is not None:
            found = self._load(list(dict.fromkeys(ids)))
        else:
            kept = statuses(latest)
            with self._in() as app:
                if keys is not None:  # what Factoid links to the entity each key names, in its text or as context
                    entities = {found for key, values in keys.items() for value in values
                                if (found := app.store.entity_by_key(key, str(value)))}
                    ids = list(dict.fromkeys(id for entity in sorted(entities)
                                             for id in app.store.fact_ids_about(entity, include_retired=True)))
                elif record is not None and (docs := self._documents(source, record)) is not None:  # one record's
                    # own facts, by its documents: by document alone, since with a status SQLite reads each that has it
                    ids = [id for doc in docs for id in app.store.fact_ids(document_id=doc)]
                else:  # every fact, as for a record the workspace's store knows no source of
                    ids = [id for status in kept or (None,) for id in app.store.fact_ids(status=status)]
                found = self._read_all(app, [f for f in app.load_facts(ids) if (kept is None or f.status in kept)
                                             and _stood(app, f)])
        found = [f for f in found if _meets(f, source, record, since, kinds)]
        found.sort(key=said_last, reverse=True)
        return found if limit is None else found[:limit]

    def counts(self) -> Counter[tuple[str, str, str, str]]:
        """Read in one query of Factoid's store, not a fact at a time. A kind is named as `_kind` names it: by the
        workspace's class stored under that name, else by the stored name."""
        from factoid.runtime import stored_name

        named = {stored_name(k): kind_name(k) for k in self.classes}
        with self._in() as app:
            rows = app.store.query(
                "select d.uri, f.class, f.status, count(*) as n from facts f join documents d on d.id = f.document_id "
                f"where f.status in ({', '.join('?' * len(LIVE))}) group by d.uri, f.class, f.status", LIVE)
        held: Counter[tuple[str, str, str, str]] = Counter()
        for row in rows:
            held[(*_origin_of(row["uri"]), named.get(row["class"]) or _snake(row["class"]), row["status"])] += row["n"]
        return held

    def _documents(self, source: str | None, record: str) -> list[str] | None:
        """The ids of a record's text and fields documents, by Factoid's rule from their uri: for its source, or with
        none given, for each source the workspace's store knows it from, the one that keeps it, as for a told record,
        and each a pass took its text or its fields in from, as `saved:` holds it. None when the store knows none: a
        pass keeps no `saved:` for a record until its text or its fields land, nor does a facts layer used outside a
        pass."""
        sources = [source] if source is not None else []
        if source is None:
            kept = self.store.record(record)
            taken = [key.removeprefix(SAVED).removesuffix(end)[:-len(record) - 1] for end in ("", FIELDS)
                     for key in self.store.states_ending(f"/{record}{end}")
                     if key.startswith(SAVED)]  # a longer id that ends alike names a source no document is of
            sources = list(dict.fromkeys([*([kept.source] if kept is not None else []), *taken]))
        return [_document_id(_uri(s, record) + end) for s in sources for end in ("", FIELDS)] or None

    def retract(self, fact_id: str) -> None:
        with self._in() as app:
            fact = app.load_fact(fact_id)
            if fact is None:
                raise FactNotFound(f"there is no fact {fact_id}: query facts for their ids")
            fact.retract("retracted through cerebro")
            left = app.store.query(f"select id from facts where document_id = ? and status in ({', '.join('?' * len(LIVE))})"
                                   " limit 1", (fact.document_id, *LIVE))
            if not left:  # a record with no fact left, as one taken out at its source, counts no drops
                self._keep_dropped(fact.document_id, None, [])

    def withdraw(self, source: str, record: str) -> list[str]:
        with self._in() as app:
            return [id for document in (_document_id(_uri(source, record) + end) for end in ("", FIELDS))
                    if app.store.document_row(document) is not None
                    for id in app.withdraw_document(document, _TAKEN_BACK)]

    def search(self, text: str, top_k: int = 10, *, source: str | None = None) -> list[Hit]:
        return self.search_spent(text, top_k, source=source)[0]

    def search_spent(self, text: str, top_k: int = 10, *, source: str | None = None) -> tuple[list[Hit], Extracted]:
        """Factoid embeds the words of each search, and its meter counts the tokens, so what a search spent is what
        the meter gained while it ran. A search Factoid has made before is replayed from its call log, and spends
        none."""
        if not text.strip():
            return [], Extracted([])
        with self._in() as app:
            # With a source, search wider, since hits from other sources are dropped after Factoid ranks them.
            pool = top_k if source is None else max(top_k, app.settings.search_candidates)
            hits, spent = _spending(app, lambda: app.search_facts(text, top_k=pool, contradictions=False),
                                    lambda error: f"a facts search failed: {error}")
            read = self._read_all(app, [hit.fact for hit in hits])
        out = [Hit(fact.id, hit.score, {"source": fact.source, "record": fact.record, "validity": hit.validity,
                                        "fact": fact})
               for hit, fact in zip(hits, read, strict=True) if source is None or fact.source == source]
        return out[:top_k], spent

    def _load(self, ids: list[str]) -> list[Fact]:
        """The facts with these ids, whatever their status, in that order. An id Factoid does not hold is left out."""
        with self._in() as app:
            return self._read_all(app, app.load_facts(ids))

    def _read_all(self, app: Any, facts: list[Any]) -> list[Fact]:
        """Each of these Factoid facts as `_read` gives it, the kinds and the documents of the lot read in one call
        each, and the facts that retire or dispute any of them read together, as Factoid relates them."""
        asked = [f.id for f in facts if f.status in RETIRED or f.status == "contradicted"]
        touching: dict[str, list[Any]] = {}
        for row in app.store.relations_of(asked) if asked else []:
            for id in dict.fromkeys((row["fact_id"], row["other_id"])):
                touching.setdefault(id, []).append(row)
        related: dict[str, list[str]] = {}  # what retired each, or the other side of each contradiction
        for f in facts:
            rows = touching.get(f.id, [])
            if f.status in RETIRED:
                related[f.id] = [r["fact_id"] for r in rows if r["other_id"] == f.id and r["relation"] == RETIRED[f.status]]
            elif f.status == "contradicted":
                related[f.id] = [r["other_id"] if r["fact_id"] == f.id else r["fact_id"] for r in rows
                                 if r["relation"] == "contradicts"]
        wanted = list(dict.fromkeys(id for ids in related.values() for id in ids))
        others = {f.id: f for f in app.load_facts(wanted)} if wanted else {}
        classes = _classes(app, [*facts, *others.values()])
        unseen = list({id for f in [*facts, *others.values()] for id in (f.document_id, *(q.document_id for q in f.quotes))}
                      - set(self._origins))
        for row in app.store.document_rows(unseen) if unseen else []:
            self._origins[row["id"]] = _origin_of(row["uri"])
        return [self._read(app, fact, classes, [others[id] for id in dict.fromkeys(related.get(fact.id, [])) if id in others])
                for fact in facts]

    def _read(self, app: Any, fact: Any, classes: Mapping[str, str], related: list[Any]) -> Fact:
        """A Factoid fact as Cerebro's, and a replaced one with when it was replaced, as Factoid's `fact.replaced`
        event tells it: the replacing save's own time, or when its documents were withdrawn. A retired one comes with
        `related`, the facts that retired it, each with its own status, leaving out one a person retracted, since
        Factoid undid what it did, and a contradicted one with those of `related` that stand."""
        read = _fact(fact, self._origin, _kind(fact, classes))
        if fact.status in RETIRED:
            return replace(read, retired_by=[_fact(f, self._origin, _kind(f, classes)) for f in related
                                             if f.status != "retracted"])
        if fact.status == "contradicted":
            return replace(read, disputed_by=[_fact(f, self._origin, _kind(f, classes)) for f in related
                                              if f.status in LIVE])
        if fact.status != REPLACED:
            return read
        last = _replaced(app, fact)
        return replace(read, replaced_at=_utc(last.get("replaced_at") or ""), taken_back=last.get("reason") == _TAKEN_BACK)

    def _origin(self, document_id: str) -> tuple[str, str]:
        """The source and record of a Factoid document, from the uri Cerebro gave it, its text's or its fields'. A
        document's id is fixed by its uri, so what is read once holds."""
        if document_id not in self._origins:
            self._origins[document_id] = _origin_of(self.app.store.document_row(document_id)["uri"])
        return self._origins[document_id]

    # -- what Factoid's checks dropped, in the workspace's store

    def dropped(self) -> dict[str, dict[str, Any]]:
        """What Factoid's checks dropped from each record at its last extraction, as the store keeps it."""
        return dict(sorted((row["record"], {"candidates": row["candidates"], "why": row["why"]})
                           for row in self.store.drops().values()))

    def _keep_dropped(self, document_id: str, record: Record | None, rejected: list[Any]) -> None:
        """Count the candidates Factoid dropped from a document, by the checks they failed, in the store: a check by
        its own name, as `grounded`, and a code check's line as Factoid writes it. A document that lost none keeps
        no row."""
        why: dict[str, int] = {}
        for candidate in rejected:
            for reason in candidate.reasons or ["unknown"]:
                name = reason if reason.startswith("validate:") else reason.rsplit(".", 1)[-1]
                why[name] = why.get(name, 0) + 1
        self.store.keep_drops(document_id, {"record": f"{record.source}/{record.id}", "candidates": len(rejected),
                                              "why": dict(sorted(why.items()))} if rejected and record is not None
                                else None)


def _classes(app: Any, facts: list[Any]) -> dict[str, str]:
    """The class name Factoid kept for each of these facts that came back as Factoid's own class, as a field's fact or
    one of a kind the workspace no longer defines does, read in one call."""
    own = [fact.id for fact in facts if type(fact).__module__.split(".")[0] == "factoid"]
    return {row["id"]: row["class"] for row in app.store.fact_rows(own)} if own else {}


def _kind(fact: Any, classes: Mapping[str, str]) -> str:
    """A fact's kind: the class name Factoid kept for it, in `classes`, so it keeps the kind it was given, else its
    class's."""
    return _snake(classes[fact.id]) if fact.id in classes else kind_name(type(fact))


def _keep_own(app: Any, record: Record) -> None:
    """Keep the record's own entity under its own id, as `_own` gives it, before Factoid reads a document of it, so
    its facts find it by that key, not by its name."""
    from factoid import Entity

    if (own := _own(record)) is not None:
        app.upsert_entity(Entity, own.text, keys=own.keys)


def _origin_of(uri: str) -> tuple[str, str]:
    """The source and record of the uri Cerebro gave a document, its text's or its fields'."""
    source, _, record = uri.removeprefix(SCHEME).removesuffix(FIELDS).partition("/")
    return unquote(source), unquote(record)


def _document_id(uri: str) -> str:
    """The id Factoid gives the document at `uri`."""
    from factoid import Document

    return Document("", uri=uri).id


def _replaced(app: Any, fact: Any) -> dict[str, Any]:
    """What Factoid's last `fact.replaced` event of a fact says, or nothing when it has none."""
    told = [json.loads(e["data"]) for e in app.store.events_for(fact.id) if e["type"] == "fact.replaced"]
    return told[-1] if told else {}


def _stood(app: Any, fact: Any) -> bool:
    """Whether a fact ever stood: Factoid keeps an ingest's facts `pending` until it ends, and replaces them when it
    does not finish."""
    return fact.status != "pending" and not (
        fact.status == REPLACED and str(_replaced(app, fact).get("reason") or "").endswith(_UNFINISHED))


def _fact(fact: Any, origin: Callable[[str], tuple[str, str]], kind: str) -> Fact:
    """A Factoid fact as Cerebro's `Fact`, of the kind given, with Factoid's status. `origin` gives the source and
    record of a document: the fact's own, and each quote's. Its time is its record's, or when the record gives none,
    when it was extracted. What the fact carries as context is left out of its mentions, which say what it names. A
    quote has no side, since Factoid does not give one."""
    mentions = [Mention(m.text, m.role or "about") for m in fact.mentions if m.role != "context"]
    subject = next((m.text for m in mentions if m.role == "subject"), mentions[0].text if mentions else "")
    source, record = origin(fact.document_id)
    return Fact(id=fact.id, text=fact.text, subject=subject, kind=kind,
                at=_utc(fact.source_datetime or fact.extracted_at), source=source, record=record,
                quotes=[Quote(q.text, q.speaker or "", _utc(q.said_at), passage=q.passage_n,
                              record=origin(q.document_id)[1]) for q in fact.quotes],
                mentions=mentions, status=fact.status,
                field=str(((getattr(fact, "scores", None) or {}).get("cell") or {}).get("key") or "")
                if kind == FIELD_KIND else "")


def _utc(value: datetime | str | None) -> str:
    """A time as `2026-11-01T09:00:00Z`. A time with no zone is taken as UTC. Empty if there is none, or it is not a
    time."""
    if not value:
        return ""
    try:
        when = value if isinstance(value, datetime) else datetime.fromisoformat(value.strip())
    except ValueError:
        return ""
    when = when if when.tzinfo else when.replace(tzinfo=UTC)
    return when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
