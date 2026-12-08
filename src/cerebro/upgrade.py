"""`cerebro upgrade`: bring a workspace an older Cerebro made forward to this one, after a backup that undoes it.

An upgrade takes the store's own layout steps, then Cerebro's data steps, then rewrites the workspace's files, and
records this Cerebro's release in the store. Before it changes anything it backs up, under
`.cerebro/backups/<from>-<time>/`, the store through its `backup`, Factoid's store and index, each file it writes,
and a manifest of each file's fingerprint before and after it and of the store's place in its history. An upgrade
stopped part way is finished by the next from that same backup. `--undo` puts back the latest backup, but only while
every file it wrote is as it left it and nothing came into the store since.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import shutil
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .agent import retired_dropped
from .errors import CerebroError
from .facts import STATE as FACTOID
from .private import make_file, make_folder, write_file
from .project import read_settings, retired_settings_dropped
from .runner import _free
from .scaffold import TEMPLATES, _bundled_files, _rewrite, templates
from .store import Store, behind_line, open_store, release

__all__ = ["UpgradeError", "undo", "upgrade"]

BACKUPS = Path(".cerebro") / "backups"
UPGRADE = Path(".cerebro") / "upgrade"  # this release's copies of the files a person changed, to merge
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
    copies: dict[str, str] = field(default_factory=dict)  # by path, this release's copies for a merge: never undone
    listed: list[str] = field(default_factory=list)  # what is left for the person, said and not done
    record: bool = False
    guessed: bool = False  # whether the store records no release, so each changed file has the nearest past base


def fingerprint(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _even(text: str) -> str:
    """The fingerprint a template file is told by, its line endings and trailing blanks evened out, so an untouched
    file an editor saved again is never taken as one a person changed."""
    lines = text.replace("\r\n", "\n").split("\n")
    return hashlib.sha256("\n".join(line.rstrip() for line in lines).rstrip().encode("utf-8")).hexdigest()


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
    _templates(root, held, plan)
    plan.data = [step for step in DATA_STEPS if held is None or (release(step[0]) or ()) > (release(held) or ())]
    plan.record = held != _ours()
    plan.files += _retired(root, {change.path for change in plan.files})
    return plan


def _template_texts() -> dict[str, dict[str, str]]:
    """The files of each template as this release lays them down, by the path each takes in a workspace: `base`, which
    every workspace gets, then each template's own."""
    base = {path: text.read_text(encoding="utf-8") for path, text in _bundled_files(None).items()}
    return {"base": base, **{name: {path: text.read_text(encoding="utf-8") for path, text in
                                    _bundled_files(name).items() if path not in base} for name in templates()}}


def _templates(root: Path, held: str | None, plan: Plan) -> None:
    """Add to `plan` the changes that bring each template file a person never changed to this release's, and the
    lines and copies for each file a person changed that this release changed too. A changed file is set beside the
    text it came from: the one the release the store records laid down, else the past text nearest to it, the older
    on a tie, so a change this release made is listed rather than missed."""
    history = json.loads((TEMPLATES / "history.json").read_text(encoding="utf-8"))
    texts, releases, new = history["texts"], history["releases"], _template_texts()
    order = sorted(releases, key=lambda name: release(name) or ())
    past: dict[str, list[tuple[str, str]]] = {}  # each path's text in each release, the oldest first
    for name in order:
        for files in releases[name].values():
            for path, sha in files.items():
                past.setdefault(path, []).append((name, texts[sha]))
    known = {path: {_even(text) for _, text in kept} for path, kept in past.items()}  # every text a release wrote
    if held in releases:
        past = {path: [(held, text) for name, text in kept if name == held] for path, kept in past.items()}
    for files in new.values():
        for path, text in files.items():
            known.setdefault(path, set()).add(_even(text))
    have = {path: (root / path).read_text(encoding="utf-8") if (root / path).is_file() else None for path in known}
    used = [name for name in new if name == "base" or any(have[path] is not None and _even(have[path]) in known[path]
                                                         for path in new[name])]
    plan.guessed = held is None
    for name in used:
        for path in sorted(set(new[name]) | {p for kept in releases.values() for p in kept.get(name, {})}):
            mine, after = have[path], new[name].get(path)
            if mine is not None and _even(mine) == (after and _even(after)):
                continue
            if mine is None or _even(mine) in known[path]:
                if mine is not None or (after is not None and not past.get(path)):  # else a file the person removed
                    said = "added, new in this release" if mine is None else \
                        "removed, as this release has no such file" if after is None else "replaced with this release's"
                    plan.files.append(Change(path, after, f"template  {path}: {said}, since you had not changed it"))
                continue
            base, before = min(past.get(path, []), key=lambda kept: _apart(kept[1], mine), default=(None, None))
            if after != before:
                old = {p: texts[sha] for p, sha in releases[base].get(name, {}).items()} if base else {}
                plan.listed += _edited(path, base or "none", before, after, old, new[name], plan.copies)
    if plan.listed:
        plan.listed.append("merge     your coding agent can merge each new copy into your file and keep your changes: "
                           "AGENTS.md says how")


def _apart(text: str, other: str) -> int:
    """How many lines differ between two texts, their line endings and trailing blanks evened out."""
    lines = [[line.rstrip() for line in t.replace("\r\n", "\n").rstrip().split("\n")] for t in (text, other)]
    return sum(max(i2 - i1, j2 - j1) for tag, i1, i2, j1, j2 in
               difflib.SequenceMatcher(None, *lines, autojunk=False).get_opcodes() if tag != "equal")


def _edited(path: str, since: str, before: str | None, after: str | None, old: dict[str, str], new: dict[str, str],
            copies: dict[str, str]) -> list[str]:
    """The lines for a file a person changed that this release changed too, and a copy of it as the release before
    had it and as this one has it, with every file of its agent's folder, for the person's coding agent to merge."""
    folder = "/".join(path.split("/")[:2]) + "/" if path.startswith("agents/") else path
    into = UPGRADE / _ours()
    for side, files in (("base", old), ("new", new)):
        copies.update({f"{into}/{side}/{each}": text for each, text in files.items()
                       if each == path or each.startswith(folder)})
    diff = difflib.unified_diff((before or "").splitlines(), (after or "").splitlines(), f"{since}/{path}",
                                f"{_ours()}/{path}", lineterm="")
    new_copy = f"{into}/new/{path}" if after is not None else "none: this release removed it"
    old_copy = f"{into}/base/{path}" if before is not None else "none: the release before had no such file"
    said = f"edited    {path}: you changed it, and so did this release, so it is left as you had it. The release's change:"
    return [said, *(f"            {line}" for line in diff), f"          new copy  {new_copy}",
            f"          old copy  {old_copy}"]


def _retired(root: Path, taken: set[str]) -> list[Change]:
    """A change for each file, but those in `taken`, that still says a key this Cerebro no longer reads."""
    files: list[tuple[str, Callable[[str], tuple[str, list[str]]]]] = [("settings.yaml", retired_settings_dropped)]
    files += [(path.relative_to(root).as_posix(), retired_dropped) for path in sorted((root / "agents").rglob("*.md"))]
    out = []
    for rel, drop in files:
        if rel in taken or not (root / rel).is_file():
            continue
        before = (root / rel).read_text(encoding="utf-8", newline="")
        after, keys = drop(before)
        if after != before:
            out.append(Change(rel, after, f"keys      {rel}: deleted {', '.join(keys)}, which this Cerebro no longer "
                                          "reads"))
    return out


def _said(plan: Plan, folder: Path) -> list[str]:
    lines = [f"backup    {folder}/"]
    if plan.guessed:
        lines.append("from      the store records no release, so each file you changed is set beside the past "
                     "release's text nearest to it, the older one on a tie")
    lines += [f"store     {line}" for line in plan.layout]
    lines += [f"data      {line}" for _, line, _ in plan.data]
    lines += [change.line for change in plan.files] + plan.listed
    return lines


def _latest(root: Path) -> Path | None:
    """The folder of the latest backup, which holds a manifest."""
    found = sorted((root / BACKUPS).glob("*/manifest.json"), key=lambda p: p.parent.name.rsplit("-", 2)[-2:])
    return found[-1].parent if found else None


def _manifest(folder: Path) -> dict[str, Any]:
    return dict(json.loads((folder / "manifest.json").read_text(encoding="utf-8")))


def _kept(folder: Path, manifest: dict[str, Any]) -> None:
    write_file(folder / "manifest.json", json.dumps(manifest, indent=2) + "\n")


def _put_back(root: Path, folder: Path, manifest: dict[str, Any], what: str) -> None:
    """Put each file the upgrade of `manifest` wrote back as the backup in `folder` holds it. Refused, with nothing
    changed, while one is neither as the upgrade found it nor as it left it."""
    for rel, kept in manifest["files"].items():
        if fingerprint(root / rel) not in (kept["before"], kept["after"]):
            raise UpgradeError(f"{rel} changed since the upgrade, so nothing was {what}: put it back as the upgrade "
                               "left it, or move your copy aside, then try again")
    for rel, kept in manifest["files"].items():
        if kept["before"] is None:
            (root / rel).unlink(missing_ok=True)
        elif fingerprint(root / rel) != kept["before"]:
            make_folder((root / rel).parent)
            shutil.copyfile(folder / "files" / rel, root / rel)


def upgrade(root: Path, *, dry_run: bool = False, now: Callable[[], datetime] = datetime.now) -> list[str]:
    """Upgrade the workspace at `root`, or with `dry_run` say what that would do and change nothing. An upgrade a
    kill stopped part way is finished from its own backup. Gives the lines it says."""
    _refuse_running(root)
    store = open_store(root, read_settings(root))
    try:
        if (line := behind_line(store, _ours())) and not store.layout_steps():
            raise UpgradeError(line)
        folder = _latest(root)
        manifest = _manifest(folder) if folder is not None else {}
        if manifest.get("done", True):
            folder, manifest = None, {}
        elif dry_run:
            return [(f"stopped   the upgrade backed up in {folder.relative_to(root)}/ stopped part way: cerebro "
                     "upgrade finishes it, and cerebro upgrade --undo puts it back")]
        else:
            _put_back(root, folder, manifest, "finished")
        plan = _planned(root, store)
        if not (plan.layout or plan.data or plan.files or plan.copies or plan.record):
            return [f"current   this workspace holds Cerebro {_ours()}'s data already: nothing to upgrade", *plan.listed]
        if type(store).backup is Store.backup or type(store).restore is Store.restore:
            raise UpgradeError(f"the store ({type(store).__name__}) has no backup and restore, so cerebro upgrade "
                               "changes nothing: give its class both, as the Store contract asks")
        folder = folder or root / BACKUPS / f"{plan.since}-{now():%Y%m%d-%H%M%S}"
        done = f"upgraded  from {plan.since} to {_ours()}" if release(plan.since) and plan.since != _ours() \
            else f"upgraded  to {_ours()}"
        lines = _said(plan, folder.relative_to(root))
        if dry_run:
            return [*lines, "dry run   nothing was changed: run cerebro upgrade to make these changes"]
        manifest = _backup(root, folder, store, plan, manifest)
        store.migrate_layout()
        for _, _, step in plan.data:
            step(store)
        for change in plan.files:
            _write(root / change.path, change.text)
        for path, text in plan.copies.items():
            _write(root / path, text)
        store.record_version(_ours())
        _kept(folder, {**manifest, "done": True, "cursor": store.cursor()})
    finally:
        store.close()
    return [*lines, done, "undo      cerebro upgrade --undo puts it all back as it was"]


def _backup(root: Path, folder: Path, store: Store, plan: Plan, manifest: dict[str, Any]) -> dict[str, Any]:
    """Back up what the upgrade changes, before any of it changes, and give the manifest, kept as not done. An
    upgrade finished from its own backup keeps that backup, and adds only the files it did not hold."""
    if not manifest:
        make_folder(folder)
        store.backup(folder / "store")
        for name in FACTOID_FILES:
            if (root / FACTOID / name).is_file():
                _copy_db(root / FACTOID / name, folder / "factoid" / name)
        manifest = {"from": plan.since, "to": _ours(), "done": False, "cursor": store.cursor(),
                    "factoid": [n for n in FACTOID_FILES if (root / FACTOID / n).is_file()], "files": {}}
    for change in plan.files:
        if change.path not in manifest["files"] and (root / change.path).is_file():
            make_folder((folder / "files" / change.path).parent)
            make_file(folder / "files" / change.path)
            shutil.copyfile(root / change.path, folder / "files" / change.path)
        after = None if change.text is None else hashlib.sha256(change.text.encode("utf-8")).hexdigest()
        manifest["files"][change.path] = {"before": manifest["files"].get(change.path, {}).get(
            "before", fingerprint(root / change.path)), "after": after}
    _kept(folder, manifest)
    return manifest


def _write(path: Path, text: str | None) -> None:
    if text is None:
        path.unlink(missing_ok=True)
    else:
        make_folder(path.parent)
        _rewrite(path, text)


def _copy_db(source: Path, target: Path) -> None:
    """Copy a SQLite file by SQLite's backup, which is whole even while another process writes it."""
    make_folder(target.parent)
    make_file(target)
    src, dst = sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True), sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()


def undo(root: Path) -> list[str]:
    """Put the workspace at `root` back as its latest upgrade found it, from that upgrade's backup, and remove the
    backup and the copies it left to merge. Refused, with nothing changed, while a file the upgrade wrote has
    changed since, or something came into the store since, which undo would lose."""
    _refuse_running(root)
    folder = _latest(root)
    if folder is None:
        raise UpgradeError(f"there is no upgrade to undo: {BACKUPS}/ holds no backup")
    manifest = _manifest(folder)
    store = open_store(root, read_settings(root))
    try:
        if store.cursor() != manifest["cursor"]:
            raise UpgradeError("the store holds what came in since the upgrade, such as a pass's records or what "
                               f"someone told it, which undo would lose, so nothing was undone. The backup stays in "
                               f"{folder.relative_to(root)}/")
        _put_back(root, folder, manifest, "undone")
        store.restore(folder / "store")
    finally:
        store.close()
    for name in FACTOID_FILES:
        if name in manifest["factoid"]:
            _copy_db(folder / "factoid" / name, root / FACTOID / name)
    shutil.rmtree(folder)
    shutil.rmtree(root / UPGRADE / manifest["to"], ignore_errors=True)
    said = [(f"undone    the upgrade from {manifest['from']} to {manifest['to']}: the store, the facts and "
             f"{len(manifest['files'])} files are as they were")]
    if release(manifest["from"]) is not None and manifest["from"] != manifest["to"]:
        said.append(f"next      this workspace needs Cerebro {manifest['from']} again: install it, or run cerebro "
                    "upgrade once more")
    return said
