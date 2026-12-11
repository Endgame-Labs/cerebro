"""`cerebro init --store <name>`: a new workspace kept in an installed store from the start, trusted before the store's
login is set, which the first command after it creates with the id trust made."""

from __future__ import annotations

import io
import json
import shutil
from pathlib import Path
from typing import Any, ClassVar

import pytest
from click.testing import CliRunner

from cerebro import __version__
from cerebro.app import Cerebro
from cerebro.cli import DAYS_NOT_KEPT, FIRST_WAITS, STORE_KEPT, STORE_LOGIN, _store_login, main
from cerebro.fakes import MemoryStore
from cerebro.guided import TerminalScreen
from cerebro.output import Printer, strip_escapes
from cerebro.secrets import open_secrets, secrets_dir
from cerebro.shown import shell_path
from cerebro.store import CONTRACT, RELEASE, SchemaError, StoreError, login
from cerebro.trust import ID_KEY, records, settings_id

pytestmark = pytest.mark.untrusted  # each workspace here is trusted as init or cerebro trust trusts it, and no other way

ANSWERS = ["--extraction-daily-usd", "1", "--compilation-daily-usd", "1", "--timezone", "UTC"]
LOGIN = "shelf://wiki"  # the one login the shelf opens with
READY = "ready for this workspace"


class ShelfStore(MemoryStore):
    """A store a package gives as `shelf`, which opens only with its login, kept under `shelf-login`, and keeps its
    data across opens, as a server's database does."""

    contract, title, login_name = CONTRACT, "Shelf DB", "shelf-login"
    held: ClassVar[dict[Path, ShelfStore]] = {}

    @classmethod
    def from_settings(cls, root: Path) -> ShelfStore:
        if login(root)[1] != LOGIN:
            raise StoreError("the shelf does not open with that login")
        return cls.held.setdefault(root.resolve(), cls())

    @classmethod
    def exists(cls, root: Path) -> bool:
        if login(root)[1] != LOGIN:  # as a server that refuses the login is asked
            raise StoreError("the shelf does not open with that login")
        return root.resolve() in cls.held


def shelf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The folder of a new workspace, with the `shelf` store installed beside Cerebro."""
    made = tmp_path / "packages" / "shelf-0.1.0.dist-info"
    made.mkdir(parents=True)
    (made / "METADATA").write_text("Metadata-Version: 2.1\nName: shelf\nVersion: 0.1.0\n"
                                   "Requires-Dist: cerebro-core<99,>=0.0.1\n")
    (made / "entry_points.txt").write_text(f"[cerebro.stores]\nshelf = {__name__}:ShelfStore\n")
    monkeypatch.syspath_prepend(str(made.parent))
    monkeypatch.setenv("CEREBRO_SECRETS_STORE", "file")
    return tmp_path / "team-wiki"


def made(root: Path, store: str = "shelf") -> None:
    done = CliRunner().invoke(main, ["init", str(root), "--store", store, *ANSWERS])
    assert done.exit_code == 0, done.output
    assert done.output.splitlines()[-1] == STORE_LOGIN.format("Shelf DB", "shelf-login", shell_path(root.resolve()))


def run(*args: str, input: str | None = None) -> Any:
    return CliRunner().invoke(main, list(args), input=input)


def waiting(root: Path) -> list[dict[str, Any]]:
    return [entry for entry in records() if entry["path"] == str(root.resolve()) and entry.get("pending")]


@pytest.mark.parametrize("store", ["shelf", f"{__name__}:ShelfStore"])
def test_init_with_a_store_names_it_and_trusts_the_workspace_before_its_login_kept_under_the_stores_own_name(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, store: str) -> None:
    root = shelf(tmp_path, monkeypatch)
    made(root, store)
    assert f"store: {{ class: {store} }}" in (root / "settings.yaml").read_text()
    assert waiting(root) and not ShelfStore.held.get(root.resolve())


@pytest.mark.parametrize(("args", "says"), [
    (["--store", "shlef"], "--store shlef is not a store installed beside Cerebro: check its spelling"),
    (["--store", "shelf", "--template", "gtm", "--preview-days", "7"],
     ("--preview-days needs the first run, which can't start until the Shelf DB connection string is set: run init "
      "without --preview-days, then cerebro secrets set shelf-login --workspace {root}, then cerebro serve --once "
      "--workspace {root}")),
    (["--store", "shelf"], ("already keeps its data in SQLite: to move it to Shelf DB, set store: in its "
                            "settings.yaml, then run cerebro trust")),  # one there keeps the store it has
])
def test_init_with_a_store_it_cannot_use_yet_is_refused_and_writes_nothing(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, args: list[str], says: str) -> None:
    root = shelf(tmp_path, monkeypatch)
    there = "already" in says
    if there:
        assert run("init", str(root), *ANSWERS).exit_code == 0
    before = sorted(tmp_path.rglob("*"))
    done = run("init", str(root), *args, *([] if there else ANSWERS))
    assert done.exit_code == 1 and says.format(root=shell_path(root.resolve())) in done.output, done.output
    assert sorted(tmp_path.rglob("*")) == before


def test_init_with_a_store_and_preview_days_begins_the_first_run_once_its_login_is_piped_in_or_says_they_were_not_kept(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from cerebro.first_run import KEY

    root = shelf(tmp_path, monkeypatch)
    done = run("init", str(root), "--store", "shelf", "--template", "gtm", "--preview-days", "7", input=LOGIN + "\n")
    assert done.exit_code == 0 and DAYS_NOT_KEPT.format(7, "Shelf DB") not in done.output, done.output
    assert ShelfStore.held[root.resolve()].state(KEY)["days"] == 7
    other = tmp_path / "other-wiki"
    refused = run("init", str(other), "--store", "shelf", "--template", "gtm", "--preview-days", "7",
                  input="shelf://other\n")
    assert refused.exit_code == 1 and refused.output.splitlines()[1] == DAYS_NOT_KEPT.format(7, "Shelf DB"), refused.output


@pytest.mark.parametrize(("store", "piped"), [([], LOGIN), (["--store", "shelf"], None)],
                         ids=["init, its login piped", "init --store"])
def test_off_a_terminal_the_walk_on_a_workspace_whose_store_waits_for_its_login_says_so_and_runs_nothing(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, store: list[str], piped: str | None) -> None:
    root = shelf(tmp_path, monkeypatch)
    made(root)
    (root / "local" / "kickoff.md").write_text("The launch moved to March 3.\n")
    done = run("init", str(root), *store, input=piped)  # the walk, shown with nothing asked: only --store reads one
    assert done.exit_code == 0, done.output
    assert done.output.splitlines()[-1] == FIRST_WAITS.format("Shelf DB", "shelf-login", shell_path(root.resolve()))
    assert not ShelfStore.held.get(root.resolve()) and not (root / ".cerebro" / "cerebro.sqlite").exists()


def test_init_with_a_store_reads_its_login_from_standard_input_and_says_first_whether_the_store_opens(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = shelf(tmp_path, monkeypatch)
    refused = run("init", str(root), "--store", "shelf", input="shelf://other\n")  # no answer: the defaults
    assert refused.exit_code == 1 and refused.output.startswith(
        f"Error: the shelf does not open with that login: run cerebro secrets set shelf-login --workspace "
        f"{shell_path(root.resolve())} with the right string\nworkspace "), refused.output
    assert "\nnext " not in refused.output and "\nmcp " not in refused.output and "\nkey " in refused.output, \
        refused.output
    assert "shelf-login" not in open_secrets(settings_id(root), root=root).names()
    kept = run("init", str(tmp_path / "other"), "--store", "shelf", input=LOGIN + "\n")
    assert kept.exit_code == 0 and kept.output.startswith(f"store     {STORE_KEPT.format('Shelf DB')}\nworkspace "), \
        kept.output
    done = run("init", str(root), "--store", "shelf", input=LOGIN + "\n")  # on the workspace it wrote, the walk
    assert done.exit_code == 0 and STORE_KEPT.format("Shelf DB") in done.output, done.output
    assert "connection string" not in done.output.replace(STORE_KEPT.format("Shelf DB"), ""), done.output
    assert open_secrets(settings_id(root), root=root).get("shelf-login") == LOGIN and ShelfStore.held[root.resolve()]


class Typed(TerminalScreen):
    """The walk's own screen, drawn on a styled printer kept in memory, each hidden line answered in turn, then input
    that ends."""

    def __init__(self, answers: list[str]) -> None:
        self.drawing = io.StringIO()
        printer = Printer(self.drawing, self.drawing, terminal=lambda stream: True, dark=True, width=lambda: 100,
                          getenv=lambda name: None)
        super().__init__(printer, lambda line: self.drawing.write(line + "\n"))
        self.answers = list(answers)

    def text(self, prompt: str, default: str = "", hidden: bool = False, source: str = "") -> str | None:
        return self.answers.pop(0) if self.answers else None

    def lines(self) -> list[str]:
        return [line.rstrip() for line in strip_escapes(self.drawing.getvalue()).splitlines()]


def test_the_walks_login_step_asks_again_with_the_stores_line_until_the_store_opens_and_keeps_only_that_login(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = shelf(tmp_path, monkeypatch)
    made(root)
    screen = Typed(["postgresql://u:wrong-password@db.example:5432/wiki", LOGIN])
    assert _store_login(root, screen, "Shelf DB", "shelf-login", "")
    said = [line for line in screen.lines() if line]
    assert said[:2] == ["Shelf DB", "Cerebro keeps this workspace in one Shelf DB database you make first."], said
    assert [line.rsplit("  ", 1)[0] for line in said if line.startswith(("  ✗", "  ✓"))] == [
        "  ✗ the shelf does not open with that login", f"  ✓ {STORE_KEPT.format('Shelf DB')}"], said
    assert said[-1] == f"✓ {STORE_KEPT.format('Shelf DB')}", said  # the step's summary, for the main screen
    assert open_secrets(settings_id(root), root=root).get("shelf-login") == LOGIN
    assert not _store_login(root, Typed(["shelf://other"]), "Shelf DB", "shelf-login", "")  # back at the view
    real = ShelfStore.from_settings

    def interrupted(root: Path) -> ShelfStore:  # Ctrl-C while a new one is tried
        raise KeyboardInterrupt

    monkeypatch.setattr(ShelfStore, "from_settings", classmethod(lambda cls, root: interrupted(root)))
    with pytest.raises(KeyboardInterrupt):
        _store_login(root, Typed(["shelf://slow"]), "Shelf DB", "shelf-login", "")
    monkeypatch.setattr(ShelfStore, "from_settings", real)
    assert open_secrets(settings_id(root), root=root).get("shelf-login") == LOGIN  # the one that opened stays


@pytest.mark.parametrize("password", ["2024/Secret", "12/cd", "pass?word12", "pass#word12", "p@ss:word12",
                                      "pass%2Fword12"])
def test_the_stores_view_never_shows_a_password_however_the_string_writes_it(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, password: str) -> None:
    root = shelf(tmp_path, monkeypatch)
    made(root)
    screen = Typed([f"postgresql://admin:{password}@db.example:5432/wiki"])
    _store_login(root, screen, "Shelf DB", "shelf-login", "")
    drawn = "\n".join(screen.lines())
    assert "Validating connection to Shelf DB" in drawn and password not in drawn and "word12" not in drawn, drawn
    assert "Secret" not in drawn and "2024" not in drawn, drawn


def test_at_a_terminal_the_stores_view_is_drawn_apart_its_failed_try_said_until_the_next_and_escape_goes_back_to_it(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The walk on a pseudo-terminal, twice: Escape at the view, its failed try said there, leaves no line of it on the
    main screen, then the store's line; init --store again carries on at the view, a failed try's line gone once the
    next is tried, then an Enter typed before Model provider draws answers nothing, and Escape there goes back to the
    view."""
    import os
    import re

    from test_output import on_a_pty

    from cerebro.output import strip_escapes

    root = shelf(tmp_path, monkeypatch)
    code = (f"import sys\nsys.path[:0] = [{str(tmp_path / 'packages')!r}, {str(Path(__file__).parent)!r}]\n"
            f"import cerebro.cli\ncerebro.cli.main(['init', {str(root)!r}, '--store', 'shelf'], prog_name='cerebro')\n")
    env = {"HOME": str(tmp_path), "TMPDIR": os.environ.get("TMPDIR", "/tmp"), "TERM": "xterm-256color",
           "XDG_CONFIG_HOME": str(tmp_path / "config"), "CEREBRO_SECRETS_STORE": "file", "COLORTERM": "truecolor",
           "PYTHON_KEYRING_BACKEND": "keyring.backends.fail.Keyring", "TZ": "UTC",
           "CEREBRO_CLAUDE": "/nonexistent/stand-in", "CEREBRO_CODEX": "/nonexistent/stand-in"}
    step, answer, wrong = 0.5, b"\x1b]11;rgb:0000/0000/0000\x1b\\", b"shelf://other\r"
    asked = [(b" select", 2, b"\r", step), (b"Your name", 1, b"Tamsin Vellacourt\r", step),
             (b"Your work email", 1, b"tamsin@quillmoor.example\r", step)] + [
        (marker, 1, b"\r", step) for marker in (b"Team or organization name", b"Team or organization web domain",
                                                b"fact extraction", b"article compilation", b"Time zone")]
    text = on_a_pty(code, env, answer=answer, seconds=40, keys=(
        *asked, (b"Connection string", 1, wrong, step), (b"that login", 1, b"\x1b", step))).decode("utf-8", "replace")
    main = strip_escapes(re.sub(r"\x1b\[\?1049h.*?\x1b\[\?1049l", "", text, flags=re.DOTALL))
    view = text[text.rfind("\x1b[?1049h"):text.rfind("\x1b[?1049l")]
    assert "Connection string" in view and "that login" in view and "Connection string" not in main, main
    assert "that login" not in main and main.rstrip().endswith(shell_path(root.resolve()) + " and provide the "
                                                                "connection string when prompted"), main
    text = on_a_pty(code, env, answer=answer, seconds=40, keys=(
        (b"Connection string", 1, wrong, step), (b"that login", 1, LOGIN.encode() + b"\r", step),
        (b"connection verified", 1, b"\r"), (b"Model provider", 1, b"\x1b", step),
        (b"Connection string", 3, b"\x1b", step))).decode("utf-8", "replace")
    tried = text.find("Validating", text.find("that login"))
    assert text.rfind("\x1b[H", 0, tried) > text.find("that login"), text[-3000:]  # the view drawn anew, its line gone
    assert "Choose a provider and model" not in text  # the Enter typed early chose nothing
    assert text.find("Connection string", text.find("Model provider")) > 0, text[-3000:]  # back at the view
    assert strip_escapes(text).rstrip().endswith("Setup stopped. Run cerebro init again to finish."), text[-2000:]


def test_once_its_login_is_set_the_first_command_creates_the_store_with_the_id_trust_made_and_status_asks_no_upgrade(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = shelf(tmp_path, monkeypatch)
    made(root)
    id = waiting(root)[0]["id"]
    assert run("secrets", "set", "shelf-login", "--workspace", str(root), input=LOGIN + "\n").exit_code == 0
    status = run("status", "--workspace", str(root))
    assert status.exit_code == 0 and READY not in status.output, status.output
    store = ShelfStore.held[root.resolve()]
    assert (store.state(ID_KEY), store.state(RELEASE)) == (id, __version__) and not waiting(root)
    assert [entry["id"] for entry in records() if entry["path"] == str(root.resolve())] == [id]


def test_trusting_again_a_new_workspace_whose_store_waits_for_its_login_keeps_it_of_this_release(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = shelf(tmp_path, monkeypatch)
    made(root)
    assert run("trust", str(root)).exit_code == 0
    assert run("secrets", "set", "shelf-login", "--workspace", str(root), input=LOGIN + "\n").exit_code == 0
    status = run("status", "--workspace", str(root))
    assert status.exit_code == 0 and READY not in status.output, status.output


def test_init_and_trust_refuse_a_store_the_facts_layer_cannot_open_beside_with_the_stores_own_line(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = shelf(tmp_path, monkeypatch)

    line, sql = "the Shelf DB database has no vector extension: run ", "create extension vector"

    def no_search(self: ShelfStore) -> dict[str, Any]:  # as a database with no vector extension
        refused = SchemaError(line + sql)
        refused.commands = (sql,)
        raise refused

    monkeypatch.setattr(ShelfStore, "facts_settings", no_search)
    refused = run("init", str(root), "--store", "shelf", input=LOGIN + "\n")  # another string is not the fix
    assert refused.exit_code == 1, refused.output
    assert refused.output.startswith(f"Error: {line}{sql}\n")
    assert "shelf-login" not in open_secrets(settings_id(root), root=root).names()
    screen = Typed([LOGIN])
    assert not _store_login(root, screen, "Shelf DB", "shelf-login", "")
    assert screen.printer.key(sql) in screen.drawing.getvalue()  # the walk shows the SQL to run as a command
    assert run("secrets", "set", "shelf-login", "--workspace", str(root), input=LOGIN + "\n").exit_code == 0
    refused = run("trust", str(root))
    assert refused.exit_code == 1, refused.output
    assert refused.output.endswith(f"Error: {line}{sql}\n")


def test_a_store_that_holds_another_workspaces_id_is_refused_and_keeps_it_though_trust_waited_for_its_login(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = shelf(tmp_path, monkeypatch)
    made(root)
    ShelfStore.held[root.resolve()] = other = ShelfStore()
    other.set_state(ID_KEY, "another-workspace")
    assert run("secrets", "set", "shelf-login", "--workspace", str(root), input=LOGIN + "\n").exit_code == 0
    refused = run("serve", "--once", "--workspace", str(root))
    assert refused.exit_code == 1 and "is not a workspace you trust" in refused.output, refused.output
    with Cerebro(root, trusted=True):  # opened however it is trusted, the store keeps the id it holds
        pass
    assert (other.state(ID_KEY), other.state(RELEASE)) == ("another-workspace", None)


@pytest.mark.parametrize("swapped", ["of another id, its store waiting", "of the same id, its own store",
                                     "of the same id, its store unreadable"])
def test_another_workspace_put_where_a_trusted_one_was_is_refused_and_keeps_no_secret(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, swapped: str) -> None:
    root, other = shelf(tmp_path, monkeypatch), tmp_path / "other"
    if "waiting" in swapped:
        made(root)
        made(other)
    else:  # on SQLite, each store holding its own workspace's id
        for folder in (root, other):
            assert run("init", str(folder), *ANSWERS).exit_code == 0
        (other / "settings.yaml").write_text((root / "settings.yaml").read_text())
        if "unreadable" in swapped:
            (other / ".cerebro" / "cerebro.sqlite").write_text("not a cerebro store")
    (other / "extensions.py").write_text(f"open({str(tmp_path / 'RAN')!r}, 'w').close()\n")
    shutil.move(root, tmp_path / "moved")
    shutil.move(other, root)
    refused = run("secrets", "set", "fireworks", "--workspace", str(root), input="fw-swapped\n")
    assert refused.exit_code == 1 and "is not a workspace you trust" in refused.output, refused.output
    assert run("serve", "--once", "--workspace", str(root)).exit_code == 1  # untrusted, or its store refuses it
    assert not (tmp_path / "RAN").exists()
    assert not [kept for kept in secrets_dir().rglob("*") if kept.is_file() and b"fw-swapped" in kept.read_bytes()]


@pytest.mark.parametrize("change", ["providers", "copy"])
def test_a_workspace_trusted_again_before_its_login_is_set_waits_for_it_and_opens_once_it_is(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str) -> None:
    root = shelf(tmp_path, monkeypatch)
    made(root)
    if change == "providers":  # trusted no longer until it is trusted again
        with (root / "settings.yaml").open("a") as settings:
            settings.write('providers:\n  fireworks: { base_url: "https://gateway.example.internal" }\n')
        assert run("trust", str(root)).exit_code == 0
    else:
        shutil.copytree(root, tmp_path / "copy")
        root = tmp_path / "copy"
        assert run("trust", "--new-id", str(root)).exit_code == 0
    assert waiting(root)
    assert run("secrets", "set", "shelf-login", "--workspace", str(root), input=LOGIN + "\n").exit_code == 0
    assert run("status", "--workspace", str(root)).exit_code == 0 and not waiting(root)


def test_a_store_that_does_not_open_says_its_own_line_runs_none_of_its_code_and_never_says_it_is_untrusted(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = shelf(tmp_path, monkeypatch)
    made(root)
    (root / "extensions.py").write_text(f"open({str(tmp_path / 'RAN')!r}, 'w').close()\n")
    assert run("secrets", "set", "shelf-login", "--workspace", str(root), input="shelf://other\n").exit_code == 0
    broken = run("serve", "--once", "--workspace", str(root))  # trust waits for a login, and this one fails another way
    assert broken.exit_code == 1 and broken.output == ("Error: the shelf does not open with that login: run cerebro "
                                                       "secrets set shelf-login --workspace "
                                                       f"{shell_path(root.resolve())}\n"), broken.output
    assert not (tmp_path / "RAN").exists()
    (root / "extensions.py").unlink()
    assert run("secrets", "set", "shelf-login", "--workspace", str(root), input=LOGIN + "\n").exit_code == 0
    assert run("status", "--workspace", str(root)).exit_code == 0
    assert open_secrets(settings_id(root), root=root).delete("shelf-login")  # the login gone from a store that opened
    unset = run("status", "--workspace", str(root))
    assert unset.exit_code == 1 and "the Shelf DB connection string isn't set: run cerebro secrets set shelf-login" in \
        unset.output, unset.output


@pytest.mark.parametrize("clone", [False, True])
def test_a_store_new_to_a_trusted_workspace_holds_this_release_and_one_new_to_a_clone_asks_for_an_upgrade(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clone: bool) -> None:
    root = shelf(tmp_path, monkeypatch)
    assert run("init", str(root), *ANSWERS).exit_code == 0  # on SQLite
    if clone:  # a folder not trusted before, whose files name the store
        shutil.copytree(root, tmp_path / "clone", ignore=shutil.ignore_patterns(".cerebro"))
        root = tmp_path / "clone"
    else:
        assert run("secrets", "set", "shelf-login", "--workspace", str(root), input=LOGIN + "\n").exit_code == 0
    with (root / "settings.yaml").open("a") as settings:
        settings.write("store: { class: shelf }\n")
    assert run("trust", *(["--new-id"] if clone else []), str(root)).exit_code == 0
    if clone:
        assert run("secrets", "set", "shelf-login", "--workspace", str(root), input=LOGIN + "\n").exit_code == 0
    status = run("status", "--workspace", str(root))
    assert status.exit_code == 0 and (READY in status.output) == clone, status.output


def test_a_workspace_moved_to_a_store_whose_login_is_wrong_takes_the_right_one_and_is_trusted_again(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = shelf(tmp_path, monkeypatch)
    assert run("init", str(root), *ANSWERS).exit_code == 0  # on SQLite
    assert run("secrets", "set", "shelf-login", "--workspace", str(root), input="shelf://other\n").exit_code == 0
    with (root / "settings.yaml").open("a") as settings:
        settings.write("store: { class: shelf }\n")
    assert run("trust", str(root)).exit_code == 1  # the login is wrong: trust says to set it
    kept = run("secrets", "set", "shelf-login", "--workspace", str(root), input=LOGIN + "\n")
    assert kept.exit_code == 0, kept.output
    assert run("trust", str(root)).exit_code == 0 and run("status", "--workspace", str(root)).exit_code == 0


def test_secrets_set_asks_a_folder_trusted_before_records_kept_its_id_to_be_trusted_again_and_nothing_else_does(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = shelf(tmp_path, monkeypatch)
    assert run("init", str(root), *ANSWERS).exit_code == 0
    path = secrets_dir().parent / "trusted.json"
    path.write_text(json.dumps([{k: v for k, v in entry.items() if k != "settings"} for entry in records()]))
    assert run("status", "--workspace", str(root)).exit_code == 0
    refused = run("secrets", "set", "fireworks", "--workspace", str(root), input="fw-key\n")
    assert refused.exit_code == 1 and refused.output == (f"Error: {root.resolve()} was trusted by an older Cerebro, "
                                                         f"which kept no id for it: run cerebro trust {root.resolve()} "
                                                         "once, then this again\n"), refused.output
    assert run("trust", str(root)).exit_code == 0
    assert run("secrets", "set", "fireworks", "--workspace", str(root), input="fw-key\n").exit_code == 0
