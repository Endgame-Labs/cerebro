"""Model calls on a plan: Claude Code's `claude -p` and Codex's `codex exec`, signed in on the person's plan.

A workspace whose provider is `claude-code` or `codex` sends each model call to that program, with no API key. Each
call runs in an empty folder of its own, with none of the program's tools, MCP servers, settings or instruction
files, and a clean environment: an API key in Cerebro's environment never reaches it, so a call never bills by the
token, and a `claude` that Cerebro itself runs under is never recursed into. Each call's program runs in a process
group of its own, ended whole once its reply is read, at its time bound, or when a stop of serve comes.

A call costs nothing per call and spends the plan's limits instead. `models.price_of` prices it at the list price of
the same model on its API, so a daily cap still bounds how much a pass does. A failed call is tried again. When
Claude Code says the plan's usage limit is reached, the provider stops for the rest of the pass.

Apps a person opens from the Dock, Claude Desktop among them, start their programs with a short PATH, so each program
is looked for in the places its installers use, after PATH. `CEREBRO_CLAUDE` or `CEREBRO_CODEX` names it outright.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .budget import Stopped, cancelling
from .errors import CerebroError
from .models import DEADLINE, PROVIDERS, TRIES, WAIT_MOST, ModelSpec, TokenCount, Tried
from .secrets import MARK

if TYPE_CHECKING:
    from .gateway import Route

__all__ = ["CALL_SECONDS", "CliRewriter", "NotSignedIn", "PlanLimited", "ProgramError", "ProgramMissing", "ask",
           "environment", "find", "override", "signed_in"]

CALL_SECONDS = 900  # a call is given up after this long: a long reply on a busy plan takes minutes
BLOCKED = False  # set by `run.block_model_requests`, as tests need: no call starts a program
# where the installers put each program, for a process started with the short PATH an app opened from the Dock gets
PLACES = ("~/.local/bin", "~/.claude/local", "/opt/homebrew/bin", "/usr/local/bin", "~/.npm-global/bin",
          "~/.bun/bin", "~/.volta/bin", "/usr/bin")
# what a call's environment keeps: no API key, so the program uses its own sign-in, and nothing of a session above it
KEPT = ("HOME", "USER", "LOGNAME", "LANG", "TZ", "TMPDIR", "SHELL", "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN",
        "CODEX_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY",
        "https_proxy", "http_proxy", "no_proxy", "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS")
SIGN_IN = "CLAUDE_CODE_OAUTH_TOKEN"  # the one secret a call's environment keeps: masked in what a failure says
TOOLLESS = ("agent_message", "reasoning", "error")  # the items a Codex call may hold: no tool ran


class ProgramError(CerebroError, RuntimeError):
    """A call to a plan's program failed."""


class ProgramMissing(ProgramError):
    """The program is not installed where Cerebro looks."""


class NotSignedIn(ProgramError):
    """The program is installed and not signed in on a plan."""


class PlanLimited(ProgramError):
    """The plan's usage limit is reached: no call succeeds until it resets."""


def override(provider: str) -> str:
    """The environment variable that names a provider's program by its full path, such as `CEREBRO_CLAUDE`."""
    return f"CEREBRO_{PROVIDERS[provider].program.upper()}"


def find(provider: str, environ: Mapping[str, str] | None = None) -> str:
    """The full path of a provider's program: its `override` variable's, else the first on PATH or in `PLACES`."""
    environ = os.environ if environ is None else environ
    command, named = PROVIDERS[provider].program, override(provider)
    given = environ.get(named, "").strip()
    if given:
        path = Path(given).expanduser()
        if not (path.is_file() and os.access(path, os.X_OK)):
            raise ProgramMissing(f"{named} is {given}, which is not a program: give the full path to {command}, or "
                                 "unset it")
        return str(path)
    places = [*environ.get("PATH", "").split(os.pathsep), *(os.path.expanduser(p) for p in PLACES)]
    found = shutil.which(command, path=os.pathsep.join(p for p in places if p))
    if found is None:
        raise ProgramMissing(f"{PROVIDERS[provider].label} runs on the {command} program, and none is on PATH or in "
                             f"{', '.join(PLACES[:3])}: install it, or set {named} to its full path")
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
    """Raise `NotSignedIn` when a provider's program has no sign-in, or one by API key, which bills by the token, and
    `ProgramMissing` when it is not found."""
    program = find(provider, environ)
    argv = [program, "auth", "status"] if provider == "claude-code" else [program, "login", "status"]
    try:
        done = subprocess.run(argv, check=False, capture_output=True, text=True, env=environment(program, environ),
                              timeout=60, stdin=subprocess.DEVNULL)
    except (subprocess.SubprocessError, OSError) as error:
        raise ProgramError(f"{program} did not say whether it is signed in ({type(error).__name__}): run "
                           f"{program} --version in a terminal to check it starts") from None
    login = PROVIDERS[provider].login
    if provider == "claude-code":
        try:
            said = json.loads(done.stdout)
        except ValueError:
            raise ProgramError(f"{program} auth status did not say whether it is signed in: update Claude Code, "
                               "then run cerebro status again") from None
        ok, by_key = bool(said.get("loggedIn")), said.get("authMethod") == "api_key"
    else:  # Codex says how it is signed in only in words
        ok, by_key = done.returncode == 0, "api key" in (done.stdout + done.stderr).lower()
    if not ok:
        raise NotSignedIn(f"{program} is not signed in: {login}. Use the sign-in of the plan you want Cerebro to spend")
    if by_key:
        raise NotSignedIn(f"{program} is signed in with an API key, which bills by the token and not your plan: "
                          f"{login}, and sign in with your plan")


@dataclass(frozen=True)
class Reply:
    """A call's reply: its text, which is the JSON of `data` when a schema was given, `data`, and what it spent."""

    text: str
    data: Any
    usage: TokenCount


_slots = {name: threading.BoundedSemaphore(p.at_once) for name, p in PROVIDERS.items() if p.program}


def ask(spec: ModelSpec, system: str, prompt: str, schema: Mapping[str, Any] | None = None, *,
        route: Route | None = None, tried: Tried | None = None, run: Callable[..., subprocess.CompletedProcess[str]] |
        None = None, sleep: Callable[[float], None] = time.sleep, environ: Mapping[str, str] | None = None) -> Reply:
    """One call on `spec`'s program: `system` as its system prompt and `prompt` as the one message, its reply held to
    `schema` when given. A failed try is tried again up to the spec's retries, each told to `tried`, or to the
    caller's `models.TRIES`. Under a `models.DEADLINE`, a call is tried once and ends by then, its wait for a slot
    counted, else it ends after `CALL_SECONDS`. A plan's usage limit stops `route`'s provider for the pass and raises
    `PlanLimited`. A stop of serve ends the program and raises `budget.Stopped`, its try the caller's to count."""
    run = run or _run
    if BLOCKED and run is _run:
        raise ProgramError("model calls are blocked in this process")
    end = DEADLINE.get()
    retries = spec.retries if end is None else 0  # its caller stops waiting then: no try runs on behind it
    program = find(spec.provider, environ)
    env, tried = environment(program, environ), tried or TRIES.get()
    attempt = 0
    while True:
        if attempt and tried is not None:
            tried.again()
        started = time.monotonic()
        until = started + CALL_SECONDS if end is None else end
        if not _slots[spec.provider].acquire(timeout=max(0.0, until - started)):
            raise ProgramError(f"{spec.provider} had no free slot in {until - started:.0f} seconds: "
                               f"{PROVIDERS[spec.provider].at_once} calls were under way")
        try:
            with tempfile.TemporaryDirectory(prefix="cerebro-call-") as folder:
                argv, given = _argv(spec, program, system, prompt, schema, Path(folder))
                done = run(argv, input=given, cwd=folder, timeout=max(1.0, until - time.monotonic()), env=env)
            return (_claude if spec.provider == "claude-code" else _codex)(done, schema is not None, env)
        except subprocess.TimeoutExpired:
            failure = ProgramError(f"{spec.provider} {spec.model} gave no reply in {until - started:.0f} seconds")
        except OSError as error:
            raise ProgramError(f"{program} did not start ({error.strerror or error})") from None
        except PlanLimited as error:
            if route is not None:
                route.stop(spec.provider, program, str(error), "wait for the plan's limit to reset, or switch models "
                           "in settings.yaml")
            raise
        except NotSignedIn:
            raise
        except ProgramError as error:
            failure = error
        finally:
            _slots[spec.provider].release()
        if tried is not None:
            tried.spent(TokenCount(input_tokens=(len(system) + len(prompt)) // 4))
        if attempt >= retries:
            raise failure
        sleep(min(2.0 ** (attempt + 2), WAIT_MOST))
        attempt += 1


def _run(argv: list[str], *, input: str, cwd: str, timeout: float,
         env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """Run one call's program in a process group of its own, which ends whole: once its reply is read, at `timeout`,
    and when a stop of serve comes, which raises `budget.Stopped`."""
    child = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             cwd=cwd, env=env, start_new_session=True)
    stopped = threading.Event()

    def end() -> None:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(child.pid, signal.SIGKILL)

    def stop() -> None:
        stopped.set()
        end()

    try:
        with cancelling(stop):
            out, err = child.communicate(input, timeout=timeout)
    finally:
        end()  # a process the program started, as an npm install's wrapper does, ends with it
        child.wait()
    if stopped.is_set():
        raise Stopped("serve stopped a model call before it ended: it runs again on a later pass")
    return subprocess.CompletedProcess(argv, child.returncode, out, err)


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


def _said(text: str, env: Mapping[str, str]) -> str:
    """What a failed call's program said, its sign-in token masked, cut to a line a person reads."""
    said = " ".join(text.split())
    if token := env.get(SIGN_IN, "").strip():
        said = said.replace(token, MARK)
    return said[:300] or "no reason given"


def _claude(done: subprocess.CompletedProcess[str], structured: bool, env: Mapping[str, str]) -> Reply:
    try:
        out = json.loads(done.stdout)
    except ValueError:
        raise ProgramError(f"claude failed: {_said(done.stderr or done.stdout, env)}") from None
    if not isinstance(out, dict):
        raise ProgramError(f"claude failed: {_said(done.stdout, env)}")
    if out.get("is_error") or out.get("subtype") not in ("success", None):
        said = _said(str(out.get("result") or out.get("subtype") or done.stderr), env)
        if out.get("api_error") == "usage_limit_reached":
            raise PlanLimited(f"Claude Code said: {said}")
        if out.get("api_error") in ("no_credential", "token_revoked") or out.get("api_error_status") == 401:
            raise NotSignedIn(f"claude is not signed in ({said}): {PROVIDERS['claude-code'].login}")
        raise ProgramError(f"claude failed: {said}")
    u = out.get("usage") or {}
    cached, written = int(u.get("cache_read_input_tokens") or 0), int(u.get("cache_creation_input_tokens") or 0)
    usage = TokenCount(int(u.get("input_tokens") or 0) + cached + written, int(u.get("output_tokens") or 0), cached,
                       written)
    if not structured:
        return Reply(str(out.get("result") or ""), None, usage)
    if (data := out.get("structured_output")) is None:
        raise ProgramError("claude gave no reply held to the schema it was given")
    return Reply(json.dumps(data), data, usage)


def _codex(done: subprocess.CompletedProcess[str], structured: bool, env: Mapping[str, str]) -> Reply:
    text, usage, errors = "", TokenCount(), []
    for line in done.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        kind = str(event.get("type"))
        item = event.get("item") or {}
        if kind.startswith("item.") and item.get("type") not in TOOLLESS:  # what it read must never go unseen
            raise ProgramError(f"codex ran its {item.get('type')} tool, which a call is never given: update codex, "
                               "or report it")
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
        raise ProgramError(f"codex failed: {_said(errors[-1] if errors else done.stderr, env)}")
    if not structured:
        return Reply(text, None, usage)
    try:
        return Reply(text, json.loads(text), usage)  # the schema holds the reply: no text around it
    except ValueError:
        raise ProgramError("codex gave a reply that is not the JSON its schema asked for") from None


class CliRewriter:
    """A `run.Rewriter` on a plan's program: one request, and the reply's text with what it spent. A failed call
    raises `run.RewriteFailed`, but for a plan's limit or a missing sign-in, which are raised as they are. Every value
    `masks` gives is masked from what is sent, as `run.PydanticRewriter` masks it."""

    def __init__(self, spec: ModelSpec, *, what: str, masks: Callable[[], Callable[[str], str]] | None = None,
                 route: Route | None = None):
        self.spec, self.what, self.route, self.masks = spec, what, route, masks

    def rewrite(self, system: str, request: str, schema: dict[str, Any] | None = None) -> tuple[str, TokenCount]:
        from .run import RewriteFailed

        if self.masks is not None:
            mask = self.masks()
            system, request = mask(system), mask(request)
        try:
            reply = ask(self.spec, system, request, schema, route=self.route)
        except (PlanLimited, NotSignedIn, ProgramMissing):
            raise
        except ProgramError as error:
            raise RewriteFailed(f"the {self.what} call failed: {error}") from error
        return reply.text, reply.usage
