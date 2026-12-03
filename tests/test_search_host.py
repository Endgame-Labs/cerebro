"""Search on a service that speaks turbopuffer's API, as `search.base_url` names it: where a workspace indexes, with
what key, what init writes, and what a person reads when the service fails. The ranking itself is the service's:
`checks/live_search_host.py` measures it on a running blowfish."""

from __future__ import annotations

import json
import os
import re
import secrets
from pathlib import Path
from typing import Any

import httpx
import pytest
from click.testing import CliRunner

from cerebro import Caller, Cerebro
from cerebro.article import Compilation, Identity
from cerebro.cli import main
from cerebro.facts import facts_index
from cerebro.fakes import FakeExtraction, FakeSecrets, MemoryStore
from cerebro.search import rank
from cerebro.search_host import BLOWFISH, TURBOPUFFER, SearchHostError, TurbopufferIndex

pytestmark = pytest.mark.search_host
YOU = Caller("you", "person")
SERVICE = "https://search.example"
KEY = "tpuf-0123456789abcdef"


class StandIn:
    """turbopuffer's write and query routes in memory: a BM25 query ranks a row by how many of its words it holds."""

    def __init__(self, status: int = 200):
        self.namespaces: dict[str, dict[str, dict[str, Any]]] = {}
        self.keys: list[str | None] = []
        self.status = status

    def _keeps(self, row: dict[str, Any], clause: list[Any]) -> bool:
        if clause[0] == "And":
            return all(self._keeps(row, c) for c in clause[1])
        key, op, want = clause
        return row.get(key) == want if op == "Eq" else str(row.get(key)) > str(want)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.keys.append(request.headers.get("authorization"))
        if self.status != 200:
            return httpx.Response(self.status, text="no")
        if request.method == "GET":
            return httpx.Response(200, json={"namespaces": [{"id": n} for n in sorted(self.namespaces)]})
        if request.method == "DELETE":
            gone = self.namespaces.pop(request.url.path.rpartition("/")[2], None)
            return httpx.Response(200 if gone is not None else 404, json={})
        name, query = re.fullmatch(r"/v2/namespaces/([^/]+)(/query)?", request.url.path).groups()  # type: ignore[union-attr]
        body = json.loads(request.content)
        if not query:
            if "distance_metric" in body and not any("vector" in row for row in body.get("upsert_rows", [])):
                return httpx.Response(400, json={"error": "the distance_metric field cannot be provided"})
            rows = self.namespaces.setdefault(name, {})
            rows.update({row["id"]: row for row in body.get("upsert_rows", [])})
            for id in body.get("deletes", []):
                rows.pop(id, None)
            return httpx.Response(200, json={"status": "OK"})
        if name not in self.namespaces:
            return httpx.Response(404, json={"error": "no namespace"})
        rows = [r for r in self.namespaces[name].values() if "filters" not in body or self._keeps(r, body["filters"])]
        if body["rank_by"][1] == "BM25":
            words = set(body["rank_by"][2].lower().split())
            scored = [{**r, "$dist": float(len(words & set(r["text"].lower().split())))} for r in rows]
            rows = sorted((r for r in scored if r["$dist"]), key=lambda r: -r["$dist"])
        else:
            rows = sorted(rows, key=lambda r: r["id"])
        return httpx.Response(200, json={"rows": rows[:body["top_k"]]})


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch) -> StandIn:
    standin = StandIn()
    real = httpx.Client
    monkeypatch.setattr("cerebro.search_host.httpx.Client", lambda **kw: real(transport=httpx.MockTransport(standin),
                                                                              **kw))
    return standin


def workspace(root: Path, secrets: FakeSecrets | None = None, embed: Any = None) -> Cerebro:
    root.mkdir()
    (root / "settings.yaml").write_text(f"id: alder-wiki\nsearch:\n  base_url: {SERVICE}/\n")
    store = MemoryStore()
    for id, title, text in (("projects/atlas", "Atlas", "The security review holds the launch."),
                            ("projects/vega", "Vega", "Vega ships in spring.")):
        store.create(Identity(id, "projects", title))
        store.write_compilation(Compilation(id, "Where it stands", text, by="projects/article"))
    return Cerebro(root, store=store, extraction=FakeExtraction(embed=embed), secrets=secrets)


def test_a_workspace_indexes_its_articles_on_the_service_settings_name_under_its_id_and_with_its_key(
        tmp_path: Path, service: StandIn) -> None:
    secrets = FakeSecrets()
    secrets.set("turbopuffer", KEY)
    found = workspace(tmp_path / "w", secrets).call(YOU, "search", {"matching": "security review", "from": "projects"})
    assert [item["id"] for item in found["items"]] == ["projects/atlas", "projects/vega"]  # not found, after
    assert sorted(service.namespaces) == ["alder-wiki-articles", "alder-wiki-cursors"]
    assert set(service.keys) == {f"Bearer {KEY}"}


def test_init_writes_blowfish_on_this_machine_and_another_service_or_the_store_when_asked(tmp_path: Path) -> None:
    def settings(*search: str) -> dict[str, Any]:
        import yaml

        folder = tmp_path / str(len(list(tmp_path.iterdir())))
        made = CliRunner().invoke(main, ["init", str(folder), "--no-cap", "--timezone", "UTC", *search])
        assert made.exit_code == 0, made.output
        return yaml.safe_load((folder / "settings.yaml").read_text()).get("search") or {}

    assert settings() == {"base_url": BLOWFISH}
    assert settings("--search", "turbopuffer") == {"base_url": TURBOPUFFER}
    assert settings("--search", "sqlite") == {}


@pytest.mark.parametrize(("status", "said"), [
    (0, "did not answer (ConnectError): set search.base_url in settings.yaml to a search service that runs"),
    (401, ("refused the key (HTTP 401): run cerebro secrets set turbopuffer, with a key from "
          "https://turbopuffer.com/dashboard, or export TURBOPUFFER_API_KEY"))])
def test_a_service_that_does_not_answer_or_refuses_the_key_says_what_to_do(
        tmp_path: Path, service: StandIn, monkeypatch: pytest.MonkeyPatch, status: int, said: str) -> None:
    service.status = status
    if not status:
        monkeypatch.setattr(StandIn, "__call__", lambda self, request: (_ for _ in ()).throw(httpx.ConnectError("no")))
    with pytest.raises(SearchHostError) as refused:
        workspace(tmp_path / "w").call(YOU, "search", {"matching": "launch", "from": "projects"})
    assert str(refused.value) == f"search at {SERVICE} {said}"


def test_reindex_indexes_every_article_again_with_its_vector_and_status_says_whether_the_service_answers(
        tmp_path: Path, service: StandIn, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "w"
    made = workspace(root)
    made.call(YOU, "search", {"matching": "launch", "from": "projects", "rank": "bm25"})
    assert all("vector" not in row or row["vector"] == [] for row in service.namespaces["alder-wiki-articles"].values())
    made.lookup.extraction.handler.embed = lambda texts: [[float(len(t)), 1.0] for t in texts]
    assert made.reindex() == (2, {})
    assert all(row["vector"] for row in service.namespaces["alder-wiki-articles"].values())

    monkeypatch.setattr("cerebro.cli.open_workspace", lambda r: made)
    said = CliRunner().invoke(main, ["status", "--workspace", str(root)]).output
    assert f"search    {SERVICE}: answering" in said
    service.status = 401
    said = CliRunner().invoke(main, ["status", "--workspace", str(root)]).output
    assert f"search    search at {SERVICE} refused the key (HTTP 401)" in said
    refused = CliRunner().invoke(main, ["search", "reindex", "--workspace", str(root)])
    assert refused.exit_code == 1 and "refused the key (HTTP 401)" in refused.output


@pytest.mark.blowfish
@pytest.mark.skipif(not os.environ.get("BLOWFISH_URL"), reason="needs a running blowfish: CI's blowfish job starts one")
def test_on_a_running_blowfish_the_index_ranks_by_words_and_meaning_lists_keeps_its_cursor_and_forgets() -> None:
    index = TurbopufferIndex(os.environ["BLOWFISH_URL"], f"cerebro-test-{secrets.token_hex(4)}", lambda: "")
    index.upsert("articles", [
        {"id": "things/a#0", "text": "The review moved the launch.", "collection": "things", "vector": [1.0, 0.0]},
        {"id": "things/b#0", "text": "A plan for spring.", "collection": "things", "vector": [0.0, 1.0]},
        {"id": "parts/c#0", "text": "Reviewing the launch again.", "collection": "parts", "vector": [0.6, 0.8]}])
    try:
        assert {h.id for h in rank(index, "articles", "reviews", 5)} == {"things/a#0", "parts/c#0"}  # by stem
        assert [h.id for h in rank(index, "articles", "reviews", 5, {"collection": "things"})] == ["things/a#0"]
        assert rank(index, "articles", "x", 5, how="semantic", vector=[0.0, 1.0])[0].id == "things/b#0"
        assert rank(index, "articles", "launch", 5, how="hybrid", vector=[0.0, 1.0])[0].attributes == {
            "collection": "parts"}  # found by both
        assert index.ids("articles", {}) == ["parts/c#0", "things/a#0", "things/b#0"]
        index.mark("articles", 7)
        index.mark("articles", 3)
        assert index.synced("articles") == 7
    finally:
        index.forget("articles")
    assert index.ids("articles", {}) == [] and index.synced("articles") == 0


def test_the_facts_layer_writes_an_entity_with_no_vector_beside_facts_with_one(service: StandIn) -> None:
    index = facts_index(SERVICE, "alder-wiki", lambda: KEY)
    index.upsert("entities", [{"id": "e1", "text": "Sam Reyes", "class": "Person"}])
    index.upsert("facts", [{"id": "f1", "text": "Sam owns the review.", "vector": [1.0, 0.0]}])
    assert sorted(service.namespaces) == ["alder-wiki-entities", "alder-wiki-facts"]
