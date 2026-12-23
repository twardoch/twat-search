# this_file: tests/unit/web/engines/test_optional_imports.py
"""Direct engine imports must identify any missing optional dependency."""

import sys
from importlib import import_module

import pytest


@pytest.mark.parametrize(
    "module",
    ["duckduckgo", "falla", "lib_falla.core", "lib_falla.core.fetch_page", "lib_falla.main", "lib_falla.utils"],
)
def test_direct_import_without_library_names_extra(module: str, monkeypatch: pytest.MonkeyPatch) -> None:
    library, extra = ("duckduckgo_search", "duckduckgo") if module == "duckduckgo" else ("playwright", "falla")
    prefix = "twat_search.web.engines."
    monkeypatch.setitem(sys.modules, library, None)
    monkeypatch.setitem(sys.modules, "playwright.async_api", None)
    for name in list(sys.modules):
        if name.startswith((prefix + "lib_falla.", prefix + module)):
            monkeypatch.delitem(sys.modules, name)

    if module.startswith("lib_falla."):
        assert import_module(prefix + module)
    else:
        with pytest.raises(ImportError, match=rf"twat-search\[{extra}\]"):
            import_module(prefix + module)
