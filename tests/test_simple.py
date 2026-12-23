#!/usr/bin/env python3
# this_file: tests/test_simple.py
from unittest.mock import AsyncMock, MagicMock


async def test_fetch_page_with_selector(playwright_factory: MagicMock) -> None:
    from twat_search.web.engines.lib_falla.core.fetch_page import fetch_page  # noqa: PLC0415

    browser = AsyncMock()
    playwright_factory.return_value.__aenter__.return_value.chromium.launch = AsyncMock(return_value=browser)
    page = browser.new_context.return_value.new_page.return_value
    page.content.return_value = "<body>Example</body>"
    assert await fetch_page("https://example.org", "body") == "<body>Example</body>"
    page.wait_for_selector.assert_awaited_once_with("body", timeout=5000)
    browser.close.assert_awaited_once()
