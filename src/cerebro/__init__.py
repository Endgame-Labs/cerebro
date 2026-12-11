"""Cerebro: a wiki your agents write and keep current, built from your sources."""

import importlib
from typing import Any

_FROM = {
    "agent": ("Agent", "AgentFileError", "Budget", "EvidenceLine"),
    "app": ("Cerebro",),
    "apps": ("App", "agent_tool", "apps_in", "evidence", "load_app", "mcp_tool"),
    "article": ("Article", "Citation", "Compilation", "Identity", "Property"),
    "caller": ("Caller",),
    "connector": ("Connector", "Listing", "Record"),
    "errors": ("CerebroError",),
    "facts": ("Extraction", "Fact", "Quote"),
    "file": ("File",),
    "lookup": ("Lookup",),
    "records": ("Decision", "Proposal"),
    "run": ("AgentRun", "Entry", "Run", "Usage"),
    "runner": ("PassResult",),
    "search": ("Hit", "Index"),
    "store": ("SQLiteIndex", "SQLiteStore", "Store", "Where"),
    "workspace": ("Workspace",),
}
_MODULE = {name: module for module, names in _FROM.items() for name in names}
__all__ = [
    "Agent",
    "AgentFileError",
    "AgentRun",
    "App",
    "Article",
    "Budget",
    "Caller",
    "Cerebro",
    "CerebroError",
    "Citation",
    "Compilation",
    "Connector",
    "Decision",
    "Entry",
    "EvidenceLine",
    "Extraction",
    "Fact",
    "File",
    "Hit",
    "Identity",
    "Index",
    "Listing",
    "Lookup",
    "PassResult",
    "Property",
    "Proposal",
    "Quote",
    "Record",
    "Run",
    "SQLiteIndex",
    "SQLiteStore",
    "Store",
    "Usage",
    "Where",
    "Workspace",
    "agent_tool",
    "apps_in",
    "evidence",
    "load_app",
    "mcp_tool",
]


def __getattr__(name: str) -> Any:
    """A name of the package's, or one of its modules, loaded when first asked for, so a command imports only what it
    runs."""
    if name == "__version__":
        from importlib import metadata

        try:
            value = metadata.version("cerebro-core")
        except metadata.PackageNotFoundError:  # run from a tree with no package record, the version is dev
            value = "dev"
    elif name in _MODULE:
        value = getattr(importlib.import_module(f".{_MODULE[name]}", __name__), name)
    else:
        missing = AttributeError(f"module {__name__!r} has no attribute {name!r}")
        if not name.isidentifier():  # "" or "a.b" names no module of the package's own
            raise missing
        try:
            value = importlib.import_module(f".{name}", __name__)
        except ModuleNotFoundError as error:
            if error.name != f"{__name__}.{name}":  # a module the submodule imports is missing: say that
                raise
            raise missing from None
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted({*globals(), *__all__})
