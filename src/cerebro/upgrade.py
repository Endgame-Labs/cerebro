"""`cerebro upgrade`: bring a workspace's template files forward to this release, after a backup that undoes it.

An upgrade takes the store's own layout steps, if it has any, then replaces each template file the person never
changed with this release's, and records this release in the store. A file they changed that the release changed too
is left as it is, with the release's copies beside it for their coding agent to merge. What loading still says of a
file, such as a key this release no longer reads, is listed for them to act on.

Before it changes anything it backs up, under `.cerebro/backups/<from>-<time>/`, the store through its `backup`,
Factoid's store and index, each file it writes, and a manifest of each file's fingerprint before and after it and
of the store's place in its history. An upgrade stopped part way is finished by the next from that same backup.
`--undo` puts back the latest backup, but only while every file it wrote is as it left it and nothing came into the
store since.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import shutil
import sqlite3
import uuid
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from .clock import system_clock
from .errors import CerebroError
from .facts import STATE as FACTOID
from .lookup import REQUESTS
from .private import UPGRADE_LOCK, held_from_upgrade, make_file, make_folder, owner_only, write_file
from .project import load, read_settings
from .runner import LEASE, READERS, SERVING, _gone, _held_by, _Reader
from .scaffold import TEMPLATES, _bundled_files, _rewrite, templates
from .store import RELEASE, Store, behind_line, open_store, release
from .tokens import USED

__all__ = ["UpgradeError", "undo", "upgrade"]

BACKUPS = Path(".cerebro") / "backups"
UPGRADE = Path(".cerebro") / "upgrade"  # this release's copies of the files a person changed, to merge
FACTOID_FILES = ("store.db", "store.db-wal", "index.db", "index.db-wal")  # its calls.db is a cache, and goes as it is


RUNNING = "a cerebro process, such as serve, is running on this workspace: stop it, then try again"
SAID = {"replaced": "unchanged by you", "added": "new in this release",
        "removed": "gone from this release, and unchanged by you"}  # why each change was made


class UpgradeError(CerebroError, ValueError):
    """An upgrade or its undo that cannot go, said before anything changed."""


@dataclass
class Change:
    """One file of the workspace an upgrade writes: its text, or None to remove it, and how it is said."""

    path: str
    text: str | None
    how: str  # replaced, added or removed


@dataclass
class Plan:
    """What an upgrade does."""

    since: str  # the release the store records, or older
    layout: list[str] = field(default_factory=list)
    files: list[Change] = field(default_factory=list)
    copies: dict[str, str] = field(default_factory=dict)  # by path, this release's copies for a merge: never undone
    merge: list[str] = field(default_factory=list)  # the files a person changed that this release changed too
    detail: list[str] = field(default_factory=list)  # a dry run's lines for each of those, with the release's diff
    record: bool = False


def fingerprint(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _even(text: str) -> str:
    """The fingerprint a template file is told by, its byte order mark, line endings and trailing blanks evened out,
    so an untouched file an editor saved again is never taken as one a person changed."""
    lines = text.removeprefix("\ufeff").replace("\r\n", "\n").split("\n")
    return hashlib.sha256("\n".join(line.rstrip() for line in lines).rstrip().encode("utf-8")).hexdigest()


def _leases(root: Path) -> list[str]:
    """The keys of the leases a process using the workspace holds: serve's from its start, and a pass's on the sources
    and on each agent it runs, on this machine or another that shares the store."""
    agents = [p.relative_to(root / "agents").with_suffix("").as_posix() for p in (root / "agents").rglob("*.md")]
    return [f"lease:{id}" for id in [SERVING.id, _Reader().id, *agents]]


def _refuse_held(root: Path, store: Store) -> None:
    """Refuse while another process holds a lease on the workspace."""
    now = system_clock()
    for key in _leases(root):
        held = store.state(key)
        if held and datetime.fromisoformat(held["until"]) > now and not _gone(SimpleNamespace(root=root), held):
            raise UpgradeError(RUNNING)
    for held in (store.state(READERS) or {}).values():  # a process that holds it open, such as cerebro mcp
        if datetime.fromisoformat(held["until"]) > now and not _gone(SimpleNamespace(root=root), held):
            raise UpgradeError(RUNNING)


@contextmanager
def _alone(root: Path) -> Iterator[None]:
    """Hold the lock one upgrade or undo on this machine holds from its start, before its backup, which no lease
    covers yet, to its end. Refused while another holds it. Where the system has no such lock, the leases alone hold
    the workspace."""
    make_folder(root / ".cerebro")
    fd = os.open(root / UPGRADE_LOCK, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        try:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except ImportError:
            pass
        except OSError:
            raise UpgradeError(RUNNING) from None
        yield
    finally:
        os.close(fd)


def _take(root: Path, store: Store, check: Callable[[], None] = lambda: None) -> str:
    """In one write: refuse while another process holds a lease on the workspace, or `check` refuses, and take every
    lease, so no serve, pass or other upgrade starts on it until `_give_back`. Gives the token they are held by."""
    token, until = uuid.uuid4().hex, system_clock() + timedelta(seconds=LEASE)
    with store.exclusive():
        _refuse_held(root, store)
        check()
        for key in _leases(root):
            store.set_state(key, _held_by(SimpleNamespace(root=root), token, until))
    return token


def _give_back(root: Path, store: Store, token: str) -> None:
    with store.exclusive():
        for key in _leases(root):
            if (store.state(key) or {}).get("by") == token:
                store.set_state(key, None)


def _ours() -> str:
    from . import __version__

    return __version__


def _planned(root: Path, store: Store) -> Plan:
    held = store.state(RELEASE)
    plan = Plan(since=held or "older", layout=store.migrate_layout(dry_run=True), record=held != _ours())
    _templates(root, held, plan)
    return plan


def _template_texts() -> dict[str, dict[str, str]]:
    """The files of each template as this release lays them down, by the path each takes in a workspace: `base`, which
    every workspace gets, then each template's own."""
    base = {path: text.read_text(encoding="utf-8") for path, text in _bundled_files(None).items()}
    return {"base": base, **{name: {path: text.read_text(encoding="utf-8") for path, text in
                                    _bundled_files(name).items() if path not in base} for name in templates()}}


def _templates(root: Path, held: str | None, plan: Plan) -> None:
    """Add to `plan` the changes that bring each template file a person never changed to this release's, and each
    file a person changed that this release changed too, with its copies. A changed file is set beside the text it
    came from: the one the release the store records laid down, else the past text closest to it, the older on a
    tie, so a change this release made is listed rather than missed."""
    history = json.loads((TEMPLATES / "history.json").read_text(encoding="utf-8"))
    texts, releases, new = history["texts"], history["releases"], _template_texts()
    past: dict[str, list[tuple[str, str]]] = {}  # each path's text in each release, the oldest first
    for name in sorted(releases, key=lambda name: release(name) or ()):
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
    for name in used:
        for path in sorted(set(new[name]) | {p for kept in releases.values() for p in kept.get(name, {})}):
            mine, after = have[path], new[name].get(path)
            if mine is not None and _even(mine) == (after and _even(after)):
                continue
            if mine is None or _even(mine) in known[path]:
                if mine is not None or (after is not None and not past.get(path)):  # else a file the person removed
                    how = "added" if mine is None else "removed" if after is None else "replaced"
                    plan.files.append(Change(path, after, how))
                continue
            base, before = max(past.get(path, []), default=(None, None), key=lambda kept: difflib.SequenceMatcher(
                None, kept[1].splitlines(), mine.splitlines(), autojunk=False).ratio())
            if after != before:
                old = {p: texts[sha] for p, sha in releases[base].get(name, {}).items()} if base else {}
                _edited(path, base or "none", before, after, old, new[name], plan)


def _edited(path: str, since: str, before: str | None, after: str | None, old: dict[str, str], new: dict[str, str],
            plan: Plan) -> None:
    """Add to `plan` a file a person changed that this release changed too: a dry run's lines for it, and a copy of it
    as the release before had it and as this one has it, with every file of its agent's folder."""
    folder = "/".join(path.split("/")[:2]) + "/" if path.startswith("agents/") else path
    into = UPGRADE / _ours()
    for side, files in (("base", old), ("new", new)):
        plan.copies.update({f"{into}/{side}/{each}": text for each, text in files.items()
                            if each == path or each.startswith(folder)})
    diff = difflib.unified_diff((before or "").splitlines(), (after or "").splitlines(), f"{since}/{path}",
                                f"{_ours()}/{path}", lineterm="")
    new_copy = f"{into}/new/{path}" if after is not None else "none: this release removed it"
    old_copy = f"{into}/base/{path}" if before is not None else "none: the release before had no such file"
    said = f"edited    {path}: you changed it, and so did this release, so it is left as you had it. The release's change:"
    plan.merge.append(path)
    plan.detail += [said, *(f"            {line}" for line in diff), f"          new copy  {new_copy}",
                    f"          old copy  {old_copy}"]


def _notices(root: Path, plan: Plan) -> list[str]:
    """What loading says of the workspace's files once the upgrade has written them, as `cerebro status` says it."""
    written = tuple(f"{change.path}:" for change in plan.files)
    return [line for line in load(root).notices if not line.startswith(written)]


def _summary(plan: Plan, notices: list[str]) -> list[str]:
    """What an upgrade says it did, a line for each kind of change."""
    lines = [f"store     {line}" for line in plan.layout]
    for how, said in SAID.items():
        if paths := [change.path for change in plan.files if change.how == how]:
            lines.append(f"changed   {', '.join(paths)}: {how}, {said}")
    if files := list(dict.fromkeys(line.split(":", 1)[0] for line in notices)):
        lines.append(f"notices   {', '.join(files)}: cerebro status says what to change in each")
    if plan.merge:
        new = f"{UPGRADE}/{_ours()}/new/"  # a person's own AGENTS.md, when it is one to merge, lacks how until merged
        guide = f"{new}AGENTS.md" if "AGENTS.md" in plan.merge else "AGENTS.md"
        lines.append(f"merge     {', '.join(plan.merge)}: ask your coding agent to merge {new} "
                     f"into {'it' if len(plan.merge) == 1 else 'them'}, as {guide} says")
    return lines


def _detail(plan: Plan, notices: list[str]) -> list[str]:
    """What a dry run says the upgrade would do, file by file."""
    lines = [f"store     {line}" for line in plan.layout]
    lines += [f"{change.how:10}{change.path}: {SAID[change.how]}" for change in plan.files]
    return lines + plan.detail + [f"notice    {line}" for line in notices]


def _latest(root: Path) -> Path | None:
    """The folder of the latest backup, which holds a manifest."""
    found = sorted((root / BACKUPS).glob("*/manifest.json"), key=lambda p: p.parent.name.rsplit("-", 2)[-2:])
    return found[-1].parent if found else None


def _manifest(folder: Path) -> dict[str, Any]:
    return dict(json.loads((folder / "manifest.json").read_text(encoding="utf-8")))


def _kept(folder: Path, manifest: dict[str, Any]) -> None:
    """Write the manifest by a partial file renamed into place, so a kill leaves the one before or this one, whole."""
    write_file(folder / "manifest.json.partial", json.dumps(manifest, indent=2) + "\n")
    os.replace(folder / "manifest.json.partial", folder / "manifest.json")


def _refuse_changed(root: Path, manifest: dict[str, Any], what: str) -> None:
    """Refuse while a file the upgrade of `manifest` wrote is neither as the upgrade found it nor as it left it."""
    for rel, kept in manifest["files"].items():
        if fingerprint(root / rel) not in (kept["before"], kept["after"]):
            raise UpgradeError(f"{rel} changed since the upgrade, so nothing was {what}: put it back as the upgrade "
                               "left it, or move your copy aside, then try again")


def _put_back(root: Path, folder: Path, manifest: dict[str, Any]) -> None:
    """Put each file the upgrade of `manifest` wrote back as the backup in `folder` holds it."""
    for rel, kept in manifest["files"].items():
        if kept["before"] is None:
            (root / rel).unlink(missing_ok=True)
        elif fingerprint(root / rel) != kept["before"]:
            make_folder((root / rel).parent)
            os.replace(_staged(folder / "files" / rel, root / rel), root / rel)


def _factoid_back(root: Path, folder: Path, manifest: dict[str, Any]) -> None:
    """Put Factoid's files back as the backup in `folder` holds them: each copied beside its place first, so a copy
    that fails leaves every file as it was."""
    staged: list[Path] = []
    try:
        with owner_only():  # as Factoid made them, the owner's alone
            for name in manifest["factoid"]:
                staged.append(_staged(folder / "factoid" / name, root / FACTOID / name))
    except BaseException:
        for partial in staged:
            partial.unlink(missing_ok=True)
        raise
    for name in ("store.db", "index.db"):
        for extra in ("-wal", "-shm"):
            (root / FACTOID / (name + extra)).unlink(missing_ok=True)
    for name, partial in zip(manifest["factoid"], staged, strict=True):
        os.replace(partial, root / FACTOID / name)


def _staged(source: Path, target: Path) -> Path:
    """A copy of `source` beside `target`, to rename into its place, or none when the copy fails."""
    partial = target.with_name(f".{target.name}.partial")
    try:
        shutil.copyfile(source, partial)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    return partial


def _waiting(root: Path) -> list[str]:
    """The files the latest upgrade left to merge, while its copies are there."""
    folder = _latest(root)
    manifest = _manifest(folder) if folder is not None else {}
    return list(manifest.get("merge", [])) if (root / UPGRADE / str(manifest.get("to"))).is_dir() else []


def upgrade(root: Path, *, dry_run: bool = False, now: Callable[[], datetime] = datetime.now) -> list[str]:
    """Upgrade the workspace at `root`, or with `dry_run` say what that would do, file by file, and change nothing. An
    upgrade a kill stopped part way is finished from its own backup. Gives the lines it says."""
    try:
        return _upgraded(root, dry_run, now)
    except (OSError, sqlite3.Error) as error:
        raise _stopped("dry run" if dry_run else "upgrade", "cerebro upgrade" + " --dry-run" * dry_run, error) from None


def _stopped(what: str, command: str, error: OSError | sqlite3.Error) -> UpgradeError:
    """What a full disk, or a folder Cerebro may not write, that stopped an upgrade, its undo or its dry run says.
    What an upgrade changed by then, the next one finishes from its backup."""
    return UpgradeError(f"the {what} stopped part way ({getattr(error, 'strerror', None) or error}): free some disk or "
                        f"fix the folder's permissions, then run {command} again")


def _upgraded(root: Path, dry_run: bool, now: Callable[[], datetime]) -> list[str]:
    store, alone = open_store(root, read_settings(root)), ExitStack()
    said: list[str] = []

    def backed_up() -> tuple[Path, Plan, dict[str, Any]] | None:
        """The backup, plan and manifest of the upgrade: None, with what to say in `said`, for one that changes
        nothing."""
        if (line := behind_line(store, _ours())) and not store.migrate_layout(dry_run=True):
            raise UpgradeError(line)
        folder = _latest(root)
        manifest = _manifest(folder) if folder is not None else {}
        if manifest.get("done", True):
            folder, manifest = None, {}
        elif dry_run:
            said.append(f"stopped   the upgrade backed up in {folder.relative_to(root)}/ stopped part way: cerebro "
                        "upgrade finishes it, and cerebro upgrade --undo puts it back")
            return None
        else:
            _refuse_changed(root, manifest, "finished")
            _put_back(root, folder, manifest)
        plan = _planned(root, store)
        if not (plan.layout or plan.files or plan.copies or plan.record):
            waiting = _waiting(root)
            said.append(f"current   this workspace holds Cerebro {_ours()}'s data already: nothing to upgrade")
            said.extend([f"merge     still to merge: {', '.join(waiting)}. Once merged, delete {UPGRADE}/{_ours()}/"]
                        if waiting else [])
            return None
        folder = folder or root / BACKUPS / f"{plan.since}-{now():%Y%m%d-%H%M%S}"
        if type(store).backup is Store.backup or type(store).restore is Store.restore:  # undo needs both
            Store.backup(store, folder.name)  # refuses, with the line that says so
        if dry_run:
            said.extend([f"backup    {folder.relative_to(root)}/", *_detail(plan, _notices(root, plan)),
                         "dry run   nothing was changed: run cerebro upgrade to make these changes"])
            return None
        return folder, plan, _backup(root, folder, store, plan, manifest)

    try:
        if not dry_run:
            alone.enter_context(_alone(root))
        else:  # it changes nothing, so it runs on a folder Cerebro may not write, but not beside an upgrade
            try:
                if (held := held_from_upgrade(root)) is not None:
                    os.close(held)
            except BlockingIOError as error:
                raise UpgradeError(str(error)) from None
        _refuse_held(root, store)
        resumed = (last := _latest(root)) is not None and not _manifest(last).get("done", True)
        if (held := backed_up()) is None:
            return said
        folder, plan, manifest = held
        try:
            token = _take(root, store)  # a backup is never made under a write, which SQLite's backup would wait on
        except UpgradeError:
            if not resumed:
                # another process began in the meantime, and this upgrade changed nothing
                store.drop_backup(folder.name)
                shutil.rmtree(folder)
            raise
        try:
            store.migrate_layout()
            for change in plan.files:
                _write(root / change.path, change.text)
            for path, text in plan.copies.items():
                make_folder((root / path).parent)
                write_file(root / path, text)
            store.set_state(RELEASE, _ours())
            _kept(folder, {**manifest, "done": True})
        finally:
            _give_back(root, store, token)
    finally:
        store.close()
        alone.close()
    return [f"backup    {folder.relative_to(root)}/", *_summary(plan, _notices(root, plan)),
            f"upgraded  to {_ours()}. cerebro upgrade --undo puts it back"]


def _backup(root: Path, folder: Path, store: Store, plan: Plan, manifest: dict[str, Any]) -> dict[str, Any]:
    """Back up what the upgrade changes, before any of it changes, and give the manifest, kept as not done. An
    upgrade finished from its own backup keeps that backup, and adds only the files it did not hold."""
    if not manifest:
        for stopped in (root / BACKUPS).glob("*/"):  # a kill stopped its backup before the upgrade changed anything
            if not (stopped / "manifest.json").is_file():
                store.drop_backup(stopped.name)
                shutil.rmtree(stopped)
        cursor = store.cursor()  # before the backup, so a write that lands while it copies shows to undo
        reference = store.backup(folder.name)  # first, so a store that cannot back itself up leaves no folder
        make_folder(folder)
        manifest = {"from": plan.since, "to": _ours(), "done": False, "store": reference,
                    "factoid": [], "files": {}, "cursor": cursor}
        for name in FACTOID_FILES:  # copied as files: no process writes them while no lease is held
            if (root / FACTOID / name).is_file():
                _copy(root / FACTOID / name, folder / "factoid" / name)
                manifest["factoid"].append(name)
    manifest["merge"] = plan.merge
    for change in plan.files:
        if change.path not in manifest["files"] and (root / change.path).is_file():
            _copy(root / change.path, folder / "files" / change.path)
        after = None if change.text is None else hashlib.sha256(change.text.encode("utf-8")).hexdigest()
        manifest["files"][change.path] = {"before": manifest["files"].get(change.path, {}).get(
            "before", fingerprint(root / change.path)), "after": after}
    _kept(folder, manifest)
    return manifest


def _copy(source: Path, target: Path) -> None:
    """Copy a file into a backup, the owner's alone."""
    make_folder(target.parent)
    make_file(target)
    shutil.copyfile(source, target)


def _write(path: Path, text: str | None) -> None:
    if text is None:
        path.unlink(missing_ok=True)
    else:
        make_folder(path.parent)
        _rewrite(path, text)


def undo(root: Path) -> list[str]:
    """Put the workspace at `root` back as its latest upgrade found it, from that upgrade's backup, and remove the
    backup and the copies it left to merge. Refused, with nothing changed, while another upgrade or undo runs, a file
    the upgrade wrote has changed since, or something came into the store since, which undo would lose."""
    try:
        settings = read_settings(root)  # refused for a folder its owner has not trusted, before the lock is written
        with _alone(root):
            return _undone(root, settings)
    except (OSError, sqlite3.Error) as error:
        raise _stopped("undo", "cerebro upgrade --undo", error) from None


def _undone(root: Path, settings: dict[str, Any]) -> list[str]:
    folder = _latest(root)
    if folder is None:
        raise UpgradeError(f"there is no upgrade to undo: {BACKUPS}/ holds no backup")
    manifest = _manifest(folder)
    store = open_store(root, settings)
    from .mcp import STORE_MARK  # here, not under the store's lock, and for an undo alone: it is slow to import

    read = {("log", REQUESTS), ("state", STORE_MARK)}

    def unchanged() -> None:
        """Refuse a store that holds what came in since the upgrade backed it up, but its leases and release, which
        the upgrade wrote itself, and what a read-only caller leaves: the request log, the MCP server's mark of the
        store, and when a token was last used."""
        if [(kind, key) for kind, key in store.changed_since(manifest["cursor"])[0] if (kind, key) not in read
                and not (kind == "state" and (key.startswith(("lease:", USED)) or key == RELEASE))]:
            raise UpgradeError("the store holds what came in since the upgrade, such as a pass's records or what "
                               f"someone told it, which undo would lose, so nothing was undone. The backup stays in "
                               f"{folder.relative_to(root)}/")

    try:
        _refuse_changed(root, manifest, "undone")
        if store.cursor() == manifest["cursor"]:  # as its backup: an undo a kill stopped put everything back already
            _refuse_held(root, store)
            return _cleared(root, folder, manifest, store)
        token = _take(root, store, unchanged)  # no pass starts from here on

        def unchanged_then_put_back() -> None:
            """Inside the restore's write, so nothing lands, and under the leases, so no pass reads: the check, then
            Factoid's files and the workspace's, before the restore itself lets the leases go, as the backup holds
            none."""
            unchanged()
            _factoid_back(root, folder, manifest)
            _put_back(root, folder, manifest)

        try:
            store.restore(manifest["store"], unchanged_then_put_back)
        except BaseException:
            _give_back(root, store, token)
            raise
        return _cleared(root, folder, manifest, store)
    finally:
        store.close()


def _cleared(root: Path, folder: Path, manifest: dict[str, Any], store: Store) -> list[str]:
    """Remove the copies left to merge, then the backup, its manifest last, so a kill part way leaves an undo to finish,
    and give what undo says: what to do next only when this Cerebro does not run on the store undo put back."""
    shutil.rmtree(root / UPGRADE / manifest["to"], ignore_errors=True)
    for kept in folder.iterdir():
        if kept.name != "manifest.json":
            shutil.rmtree(kept) if kept.is_dir() else kept.unlink()
    shutil.rmtree(folder)
    since = f" from {manifest['from']}" if release(manifest["from"]) is not None else ""
    files = len(manifest["files"])
    back = f"the store, the facts and {files} file{'s' * (files != 1)}" if files else "the store and the facts"
    said = [f"undone    the upgrade{since} to {manifest['to']}: {back} are as they were"]
    if not behind_line(store, _ours()):
        return said
    if not since:
        said.append("next      this workspace needs the Cerebro that made it: install that release again, or run "
                    "cerebro upgrade once more")
    else:
        said.append(f"next      this workspace needs Cerebro {manifest['from']} again: install it, or run cerebro "
                    "upgrade once more")
    return said
