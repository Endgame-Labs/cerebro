"""Connectors, one module per kind of source. Each passes the `Connector` suite. `CONNECTORS` is the one table of
the kinds the app builds a connector for, each with its class: the app builds each kind with its class's `build`,
and a merge reads the identity keys each class declares. A caller still hands the kinds it builds to
`cerebro.source.load_sources`. `KINDS` gives each kind's module, which declares the keys of a source file its kind
reads as `SOURCE_KEYS`, the keys of a `select:` entry as `SELECT_KEYS`, and as `REFUSED_KEYS` a reason for a key it
refuses where a plain refusal would not say enough. Both import a kind's module the first time its entry is read, so
a command loads only the connectors it uses."""

from __future__ import annotations

import importlib
from collections.abc import Callable, Iterator, Mapping
from types import ModuleType
from typing import Any

from ..connector import Connector

__all__ = ["CONNECTORS", "KINDS"]

_WHERE = {
    "files": ("files", "FilesConnector"), "calendar": ("calendar", "CalendarConnector"),
    "database": ("database", "DatabaseConnector"), "github": ("github", "GithubConnector"),
    "gmail": ("gmail", "GmailConnector"), "gong": ("gong", "GongConnector"), "granola": ("granola", "GranolaConnector"),
    "linear": ("linear", "LinearConnector"), "mcp": ("mcp_source", "McpSource"),
    "salesforce": ("salesforce", "SalesforceConnector"), "slack": ("slack", "SlackConnector")}


class _Loaded(Mapping[str, Any]):
    def __init__(self, value: Callable[[ModuleType, str], Any]) -> None:
        self._value = value

    def __getitem__(self, kind: str) -> Any:
        module, name = _WHERE[kind]
        return self._value(importlib.import_module(f"{__name__}.{module}"), name)

    def __contains__(self, kind: object) -> bool:
        return kind in _WHERE

    def __iter__(self) -> Iterator[str]:
        return iter(_WHERE)

    def __len__(self) -> int:
        return len(_WHERE)


CONNECTORS: Mapping[str, type[Connector]] = _Loaded(getattr)
KINDS: Mapping[str, ModuleType] = _Loaded(lambda module, _: module)
