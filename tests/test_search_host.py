"""Search on a service that speaks turbopuffer's API, as `search.base_url` names it: where a workspace indexes, with
what key, what init writes, and what a person reads when the service fails. The ranking itself is the service's:
`checks/live_search_host.py` measures it on a running blowfish."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from click.testing import CliRunner

from cerebro import Caller, Cerebro
from cerebro.article import Compilation, Identity
from cerebro.cli import main
from cerebro.fakes import FakeExtraction, FakeSecrets, MemoryStore
from cerebro.search_host import BLOWFISH, TURBOPUFFER, SearchHostError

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
        name, query = re.fullmatch(r"/v2/namespaces/([^/]+)(/query)?", request.url.path).groups()  # type: ignore[union-attr]
        body = json.loads(request.content)
        if not query:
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


def workspace(root: Path, secrets: FakeSecrets | None = None) -> Cerebro:
    root.mkdir()
    (root / "settings.yaml").write_text(f"id: alder-wiki\nsearch:\n  base_url: {SERVICE}/\n")
    store = MemoryStore()
    for id, title, text in (("projects/atlas", "Atlas", "The security review holds the launch."),
                            ("projects/vega", "Vega", "Vega ships in spring.")):
        store.create(Identity(id, "projects", title))
        store.write_compilation(Compilation(id, "Where it stands", text, by="projects/article"))
    return Cerebro(root, store=store, extraction=FakeExtraction(), secrets=secrets)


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
