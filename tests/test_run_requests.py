"""A run's requests to a provider, over real loopback HTTP to a stand-in for Fireworks' chat API: each reply is
streamed, so it takes as long as it keeps coming, and a try that stalls, is cut short, times out, meets a rate limit
or a server error is tried again up to its model's retries, checked against the cap first, and counted as spent. A
stand-in for Claude's Messages API shows what a run on Claude asks for."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner
from suites.agent_run import AGENT, EVIDENCE
from test_tokens import LOOPBACK, no_network  # noqa: F401  autouse: sockets reach 127.0.0.1 alone

from cerebro import Cerebro, Record, cli
from cerebro.agent import Budget
from cerebro.budget import METER, Meter, MeterTurn
from cerebro.fakes import FakeConnector, FakeExtraction
from cerebro.gateway import Gateway, Route
from cerebro.held import pass_first_run
from cerebro.models import cost, read_model
from cerebro.run import PydanticRun

TEXT = "## Summary\n\nIt moved [^f_1].\n\n## Next\n\nWatch March."
ARGS = json.dumps({"text": TEXT})
CALL = {"id": "call_1", "type": "function", "function": {"name": "write_article", "arguments": ARGS}}
USAGE = {"prompt_tokens": 120, "completion_tokens": 30, "total_tokens": 150}


class Provider(ThreadingHTTPServer):
    """Answers each request with the next of `script`, and the last once it runs out: a status, `steady` (the hand-in
    in pieces, `GAP` seconds apart, or whole after all of them when the request asks for no stream), `stall`, `late`
    (steady after a wait of five gaps for its first piece), `hang` (no piece) or `drip` (an empty piece each gap, then
    steady), each until `release` is set or `HOLD` passes, `cut` (every piece, then closed with no finish), `spent`
    (a piece, then the refusal of a spent credit), or `opened` (what it read, then that refusal, before any piece)."""

    GAP, PIECES = 0.15, 6

    HOLD = 8.0  # seconds `hang` and `drip` go on at most, unless `release` is set first

    def __init__(self, script: list[Any], answer: type[BaseHTTPRequestHandler]):
        super().__init__((LOOPBACK, 0), answer)
        self.script, self.asked, self.bodies, self.release = script, 0, [], threading.Event()


class _Answer(BaseHTTPRequestHandler):
    server: Provider

    def log_message(self, *args: Any) -> None:
        pass

    def do_POST(self) -> None:
        streamed = json.loads(self.rfile.read(int(self.headers["Content-Length"]))).get("stream")
        step = self.server.script[min(self.server.asked, len(self.server.script) - 1)]
        self.server.asked += 1
        if isinstance(step, int):
            self._send(step, {"error": {"message": "scripted", "code": step}}, {"Retry-After": "0"})
        elif not streamed:
            time.sleep(self.server.GAP * self.server.PIECES)
            self._send(200, {"id": "c", "object": "chat.completion", "created": 0, "model": "m", "usage": USAGE,
                             "choices": [{"index": 0, "finish_reason": "tool_calls",
                                          "message": {"role": "assistant", "content": None, "tool_calls": [CALL]}}]})
        else:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            time.sleep(5 * self.server.GAP if step == "late" else 0)
            if step == "hang":
                self.server.release.wait(self.server.HOLD)
                return
            if step == "opened":  # what it read counted as the stream opens, then the refusal, before any event
                self._line({"id": "c", "object": "chat.completion.chunk", "created": 0, "model": "m", "choices": [],
                            "usage": {**USAGE, "completion_tokens": 0}})
                return self._line({"error": {"message": "scripted", "type": "insufficient_quota",
                                             "code": "insufficient_quota"}})
            size = -(-len(ARGS) // self.server.PIECES)
            pieces = [ARGS[i:i + size] for i in range(0, len(ARGS), size)]
            self._event({"role": "assistant", "tool_calls": [{**CALL, "function": {"name": "write_article",
                                                                                  "arguments": ""}, "index": 0}]})
            held = time.monotonic() + self.server.HOLD
            while step == "drip" and time.monotonic() < held and not self.server.release.wait(self.server.GAP):
                self._event({"tool_calls": [{"index": 0, "function": {"arguments": ""}}]})
            for n, piece in enumerate(pieces):
                if step == "stall" and n:
                    time.sleep(10 * self.server.GAP)
                    return
                if step == "spent" and n:
                    return self._line({"error": {"message": "scripted", "type": "insufficient_quota",
                                                 "code": "insufficient_quota"}})
                time.sleep(self.server.GAP)
                self._event({"tool_calls": [{"index": 0, "function": {"arguments": piece}}]})
            if step == "cut":
                return
            self._event({}, "tool_calls")
            self._line({"id": "c", "object": "chat.completion.chunk", "created": 0, "model": "m", "choices": [],
                        "usage": USAGE})
            self.wfile.write(b"data: [DONE]\n\n")

    def _send(self, status: int, body: Any, headers: dict[str, str] | None = None) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        for name, value in {"Content-Type": "application/json", "Content-Length": str(len(data)),
                            **(headers or {})}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def _event(self, delta: dict[str, Any], finish: str | None = None) -> None:
        self._line({"id": "c", "object": "chat.completion.chunk", "created": 0, "model": "m",
                    "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]})

    def _line(self, chunk: dict[str, Any]) -> None:
        self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
        self.wfile.flush()


class _Claude(_Answer):
    """Claude's Messages API: keeps each request's body, then streams the hand-in, most of what it read from the
    cache, or answers a status in the script with Claude's error for it, and `spend` with the refusal Claude gives
    once the account's spend limit is reached."""

    def do_POST(self) -> None:
        self.server.bodies.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        step = self.server.script[min(self.server.asked, len(self.server.script) - 1)]
        self.server.asked += 1
        if step == "spend":
            return self._send(429, {"type": "error", "error": {"type": "rate_limit_error", "message": "scripted",
                                                              "details": {"error_code": "enforced_spend_limit_reached"}}})
        if isinstance(step, int):
            kind = {401: "authentication_error", 429: "rate_limit_error"}[step]
            return self._send(step, {"type": "error", "error": {"type": kind, "message": "scripted"}})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        usage = {"input_tokens": 20, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 1000,
                 "output_tokens": 1}
        for event in ({"type": "message_start", "message": {"id": "msg_1", "type": "message", "role": "assistant",
                                                             "model": "m", "content": [], "usage": usage}},
                      {"type": "content_block_start", "index": 0, "content_block": {
                          "type": "tool_use", "id": "toolu_1", "name": "write_article", "input": {}}},
                      {"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta",
                                                                            "partial_json": ARGS}},
                      {"type": "content_block_stop", "index": 0},
                      {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 30}},
                      {"type": "message_stop"}):
            self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())
        self.wfile.flush()


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """Starts a stand-in provider for a script and gives a run on it: the compilation model settings.yaml names as
    `{ provider: fireworks, model: glm-5p3 }`, or with `claude` Claude's stand-in and `{ provider: anthropic, model:
    claude-opus-5-5 }`, and `more`, on the stand-in's host, with the stall limit cut to three of its gaps, and the
    wait for a reply to start to ten."""
    monkeypatch.setattr("pydantic_ai.models.ALLOW_MODEL_REQUESTS", True)
    monkeypatch.setattr("cerebro.run.STALL", 3 * Provider.GAP)
    monkeypatch.setattr("cerebro.run.FIRST_BYTE", 10 * Provider.GAP)
    started: list[Provider] = []

    def start(script: list[Any], claude: bool = False, **more: Any) -> tuple[Provider, PydanticRun]:
        server = Provider(script, _Claude if claude else _Answer)
        started.append(server)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        name, model = ("anthropic", "claude-opus-5-5") if claude else ("fireworks", "glm-5p3")
        route = Route(name, f"http://{LOOPBACK}:{server.server_port}")
        gateway = Gateway({name: route}, lambda: datetime(2026, 11, 27, tzinfo=UTC), UTC)
        spec = read_model({"provider": name, "model": model, **more}, "settings.yaml models.compilation")
        return server, PydanticRun.from_spec(spec, key=lambda provider: "stand-in", gateway=gateway)

    yield start
    for server in started:
        server.shutdown()
        server.server_close()


@contextmanager
def metered(meter: Meter) -> Iterator[MeterTurn]:
    held = METER.set(turn := meter.turn("a run"))
    try:
        yield turn
    finally:
        METER.reset(held)


def test_a_reply_that_keeps_coming_lands_past_the_stall_limit_and_a_stalled_try_is_tried_again_and_counted(
        provider: Any) -> None:
    server, run = provider(["stall", "steady"])
    with metered(Meter(100.0, lambda: 0.0)) as turn:
        done = run.run(AGENT, EVIDENCE, [], Budget())
    assert done.status == "done" and done.result is not None and done.result.text == TEXT
    assert server.asked == done.usage.requests == 2 and done.usage.output_tokens == USAGE["completion_tokens"]
    assert done.usage.input_tokens > USAGE["prompt_tokens"]  # the stalled try read what the run held
    assert turn.usd == pytest.approx(cost("fireworks", "glm-5p3", done.usage))


def test_a_reply_that_starts_late_after_a_silence_longer_than_the_stall_limit_lands_on_its_first_try(
        provider: Any) -> None:
    server, run = provider(["late"])
    assert run.run(AGENT, EVIDENCE, [], Budget()).status == "done" and server.asked == 1


def test_each_try_again_of_a_model_call_is_checked_against_the_spending_cap_before_it_starts(provider: Any) -> None:
    server, run = provider([503, "steady"])
    spent = iter([0.0])  # under the cap for the first try, and past it by the second
    with metered(Meter(1.0, lambda: next(spent, 5.0))):
        assert run.run(AGENT, EVIDENCE, [], Budget()).status == "cut"
    assert server.asked == 1


@pytest.mark.parametrize(("job", "own", "script", "asked", "status", "billed"), [
    ({}, None, [429, 408, 503], 4, "failed", True),
    ({"retries": 1}, {}, [503], 2, "failed", True),
    ({"retries": 1}, {"retries": 0}, [429], 1, "failed", True),
    ({}, None, ["cut", "steady"], 2, "done", True),
    ({}, None, [401], 1, "refused", False),
    ({"claude": True}, None, ["spend"], 1, "refused", False),
    ({}, None, ["spent"], 1, "refused", True),  # refused once its reply started: what it read is billed
    ({}, None, ["opened"], 1, "refused", True),  # refused once its stream opened, before any event: likewise
])
def test_a_failed_try_counts_and_goes_again_up_to_the_agents_retries_then_its_jobs_unless_its_key_or_spend_is_refused(
        provider: Any, job: dict[str, int], own: dict[str, int] | None, script: list[Any], asked: int,
        status: str, billed: bool) -> None:
    server, run = provider(script, **job)
    agent = AGENT if own is None else replace(AGENT, model={"provider": "fireworks", "model": "glm-5p3", **own})
    with metered(Meter(100.0, lambda: 0.0)) as turn:
        done = run.run(agent, EVIDENCE, [], Budget())
    assert done.status == status and server.asked == done.usage.requests == asked
    assert (turn.usd > 0) == (done.usage.input_tokens > 0) == billed  # a call refused before it started is not


@pytest.mark.parametrize("step", ["hang", "drip"])
def test_a_call_whose_caller_stops_waiting_is_tried_once_ends_by_then_and_counts(
        provider: Any, monkeypatch: pytest.MonkeyPatch, step: str) -> None:
    from cerebro.models import DEADLINE

    server, run = provider([step])
    monkeypatch.setattr("cerebro.run.FIRST_BYTE", 60.0)  # past the reply's own end: only the caller's bound ends it
    began = time.monotonic()
    token = DEADLINE.set(began + 2.0)
    try:
        with metered(Meter(100.0, lambda: 0.0)) as turn:
            done = run.run(AGENT, EVIDENCE, [], Budget())
    finally:
        DEADLINE.reset(token)
        server.release.set()
    assert time.monotonic() - began < server.HOLD - 2  # it ended by the bound, not when the stand-in let go
    assert done.status == "failed" and done.usage.requests == 1 and turn.usd > 0


@pytest.mark.parametrize(("model", "effort", "thinking", "output"), [
    ("claude-opus-5-5", "high", {"type": "adaptive"}, {"effort": "high"}),
    ("claude-sonnet-5-5", "none", {"type": "between_tools"}, None),  # its least thinking, which `low` is not
])
def test_a_run_on_claude_asks_for_its_effort_and_to_cache_what_each_turn_repeats_and_lands_its_hand_in(
        provider: Any, model: str, effort: str, thinking: dict[str, str], output: dict[str, str] | None) -> None:
    server, run = provider(["hand in"], claude=True, model=model, effort=effort)
    done = run.run(AGENT, EVIDENCE, [], Budget())
    assert done.status == "done" and done.result is not None and done.result.text == TEXT
    [body] = server.bodies
    assert body["thinking"] == thinking and body.get("output_config") == output
    assert all("cache_control" in part for part in (body, body["system"][-1], body["tools"][-1]))
    assert (done.usage.cache_read_tokens, done.usage.cache_write_tokens) == (1000, 100)


def _on_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, step: Any) -> Provider:
    """A workspace at `tmp_path` that writes on Claude's stand-in, at its own host with no gateway, answering `step`,
    one try a call, one run at a time."""
    server = Provider([step], _Claude)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    monkeypatch.setattr("pydantic_ai.models.ALLOW_MODEL_REQUESTS", True)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "stand-in")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://{LOOPBACK}:{server.server_port}")
    (tmp_path / "settings.yaml").write_text(
        "models:\n  extraction: { provider: fireworks, model: glm-5p3-flash }\n"
        "  decision: { provider: typesafe, model: jev-1.13.0 }\n"
        "  compilation: { provider: anthropic, model: claude-opus-5-5, retries: 0 }\ncompile: { concurrency: 1 }\n")
    return server


NOTE = Record(id="n1", source="notes", revision="1", at="2026-11-10T09:00:00Z", body="The review moved.")
WRITER = "---\nevidence:\n  - query: { from: facts, source: notes }\n---\n\n# Output\n\n## Summary\n"
NOW = datetime(2026, 11, 17, 9, tzinfo=UTC)


def test_a_curators_refused_key_on_claude_leaves_extraction_on_fireworks_to_run_in_the_same_pass(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    server = _on_claude(tmp_path, monkeypatch, 401)
    for folder in ("things", "reports"):
        (tmp_path / "agents" / folder).mkdir(parents=True)
    (tmp_path / "agents" / "things" / "curator.md").write_text("---\nheartbeat: [change]\n---\nKeep things.\n")
    (tmp_path / "agents" / "reports" / "daily.md").write_text(WRITER)  # its line reads the note
    try:
        with Cerebro(tmp_path, extraction=FakeExtraction(), connectors=[FakeConnector("notes", [NOTE])],
                     clock=lambda: NOW) as workspace:
            pass_first_run(workspace.store, "2026-11-10T09:00:00Z")  # past it, a curator holds no record unread
            result = workspace.run_once()
    finally:
        server.shutdown()
        server.server_close()
    assert server.asked == 1 and "things/curator" in result.failed and result.extracted == 1


def test_a_host_refused_in_one_pass_is_called_again_in_the_next_pass_of_the_same_workspace(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    server = _on_claude(tmp_path, monkeypatch, 401)
    (tmp_path / "agents" / "reports").mkdir(parents=True)
    for name in ("daily", "weekly"):
        (tmp_path / "agents" / "reports" / f"{name}.md").write_text(WRITER)
    try:
        with Cerebro(tmp_path, extraction=FakeExtraction(), connectors=[FakeConnector("notes", [NOTE])],
                     clock=lambda: NOW) as workspace:
            asked = [(workspace.run_once(), server.asked)[1] for _ in range(2)]  # as serve runs pass after pass
    finally:
        server.shutdown()
        server.server_close()
    assert asked == [1, 2]  # the article the first pass left waiting runs on the second


def test_an_article_a_refused_host_left_waiting_says_the_host_refused_and_no_budget_is_spent(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    server = _on_claude(tmp_path, monkeypatch, 401)
    (tmp_path / "agents" / "reports").mkdir(parents=True)
    for name in ("daily", "weekly"):
        (tmp_path / "agents" / "reports" / f"{name}.md").write_text(WRITER)

    def opened(root: Path) -> Cerebro:
        return Cerebro(root, extraction=FakeExtraction(), connectors=[FakeConnector("notes", [NOTE])], clock=lambda: NOW)

    monkeypatch.setattr(cli, "open_workspace", opened)
    try:
        with opened(tmp_path) as workspace:
            workspace.run_once()  # the facts its articles are written from
        done = CliRunner().invoke(cli.main, ["compile", "--article", "reports", "--workspace", str(tmp_path)])
    finally:
        server.shutdown()
        server.server_close()
    host = f"{LOOPBACK}:{server.server_port}"
    assert [line for line in done.output.splitlines() if line.startswith("waiting")] == [
        f"waiting  reports/weekly  reports/weekly: {host} refused an anthropic agent run call with HTTP 401"]


@pytest.mark.parametrize(("step", "asked", "stop"), [
    (401, 1, "HTTP 401 at 09:00 UTC. Nothing more goes to {host} this pass: check the anthropic key"),
    ("spend", 1, "HTTP 429 at 09:00 UTC. Nothing more goes to {host} this pass: add credit or raise your spend limit"),
    (429, 2, None),
])
def test_a_refusal_on_the_providers_own_host_stops_the_pass_before_the_next_article_and_a_rate_limit_does_not(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, step: Any, asked: int, stop: str | None) -> None:
    server = _on_claude(tmp_path, monkeypatch, step)
    (tmp_path / "agents" / "reports").mkdir(parents=True)
    for name in ("daily", "weekly"):
        (tmp_path / "agents" / "reports" / f"{name}.md").write_text(WRITER)
    try:
        with Cerebro(tmp_path, extraction=FakeExtraction(), connectors=[FakeConnector("notes", [NOTE])],
                     clock=lambda: NOW) as workspace:
            result = workspace.run_once()
    finally:
        server.shutdown()
        server.server_close()
    said, host = result.stops[0] if result.stops else None, f"{LOOPBACK}:{server.server_port}"
    assert server.asked == len(result.failed) == asked and (said is None) == (stop is None)
    assert stop is None or said.startswith(f"Model calls stopped: {host} refused an anthropic agent run ") \
        and stop.format(host=host) in said
