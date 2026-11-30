"""Which article: the working set and merges.

A fact reaches an article by the keys it carries, as Factoid links them, and the tells to it, as `lookup.reads` reads
them: Cerebro keeps no link of its own from a fact to an article. An
article merged into another is followed to its survivor, as the latest `redirect` row of the `merges` log says.
"""

from __future__ import annotations

from .article import Identity
from .store import Store, own_key

__all__ = ["OWN_WEIGHED", "follow", "in_working_set", "redirects", "working"]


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


OWN_WEIGHED = own_key("own-side")  # with `:<source>`, who was on the workspace's own side when its names were read

