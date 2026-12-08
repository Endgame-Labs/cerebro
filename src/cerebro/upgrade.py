"""`cerebro upgrade`: bring a workspace an older Cerebro made forward to this one, after a backup that undoes it.

An upgrade takes the store's own layout steps, then Cerebro's data steps, then rewrites the workspace's files, and
records this Cerebro's release in the store. Before it changes anything it backs up, under
`.cerebro/backups/<from>-<time>/`, the store through its `backup`, Factoid's store and index, each file it writes,
and a manifest of each file's fingerprint before and after. `--undo` puts back the latest backup, but only while
every file it wrote is as it left it.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .agent import retired_dropped
from .errors import CerebroError
from .facts import STATE as FACTOID
from .private import make_folder
from .project import read_settings, retired_settings_dropped
from .runner import _free
from .scaffold import _rewrite
from .store import Store, behind_line, open_store, release

__all__ = ["UpgradeError", "undo", "upgrade"]

BACKUPS = Path(".cerebro") / "backups"
RETIRED = ("rendered", "latest", "collections")  # the keys of workspace files this Cerebro no longer reads
FACTOID_FILES = ("store.db", "index.db")  # Factoid's own data: its calls.db is a cache, and goes as it is

# Cerebro's data steps, each with the release that made it, the line an upgrade says of it, and the step, written
# against the store's ordinary calls so it runs on any store. A store with no release recorded takes every one, so a
# step leaves data already in its shape as it is.
DATA_STEPS: list[tuple[str, str, Callable[[Store], None]]] = []


class UpgradeError(CerebroError, ValueError):
    """An upgrade or its undo that cannot go, said before anything changed."""


@dataclass
class Change:
    """One file of the workspace an upgrade writes: its text, or None to remove it, and the line it says."""

    path: str
    text: str | None
    line: str


@dataclass
class Plan:
    """What an upgrade does, each part with the lines it says."""

    since: str  # the release the workspace was made by, as the store records it or its files say
    layout: list[str] = field(default_factory=list)
    data: list[tuple[str, str, Callable[[Store], None]]] = field(default_factory=list)
    files: list[Change] = field(default_factory=list)
    listed: list[str] = field(default_factory=list)  # what is left for the person, said and not done
    record: bool = False


def fingerprint(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _refuse_running(root: Path) -> None:
    """Refuse while another process holds the workspace, as serve does from its start and a pass while it runs."""
    if any(not _free(lock) for lock in (root / ".cerebro" / "holders").glob("*.lock")):
        raise UpgradeError("a cerebro process, such as serve, is running on this workspace: stop it, then try again")


def _ours() -> str:
    from . import __version__

    return __version__


def _planned(root: Path, store: Store) -> Plan:
    held = store.data_version()
    plan = Plan(since=held or "older", layout=store.layout_steps())
    plan.data = [step for step in DATA_STEPS if held is None or (release(step[0]) or ()) > (release(held) or ())]
    plan.record = held != _ours()
    plan.files += _retired(root, {change.path for change in plan.files})
    return plan


def _retired(root: Path, taken: set[str]) -> list[Change]:
    """A change for each file, but those in `taken`, that still says a key this Cerebro no longer reads."""
    files = [("settings.yaml", retired_settings_dropped)]
    files += [(path.relative_to(root).as_posix(), retired_dropped) for path in sorted((root / "agents").rglob("*.md"))]
    out = []
    for rel, drop in files:
        if rel in taken or not (root / rel).is_file():
            continue
        before = (root / rel).read_text(encoding="utf-8", newline="")
        if (after := drop(before)) != before:
            keys = [f"{key}:" for key in RETIRED if re.search(rf"\b{key}\s*:", before)
                    and not re.search(rf"\b{key}\s*:", after)]
            out.append(Change(rel, after, f"keys      {rel}: deleted {', '.join(keys)}, which this Cerebro no longer "
                                          "reads"))
    return out


def _said(plan: Plan, folder: Path) -> list[str]:
    lines = [f"backup    {folder}/"]
    lines += [f"store     {line}" for line in plan.layout]
    lines += [f"data      {line}" for _, line, _ in plan.data]
    lines += [change.line for change in plan.files] + plan.listed
    return lines


def upgrade(root: Path, *, dry_run: bool = False, now: Callable[[], datetime] = datetime.now) -> list[str]:
    """Upgrade the workspace at `root`, or with `dry_run` say what that would do and change nothing. Gives the lines
    it says."""
    _refuse_running(root)
    store = open_store(root, read_settings(root))
    try:
        if (line := behind_line(store, _ours())) and not store.layout_steps():
            raise UpgradeError(line)
        plan = _planned(root, store)
        if not (plan.layout or plan.data or plan.files or plan.record):
            return [f"current   this workspace holds Cerebro {_ours()}'s data already: nothing to upgrade", *plan.listed]
        if type(store).backup is Store.backup or type(store).restore is Store.restore:
            raise UpgradeError(f"the store ({type(store).__name__}) has no backup and restore, so cerebro upgrade "
                               "changes nothing: give its class both, as the Store contract asks")
        folder = BACKUPS / f"{plan.since}-{now():%Y%m%d-%H%M%S}"
        lines = _said(plan, folder) + [f"upgraded  from {plan.since} to {_ours()}"]
        if dry_run:
            return [*lines[:-1], "dry run   nothing was changed: run cerebro upgrade to make these changes"]
        _backup(root, root / folder, store, plan)
        store.migrate_layout()
        for _, _, step in plan.data:
            step(store)
        _write(root, root / folder, plan)
        store.record_version(_ours())
    finally:
        store.close()
    return [*lines, "undo      cerebro upgrade --undo puts it all back as it was"]


def _backup(root: Path, folder: Path, store: Store, plan: Plan) -> None:
    """Back up what the upgrade changes, before any of it changes."""
    make_folder(folder)
    store.backup(folder / "store")
    for name in FACTOID_FILES:
        if (root / FACTOID / name).is_file():
            _copy_db(root / FACTOID / name, folder / "factoid" / name)
    for change in plan.files:
        if (root / change.path).is_file():
            (folder / "files" / change.path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root / change.path, folder / "files" / change.path)
    manifest = {"from": plan.since, "to": _ours(), "factoid": [n for n in FACTOID_FILES if (root / FACTOID / n).is_file()],
                "files": {c.path: {"before": fingerprint(root / c.path)} for c in plan.files}}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def _write(root: Path, folder: Path, plan: Plan) -> None:
    """Write each file of `plan`, and the fingerprint each has after into the manifest."""
    for change in plan.files:
        path = root / change.path
        if change.text is None:
            path.unlink(missing_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            _rewrite(path, change.text)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    for rel, kept in manifest["files"].items():
        kept["after"] = fingerprint(root / rel)
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def _copy_db(source: Path, target: Path) -> None:
    """Copy a SQLite file by SQLite's backup, which is whole even while another process writes it."""
    target.parent.mkdir(parents=True, exist_ok=True)
    src, dst = sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True), sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()


def undo(root: Path) -> list[str]:
    """Put the workspace at `root` back as its latest upgrade found it, from that upgrade's backup, and remove the
    backup. Refused, with nothing changed, while a file the upgrade wrote has changed since."""
    _refuse_running(root)
    found = sorted((root / BACKUPS).glob("*/manifest.json"), key=lambda p: p.parent.name.rsplit("-", 2)[-2:])
    if not found:
        raise UpgradeError(f"there is no upgrade to undo: {BACKUPS}/ holds no backup")
    folder = found[-1].parent
    manifest = json.loads(found[-1].read_text(encoding="utf-8"))
    for rel, kept in manifest["files"].items():
        if fingerprint(root / rel) != kept.get("after"):
            raise UpgradeError(f"{rel} changed since the upgrade, so nothing was undone: put it back as the upgrade "
                               "left it, or move your copy aside, then try again")
    store = open_store(root, read_settings(root))
    try:
        store.restore(folder / "store")
    finally:
        store.close()
    for name in FACTOID_FILES:
        if name in manifest["factoid"]:
            _copy_db(folder / "factoid" / name, root / FACTOID / name)
    for rel, kept in manifest["files"].items():
        if kept["before"] is None:
            (root / rel).unlink(missing_ok=True)
        else:
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(folder / "files" / rel, root / rel)
    shutil.rmtree(folder)
    said = [(f"undone    the upgrade from {manifest['from']} to {manifest['to']}: the store, the facts and "
             f"{len(manifest['files'])} files are as they were")]
    if release(manifest["from"]) is not None:
        said.append(f"next      this workspace needs Cerebro {manifest['from']} again: install it, or run cerebro "
                    "upgrade once more")
    return said
