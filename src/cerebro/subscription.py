"""Model calls on a subscription: Claude Code's `claude -p` and Codex's `codex exec`, signed in on the person's plan.

A workspace whose provider is `claude-code` or `codex` sends each model call to that program, with no API key. Each
call runs in an empty folder of its own, with none of the program's tools, MCP servers, settings or instruction
files, and a clean environment: an API key in Cerebro's environment never reaches it, so a call never bills by the
token, and a `claude` that Cerebro itself runs under is never recursed into.

A call costs nothing per call and spends the plan's limits instead. `models.price_of` prices it at the list price of
the same model on its API, so a daily cap still bounds how much a pass does. A short rate limit is waited out and
tried again. A plan's usage limit stops the provider for the rest of the pass, with the time the plan says it resets.

Apps a person opens from the Dock, Claude Desktop among them, start their programs with a short PATH, so each program
is looked for in the places its installers use, after PATH. `CEREBRO_CLAUDE` or `CEREBRO_CODEX` names it outright.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .errors import CerebroError
from .models import DEADLINE, PROVIDERS, TRIES, WAIT_MOST, ModelSpec, TokenCount, Tried, json_reply

if TYPE_CHECKING:
    from .gateway import Route

__all__ = ["CALL_SECONDS", "OVERRIDES", "CliRewriter", "NotSignedIn", "PlanLimited", "ProgramError", "ProgramMissing",
           "ask", "environment", "find", "signed_in"]

OVERRIDES = {"claude-code": "CEREBRO_CLAUDE", "codex": "CEREBRO_CODEX"}
LOGIN = {"claude-code": "run claude, then /login, once", "codex": "run codex login, once"}
CALL_SECONDS = 900  # a call is given up after this long: a long reply on a busy plan takes minutes
SLOTS = 4  # calls a provider runs at once: more only meet the plan's rate limit sooner
BLOCKED = False  # set by `run.block_model_requests`, as tests need: no call starts a program
# where the installers put each program, for a process started with the short PATH an app opened from the Dock gets
PLACES = ("~/.local/bin", "~/.claude/local", "/opt/homebrew/bin", "/usr/local/bin", "~/.npm-global/bin",
          "~/.bun/bin", "~/.volta/bin", "/usr/bin")
# what a call's environment keeps: no API key, so the program uses its own sign-in, and nothing of a session above it
KEPT = ("HOME", "USER", "LOGNAME", "LANG", "TZ", "TMPDIR", "SHELL", "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN",
        "CODEX_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY",
        "https_proxy", "http_proxy", "no_proxy", "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS")
LIMITED = re.compile(r"usage limit|hit your limit|limit reached|rate.?limit|too many requests|\b429\b|overloaded",
                     re.IGNORECASE)
LONG_LIMIT = re.compile(r"usage limit|hit your limit|\bresets\b", re.IGNORECASE)  # the plan's window, not a blip
SIGNED_OUT = re.compile(r"not logged in|/login|log ?in again|401 unauthorized|invalid api key|authentication",
                        re.IGNORECASE)


class ProgramError(CerebroError, RuntimeError):
    """A call to a subscription's program failed."""


class ProgramMissing(ProgramError):
    """The program is not installed where Cerebro looks."""


class NotSignedIn(ProgramError):
    """The program is installed and not signed in."""


class PlanLimited(ProgramError):
    """The plan's usage limit is reached: no call succeeds until it resets."""


def find(provider: str, environ: Mapping[str, str] | None = None) -> str:
    """The full path of a provider's program: its override variable's, else the first on PATH or in `PLACES`."""
    environ = os.environ if environ is None else environ
    command = PROVIDERS[provider].program
    given = environ.get(OVERRIDES[provider], "").strip()
    if given:
        path = Path(given).expanduser()
        if not (path.is_file() and os.access(path, os.X_OK)):
            raise ProgramMissing(f"{OVERRIDES[provider]} is {given}, which is not a program: give the full path to "
                                 f"{command}, or unset it")
        return str(path)
    places = [*environ.get("PATH", "").split(os.pathsep), *(os.path.expanduser(p) for p in PLACES)]
    found = shutil.which(command, path=os.pathsep.join(p for p in places if p))
    if found is None:
        raise ProgramMissing(f"{PROVIDERS[provider].label} runs on the {command} program, and none is on PATH or in "
                             f"{', '.join(PLACES[:3])}: install it, or set {OVERRIDES[provider]} to its full path")
    return found


def environment(program: str, environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """The environment a call runs in: `KEPT` and the locale, and a PATH that starts at the program's own folder."""
    environ = os.environ if environ is None else environ
    out = {k: v for k, v in environ.items() if k in KEPT or k.startswith("LC_")}
    node = shutil.which("node", path=environ.get("PATH", ""))  # an npm or bun install's `#!/usr/bin/env node`
    folders = [Path(program).parent, Path(os.path.realpath(program)).parent, *([Path(node).parent] if node else [])]
    out["PATH"] = os.pathsep.join(dict.fromkeys([*map(str, folders), "/usr/bin", "/bin", "/usr/sbin", "/sbin"]))
    return out


def signed_in(provider: str, environ: Mapping[str, str] | None = None) -> None:
    """Raise `NotSignedIn` when a provider's program says it has no sign-in, `ProgramMissing` when it is not found."""
    program = find(provider, environ)
    argv = [program, "auth", "status"] if provider == "claude-code" else [program, "login", "status"]
    try:
        done = subprocess.run(argv, check=False, capture_output=True, text=True, env=environment(program, environ),
                              timeout=60, stdin=subprocess.DEVNULL)
    except (subprocess.SubprocessError, OSError) as error:
        raise ProgramError(f"{program} did not say whether it is signed in ({type(error).__name__}): run "
                           f"{program} --version in a terminal to check it starts") from None
    said = done.stdout + done.stderr
    if provider == "claude-code":
        try:
            ok = bool(json.loads(done.stdout).get("loggedIn"))
        except ValueError:
            ok = done.returncode == 0
    else:
        ok = done.returncode == 0 and "not logged in" not in said.lower()
    if not ok:
        raise NotSignedIn(f"{program} is not signed in: {LOGIN[provider]}. Use the sign-in of the plan you want "
                          "Cerebro to spend")


@dataclass(frozen=True)
class Reply:
    """A call's reply: its text, the object its schema asked for when one was given, and what it spent."""

    text: str
    data: Any
    usage: TokenCount


_slots: dict[str, threading.BoundedSemaphore] = {name: threading.BoundedSemaphore(SLOTS) for name in OVERRIDES}


def ask(spec: ModelSpec, system: str, prompt: str, schema: Mapping[str, Any] | None = None, *,
        route: Route | None = None, tried: Tried | None = None,
        run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run, sleep: Callable[[float], None] = time.sleep,
        environ: Mapping[str, str] | None = None, seconds: float = CALL_SECONDS) -> Reply:
    """One call on `spec`'s program: `system` as its system prompt and `prompt` as the one message, its reply held to
    `schema` when given. A rate limit is tried again up to the spec's retries, each try told to `tried`, or to the
    caller's `models.TRIES`. A plan's usage limit stops `route`'s provider for the pass and raises `PlanLimited`. A
    try waits for a slot and runs `seconds` at most, all told."""
    if BLOCKED and run is subprocess.run:
        raise ProgramError("model calls are blocked in this process")
    if (bound := DEADLINE.get()) is not None:  # its caller stops waiting then: no try runs on behind it
        seconds, spec = min(seconds, bound), replace(spec, retries=0)
    program = find(spec.provider, environ)
    tried = tried or TRIES.get()
    attempt = 0
    while True:
        if attempt and tried is not None:
            tried.again()
        started = time.monotonic()
        if not _slots[spec.provider].acquire(timeout=seconds):
            raise ProgramError(f"{spec.provider} had no free slot in {seconds:g} seconds: {SLOTS} calls were under way")
        try:
            with tempfile.TemporaryDirectory(prefix="cerebro-call-") as folder:
                argv, given = _argv(spec, program, system, prompt, schema, Path(folder))
                done = run(argv, input=given, capture_output=True, text=True, cwd=folder,
                           timeout=max(1.0, seconds - (time.monotonic() - started)), env=environment(program, environ))
            return (_claude if spec.provider == "claude-code" else _codex)(done, schema is not None)
        except subprocess.TimeoutExpired:
            failure: ProgramError = ProgramError(f"{spec.provider} {spec.model} gave no reply in {seconds:g} seconds")
        except OSError as error:
            raise ProgramError(f"{program} did not start ({error.strerror or error})") from None
        except PlanLimited as error:
            failure = error
            if LONG_LIMIT.search(str(error)) or attempt >= spec.retries:
                if route is not None:
                    route.stop(spec.provider, PROVIDERS[spec.provider].program, str(error),
                               "wait for the plan's limit to reset, or switch models in settings.yaml")
                raise
        finally:
            _slots[spec.provider].release()
        if tried is not None:
            tried.spent(TokenCount(input_tokens=(len(system) + len(prompt)) // 4))
        if attempt >= spec.retries:
            raise failure
        sleep(min(2.0 ** (attempt + 2), WAIT_MOST))
        attempt += 1


def _argv(spec: ModelSpec, program: str, system: str, prompt: str, schema: Mapping[str, Any] | None,
          folder: Path) -> tuple[list[str], str]:
    """The command line of one call, and what it reads on stdin."""
    if spec.provider == "claude-code":
        argv = [program, "-p", "--output-format", "json", "--model", spec.model, "--tools", "", "--strict-mcp-config",
                "--setting-sources", "", "--no-session-persistence", "--system-prompt-file", str(folder / "system.md")]
        (folder / "system.md").write_text(system, encoding="utf-8")
        if spec.effort:
            argv += ["--effort", "low" if spec.effort == "none" else spec.effort]
        if schema is not None:
            argv += ["--json-schema", json.dumps(schema)]
        return argv, prompt
    (folder / "instructions.md").write_text(system, encoding="utf-8")
    argv = [program, "exec", "--json", "--ephemeral", "--skip-git-repo-check", "--ignore-rules", "--ignore-user-config",
            "-s", "read-only", "-m", spec.model, "-c", f"model_instructions_file={json.dumps(str(folder / 'instructions.md'))}",
            "-c", 'web_search="disabled"', "-c", "mcp_servers={}", "-c", "project_doc_max_bytes=0"]
    for feature in ("shell_tool", "apps", "plugins", "skill_search", "tool_suggest", "sleep_tool"):
        argv += ["--disable", feature]
    if spec.effort:
        effort = {"none": "minimal", "max": "xhigh"}.get(spec.effort, spec.effort)
        argv += ["-c", f"model_reasoning_effort={json.dumps(effort)}"]
    if schema is not None:
        (folder / "schema.json").write_text(json.dumps(schema), encoding="utf-8")
        argv += ["--output-schema", str(folder / "schema.json")]
    return [*argv, "-"], prompt


def _failed(provider: str, said: str) -> ProgramError:
    """The error a call's failure text names, its text cut to a line a person reads."""
    said = " ".join(said.split())[:300] or "no reason given"
    if SIGNED_OUT.search(said):
        return NotSignedIn(f"{PROVIDERS[provider].program} is not signed in ({said}): {LOGIN[provider]}")
    if LIMITED.search(said):
        return PlanLimited(f"{PROVIDERS[provider].label} said: {said}")
    return ProgramError(f"{PROVIDERS[provider].program} failed: {said}")


def _claude(done: subprocess.CompletedProcess[str], structured: bool) -> Reply:
    try:
        out = json.loads(done.stdout)
    except ValueError:
        raise _failed("claude-code", done.stderr or done.stdout) from None
    if not isinstance(out, dict) or out.get("is_error") or out.get("subtype") not in ("success", None):
        said = str(out.get("result") or out.get("subtype") or "") if isinstance(out, dict) else ""
        if isinstance(out, dict) and out.get("api_error_status") == 429:
            said = f"rate limit: {said}"
        raise _failed("claude-code", said or done.stderr)
    u = out.get("usage") or {}
    cached, written = int(u.get("cache_read_input_tokens") or 0), int(u.get("cache_creation_input_tokens") or 0)
    usage = TokenCount(int(u.get("input_tokens") or 0) + cached + written, int(u.get("output_tokens") or 0), cached,
                       written)
    text = str(out.get("result") or "")
    data = out.get("structured_output") if structured else None
    if structured and data is None:
        data = _json_in(text, "claude-code")
    return Reply(text, data, usage)


def _codex(done: subprocess.CompletedProcess[str], structured: bool) -> Reply:
    text, usage, errors = "", TokenCount(), []
    for line in done.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        kind = event.get("type")
        item = event.get("item") or {}
        if kind == "item.completed" and item.get("type") == "agent_message":
            text = str(item.get("text") or "")
        elif kind == "turn.completed":
            u = event.get("usage") or {}
            usage = TokenCount(int(u.get("input_tokens") or 0), int(u.get("output_tokens") or 0),
                               int(u.get("cached_input_tokens") or 0))
        elif kind == "turn.failed":
            errors.append(str((event.get("error") or {}).get("message") or ""))
        elif kind == "error":  # a reconnect it recovers from says so too: only a turn with no reply failed
            errors.append(str(event.get("message") or ""))
    if not text:
        raise _failed("codex", errors[-1] if errors else done.stderr)
    return Reply(text, _json_in(text, "codex") if structured else None, usage)


def _json_in(text: str, provider: str) -> Any:
    """The JSON object a reply held to a schema gives as its text."""
    if (found := json_reply(text)) is None:
        raise ProgramError(f"{PROVIDERS[provider].program} gave a reply that is not the JSON asked for")
    return found


class CliRewriter:
    """A `run.Rewriter` on a subscription's program: one request, and the reply's text with what it spent. A failed
    call raises `run.RewriteFailed`, but for a plan's limit or a missing sign-in, which are raised as they are. Every
    value `masks` gives is masked from what is sent, as `run.PydanticRewriter` masks it."""

    def __init__(self, spec: ModelSpec, *, what: str, masks: Callable[[], Callable[[str], str]],
                 route: Route | None = None):
        self.spec, self.what, self.route, self.masks = spec, what, route, masks

    def rewrite(self, system: str, request: str) -> tuple[str, TokenCount]:
        from .run import RewriteFailed

        mask = self.masks()
        system, request = mask(system), mask(request)

        try:
            reply = ask(self.spec, system, request, route=self.route)
        except (PlanLimited, NotSignedIn, ProgramMissing):
            raise
        except ProgramError as error:
            raise RewriteFailed(f"the {self.what} call failed: {error}") from error
        return reply.text, reply.usage
