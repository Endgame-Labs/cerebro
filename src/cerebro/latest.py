"""Whether a newer Cerebro is out, from GitHub's latest release, asked at most once a day on this machine.

The answer is kept with when it was asked in `<config>/cerebro/latest.json`, beside `trusted.json`. The request carries
a `cerebro/<version>` user agent and nothing of a workspace or the person. Nothing waits on it, and a check that
fails, for no network or any other reason, says nothing. `CEREBRO_NO_UPDATE_CHECK=1` turns the check and its line off.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from . import __version__
from .private import make_folder, write_file
from .secrets import secrets_dir

OFF = "CEREBRO_NO_UPDATE_CHECK"
URL = "https://api.github.com/repos/Endgame-Labs/cerebro/releases/latest"
PAGE = "https://github.com/Endgame-Labs/cerebro/releases/latest"
DAY = 24 * 60 * 60
TIMEOUT = 2.0


def off() -> bool:
    """Whether the check is turned off: any value of `CEREBRO_NO_UPDATE_CHECK` but empty or 0."""
    return os.environ.get(OFF, "").strip() not in ("", "0")


def cache() -> Path:
    return secrets_dir().parent / "latest.json"


def fetch() -> str:
    """The latest release's version, its tag with no leading v."""
    reply = httpx.get(URL, headers={"User-Agent": f"cerebro/{__version__}"}, timeout=TIMEOUT)
    reply.raise_for_status()
    return str(reply.json()["tag_name"]).removeprefix("v")


def known() -> dict[str, Any]:
    """What the last check kept, `checked` in seconds and the `version` found, or nothing when none reads."""
    try:
        kept = json.loads(cache().read_text())
        return {"checked": float(kept["checked"]), "version": kept["version"]}
    except Exception:  # noqa: BLE001 - a cache that does not read is one never written
        return {}


def check() -> None:
    """Ask, and keep the answer with the time asked. A failed ask keeps the last answer, and counts as the day's."""
    version = known().get("version")
    with contextlib.suppress(Exception):  # offline, or any other failure, says nothing
        version = fetch()
    with contextlib.suppress(Exception):  # a cache that cannot be written is asked for again next time
        make_folder(cache().parent)
        write_file(cache(), json.dumps({"checked": time.time(), "version": version}))


def stale() -> bool:
    return time.time() - known().get("checked", 0.0) >= DAY


def refresh() -> None:
    """When the last check is a day old, check in a daemon thread, for next time: nothing waits on it."""
    if not off() and stale():
        threading.Thread(target=check, name="cerebro-latest", daemon=True).start()


def notice() -> str:
    """The line that says a newer release is out, or "" when none is known to be."""
    found = known().get("version")
    if off() or not _newer(found, __version__):
        return ""
    return f"cerebro {found} is out, you have {__version__}: see {PAGE}, then run cerebro upgrade"


def _newer(found: Any, have: str) -> bool:
    """Whether release `found` comes after `have`, each dotted numbers. A `dev` tree is never behind."""
    if not all(isinstance(v, str) and re.fullmatch(r"\d+(\.\d+)*", v) for v in (found, have)):
        return False
    return tuple(map(int, found.split("."))) > tuple(map(int, have.split(".")))


def watch(say: Callable[[str], None], wait: Callable[[float], bool]) -> None:
    """Serve's check: now, then each day until `wait` says serve stopped, saying each newer release once."""
    said = ""
    while not off():
        if stale():
            check()
        if (line := notice()) and line != said:
            say(line)
            said = line
        if wait(DAY):
            return
