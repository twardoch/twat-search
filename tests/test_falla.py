#!/usr/bin/env python3
# this_file: tests/test_falla.py
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock

if TYPE_CHECKING:
    from twat_search.web.engines.lib_falla.core.duckduckgo import DuckDuckGo


async def test_fetch_page_closes_page(duckduckgo: "DuckDuckGo") -> None:
    duckduckgo.browser = AsyncMock()
    page = duckduckgo.browser.new_context.return_value.new_page.return_value
    page.evaluate.return_value = False
    page.content.return_value = "<html>Fonts</html>"
    page.title.return_value = "Fonts"
    url = duckduckgo.get_url("FontLab")
    try:
        assert await duckduckgo._fetch_page(url) == "<html>Fonts</html>"
        assert page.goto.await_args.args == (url,)
        page.close.assert_awaited_once()
    finally:
        await duckduckgo._close_browser()
