"""Source files: a workspace's `sources/` folder becomes connectors, and a bad file is refused alone with one line."""

from __future__ import annotations

from pathlib import Path

import pytest

from cerebro.connectors.files import FilesConnector
from cerebro.source import Select, SourceError, load_sources, read_source

# sources/local.yaml as a new workspace's base copies it.
LOCAL_YAML = """\
# Notes, call notes and emails you drop into local/ in this workspace, one
# record per file, its body the text. connect adds a source with your login.
kind: files
select:
  - glob: "local/**/*.md"
    extract: facts
"""
CRM = "kind: salesforce\norg: work\ndefault_window: last_30_days\nobjects:\n  Account: { identity: { salesforce_id: Id } }\n"


def workspace(tmp_path: Path, files: dict[str, str]) -> Path:
    (tmp_path / "sources").mkdir()
    for name, text in files.items():
        (tmp_path / "sources" / name).write_text(text)
    return tmp_path


def test_a_workspaces_sources_become_connectors_and_a_bad_file_or_a_kind_with_no_connector_stops_only_itself(
        tmp_path: Path) -> None:
    root = workspace(tmp_path, {"local.yaml": LOCAL_YAML, "crm.yaml": CRM, "broken.yaml": "kind: files\ningest: 90d\n",
                            "notes.txt": "not a source"})
    (root / "local").mkdir()
    (root / "local" / "call.md").write_text("Topic: Apollo\n\nWe met.\n")
    (root / "local" / "empty.md").write_text("")
    (root / "local" / "readme.txt").write_text("Not markdown, so the glob leaves it out.")
    found = load_sources(root, {"files": FilesConnector})
    assert [c.name for c in found.connectors] == ["local"]
    assert [r.id for r in found.connectors[0].list().records] == ["local/call.md", "local/empty.md"]
    assert found.refused == [("sources/broken.yaml line 2: ingest: 90d is no range: write all or none, a range such as "
                              "last_90_days or this_quarter, or a list of ranges, as [last_90_days, next_14_days]")]
    assert found.notices == ["sources/crm.yaml: kind salesforce has no connector here: it loads and lists nothing"]
    crm = next(f for f in found.files if f.name == "crm")
    assert crm.default() == ("last_30_days",) and crm.floor() == ("last_90_days",) and crm.settings["org"] == "work"
    local = next(f for f in found.files if f.name == "local")
    assert local.kind == "files" and local.select[0].glob == "local/**/*.md" and local.select[0].extract == "facts"
    assert local.floor() == local.default() == ("all",)
    assert load_sources(tmp_path / "nowhere", {}).files == []


@pytest.mark.parametrize(("text", "line"), [
    ("kind: files\ningest: [last_30_days, last_month]\n", "ingest: last_month is no range"),
    ("kind: files\ningest: [none, last_30_days]\n", "ingest: none is never in a list: write ingest: none alone"),
    ("kind: files\ndefault_window: none\n", "default_window: none is no range: write all, a range"),
    ("kind: files\nextract: none\n", "extract none: write one of facts or records"),
    ("kind: files\nselect:\n  - extract: facts\n", "select[0]: glob is required"),
    ("kind: files\nselect:\n  - glob: a/*.md\n    id: \"{name}\"\n", "select[0].id: {name} is not a template"),
    ("kind: files\nselect:\n  - glob: a/*.md\n    id: \"{row.id}\"\n", "{row.id} needs rows"),
    ("kind: files\nselect:\n  - glob: a/*.md\n    globs: b\n", "select[0].globs is not a key"),
    ("kind: files\nrepos: [a/b]\n", "repos belongs to a source of kind github"),
    ("kind: files\nfolder: notes\n", "line 2: folder is not a key a source of kind files reads"),
    ("kind: gong\nteams: [ENG]\n", "teams belongs to a source of kind linear"),
    ("kind: gmail\nlabels: [INBOX]\n", "line 2: labels is not a key a source of kind gmail reads"),
    ("kind: linear\nteams: [ENG]\nprojects: [x]\n", "line 3: projects is not a key a source of kind linear reads"),
    ("kind: mcp\ncommand: run\nbinding: contract\nbindings: x\n", "line 4: bindings is not a key a source of kind mcp"),
    ("kind: files\nbinding: contract\n", "binding belongs to a source of kind mcp"),
    ("kind: crm\n", "kind crm is not a kind of source"),
    ("default_window: last_30_days\n", "kind is missing"),
    ("kind: gong\nauth: { item: x }\n", "auth: write a word such as oauth"),
    ("kind: mcp\nurl: https://x.example\ncommand: run\n", "url and command"),
    ("kind: files\nkind: files\n", "line 2: the key kind is given twice: fix the YAML"),
])
def test_a_bad_source_file_is_refused_with_one_line_that_names_the_file_and_the_key(tmp_path: Path, text: str,
                                                                                   line: str) -> None:
    path = tmp_path / "local.yaml"
    path.write_text(text)
    with pytest.raises(SourceError) as refused:
        read_source(path)
    message = str(refused.value)
    assert message.startswith("sources/local.yaml ") and line in message and "\n" not in message


def test_a_built_kind_keeps_the_lines_of_its_own(tmp_path: Path) -> None:
    (tmp_path / "work.yaml").write_text("kind: linear\nteams: [ENG]\n")
    (tmp_path / "crm.yaml").write_text(CRM)
    assert read_source(tmp_path / "work.yaml").settings == {"teams": ["ENG"]}
    assert read_source(tmp_path / "crm.yaml").settings == {
        "org": "work", "objects": {"Account": {"identity": {"salesforce_id": "Id"}}}}


@pytest.mark.parametrize(("text", "floor", "default"), [
    ("kind: gmail\n", ("last_90_days",), ("last_90_days",)),
    ("kind: files\n", ("all",), ("all",)),
    ("kind: calendar\n", ("last_90_days", "next_14_days"), ("last_90_days", "next_14_days")),
    ("kind: salesforce\n", ("last_90_days",), ("last_90_days", "next_14_days")),
    ("kind: mcp\ncommand: run\nbinding:\n  list: { tool: t, args: { query: select id from rows } }\n",
     ("last_90_days",), ("all",)),
    ("kind: calendar\ningest: none\ndefault_window: [last_30_days, next_7_days]\n", (),
     ("last_30_days", "next_7_days")),
])
def test_what_a_source_reads_unasked_and_how_far_a_windowless_line_reaches_are_its_files_or_its_kinds(
        tmp_path: Path, text: str, floor: tuple[str, ...], default: tuple[str, ...]) -> None:
    path = tmp_path / "s.yaml"
    path.write_text(text)
    source = read_source(path)
    assert (source.floor(), source.default()) == (floor, default)


def test_a_fiscal_range_is_refused_while_workspace_md_states_no_fiscal_year(tmp_path: Path) -> None:
    from cerebro.source import load_sources

    (tmp_path / "sources").mkdir()
    (tmp_path / "sources" / "notes.yaml").write_text("kind: files\ningest: this_fiscal_year\n")
    assert load_sources(tmp_path, {"files": lambda source, root: None}).refused == [(
        "sources/notes.yaml line 2: ingest: this_fiscal_year needs the fiscal year's start, and workspace.md states none: add "
        "a rule such as \"The fiscal year starts February 1.\", or write another range")]
    (tmp_path / "workspace.md").write_text("The fiscal year starts February 1.\n")
    assert load_sources(tmp_path, {"files": lambda source, root: None}).refused == []


def test_every_line_of_a_source_file_reads_into_its_record(tmp_path: Path) -> None:
    path = tmp_path / "shared.yaml"
    path.write_text("kind: files\nextract: records\nrefresh: 1d\n"
                    "select:\n  - glob: \"~/shared/*.md\"\n    extract: facts\n    id: \"shared:{path}\"\n"
                    "    url: \"https://files.example/{path}\"\n    at: \"2026-11-01\"\n"
                    "    identity: { origin: \"{path}\" }\n    fields: { kind: shared, size: 3 }\n")
    source = read_source(path)
    assert (source.name, source.extract, source.refresh) == ("shared", "records", "1d")
    assert source.select == [Select(glob="~/shared/*.md", extract="facts", id="shared:{path}",
                                    url="https://files.example/{path}", at="2026-11-01",
                                    identity={"origin": "{path}"}, fields={"kind": "shared", "size": "3"})]
    assert source.settings == {} and source.path == path
    mcp = tmp_path / "wiki.yaml"
    mcp.write_text("kind: mcp\ncommand: wiki-server\nenv: [WIKI_TOKEN]\nbinding: contract\ncapabilities: [fetch_by_id]\n")
    read = read_source(mcp)
    assert read.env == ["WIKI_TOKEN"] and read.command == "wiki-server" and read.capabilities == ["fetch_by_id"]
    assert read.settings == {"binding": "contract"}


def test_a_span_reads_hours_as_hours() -> None:
    from datetime import timedelta

    from cerebro.source import span

    assert span("36h") == timedelta(hours=36) and span("90d") == timedelta(days=90)


@pytest.mark.parametrize(("text", "said"), [
    ('kind: files\nselect:\n  - glob: "notes/*.md"\n    into: things\n', r"line 4: select\[0\]\.into"),
    ('kind: files\ninto: things\nselect:\n  - glob: "notes/*.md"\n', r"line 2: into")])
def test_a_source_file_that_sends_records_into_a_collection_is_refused_with_its_line(
        tmp_path: Path, text: str, said: str) -> None:
    path = tmp_path / "notes.yaml"
    path.write_text(text)
    with pytest.raises(SourceError, match=rf"^sources/notes.yaml {said}: a record lands in no collection, and an "
                                          r"article reads the records that carry its keys: delete into"):
        read_source(path)
