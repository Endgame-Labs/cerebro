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
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .budget import Stopped, cancelling
from .errors import CerebroError
from .models import DEADLINE, PROVIDERS, TRIES, WAIT_MOST, ModelSpec, TokenCount, Tried
from .secrets import MARK, Scrubber

if TYPE_CHECKING:
    from .gateway import Route

__all__ = ["CALL_SECONDS", "CliRewriter", "NotSignedIn", "PlanLimited", "ProgramError", "ProgramMissing", "ask",
           "environment", "find", "signed_in", "unready"]

CALL_SECONDS = 900  # a call is given up after this long: a long reply on a busy plan takes minutes
BLOCKED = False  # set by `run.block_model_requests`, as tests need: no call starts a program
# what a call's environment keeps, with its program's own `kept`: no API key, so the program uses its own sign-in,
# and nothing of a session above it
KEPT = ("HOME", "USER", "LOGNAME", "LANG", "TZ", "TMPDIR", "SHELL", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
        "XDG_CACHE_HOME", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "no_proxy",
        "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS")
SIGN_IN = "CLAUDE_CODE_OAUTH_TOKEN"  # the one secret a call's environment keeps: masked in what a failure says
TOOLLESS = ("agent_message", "reasoning", "error")  # the items a Codex call may hold: no tool ran
CODEX_LIMIT = "You've hit your usage limit"  # Codex names its plan's limit only in these words, and gives no code


class ProgramError(CerebroError, RuntimeError):
    """A call to a plan's program failed. `usage` is what it spent, when the program said."""

    def __init__(self, said: str, usage: TokenCount | None = None):
        super().__init__(said)
        self.usage = usage


class ProgramMissing(ProgramError):
    """The program is not installed where Cerebro looks."""


class NotSignedIn(ProgramError):
    """The program is installed and not signed in on a plan."""


class PlanLimited(ProgramError):
    """The plan's usage limit is reached: no call succeeds until it resets. `said` is the program's own words."""

    def __init__(self, said: str, label: str = "Claude Code"):
        super().__init__(f"{label} said: {said}")
        self.said = said


def find(provider: str, environ: Mapping[str, str] | None = None) -> str:
    """The full path of a provider's program: the one `CEREBRO_<PROGRAM>` names, such as `CEREBRO_CLAUDE`, else the
    first on PATH or in the provider's `places`, for a process started with the short PATH an app opened from the Dock
    gets."""
    environ = os.environ if environ is None else environ
    command = PROVIDERS[provider].program
    named = f"CEREBRO_{command.upper()}"
    given = environ.get(named, "").strip()
    if given:
        path = Path(given).expanduser()
        if not (path.is_file() and os.access(path, os.X_OK)):
            raise ProgramMissing(f"{named} is {given}, which is not a program: give the full path to {command}, or "
                                 "unset it")
        return str(path)
    own = PROVIDERS[provider].places
    places = [*environ.get("PATH", "").split(os.pathsep), *(os.path.expanduser(p) for p in own)]
    found = shutil.which(command, path=os.pathsep.join(p for p in places if p))
    if found is None:
        raise ProgramMissing(f"{PROVIDERS[provider].label} runs on the {command} program, and none is on PATH or in "
                             f"{', '.join(own)}: install it, or set {named} to its full path")
    return found


def environment(provider: str, program: str, environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """The environment a call runs in: `KEPT`, the provider's own `kept`, the locale, and a PATH that starts at the
    program's own folder."""
    environ = os.environ if environ is None else environ
    kept = (*KEPT, *PROVIDERS[provider].kept)
    out = {k: v for k, v in environ.items() if k in kept or k.startswith("LC_")}
    node = shutil.which("node", path=environ.get("PATH", ""))  # an npm or bun install's `#!/usr/bin/env node`
    folders = [Path(program).parent, Path(os.path.realpath(program)).parent, *([Path(node).parent] if node else [])]
    out["PATH"] = os.pathsep.join(dict.fromkeys([*map(str, folders), "/usr/bin", "/bin", "/usr/sbin", "/sbin"]))
    return out


def signed_in(provider: str, environ: Mapping[str, str] | None = None,
              mask: Callable[[str], str] | None = None, timeout: float = 60) -> None:
    """Raise `NotSignedIn` when a provider's program has no sign-in, or one by API key, which bills by the token, and
    `ProgramMissing` when it is not found. What it quotes of the program's words is masked by `mask`, and of each
    provider's key `environ` sets."""
    environ = os.environ if environ is None else environ
    program = find(provider, environ)
    argv = [program, "auth", "status"] if provider == "claude-code" else [program, "login", "status"]
    env = environment(provider, program, environ)
    try:
        done = subprocess.run(argv, check=False, capture_output=True, text=True, env=env, timeout=timeout,
                              stdin=subprocess.DEVNULL)
    except (subprocess.SubprocessError, OSError) as error:
        raise ProgramError(f"{program} did not say whether it is signed in ({type(error).__name__}): run "
                           f"{program} --version in a terminal to check it starts") from None
    login, asked = PROVIDERS[provider].login, " ".join(argv[1:])
    heard = Scrubber.of(environ.get(p.variable, "") for p in PROVIDERS.values() if p.variable)(
        f"{done.stderr} {done.stdout}")
    unsaid = ProgramError(f"{program} {asked} did not say whether it is signed in "
                          f"({_said(mask(heard) if mask else heard, env)}): run {program} {asked} in a terminal to see "
                          "why")
    if provider == "claude-code":
        try:
            said = json.loads(done.stdout)
        except ValueError:
            raise unsaid from None
        ok, by_key = bool(said.get("loggedIn")), said.get("authMethod") == "api_key"
    else:  # Codex says how it is signed in only in words, on stdout or stderr: only a plan's names ChatGPT
        words = f"{done.stdout}\n{done.stderr}".lower()
        ok, by_key = done.returncode == 0, "logged in using chatgpt" not in words
        if ok and by_key and "api key" not in words:
            raise unsaid
    if not ok:
        raise NotSignedIn(f"{program} is not signed in: {login}. Use the sign-in of the plan you want Cerebro to spend")
    if by_key:
        raise NotSignedIn(f"{program} is signed in with an API key, which bills by the token and not your plan: "
                          f"{login}, and sign in with your plan, or use --provider {PROVIDERS[provider].priced_as} to "
                          "pay by the token")


def unready(models: Iterable[ModelSpec], mask: Callable[[str], str] | None = None, timeout: float = 60) -> list[str]:
    """What keeps the plans' programs the models run on from taking calls, one line each: not found, not signed in,
    or signed in by API key, what a program said masked by `mask`."""
    out = []
    for provider in dict.fromkeys(spec.provider for spec in models if PROVIDERS[spec.provider].program):
        try:
            signed_in(provider, mask=mask, timeout=timeout)
        except ProgramError as error:
            out.append(str(error))
    return out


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
    caller's `models.TRIES`, at what the program said it spent, else at what it read. Under a `models.DEADLINE`, a
    call is tried once and ends by then, its wait for a slot counted, else it ends after `CALL_SECONDS`. A plan's usage
    limit stops `route`'s provider for the pass and raises `PlanLimited`, its try counted at nothing, as a refused call
    is. A stop of serve ends the program and raises `budget.Stopped`, its try told to the caller's `models.TRIES`: an
    agent run counts its own."""
    run = run or _run
    if BLOCKED and run is _run:
        raise ProgramError("model calls are blocked in this process")
    end = DEADLINE.get()
    retries = spec.retries if end is None else 0  # its caller stops waiting then: no try runs on behind it
    program = find(spec.provider, environ)
    env, tried = environment(spec.provider, program, environ), tried or TRIES.get()
    waited = "before its caller stopped waiting" if end is not None else f"in {CALL_SECONDS} seconds"
    sent = system + prompt + (json.dumps(schema) if schema is not None else "")
    read = TokenCount(input_tokens=len(sent) // 4)
    attempt = 0
    while True:
        if attempt and tried is not None:
            tried.again()
        started = time.monotonic()
        until = started + CALL_SECONDS if end is None else end
        if not _slots[spec.provider].acquire(timeout=max(0.0, until - started)):
            raise ProgramError(f"{spec.provider} had no free slot {waited}: {PROVIDERS[spec.provider].at_once} calls "
                               "were under way")
        try:
            with tempfile.TemporaryDirectory(prefix="cerebro-call-") as folder:
                argv, given = _argv(spec, program, system, prompt, schema, Path(folder))
                done = run(argv, input=given, cwd=folder, timeout=max(1.0, until - time.monotonic()), env=env)
            if spec.provider == "claude-code":
                return _claude(done, schema, env, attempt + 1)
            return _codex(done, schema is not None, env)
        except subprocess.TimeoutExpired:
            failure = ProgramError(f"{spec.provider} {spec.model} gave no reply {waited}")
        except OSError as error:
            raise ProgramError(f"{program} did not start ({error.strerror or error})") from None
        except Stopped:
            if (outer := TRIES.get()) is not None:
                outer.spent(read)
            raise
        except PlanLimited as error:
            if route is not None:
                route.stop(spec.provider, program, f"{PROVIDERS[spec.provider].label} refused a call for the plan's "
                           f"limit", f"it said \"{error.said}\", so wait for the plan's limit to reset, or switch models "
                           "in settings.yaml")
            raise
        except NotSignedIn:
            raise
        except ProgramError as error:
            failure = error
        finally:
            _slots[spec.provider].release()
        if tried is not None:
            tried.spent(failure.usage or read)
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
        if schema is not None:
            system += ("\n\n# Your reply\n\nReply with one JSON object that fits this JSON Schema, and nothing else: no "
                       f"text or code fence around it.\n\n{json.dumps(schema)}")
        (folder / "system.md").write_text(system, encoding="utf-8")
        if spec.effort:
            argv += ["--effort", spec.effort]
        return argv, prompt
    (folder / "instructions.md").write_text(system, encoding="utf-8")
    argv = [program, "exec", "--json", "--ephemeral", "--skip-git-repo-check", "--ignore-rules", "--ignore-user-config",
            "-s", "read-only", "-m", spec.model, "-c", f"model_instructions_file={json.dumps(str(folder / 'instructions.md'))}",
            "-c", 'web_search="disabled"', "-c", "mcp_servers={}", "-c", "project_doc_max_bytes=0"]
    for feature in ("shell_tool", "apps", "plugins", "skill_search", "tool_suggest", "sleep_tool"):
        argv += ["--disable", feature]
    if spec.effort:
        argv += ["-c", f"model_reasoning_effort={json.dumps(spec.effort)}"]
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


def _claude(done: subprocess.CompletedProcess[str], schema: Mapping[str, Any] | None, env: Mapping[str, str],
            tries: int) -> Reply:
    """A call's reply, `tries` the tries it is, this one included."""
    try:
        out = json.loads(done.stdout)
    except ValueError:
        raise ProgramError(f"claude failed: {_said(done.stderr or done.stdout, env)}") from None
    if not isinstance(out, dict):
        raise ProgramError("claude gave a reply that is not a JSON object: ask again, or report it")
    if out.get("is_error") or out.get("subtype") not in ("success", None):
        said = _said(str(out.get("result") or out.get("subtype") or done.stderr), env)
        if out.get("api_error") == "usage_limit_reached":
            raise PlanLimited(said)
        if out.get("api_error") in ("no_credential", "token_revoked") or out.get("api_error_status") == 401:
            raise NotSignedIn(f"claude is not signed in ({said}): {PROVIDERS['claude-code'].login}")
        raise ProgramError(f"claude failed: {said}")
    u = out.get("usage") or {}
    cached, written = int(u.get("cache_read_input_tokens") or 0), int(u.get("cache_creation_input_tokens") or 0)
    usage = TokenCount(int(u.get("input_tokens") or 0) + cached + written, int(u.get("output_tokens") or 0), cached,
                       written)
    text = str(out.get("result") or "")
    if schema is None:
        return Reply(text, None, usage)
    import jsonschema  # here, not at the top: it adds 40 ms to the start of every command

    try:
        data = json.loads(text[text.find("{"):text.rfind("}") + 1])  # its one object, past a preface or a code fence
        jsonschema.validate(data, schema)
    except (ValueError, jsonschema.ValidationError):
        raise ProgramError(f"claude's reply couldn't be read after {tries} {'tries' if tries > 1 else 'try'}: run it "
                           "again, or report it if it keeps happening", usage) from None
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
        said = _said(errors[-1] if errors else done.stderr, env)
        raise PlanLimited(said, "Codex") if said.startswith(CODEX_LIMIT) else ProgramError(f"codex failed: {said}")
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
