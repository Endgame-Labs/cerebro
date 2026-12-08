"""Model calls through a gateway: the `providers:` block of `settings.yaml`.

`base_url` and `headers` at the top of the block apply to every provider, and a provider's own block, such as
`fireworks:`, overrides them. A `base_url` swaps the scheme and host of each URL Cerebro calls for that provider and
keeps the provider's own path; with one set, the provider's key is optional, and `NO_KEY` is sent where a library
insists on one. A header's value is text, `{ secret: name }`, read from the secrets store when a call is made, or a
mapping of text values, sent as one JSON object; a provider's mapping is merged over the shared one. `{call}`,
`{agent}` and `{run}` in a value are filled on each call, and a value whose placeholder has nothing to fill is left
out. A host that refuses a call with a status in `STOP`, a refused key or payment due, stops that host for the pass: no
call bound for it starts until the next, and calls to other hosts go on. A gateway's host carries every provider routed
to it. An agent run's refusal stops the provider's own host too, as does a credit or spend limit the provider says is
spent. Any other refusal fails that call alone.
"""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, tzinfo
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx

from .budget import CallRefused
from .errors import CerebroError
from .models import PROVIDERS, ModelSpec, advice_for
from .secrets import SecretsError, check_name
from .shown import shown

__all__ = ["HOSTED", "NO_KEY", "SETTINGS_KEYS", "STOP", "Gateway", "ProvidersError", "Route", "calls_go_to", "read_providers",
           "route_lines"]

NO_KEY = "unused"  # the key sent through a gateway that holds the provider's key itself
STOP = (401, 402, 403)  # a refused key or payment due, which every later call meets: a 400 is one bad request
SPENT = "add credit or raise your spend limit at the provider"
EXAMPLE = "http://gateway.example.internal:8769"
PLACES = ("call", "agent", "run")
TOKEN = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")  # a header name, as HTTP spells one
LINE = re.compile(r"[\t\x20-\x7e]*")  # a header's value as every HTTP client sends it: one line of ASCII
HOSTED = [name for name, p in PROVIDERS.items() if not p.program]  # a subscription's calls go to its program, not a host
SETTINGS_KEYS = {"providers": {"base_url": None, "headers": None,
                               **{name: {"base_url": None, "headers": None} for name in HOSTED}}}


class ProvidersError(CerebroError, ValueError):
    """A `providers:` block the workspace cannot run on."""


@dataclass(frozen=True)
class Secret:
    """A header's value kept in the secrets store, under `name`."""

    name: str


def _no_secret(name: str) -> str:
    raise SecretsError(f"the header secret {name} is read with no secrets store open: give the workspace an id")


@dataclass(frozen=True)
class Route:
    """Where one provider's calls go, and the headers they carry. An empty `base_url` keeps the provider's own host."""

    provider: str
    base_url: str = ""
    headers: Mapping[str, str | Secret | Mapping[str, str]] = field(default_factory=dict)
    secret: Callable[[str], str] = _no_secret
    stop: Callable[[str, str, str, str], None] = lambda provider, host, said, advice: None

    def url(self, own: str) -> str:
        """`own`, a URL of the provider's, on this route's host, its path kept."""
        if not self.base_url:
            return own
        base, parts = urlsplit(self.base_url), urlsplit(own)
        return urlunsplit((base.scheme, base.netloc, parts.path, parts.query, ""))

    def sent(self, call: str, agent: str = "", run: str = "") -> dict[str, str]:
        """The headers of one call: `call` names its kind, `agent` and `run` the agent run it is part of, if any."""
        filled = {"call": call, "agent": agent, "run": run}
        out: dict[str, str] = {}
        for name, value in self.headers.items():
            if isinstance(value, Secret):
                out[name] = self.secret(value.name)
            elif isinstance(value, Mapping):
                kept = {k: v for k, v in ((k, _fill(v, filled)) for k, v in value.items()) if v is not None}
                out[name] = json.dumps(kept, separators=(",", ":"))
            elif (text := _fill(value, filled)) is not None:
                out[name] = text
        return out

    def over(self, own: Mapping[str, str], call: str) -> dict[str, str]:
        """`own`, a client's headers, with this route's sent over them, a name matched in any case as HTTP reads it: a
        header named `Authorization` replaces the key's."""
        sent = self.sent(call)
        return {**{k: v for k, v in own.items() if k.lower() not in {n.lower() for n in sent}}, **sent}

    def refused(self, status: int, call: str, own: str = "", spent: bool = False) -> bool:
        """Whether a refusal with HTTP `status` stops its host for the pass, and stop it if so: a status in `STOP`, or
        with `spent` a credit or spend limit the provider says is spent, from a gateway's host or, given `own`, the
        provider's URL, from its own."""
        host = urlsplit(self.base_url or own).netloc
        if not host or not (spent or status in STOP):
            return False
        a = "an" if self.provider[0] in "aeiou" else "a"
        advice = advice_for(status, None if self.base_url else f"the {self.provider} key") if status in STOP else SPENT
        self.stop(self.provider, host, f"{host} refused {a} {self.provider} {shown_call(call)} call with HTTP {status}",
                  advice)
        return True


def _fill(value: str, filled: Mapping[str, str]) -> str | None:
    for place, by in filled.items():
        if "{" + place + "}" in value:
            if not by:
                return None
            value = value.replace("{" + place + "}", by)
    return value


class Gateway:
    """Each provider's route, and each host that refused a call this pass, with its stop line. `clock` and `zone` time
    the stop line, as the cap's stop line is timed."""

    def __init__(self, routes: Mapping[str, Route], clock: Callable[[], datetime], zone: tzinfo,
                 secret: Callable[[str], str] = _no_secret,
                 mask: Callable[[], Callable[[str], str]] = lambda: lambda text: text):
        self.stopped: dict[str, CallRefused] = {}  # each host and port that refused a call this pass, and its refusal
        self.mask = mask  # what a plan's program said of its sign-in is masked of
        self.asked: set[str] = set()  # each plan whose program was asked this pass whether it is ready
        self._asking = threading.Lock()
        self.clock, self.zone = clock, zone
        self.routes = {name: Route(name, route.base_url, route.headers, secret, self._refuse)
                       for name, route in routes.items()}
        # the host and port each provider's calls go to: its route's, else its own, known once that host refused one
        self.hosts = {name: urlsplit(route.base_url).netloc for name, route in self.routes.items() if route.base_url}

    def route(self, provider: str) -> Route:
        return self.routes.get(provider) or Route(provider, stop=self._refuse)

    def _refuse(self, provider: str, host: str, said: str, advice: str) -> None:
        at = self.clock().astimezone(self.zone).strftime("%H:%M %Z")
        self.hosts[provider] = host
        self.stopped.setdefault(host, CallRefused(f"Model calls stopped: {said} at {at}. Nothing more goes to {host} "
                                                  f"this pass: {advice}, and the next pass tries again.", said))

    def refused_at(self, url: str, status: int, call: str) -> None:
        """Stop the pass when the host of `url`, a route's, refused a call with a status in `STOP`, for a caller that
        knows the call's URL alone."""
        def origin(of: str) -> tuple[str, str, int | None]:
            found = httpx.URL(of)
            return found.scheme, found.host, found.port

        route = next((r for r in self.routes.values() if r.base_url and origin(r.base_url) == origin(url)), None)
        if status in STOP and route is not None:
            host = urlsplit(route.base_url).netloc
            self._refuse(route.provider, host, f"{host} refused a {call} call with HTTP {status}",
                         advice_for(status, None))

    def new_pass(self) -> None:
        """Forget each refusal and each plan's readiness: a pass asks again."""
        self.stopped.clear()
        self.asked.clear()

    def _ready(self, provider: str) -> None:
        """Stop a plan's program for the pass, as a plan's limit does, when `status` would say it is not ready: missing,
        not signed in, signed in by API key, or not saying. Asked once a pass, before its first call."""
        from . import subscription

        with self._asking:
            if provider in self.asked or subscription.BLOCKED:
                return
            for line in subscription.unready([ModelSpec(provider, "")], self.mask()):
                host = self.hosts[provider] = PROVIDERS[provider].program
                self.stopped.setdefault(host, CallRefused(f"Model calls stopped: {line}. Nothing more goes to {host} "
                                                          "this pass, and the next pass tries again.", line))
            self.asked.add(provider)

    def check(self, provider: str = "", url: str = "") -> None:
        """Refuse a call before it starts when the host it is bound for, `url`'s, else `provider`'s, refused one this
        pass, or when it is a plan whose program is not ready."""
        if provider in PROVIDERS and PROVIDERS[provider].program and provider not in self.asked:
            self._ready(provider)
        if (refused := self.stopped.get(urlsplit(url).netloc if url else self.hosts.get(provider, ""))) is not None:
            raise CallRefused(str(refused), refused.said)


def shown_call(call: str) -> str:
    """A call's name as a person reads it: `agent run`, where a header carries `agent_run`."""
    return call.replace("_", " ")


def calls_go_to(settings: Mapping[str, Any]) -> dict[str, list[str]]:
    """Each host model calls go to that is not a provider's own, with the providers sent there: a provider's own
    `base_url`, else the shared one, as the file writes it. Read as text and never refused, for `status` and for what
    trusting a workspace would allow."""
    block = settings.get("providers")
    if not isinstance(block, dict):
        return {}
    out: dict[str, list[str]] = {}
    for name in HOSTED:
        own = block.get(name)
        url = own.get("base_url") if isinstance(own, dict) and own.get("base_url") is not None else block.get("base_url")
        if url is not None:
            out.setdefault(str(url), []).append(name)
    return out


def route_lines(settings: Mapping[str, Any]) -> list[str]:
    """One line for each host of `calls_go_to`, after its label."""
    by = calls_go_to(settings)
    return [f"{', '.join(names)} calls go to {shown(url, 200)}" for url, names in by.items()]


def read_providers(settings: Mapping[str, Any]) -> dict[str, Route]:
    """Each provider's route from the `providers:` block, for the providers it changes. Refused in one line that names
    the key: a `base_url` that is not a scheme and a host, a header that is not text, a secret or a mapping of text."""
    block = settings.get("providers")
    if block is None:
        return {}
    if not isinstance(block, dict):
        raise ProvidersError(f"settings.yaml providers is not a map: write base_url and headers under it, as "
                             f"base_url: {EXAMPLE}")
    base = _base(block.get("base_url"), "providers.base_url")
    shared = _headers(block.get("headers"), "providers.headers")
    routes = {}
    for name in HOSTED:
        own = block.get(name)
        if own is not None and not isinstance(own, dict):
            raise ProvidersError(f"settings.yaml providers.{name} is not a map: write base_url or headers under it")
        own = own or {}
        url = _base(own.get("base_url"), f"providers.{name}.base_url") or base
        headers = dict(shared)
        for header, value in _headers(own.get("headers"), f"providers.{name}.headers").items():
            below = headers.get(header)
            both = isinstance(value, Mapping) and isinstance(below, Mapping)
            headers[header] = {**below, **value} if both else value  # type: ignore[dict-item]
        if url or headers:
            routes[name] = Route(name, url, headers)
    return routes


def _base(value: Any, where: str) -> str:
    if value is None:
        return ""
    try:
        parts = urlsplit(value) if isinstance(value, str) else None
        _ = parts and parts.port  # a port out of range is refused here, not on each call
    except ValueError:
        parts = None
    if parts is None or parts.scheme not in ("http", "https") or not parts.hostname or parts.path not in ("", "/") \
            or parts.query or parts.fragment or parts.username is not None:
        raise ProvidersError(f"settings.yaml {where} is {_said(value)}: write a scheme and a host alone, as {EXAMPLE}: "
                             "each call keeps its provider's own path")
    return urlunsplit((parts.scheme, parts.netloc, "", "", ""))


def _headers(value: Any, where: str) -> dict[str, str | Secret | Mapping[str, str]]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ProvidersError(f"settings.yaml {where} is not a map: write each header's name and its value under it")
    out: dict[str, str | Secret | Mapping[str, str]] = {}
    for name, given in value.items():
        at = f"{where}.{name}"
        if not isinstance(name, str) or not TOKEN.fullmatch(name):
            raise ProvidersError(f"settings.yaml {where} has the header {_said(name)}, which is no header name: use "
                                 "letters, digits and -, as X-Example-Context")
        if isinstance(given, dict) and list(given) == ["secret"]:
            try:
                out[name] = Secret(check_name(str(given["secret"])))
            except SecretsError as error:
                raise ProvidersError(f"settings.yaml {at}.secret: {error}") from None
        elif isinstance(given, dict):
            for key, text in given.items():
                if not isinstance(key, str) or not isinstance(text, str):
                    fix = f"write it in quotes, as {key}: \"{text}\"" if isinstance(text, (int, float)) else \
                        "write one text value"
                    raise ProvidersError(f"settings.yaml {at}.{key} is {_said(text)}, which is not text: a mapping is "
                                         f"sent as JSON of text values, so {fix}")
            out[name] = dict(given)
        elif isinstance(given, str) and LINE.fullmatch(given):
            out[name] = given
        elif isinstance(given, str):
            raise ProvidersError(f"settings.yaml {at} holds a line break or a letter outside ASCII, which no header "
                                 "value can: write one line of ASCII, or a mapping, which is sent as JSON")
        else:
            raise ProvidersError(f"settings.yaml {at} is {_said(given)}: write text, a mapping of text values, or "
                                 "{ secret: name } for a value the secrets store keeps")
    return out


def _said(value: Any) -> str:
    if isinstance(value, dict):
        return "a map"
    if isinstance(value, list):
        return "a list"
    if value is None:
        return "empty"
    return shown(json.dumps(value) if isinstance(value, bool) else value, 80)
