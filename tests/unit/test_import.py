# this_file: tests/unit/test_import.py
"""Importing twat-search must not require the removed cache packages."""

import subprocess
import sys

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
