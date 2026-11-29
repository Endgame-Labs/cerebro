"""Which article: the working set, merges, and the records admits made articles of.

A fact reaches an article by the keys it carries, as Factoid links them, the record an admit made the article of, and
the tells to it, as `lookup.reads` reads them: Cerebro keeps no link of its own from a fact to an article but a tell's
to its target. An article merged into another is followed to its survivor, as the latest `redirect` row of the
`merges` log says.
"""

from __future__ import annotations

from .article import Identity
from .connector import Record
from .store import Store, own_key

__all__ = ["ADMITTED_FROM", "OWN_WEIGHED", "admitted_from", "follow", "in_working_set", "link_to", "linked_keys",
           "naming_keys", "redirects", "working"]


def in_working_set(who: Identity) -> bool:
    """The one definition of the working set: an article neither archived nor merged away. `working`, `curate`'s
    working set and the connectors' bounds, and what a query of a collection serves all read it."""
    return who.status == "active"


def working(store: Store, id: str) -> bool:
    """Whether an article is in the working set: it exists, and `in_working_set` holds it."""
    article = store.article(id)
    return article is not None and in_working_set(article.identity)


def redirects(store: Store) -> dict[str, str]:
    """Each merged article's survivor, by id, from the latest `redirect` row of the `merges` log for it. A split
    writes one with no `to`, which gives the article back its own id."""
    found: dict[str, str] = {}
    for row in store.latest("merges", key="redirect"):
        if row.data.get("to"):
            found[row.data["redirect"]] = row.data["to"]
    return found


def follow(id: str, moved: dict[str, str]) -> str:
    """The id an article's merges lead to, from `redirects`, or the id itself."""
    seen = {id}
    while id in moved and moved[id] not in seen:
        id = moved[id]
        seen.add(id)
    return id


def linked_keys(record: Record) -> dict[str, list[str]]:
    """The keys a record is kept under in `keys:<source>`: its own, and each id it links to under each key it
    carries."""
    return {key: [*values, *(id for id in record.links if id and id not in values)]
            for key, values in record.keys.items()}


def naming_keys(record: Record) -> dict[str, list[str]]:
    """The keys that name a record: all but those it only carries, as `Record.carried` says, which point at
    something else, such as a part's parties."""
    carried = set(record.carried or ())
    return {key: values for key, values in record.keys.items() if key not in carried}


ADMITTED_FROM = own_key("admitted-from")  # the article an admit made of each record, by `<source>:<id>`
OWN_WEIGHED = own_key("own-side")  # with `:<source>`, who was on the workspace's own side when its names were read


def admitted_from(store: Store, record: Record) -> list[str]:
    """The article an admit made of this record, as `curate` keeps it when the admit lands: that article reads the
    record's facts whatever keys either holds."""
    found = (store.state(ADMITTED_FROM) or {}).get(f"{record.source}:{record.id}")
    return [found] if isinstance(found, str) and found else []


def link_to(store: Store, fact_id: str, ids: list[str], at: str = "", *, how: str) -> list[str]:
    """Link a tell's fact to its target, tied as `how`, each merged one followed to its survivor, and give the ids it
    linked to. A link that followed a merge is a `followed` row of the `merges` log, with its tie, so a split gives the fact
    back to the article it named."""
    moved = redirects(store) if ids else {}
    found = []
    for id in dict.fromkeys(ids):
        into = follow(id, moved)
        if into != id:
            store.append("merges", {"at": at, "followed": id, "to": into, "fact": fact_id, "how": how})
        if into not in found:
            found.append(into)
    if found:
        store.link(fact_id, found, at, how)
    return found
