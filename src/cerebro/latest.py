"""Whether a newer Cerebro is out, from GitHub's latest release, asked at most once a day on this machine.

The answer is kept with when it was asked in `<config>/cerebro/latest.json`, beside `trusted.json`. The request carries
a `cerebro/<version>` user agent and nothing of a workspace or the person. `status` waits for it at most the 2 seconds
it may take, once a day, and a check that fails, for no network or any other reason, says nothing.
`CEREBRO_NO_UPDATE_CHECK=1` turns the check and its line off.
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
VERSION = re.compile(r"[0-9]{1,6}(\.[0-9]{1,6}){1,3}")  # a release's version: N.N, N.N.N or N.N.N.N, in ASCII


def off() -> bool:
    """Whether the check is turned off: any value of `CEREBRO_NO_UPDATE_CHECK` but empty or 0."""
    return os.environ.get(OFF, "").strip() not in ("", "0")


def cache() -> Path:
    return secrets_dir().parent / "latest.json"


def fetch() -> str:
    """The latest release's version, its tag with no leading v. A tag that is not a version is no answer, so nothing
    else of the reply, such as a link, is ever kept or printed."""
    reply = httpx.get(URL, headers={"User-Agent": f"cerebro/{__version__}"}, timeout=TIMEOUT)
    reply.raise_for_status()
    version = str(reply.json()["tag_name"]).removeprefix("v")
    if not VERSION.fullmatch(version):
        raise ValueError("the latest release's tag is no version")
    return version


def known() -> dict[str, Any]:
    """What the last check kept: when one was `tried`, and when one `checked` and the `version` it found. A cache that
    does not read, by hand, by a write cut short or by an older build that kept a version that is none, is none."""
    with contextlib.suppress(Exception):
        kept = json.loads(cache().read_text())
        times, version = (kept["tried"], kept.get("checked", 0)), kept.get("version", "")
        if all(isinstance(t, int | float) and 0 <= t <= time.time() for t in times) and isinstance(version, str) \
                and (version == "" or VERSION.fullmatch(version)):
            return kept
    return {}


def check() -> None:
    """Ask, and keep when it was tried. Only an answer moves `checked` and the version. A failed try says nothing."""
    kept = known()
    kept["tried"] = time.time()
    _keep(kept)  # first, so a check that hangs past the end of its command is still the day's one try
    with contextlib.suppress(Exception):  # offline, or any other failure
        kept |= {"version": fetch(), "checked": kept["tried"]}
        _keep(kept)


def _keep(kept: dict[str, Any]) -> None:
    with contextlib.suppress(Exception):  # a cache that cannot be written is tried again next time
        make_folder(cache().parent)
        write_file(cache(), json.dumps(kept))


def stale() -> bool:
    return time.time() - known().get("tried", 0) >= DAY


def refresh() -> Callable[[], None]:
    """When the last try is a day old, check in a daemon thread. Gives what waits for that check to keep its answer,
    for at most what is left of `TIMEOUT`, as a command ends."""
    if off() or not stale():
        return lambda: None
    began = time.monotonic()
    checking = threading.Thread(target=check, name="cerebro-latest", daemon=True)
    checking.start()
    return lambda: checking.join(max(0.0, began + TIMEOUT - time.monotonic()))


def notice() -> str:
    """The line that says a newer release is out, or "" when none is known to be."""
    found = known().get("version")
    if off() or not _newer(found, __version__):
        return ""
    return f"cerebro {found} is out, you have {__version__}: install it from {PAGE}, then run cerebro upgrade"


def _newer(found: Any, have: str) -> bool:
    """Whether release `found` comes after `have`, each a version. A `dev` tree is never behind."""
    if not all(isinstance(v, str) and VERSION.fullmatch(v) for v in (found, have)):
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
