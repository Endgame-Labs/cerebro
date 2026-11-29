"""`cerebro admit <collection>/<slug>`: a caller adds an article to the working set by hand, at any time, by its path
in slug form, and it is their decision, so it lands in the call, whether or not a curator keeps the collection. With
one path, `--title` names it and each `--identity name=value` gives it a key. An archived article comes back. Each
path is admitted on its own, and the failures are joined."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner, Result

from cerebro import Cerebro, cli
from cerebro.article import Identity
from cerebro.caller import Caller
from cerebro.cli import main
from cerebro.fakes import FakeConnector, FakeExtraction

CURATOR = "---\nevidence:\n  - query: { from: facts }\nheartbeat: [manual]\n---\n\nKeep {0}.\n"


class Workspace:
    def __init__(self, root: Path, monkeypatch: pytest.MonkeyPatch, *curated: str):
        self.root = root
        (root / "agents").mkdir(parents=True)
        (root / "settings.yaml").write_text("{}\n")
        for collection in curated:
            (root / "agents" / collection).mkdir()
            (root / "agents" / collection / "curator.md").write_text(CURATOR.replace("{0}", collection))
        self.extraction = FakeExtraction()
        monkeypatch.setattr(cli, "open_workspace", lambda folder: self.open())

    def open(self) -> Cerebro:
        return Cerebro(self.root, extraction=self.extraction, connectors=[FakeConnector("src", [])])

    def run(self, *args: str) -> Result:
        return CliRunner().invoke(main, ["admit", *args, "--workspace", str(self.root)])

    def article(self, id: str) -> Identity | None:
        with self.open() as workspace:
            found = workspace.store.article(id)
            return found.identity if found is not None else None


def test_an_admit_with_a_title_and_keys_makes_the_article_in_the_call(tmp_path: Path,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    w = Workspace(tmp_path / "w", monkeypatch, "things")
    done = w.run("things/alder-works", "--title", "Alder Works", "--identity", "domain=alder.example")
    assert done.exit_code == 0 and done.output == "things/alder-works is a new article in the working set.\n"
    made = w.article("things/alder-works")
    assert made is not None and (made.title, made.keys, made.status) == ("Alder Works", {"domain": ["alder.example"]},
                                                                         "active")
    assert made.admitted_by == Caller("you", "person")


def test_an_admit_with_no_identity_makes_a_keyless_article_where_no_curator_keeps_the_collection(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = Workspace(tmp_path / "w", monkeypatch)
    assert w.run("things/pat-quill", "--title", "Pat Quill").exit_code == 0
    made = w.article("things/pat-quill")
    assert made is not None and (made.title, made.keys) == ("Pat Quill", {})


def test_a_path_not_in_slug_form_is_refused_with_the_form_and_nothing_is_made(tmp_path: Path,
                                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    w = Workspace(tmp_path / "w", monkeypatch, "things")
    refused = w.run("things/Alder Works")
    assert refused.exit_code == 1, refused.output
    assert refused.output == ('Error: admit things/Alder Works: it is not a path in slug form: cerebro admit '
                              'things/alder-works --title "Alder Works"\n')
    assert w.article("things/alder-works") is None


def test_an_admit_of_a_path_in_the_working_set_is_refused_naming_it_and_a_title_another_has_is_no_bar(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = Workspace(tmp_path / "w", monkeypatch, "things")
    assert w.run("things/alder", "--title", "Alder").exit_code == 0
    again = w.run("things/alder")
    assert again.exit_code == 1 and "admit: things/alder is in the working set already: edit changes it" in again.output
    assert w.run("things/alder-works", "--title", "Alder").exit_code == 0
    assert w.article("things/alder-works").title == "Alder"  # type: ignore[union-attr]


def test_an_archived_article_comes_back_unchanged_and_with_a_title_takes_it(tmp_path: Path,
                                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    w = Workspace(tmp_path / "w", monkeypatch, "things")
    with w.open() as workspace:
        workspace.store.create(Identity("things/birch", "things", "Birch", {"code": ["b1"]}, "archived"))
    back = w.run("things/birch")
    assert back.exit_code == 0 and back.output == "things/birch joins the working set again.\n"
    assert (w.article("things/birch").status, w.article("things/birch").keys) == (  # type: ignore[union-attr]
        "active", {"code": ["b1"]})
    with w.open() as workspace:
        workspace.act(Caller("you", "person"), "archive", {"article": "things/birch", "reason": "quiet"})
    assert w.run("things/birch", "--title", "Birch Yard", "--identity", "site=yard").exit_code == 0
    again = w.article("things/birch")
    assert again is not None and (again.title, again.keys) == ("Birch Yard", {"code": ["b1"], "site": ["yard"]})


def test_title_and_identity_go_with_one_article_and_an_identity_is_name_equals_value(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = Workspace(tmp_path / "w", monkeypatch, "things")
    several = w.run("things/alder", "things/birch", "--title", "Alder")
    assert several.exit_code == 2 and "--title and --identity go with one article" in several.output
    bare = w.run("things/alder", "--identity", "domain")
    assert bare.exit_code == 2 and "--identity domain is not name=value: give it as --identity project=Atlas" in \
        bare.output
    assert w.article("things/alder") is None


def test_each_path_is_admitted_on_its_own_and_the_failures_are_joined(tmp_path: Path,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    w = Workspace(tmp_path / "w", monkeypatch, "things")
    done = w.run("things/alder", "things/Birch Yard", "things/cedar")
    assert done.exit_code == 1, done.output
    assert w.article("things/alder") is not None and w.article("things/cedar") is not None
    assert "things/Birch Yard: it is not a path in slug form" in done.output


def test_no_path_is_a_usage_error_that_exits_2(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = Workspace(tmp_path / "w", monkeypatch, "projects")
    refused = w.run()
    assert refused.exit_code == 2 and "cerebro admit <collection>/<slug>" in refused.output


def test_the_slug_lowers_each_letter_on_its_own() -> None:
    """The slug lowers letter by letter, so a capital I with a dot is an i, never an i and a mark."""
    from cerebro.records import _slug

    assert _slug("İstanbul") == "istanbul" and _slug("Café Zürich") == "café-zürich"
