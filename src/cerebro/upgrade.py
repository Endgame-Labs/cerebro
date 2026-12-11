"""`cerebro upgrade`: move a workspace's data forward to this release, after a backup that reverts it, and offer the
release's new or updated files without changing a file of the person's.

An upgrade takes the store's own layout steps, if it has any, and records this release in the store. Each template
file this release has a newer copy of, told by comparing the workspace's files with every release's texts, is
laid out under `.cerebro/upgrade/<release>/`, with the text it came from where Cerebro can tell, and an `AGENTS.md`
that tells a coding agent how to bring them in. Agent files are the person's, to change and to undo.

Before it changes anything it backs up, under `.cerebro/backups/<from>-<time>/`, the store through its `backup`,
Factoid's store and index, and a manifest of the store's place in its history. An upgrade stopped part way is
finished by the next from that same backup. `--revert` puts the latest backup back, but only while nothing came into
the store since.
"""

from __future__ import annotations

import difflib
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

from .budget import LOG as SPEND
from .clock import system_clock
from .errors import CerebroError
from .facts import STATE as FACTOID
from .lookup import REQUESTS
from .private import UPGRADE_LOCK, held_from_upgrade, make_file, make_folder, owner_only, write_file
from .project import load, read_settings
from .runner import LEASE, READERS, SERVING, _gone, _held_by, _Reader
from .scaffold import TEMPLATES, _bundled_files, templates
from .store import RELEASE, Store, behind_line, open_store, release
from .tokens import USED

__all__ = ["UpgradeError", "revert", "upgrade"]

BACKUPS = Path(".cerebro") / "backups"
UPGRADE = Path(".cerebro") / "upgrade"  # this release's new or updated files, for a coding agent to bring in
FACTOID_FILES = ("store.db", "store.db-wal", "index.db", "index.db-wal")  # its calls.db is a cache, and goes as it is


RUNNING = "a cerebro process, such as serve, is running on this workspace: stop it, then try again"
DRY_RUN = "dry run   nothing was changed: run cerebro upgrade to make these changes"
GUIDE = """# Bring in Cerebro {release}'s new or updated files

`cerebro upgrade` changed none of this workspace's files. Cerebro {release} has new or updated copies of the files
listed below. Bring them in for the person:

- `new/<path>` is the release's copy of the file at `<path>` in the workspace, the folder that holds `.cerebro/`.
- `base/<path>`, where there is one, is the release's copy the person's file came from. What changed between the two
  is the release's change. A file with no `base/` copy is new.

For each file:

1. Fold the release's change into the person's file, and keep their own edits. Add a new file as it is, unless
   the person has a file of their own in its place.
2. Where the release's copy names a source, as in `source: [local, slack]`, check that the person has it: their
   sources are the files in `sources/`. Use their name for it. Where it names a source they lack, take out only that
   source and keep the rest of the line.
3. Skip a change that does not fit this workspace, and tell the person which and why.

Then run `cerebro agents list` and fix what it says. Last, remove this folder, `.cerebro/upgrade/{release}/`.

## Files

{files}
"""


class UpgradeError(CerebroError, ValueError):
    """An upgrade or its revert that cannot go, said before anything changed."""


@dataclass
class Plan:
    """What an upgrade does."""

    since: str  # the release the store records, or older
    layout: list[str] = field(default_factory=list)
    offered: dict[str, tuple[str | None, str]] = field(default_factory=dict)  # by path: the text it came from, and ours
    gone: list[str] = field(default_factory=list)  # the template files this release no longer has
    record: bool = False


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
    """Hold the lock one upgrade or revert on this machine holds from its start, before its backup, which no lease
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


def _template_texts() -> dict[str, dict[str, str]]:
    """The files of each template as this release lays them down, by the path each takes in a workspace: `base`, which
    every workspace gets, then each template's own."""
    base = {path: text.read_text(encoding="utf-8") for path, text in _bundled_files(None).items()}
    return {"base": base, **{name: {path: text.read_text(encoding="utf-8") for path, text in
                                    _bundled_files(name).items() if path not in base} for name in templates()}}


def _planned(root: Path, store: Store) -> Plan:
    """The plan of an upgrade of the workspace at `root`: its store's layout steps, whether to record this release, and
    each file of a template the workspace uses that this release has a newer copy of, told by
    the files alone. A file is set beside the release text closest to it, this release's among them, the older on a
    tie, and offered unless that text is this release's: a file whose text matches no release is set beside the
    closest all the same. A missing file is offered only when no release before had it, and a file this release no
    longer has is listed as gone."""
    held = store.state(RELEASE)
    plan = Plan(since=held or "older", layout=store.migrate_layout(dry_run=True), record=held != _ours())
    history = json.loads((TEMPLATES / "history.json").read_text(encoding="utf-8"))
    texts, releases, new = history["texts"], history["releases"], _template_texts()
    past: dict[str, list[str]] = {}  # each path's texts in the releases before, the oldest first
    for name in sorted(releases, key=lambda name: release(name) or ()):
        for files in releases[name].values():
            for path, sha in files.items():
                past.setdefault(path, []).append(texts[sha])
    have = {path: _text(root / path) for path in {*past, *(path for files in new.values() for path in files)}}
    used = [name for name in new if name == "base" or any(have[path] in [*past.get(path, []), text]
                                                         for path, text in new[name].items())]
    for name in used:
        for path in sorted(set(new[name]) | {p for kept in releases.values() for p in kept.get(name, {})}):
            mine, after = have[path], new[name].get(path)
            if mine is None:
                if after is not None and path not in past:
                    plan.offered[path] = (None, after)
            elif after is None:
                plan.gone.append(path)
            elif mine:  # an empty or unreadable file came from no release text, so none is offered for it
                lines = mine.splitlines()
                before = max([*dict.fromkeys(past.get(path, [])), after], key=lambda text: difflib.SequenceMatcher(
                    None, text.splitlines(), lines, autojunk=False).ratio())
                if before != after:
                    plan.offered[path] = (before, after)
    return plan


def _text(path: Path) -> str | None:
    """A file's text, None when there is no file, and "" when it cannot be read as UTF-8: loading the workspace says
    what to do with it."""
    try:
        return path.read_text(encoding="utf-8") if path.is_file() else None
    except (OSError, UnicodeDecodeError):
        return ""


def _lay_out(root: Path, plan: Plan) -> None:
    """Lay out each offered file under `.cerebro/upgrade/<release>/`, beside the text it came from where known,
    with the guide that tells a coding agent how to bring them in, written last."""
    into = root / UPGRADE / _ours()
    shutil.rmtree(into, ignore_errors=True)
    for path, (before, after) in plan.offered.items():
        for side, text in (("base", before), ("new", after)):
            if text is not None:
                make_folder((into / side / path).parent)
                write_file(into / side / path, text)
    files = [f"- `{path}`" + " (new)" * (before is None) for path, (before, _) in plan.offered.items()]
    files += [f"- `{path}`: gone from Cerebro {_ours()}. The person's file stays: tell them, and leave it unless they "
              "ask" for path in plan.gone]
    write_file(into / "AGENTS.md", GUIDE.format(release=_ours(), files="\n".join(files)))


def _summary(plan: Plan, notices: list[str]) -> list[str]:
    """What an upgrade says it did: its layout steps, what loading the workspace's files says, and its end."""
    lines = [f"store     {line}" for line in plan.layout]
    if files := list(dict.fromkeys(line.split(":", 1)[0] for line in notices)):
        lines.append(f"notices   {', '.join(files)}: cerebro status says what to change in each")
    lines.append(f"upgraded  to {_ours()}. cerebro upgrade --revert restores the previous store and facts")
    return lines + _announced(plan)


def _announced(plan: Plan) -> list[str]:
    """The line that says how many files an upgrade laid out, and where a coding agent reads how to bring them
    in, or none."""
    n = len(plan.offered)
    return [(f"notice    {_ours()} has {n} new or updated file{'s' * (n != 1)}: point your coding agent at "
            f"{UPGRADE.as_posix()}/{_ours()}/AGENTS.md for instructions on how to bring {'them' if n != 1 else 'it'} "
            "in")] if n else []


def _detail(plan: Plan, notices: list[str]) -> list[str]:
    """What a dry run says the upgrade would do, file by file."""
    lines = [f"store     {line}" for line in plan.layout]
    lines += [f"offer     {path}: {'new' if before is None else 'updated'} in {_ours()}"
              for path, (before, _) in plan.offered.items()]
    lines += [f"gone      {path}: not in {_ours()}, and your file stays" for path in plan.gone]
    return lines + [f"notice    {line}" for line in notices]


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


def upgrade(root: Path, *, dry_run: bool = False, now: Callable[[], datetime] = datetime.now) -> list[str]:
    """Upgrade the workspace at `root`, or with `dry_run` say what that would do and change nothing. An upgrade a kill
    stopped part way is finished from its own backup. Gives the lines it says."""
    try:
        return _upgraded(root, dry_run, now)
    except (OSError, sqlite3.Error) as error:
        raise _stopped("dry run" if dry_run else "upgrade", "cerebro upgrade" + " --dry-run" * dry_run, error) from None


def _stopped(what: str, command: str, error: OSError | sqlite3.Error) -> UpgradeError:
    """What a full disk, or a folder Cerebro may not write, that stopped an upgrade, its revert or its dry run says.
    What an upgrade changed by then, the next one finishes from its backup."""
    return UpgradeError(f"the {what} stopped part way ({getattr(error, 'strerror', None) or error}): free some disk or "
                        f"fix the folder's permissions, then run {command} again")


def _upgraded(root: Path, dry_run: bool, now: Callable[[], datetime]) -> list[str]:
    store, alone = open_store(root, read_settings(root)), ExitStack()
    said: list[str] = []

    def backed_up() -> tuple[Path, Plan] | None:
        """The backup and plan of the upgrade: None, with what to say in `said`, for one that changes nothing."""
        if (line := behind_line(store, _ours())) and not store.migrate_layout(dry_run=True):
            raise UpgradeError(line)
        if stopped and dry_run:
            said.append(f"stopped   the upgrade backed up in {last.relative_to(root)}/ stopped part way: cerebro "
                        "upgrade finishes it, and cerebro upgrade --revert restores the previous store and facts")
            return None
        plan = _planned(root, store)
        if not (stopped or plan.layout or plan.record):  # no backup: only the files it offers are laid out
            said.append(f"current   this workspace holds Cerebro {_ours()}'s data already: nothing to upgrade")
            if plan.offered and not (root / UPGRADE / _ours() / "AGENTS.md").is_file():
                if dry_run:
                    said.extend([*_detail(plan, []), DRY_RUN])
                    return None
                _lay_out(root, plan)
            said.extend(_announced(plan))
            return None
        folder = last if stopped else root / BACKUPS / f"{plan.since}-{now():%Y%m%d-%H%M%S}"
        if type(store).backup is Store.backup or type(store).restore is Store.restore:  # revert needs both
            Store.backup(store, folder.name)  # refuses, with the line that says so
        if dry_run:
            said.extend([*_detail(plan, load(root, trusted=True).notices), DRY_RUN])
            return None
        if not stopped:
            _backup(root, folder, store, plan)
        return folder, plan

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
        last = _latest(root)
        stopped = last is not None and not _manifest(last).get("done", True)
        if (held := backed_up()) is None:
            return said
        folder, plan = held
        try:
            token = _take(root, store)  # a backup is never made under a write, which SQLite's backup would wait on
        except UpgradeError:
            if not stopped:
                # another process began in the meantime, and this upgrade changed nothing
                store.drop_backup(folder.name)
                shutil.rmtree(folder)
            raise
        try:
            store.migrate_layout()
            if plan.offered:
                _lay_out(root, plan)
            store.set_state(RELEASE, _ours())
            _kept(folder, {**_manifest(folder), "done": True})
        finally:
            _give_back(root, store, token)
    finally:
        store.close()
        alone.close()
    return [f"backup    {folder.relative_to(root)}/", *_summary(plan, load(root, trusted=True).notices)]


def _backup(root: Path, folder: Path, store: Store, plan: Plan) -> None:
    """Back up the store and Factoid's files before either changes, with the manifest, kept as not done."""
    _drop_stopped(root, store)
    cursor = store.cursor()  # before the backup, so a write that lands while it copies shows to revert
    spend = max((row.seq for row in store.latest(SPEND, "layer")), default=0)  # a log's seq is not the cursor's
    make_folder(folder)  # first, so a kill once the store is copied leaves a folder that says to drop the copy
    reference = store.backup(folder.name)
    manifest = {"from": plan.since, "to": _ours(), "done": False, "store": reference, "factoid": [], "cursor": cursor,
                "spend": spend}
    for name in FACTOID_FILES:  # copied as files: no process writes them while no lease is held
        if (root / FACTOID / name).is_file():
            _copy(root / FACTOID / name, folder / "factoid" / name)
            manifest["factoid"].append(name)
    _kept(folder, manifest)


def _drop_stopped(root: Path, store: Store) -> list[str]:
    """Drop each backup a kill stopped before its manifest was kept, when the upgrade had changed nothing yet, and
    give a line for each."""
    said: list[str] = []
    for stopped in sorted((root / BACKUPS).glob("*/")):
        if not (stopped / "manifest.json").is_file():
            store.drop_backup(stopped.name)
            shutil.rmtree(stopped)
            said.append(f"removed   {stopped.relative_to(root)}/, the part-made backup of an upgrade that stopped "
                        "before it changed anything, so it had nothing to revert")
    return said


def _copy(source: Path, target: Path) -> None:
    """Copy a file into a backup, the owner's alone."""
    make_folder(target.parent)
    make_file(target)
    shutil.copyfile(source, target)


SEARCHES = ("search", "rerank")  # the runs a search's spend is kept under, by budget.Metered and the reranker


def revert(root: Path) -> list[str]:
    """Put the store and Factoid's files of the workspace at `root` back as its latest upgrade found them, from that
    upgrade's backup, and remove the backup and the files it offered. Refused, with nothing changed, while
    another upgrade or revert runs, or something came into the store since, which revert would lose."""
    try:
        settings = read_settings(root)  # refused for a folder its owner has not trusted, before the lock is written
        with _alone(root):
            return _reverted(root, settings)
    except (OSError, sqlite3.Error) as error:
        raise _stopped("revert", "cerebro upgrade --revert", error) from None


def _reverted(root: Path, settings: dict[str, Any]) -> list[str]:
    with open_store(root, settings) as store:
        removed = _drop_stopped(root, store)
    folder = _latest(root)
    if folder is None and removed:  # cleaning up was all there was to do
        return removed
    if folder is None:
        raise UpgradeError(f"there is no upgrade to revert: {BACKUPS}/ holds no backup")
    manifest = _manifest(folder)
    store = open_store(root, settings)
    from .mcp import STORE_MARK  # here, not under the store's lock, and for a revert alone: it is slow to import

    spend = manifest.get("spend")  # an earlier backup's manifest has none: then no spend is let through
    read = {("log", REQUESTS), ("state", STORE_MARK), *([("log", SPEND)] if spend is not None else [])}

    def unchanged() -> None:
        """Refuse a store that holds what came in since the upgrade backed it up, but its leases and release, which
        the upgrade wrote itself, and what a read-only caller leaves: the request log, what its searches spent, the
        MCP server's mark of the store, and when a token was last used."""
        if (spend is not None and [row for row in store.rows(SPEND, since=spend)
                                   if row.data.get("run") not in SEARCHES]) or [
                (kind, key) for kind, key in store.changed_since(manifest["cursor"])[0] if (kind, key) not in read
                and not (kind == "state" and (key.startswith(("lease:", USED)) or key == RELEASE))]:
            raise UpgradeError("the store holds what came in since the upgrade, such as a pass's records or what "
                               f"someone told it, which revert would lose, so nothing was reverted. The backup stays "
                               f"in {folder.relative_to(root)}/")

    try:
        if store.cursor() == manifest["cursor"]:  # as its backup: a revert a kill stopped put everything back already
            _refuse_held(root, store)
            return [*removed, *_cleared(root, folder, manifest, store)]
        token = _take(root, store, unchanged)  # no pass starts from here on

        def unchanged_then_put_back() -> None:
            """Inside the restore's write, so nothing lands, and under the leases, so no pass reads: the check, then
            Factoid's files, before the restore itself lets the leases go, as the backup holds none."""
            unchanged()
            _factoid_back(root, folder, manifest)

        try:
            store.restore(manifest["store"], unchanged_then_put_back)
        except BaseException:
            _give_back(root, store, token)
            raise
        return [*removed, *_cleared(root, folder, manifest, store)]
    finally:
        store.close()


def _cleared(root: Path, folder: Path, manifest: dict[str, Any], store: Store) -> list[str]:
    """Remove the files offered, then the store's copy, then the backup, its manifest last, so a kill part way
    leaves a revert to finish, and give what revert says: what to do next only when this Cerebro does not run on the
    store put back."""
    shutil.rmtree(root / UPGRADE / manifest["to"], ignore_errors=True)
    store.drop_backup(folder.name)
    for kept in folder.iterdir():
        if kept.name != "manifest.json":
            shutil.rmtree(kept) if kept.is_dir() else kept.unlink()
    shutil.rmtree(folder)
    since = f" from {manifest['from']}" if release(manifest["from"]) is not None else ""
    said = [f"revert    upgrade{since} to {manifest['to']} reverted: previous store and facts have been restored"]
    if not behind_line(store, _ours()):
        return said
    if not since:
        said.append("next      this workspace needs the Cerebro that made it: install that release again, or run "
                    "cerebro upgrade once more")
    else:
        said.append(f"next      this workspace needs Cerebro {manifest['from']} again: install it, or run cerebro "
                    "upgrade once more")
    return said
