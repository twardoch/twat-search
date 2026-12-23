# this_file: tests/unit/test_import.py
"""Importing twat-search must not require the removed cache packages."""

import json
import importlib
import sys
from unittest.mock import patch

import pytest

from twat_search.__main__ import main
from twat_search.web.api import search, search_detailed
from twat_search.web.cli import SearchCLI
from twat_search.web.config import Config
from twat_search.web.exceptions import SearchError

BLOCKED = ("twat_cache", "klepto", "aiocache")


def _fresh_import(blocked: tuple[str, ...]) -> None:
    with patch.dict(sys.modules, dict.fromkeys(blocked)):
        for name in list(sys.modules):
            if name == "twat_search" or name.startswith("twat_search."):
                del sys.modules[name]
        package = importlib.import_module("twat_search")
        importlib.import_module("twat_search.web.api")
        importlib.import_module("twat_search.__main__")
        assert "web" in package.__all__


def test_import_when_cache_packages_absent_then_succeeds() -> None:
    _fresh_import(BLOCKED)


def test_import_when_optional_backends_absent_then_stderr_is_empty(capsys: pytest.CaptureFixture[str]) -> None:
    _fresh_import(("playwright", "googlesearch", "scrape_bing", "duckduckgo_search", "loguru"))
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize(
    ("engine", "module", "extra"),
    [
        ("duckduckgo", "duckduckgo_search", "duckduckgo"),
        ("google_scraper", "googlesearch", "google_scraper"),
        ("bing_scraper", "scrape_bing", "bing_scraper"),
        ("google_browser", "playwright", "falla"),
    ],
)
async def test_search_when_backend_library_absent_then_failure_names_extra(
    engine: str, module: str, extra: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, module, None)
    response = await search_detailed("q", engines=[engine], config=Config())
    assert f"twat-search[{extra}]" in response.failures[0].message


def test_cli_json_when_backend_library_absent_then_output_is_parsable(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setitem(sys.modules, "duckduckgo_search", None)
    monkeypatch.setattr(sys, "argv", ["twat-search", "web", "q", "q", "--engine", "duckduckgo", "--explain", "--json"])
    with patch.object(SearchCLI, "_configure_logging"):
        main()
    assert "twat-search[duckduckgo]" in json.dumps(json.loads(capsys.readouterr().out))


async def test_flat_search_when_backend_library_absent_then_error_names_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "duckduckgo_search", None)
    with pytest.raises(SearchError, match=r"twat-search\[duckduckgo\]"):
        await search("q", engines=["duckduckgo"], config=Config())
