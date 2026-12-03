"""The facts layer's models on a provider Factoid has no client for: a local bridge that speaks Factoid's API.

Factoid calls three endpoints on a provider: `/chat/completions` to extract, `/embeddings` to search, and
`/systemone` to decide. Factoid itself is not changed. Where the extraction model runs on Anthropic or on a
subscription's program, or the decision model has no decision API, Factoid's models point at this bridge, which
answers on 127.0.0.1 with a token made for the process. Factoid's own call log, cache, meter and budget hooks see each
call as they see any other.

- `/chat/completions` asks the workspace's extraction model, through `write`.
- `/systemone` asks the workspace's decision model, a `models.Decider`, Factoid's questions in one request.
- `/embeddings` embeds on this machine, by hashing the words and word pieces of each text. It costs nothing and needs no
  model. It finds the same words, not the same meaning in other words: a reworded fact is matched less often, so it
  loses its id when its record is read again, and a fact said twice in other words is kept twice more often.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import math
import re
import secrets
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlsplit

from .errors import CerebroError
from .models import DEADLINE, TRIES, Choice, Decider, Question, Score, TokenCount, Tried, YesNo

__all__ = ["DIMENSIONS", "EMBEDDING", "Bridge", "embed"]

EMBEDDING = "local/hashed"  # the embedding model the bridge serves, as Factoid names it
DIMENSIONS = 512
_WORD = re.compile(r"\w+", re.UNICODE)
# Status the bridge answers a failure with: Factoid tries again on 5xx and 429, and fails the call on any other,
# such as a refusal, which its line says.
REFUSED, FAILED = 402, 502
SECONDS = 150  # a call the bridge makes ends inside the facts layer's own wait of 180 seconds

Write = Callable[[str, str, int], tuple[str, TokenCount]]


def embed(text: str) -> list[float]:
    """A text as a unit vector of `DIMENSIONS`: each word, each pair of words in a row, and each 4-letter piece of a
    word adds a signed count where its hash falls, so texts that share words point the same way."""
    words = [w.lower() for w in _WORD.findall(text)]
    features = [*words, *(f"{a} {b}" for a, b in itertools.pairwise(words)),
                *(f"#{w[i:i + 4]}" for w in words if len(w) > 4 for i in range(len(w) - 3))]
    vector = [0.0] * DIMENSIONS
    for feature in features:
        digest = hashlib.blake2b(feature.encode(), digest_size=8).digest()
        place = int.from_bytes(digest[:4], "little") % DIMENSIONS
        vector[place] += 1.0 if digest[4] & 1 else -1.0
    norm = math.sqrt(math.fsum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]


def _question(wire: dict[str, Any]) -> Question:
    """One of Factoid's questions, as `/systemone` takes it, as this side's own."""
    kind, said, criteria = wire.get("type"), str(wire.get("instructions") or ""), wire.get("criteria")
    if kind == "noul":
        when = criteria if isinstance(criteria, dict) else {}
        plain = (when.get("true"), when.get("false")) in ((None, None), ("Yes.", "No."))
        return YesNo(said if plain else f"{said}\nAnswer yes when: {when.get('true')}\nAnswer no when: {when.get('false')}")
    if kind == "choice" and isinstance(criteria, dict):
        return Choice.of(said, {str(k): str(v) for k, v in criteria.items()})
    if kind == "score" and isinstance(criteria, list):
        return Score.of(said, [str(level) for level in criteria])
    raise CerebroError(f"the facts layer asked a question of type {kind!r}, which the bridge does not take")


class Refused(CerebroError):
    """A call the bridge refused, such as one to a program that is not signed in: its line says why."""


class NotServed(LookupError):
    """A path the bridge does not answer."""


class Bridge:
    """The bridge for one workspace: `write` asks its extraction model, and `decider` its decision model. `tried` gives
    what each try of a job's call is told to, `models.Tried`, which counts what the facts layer never sees: a try that
    failed, and each request of a judge. The facts layer checks the cap before each call it sends. It serves on a free
    port of 127.0.0.1 from its first use until `close`. `token` is the bearer token each request must carry. A call it
    refused is answered `REFUSED` with the line that says why, which the facts layer raises as `Refused`."""

    def __init__(self, write: Write | None, decider: Decider | None, tried: Callable[[str], Tried]):
        self.write, self.decider, self.tried = write, decider, tried
        self.token = secrets.token_urlsafe(24)
        self._server: ThreadingHTTPServer | None = None
        self._lock = threading.Lock()

    @property
    def base_url(self) -> str:
        """Where the bridge answers, started on first use."""
        with self._lock:
            if self._server is None:
                self._server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(self))
                self._server.daemon_threads = True
                threading.Thread(target=self._server.serve_forever, name="cerebro-bridge", daemon=True).start()
            return f"http://127.0.0.1:{self._server.server_address[1]}"

    @property
    def route(self) -> _Route:
        """Where Factoid's bridged models send each call, and the token it carries, as a gateway's `Route` says."""
        return _Route(self)

    def close(self) -> None:
        with self._lock:
            if self._server is not None:
                self._server.shutdown()
                self._server.server_close()
                self._server = None

    def answer(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        """The reply to one request of Factoid's, by the endpoint its path ends in: its tries are told to its job's
        `tried`, and it ends by `SECONDS` from now."""
        tried = self.tried("decision" if path.endswith("/systemone") else "extraction")
        tokens = TRIES.set(tried), DEADLINE.set(time.monotonic() + SECONDS)
        try:
            return self._answer(path, body)
        finally:
            TRIES.reset(tokens[0])
            DEADLINE.reset(tokens[1])

    def _answer(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        if path.endswith("/embeddings"):
            texts = body.get("input")
            texts = [texts] if isinstance(texts, str) else [str(t) for t in texts or []]
            return {"data": [{"index": i, "embedding": embed(t)} for i, t in enumerate(texts)],
                    "usage": {"prompt_tokens": 0, "total_tokens": 0}}
        if path.endswith("/chat/completions") and self.write is not None:
            system = "\n\n".join(str(m.get("content") or "") for m in body.get("messages", []) if m.get("role") == "system")
            prompt = "\n\n".join(str(m.get("content") or "") for m in body.get("messages", []) if m.get("role") != "system")
            if (body.get("response_format") or {}).get("type") == "json_object":
                system += "\n\nReply with one JSON object and nothing else."
            most = int(body.get("max_completion_tokens") or body.get("max_tokens") or 4000)
            text, usage = self.write(system, prompt, most)
            return {"choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                                 "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": usage.input_tokens, "completion_tokens": usage.output_tokens,
                              "prompt_tokens_details": {"cached_tokens": usage.cache_read_tokens}}}
        if path.endswith("/systemone") and self.decider is not None:
            asked = {key: _question(wire) for key, wire in (body.get("questions") or {}).items()}
            decision = self.decider.decide(body.get("state"), asked)
            answers = {}
            for key, question in asked.items():
                got = decision.answers[key]
                kind = question.wire()["type"]
                answers[key] = {"type": kind, "noul": got.yes} if isinstance(question, YesNo) else {
                    "type": kind, "choice": got.choice, "score": got.score, "confidence": got.confidence,
                    "probabilities": got.probabilities}
            return {"model": decision.model, "answers": answers,
                    "usage": {"input_tokens": decision.usage.input_tokens,
                              "output_tokens": decision.usage.output_tokens}}
        raise NotServed(path)


class _Route:
    def __init__(self, bridge: Bridge):
        self.bridge = bridge

    def url(self, own: str) -> str:
        """`own`, a URL of Factoid's provider, on the bridge, its path kept."""
        return self.bridge.base_url + urlsplit(own).path

    def over(self, own: dict[str, str], call: str) -> dict[str, str]:
        return {**{k: v for k, v in own.items() if k.lower() != "authorization"},
                "Authorization": f"Bearer {self.bridge.token}"}


def _handler(bridge: Bridge) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:  # what it serves is the facts layer's to log
            return

        def _send(self, status: int, data: dict[str, Any]) -> None:
            raw = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self) -> None:
            given = self.headers.get("Authorization", "").encode()  # as bytes: a str of non-ASCII cannot be compared
            if not secrets.compare_digest(given, f"Bearer {bridge.token}".encode()):
                self._send(401, {"error": {"message": "no live token"}})
                return
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
                self._send(200, bridge.answer(self.path, body))
            except NotServed:
                self._send(404, {"error": {"message": f"the bridge does not answer {self.path}"}})
            except Exception as error:  # noqa: BLE001 - the facts layer reads the status and the line, and says them
                from .budget import BudgetSpent, CallRefused
                from .subscription import NotSignedIn, PlanLimited, ProgramMissing

                if isinstance(error, (Refused, CallRefused, BudgetSpent, PlanLimited, NotSignedIn, ProgramMissing)):
                    self._send(REFUSED, {"error": {"message": str(error)}})
                else:
                    self._send(FAILED, {"error": {"message": f"{type(error).__name__}: {error}"}})

    return Handler
