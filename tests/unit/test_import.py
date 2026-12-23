# this_file: tests/unit/test_import.py
"""Importing twat-search must not require the removed cache packages."""

import json
import subprocess
import sys

import pytest

BLOCKED = ("twat_cache", "klepto", "aiocache")


def test_import_when_cache_packages_absent_then_succeeds() -> None:
    code = (
        "import sys\n"
        f"sys.modules.update(dict.fromkeys({BLOCKED!r}))\n"
        "import twat_search, twat_search.web.api, twat_search.__main__\n"
        "assert 'web' in twat_search.__all__\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, check=False)

    assert result.returncode == 0, result.stderr


def test_import_when_optional_backends_absent_then_stderr_is_empty() -> None:
    blocked = ("playwright", "googlesearch", "scrape_bing", "duckduckgo_search", "loguru")
    code = f"import sys\nsys.modules.update(dict.fromkeys({blocked!r}))\nimport twat_search.web.api\n"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, check=False)

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""


@pytest.mark.parametrize(
    ("engine", "module", "extra"),
    [
        ("duckduckgo", "duckduckgo_search", "duckduckgo"),
        ("google_scraper", "googlesearch", "google_scraper"),
        ("bing_scraper", "scrape_bing", "bing_scraper"),
        ("google_browser", "playwright", "falla"),
    ],
)
def test_search_when_backend_library_absent_then_failure_names_extra(engine: str, module: str, extra: str) -> None:
    code = (
        "import asyncio, sys\n"
        f"sys.modules[{module!r}] = None\n"
        "from twat_search.web.api import search_detailed\n"
        "from twat_search.web.config import Config\n"
        f"response = asyncio.run(search_detailed('q', engines=[{engine!r}], config=Config()))\n"
        "print(response.failures[0].message)\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, check=False)

    assert result.returncode == 0, result.stderr
    assert f"twat-search[{extra}]" in result.stdout


def test_cli_json_when_backend_library_absent_then_output_is_parsable() -> None:
    code = (
        "import sys\n"
        "sys.modules['duckduckgo_search'] = None\n"
        "sys.argv = ['twat-search', 'web', 'q', 'q', '-e', 'duckduckgo', '--explain', '--json']\n"
        "from twat_search.__main__ import main\n"
        "main()\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, check=False)

    assert "twat-search[duckduckgo]" in json.dumps(json.loads(result.stdout)), result.stdout


def test_flat_search_when_backend_library_absent_then_error_names_extra() -> None:
    code = (
        "import asyncio, sys\n"
        "sys.modules['duckduckgo_search'] = None\n"
        "from twat_search.web.api import search\n"
        "from twat_search.web.config import Config\n"
        "asyncio.run(search('q', engines=['duckduckgo'], config=Config()))\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, check=False)

    assert "SearchError" in result.stderr
    assert "twat-search[duckduckgo]" in result.stderr
