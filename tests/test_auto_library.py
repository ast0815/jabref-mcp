"""The auto-detected library follows JabRef's focused library."""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

import pytest
from fastmcp import Client

from jabref_mcp.bibtex_io import LibrarySet
from jabref_mcp.config import Config
from jabref_mcp.server import create_app


def write_prefs(path: Path, focused: str | None, recent: list[str] | None = None) -> None:
    entries = []
    if focused is not None:
        entries.append(f'<entry key="lastFocused" value="{escape(focused)}"/>')
    if recent:
        entries.append(
            f'<entry key="recentDatabases" value="{escape(";".join(recent))}"/>'
        )
    path.write_text(
        "<?xml version='1.0' encoding='UTF-8'?><prefs>" + "".join(entries) + "</prefs>",
        encoding="utf-8",
    )


@pytest.fixture()
def libraries(tmp_path: Path) -> tuple[Path, Path]:
    first = tmp_path / "one.bib"
    second = tmp_path / "two_long.bib"
    first.write_text("@article{alpha, title={Alpha paper}}\n", encoding="utf-8")
    second.write_text("@article{beta, title={Beta paper}}\n", encoding="utf-8")
    return first, second


def test_follows_focused_library_without_restart(tmp_path: Path, libraries):
    first, second = libraries
    prefs = tmp_path / "prefs.xml"
    write_prefs(prefs, str(first))

    libs = LibrarySet(bib_files=[], auto_detect=True, prefs_path=str(prefs))
    assert [lib.path for lib in libs.libraries()] == [str(first)]

    write_prefs(prefs, str(second))
    assert [lib.path for lib in libs.libraries()] == [str(second)]
    assert libs.find_entry("beta") is not None


def test_falls_back_to_configured_files_when_prefs_missing(tmp_path: Path, libraries):
    _, second = libraries
    libs = LibrarySet(
        bib_files=[str(second)],
        auto_detect=True,
        prefs_path=str(tmp_path / "absent" / "prefs.xml"),
    )
    assert [lib.path for lib in libs.libraries()] == [str(second)]


def test_ignores_focused_library_that_no_longer_exists(tmp_path: Path, libraries):
    _, second = libraries
    prefs = tmp_path / "prefs.xml"
    write_prefs(prefs, str(tmp_path / "gone.bib"))

    libs = LibrarySet(bib_files=[str(second)], auto_detect=True, prefs_path=str(prefs))
    assert [lib.path for lib in libs.libraries()] == [str(second)]


def test_uses_recent_databases_as_last_resort(tmp_path: Path, libraries):
    first, second = libraries
    prefs = tmp_path / "prefs.xml"
    write_prefs(prefs, None, recent=[str(tmp_path / "gone.bib"), str(second)])

    libs = LibrarySet(bib_files=[str(first)], auto_detect=True, prefs_path=str(prefs))
    assert [lib.path for lib in libs.libraries()] == [str(second)]


async def test_list_libraries_reports_auto_source(tmp_path: Path, libraries):
    first, _ = libraries
    prefs = tmp_path / "prefs.xml"
    write_prefs(prefs, str(first))

    app = create_app(
        Config(bib_files=[], import_timeout=10, auto_library=True, prefs_path=str(prefs))
    )
    async with Client(app) as client:
        result = await client.call_tool("list_libraries", {})
        text = "".join(getattr(block, "text", "") for block in result.content)

    assert "one.bib" in text
    assert "source: JabRef's focused library" in text


def test_auto_library_is_off_unless_enabled(tmp_path: Path, libraries, monkeypatch):
    first, _ = libraries
    prefs = tmp_path / "prefs.xml"
    write_prefs(prefs, str(first))
    monkeypatch.setenv("JABREF_MCP_PREFS", str(prefs))

    monkeypatch.delenv("JABREF_MCP_AUTO_LIBRARY", raising=False)
    assert Config.from_env().auto_library is False

    monkeypatch.setenv("JABREF_MCP_AUTO_LIBRARY", "1")
    cfg = Config.from_env()
    assert cfg.auto_library is True
    assert cfg.prefs_path == str(prefs)
