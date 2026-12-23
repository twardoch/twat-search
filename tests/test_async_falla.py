#!/usr/bin/env python3
# this_file: tests/test_async_falla.py
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, patch

if TYPE_CHECKING:
    from twat_search.web.engines.lib_falla.core.duckduckgo import DuckDuckGo


async def test_async_search_parses_result(duckduckgo: "DuckDuckGo") -> None:
    html = '<div class="result"><a class="result__a result__title" href="https://example.org/">Fonts</a></div>'
    with patch.object(duckduckgo, "_fetch_page", AsyncMock(return_value=html)) as fetch:
        results = await duckduckgo.search_async("FontLab")
    fetch.assert_awaited_once_with(duckduckgo.get_url("FontLab"))
    assert results == [{"title": "Fonts", "link": "https://example.org/", "snippet": ""}]
