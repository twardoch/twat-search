# this_file: src/twat_search/web/engines/lib_falla/core/falla.py
"""
Base Falla class for search engine scraping.

This module provides the base class for all Falla search engine scrapers.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import re
import subprocess
import sys
from importlib import import_module
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any, ClassVar, Optional, Union

import bs4
import requests
from bs4 import BeautifulSoup

from twat_search.web.browser_transport import (
    BrowserChallengeError,
    build_browser_evidence,
    write_browser_failure_evidence,
)
from twat_search.web.engines.lib_falla.settings import SPLASH_SCRAP_URL
from twat_search.web.scraper_transport import fetch_scraper_html

if TYPE_CHECKING:
    from collections.abc import Mapping

    from playwright.async_api import Browser, BrowserContext

    from twat_search.web.config import BrowserConfig, ProxyConfig


def _playwright() -> ModuleType:
    try:
        return import_module("playwright.async_api")
    except ImportError as exc:
        msg = "Install twat-search[falla] to use browser engines"
        raise ImportError(msg) from exc


# Set up logger
logger = logging.getLogger(__name__)


class Falla:
    """
    Base class for all Falla search engine implementations.

    This class provides common functionality for web scraping search engines,
    including methods for making requests, parsing HTML, and extracting results.
    It supports both synchronous and asynchronous operation.
    """

    def __init__(self, name: str = "") -> None:
        """
        Initialize a new Falla search engine instance.

        Args:
            name: The name of the search engine
        """
        self.name = name
        self.results: list[dict[str, str]] = []
        self.use_method = "requests"  # Default to requests, can be "requests", "playwright", or "splash"
        self.container_element: tuple[str, Mapping[str, Any]] = ("div", {})

        # Playwright-specific attributes
        self.browser: Browser | None = None
        self.browser_context: BrowserContext | None = None
        self.max_retries = 3
        self.current_retry = 0
        self.wait_for_selector: str | None = None
        self.browser_config: BrowserConfig | None = None
        self.proxy_config: ProxyConfig | None = None
        self.current_query = ""

    def _get_browser_config(self) -> BrowserConfig:
        """Return browser config without importing global config during module load."""
        if self.browser_config is None:
            from twat_search.web.config import BrowserConfig  # noqa: PLC0415

            self.browser_config = BrowserConfig()
        return self.browser_config

    def _get_proxy_config(self) -> ProxyConfig:
        """Return proxy config without importing global config during module load."""
        if self.proxy_config is None:
            from twat_search.web.config import ProxyConfig  # noqa: PLC0415

            self.proxy_config = ProxyConfig()
        return self.proxy_config

    async def _initialize_browser(self) -> None:
        """
        Initialize the Playwright browser if not already initialized.
        """
        if self.browser is None:
            browser_config = self._get_browser_config()
            p = await _playwright().async_playwright().start()
            browser_type = getattr(p, browser_config.browser_type)
            self.browser = await browser_type.launch(**browser_config.launch_kwargs())

        if self.browser_context is None and self.browser is not None:
            browser_config = self._get_browser_config()
            self.browser_context = await self.browser.new_context(
                **browser_config.context_kwargs(self._get_proxy_config()),
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
            )

    async def _content_or_raise_browser_challenge(self, page: Any, url: str) -> str:
        """Return page HTML or raise structured evidence for challenge pages."""
        html = await page.content()
        try:
            title = await page.title()
        except Exception:
            title = None

        evidence = build_browser_evidence(
            engine=self.name or self.__class__.__name__,
            query=self.current_query,
            html=html,
            url=url,
            title=title,
        )
        if not evidence.blocked and not evidence.needs_consent:
            return html

        screenshot: bytes | None = None
        browser_config = self._get_browser_config()
        if browser_config.screenshots_on_failure:
            with contextlib.suppress(Exception):
                screenshot = await page.screenshot()

        with contextlib.suppress(Exception):
            evidence = write_browser_failure_evidence(
                engine=self.name or self.__class__.__name__,
                query=self.current_query,
                html=html,
                config=browser_config,
                url=url,
                title=title,
                screenshot=screenshot,
            )
        raise BrowserChallengeError(evidence)

    async def _close_browser(self) -> None:
        """
        Close the Playwright browser and context if they exist.
        """
        if self.browser_context:
            await self.browser_context.close()
            self.browser_context = None

        if self.browser:
            await self.browser.close()
            self.browser = None

    async def _fetch_page(self, url: str) -> str:
        """
        Fetch a page using Playwright.

        Args:
            url: URL to fetch

        Returns:
            HTML content as string
        """
        playwright = _playwright()

        page = None
        try:
            await self._initialize_browser()
            if not self.browser_context:
                logger.error("Browser context not initialized")
                return ""

            page = await self.browser_context.new_page()

            # Set timeout for navigation to prevent hanging
            browser_config = self._get_browser_config()
            await page.goto(url, timeout=browser_config.navigation_timeout * 1000, wait_until="domcontentloaded")

            # Wait a moment for JavaScript to render content
            try:
                # If we know what to wait for (a selector), use that
                if self.wait_for_selector:
                    logger.info(f"Waiting for selector: {self.wait_for_selector}")
                    await page.wait_for_selector(
                        self.wait_for_selector,
                        timeout=browser_config.action_timeout * 1000,
                    )
                else:
                    # Otherwise wait a short time
                    await asyncio.sleep(2)
            except playwright.TimeoutError:
                # If timeout occurs when waiting for selector, continue anyway
                logger.warning(f"Timeout waiting for selector in {self.name}")

            return await self._content_or_raise_browser_challenge(page, url)
        except BrowserChallengeError:
            raise
        except Exception as e:
            logger.error(f"Error fetching page with Playwright: {e}")
            self.current_retry += 1
            if self.current_retry < self.max_retries:
                # Wait before retrying
                await asyncio.sleep(2)
                return await self._fetch_page(url)
            return ""
        finally:
            if page:
                await page.close()

    def get_element_from_type(
        self,
        bs_obj: bs4.element.Tag,
        type_elem: str,
        attr_elem: dict[str, Any],
    ) -> bs4.element.Tag | None:
        """
        Get a BeautifulSoup element by type and attributes.

        Args:
            bs_obj: BeautifulSoup object
            type_elem: HTML element type (e.g., 'div', 'a')
            attr_elem: Dictionary of attributes to match

        Returns:
            BeautifulSoup element or None if not found
        """
        try:
            result = bs_obj.find(type_elem, attr_elem)
            return result if isinstance(result, bs4.element.Tag) else None
        except Exception as e:
            logger.debug(f"Error getting element: {e}")
            return None

    def get_tag(
        self,
        element: bs4.element.Tag,
        _type: str = "div",
        _attr: dict[str, Any] | None = None,
    ) -> bs4.element.Tag | None:
        """
        Get a tag from within an element.

        Args:
            element: Parent BeautifulSoup element
            _type: Type of tag to find
            _attr: Attributes to match

        Returns:
            BeautifulSoup element or None if not found
        """
        if _attr is None:
            _attr = {}
        try:
            result = element.find(_type, _attr)
            return result if isinstance(result, bs4.element.Tag) else None
        except Exception as e:
            logger.debug(f"Error getting tag: {e}")
            return None

    async def parse_entry_point_async(self, entry_point: str) -> BeautifulSoup | None:
        """
        Parse the entry point URL and return a BeautifulSoup object asynchronously.

        Args:
            entry_point: URL to parse

        Returns:
            BeautifulSoup object or None if parsing fails
        """
        try:
            if self.use_method == "playwright":
                content = await self._fetch_page(entry_point)
                return BeautifulSoup(content, "html.parser")
            if self.use_method == "splash":
                return BeautifulSoup(self.scrapy_splash_request(entry_point), "html.parser")
            # requests
            return BeautifulSoup(self.get_html_content(entry_point), "html.parser")
        except Exception as e:
            logger.error(f"Error parsing entry point: {e}")
            return None

    def parse_entry_point(self, entry_point: str) -> BeautifulSoup | None:
        """
        Parse the entry point URL and return a BeautifulSoup object.

        Args:
            entry_point: URL to parse

        Returns:
            BeautifulSoup object or None if parsing fails
        """
        try:
            if self.use_method == "playwright":
                # Check if we're already in an event loop
                try:
                    loop = asyncio.get_running_loop()
                    # We're in an event loop, use a coroutine directly
                    if loop.is_running():
                        # Create a new future and run the coroutine
                        content_future = asyncio.create_task(self._fetch_page_sync(entry_point))
                        # Wait for the future to complete
                        content = loop.run_until_complete(content_future)
                    else:
                        # Loop exists but not running
                        content = loop.run_until_complete(self._fetch_page_sync(entry_point))
                except RuntimeError:
                    # No event loop exists, create one
                    content = asyncio.run(self._fetch_page_sync(entry_point))

                if not content:
                    logger.warning(f"No content returned from {entry_point}")
                    return None

                return BeautifulSoup(content, "html.parser")

            if self.use_method == "splash":
                return BeautifulSoup(self.scrapy_splash_request(entry_point), "html.parser")

            # requests method
            return BeautifulSoup(self.get_html_content(entry_point), "html.parser")
        except Exception as e:
            logger.error(f"Error parsing entry point: {e}", exc_info=True)
            return None

    async def _fetch_page_sync(self, url: str) -> str:
        """
        Fetch a page using Playwright for synchronous operations.
        This is a separate method to avoid issues with nested event loops.

        Args:
            url: URL to fetch

        Returns:
            HTML content as string
        """
        playwright = _playwright()

        try:
            async with playwright.async_playwright() as p:
                browser_config = self._get_browser_config()
                browser_type = getattr(p, browser_config.browser_type)
                browser = await browser_type.launch(**browser_config.launch_kwargs())
                try:
                    context = await browser.new_context(
                        **browser_config.context_kwargs(self._get_proxy_config()),
                        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
                    )

                    page = await context.new_page()
                    # Increase timeout to 60 seconds for slow connections
                    await page.goto(
                        url, timeout=browser_config.navigation_timeout * 1000, wait_until="domcontentloaded"
                    )

                    # Wait for selector if specified
                    if self.wait_for_selector:
                        try:
                            logger.info(f"Waiting for selector: {self.wait_for_selector}")
                            # Increase timeout to 10 seconds for selector
                            await page.wait_for_selector(
                                self.wait_for_selector,
                                timeout=browser_config.action_timeout * 1000,
                            )
                        except playwright.TimeoutError:
                            # If timeout occurs when waiting for selector, continue anyway
                            logger.warning(f"Timeout waiting for selector in {self.name}")
                    else:
                        # Otherwise wait a short time
                        await asyncio.sleep(2)

                    content = await self._content_or_raise_browser_challenge(page, url)
                    logger.info(f"Got content length: {len(content)}")

                    # Log a preview of the content for debugging
                    if len(content) > 0:
                        logger.debug(f"Content preview: {content[:200]}...")
                    else:
                        logger.warning("Received empty content")

                    return content
                finally:
                    await browser.close()
        except BrowserChallengeError:
            raise
        except Exception as e:
            logger.error(f"Error fetching page with Playwright: {e}")
            self.current_retry += 1
            if self.current_retry < self.max_retries:
                # Wait before retrying with exponential backoff
                wait_time = 2**self.current_retry  # 2, 4, 8, 16...
                logger.info(f"Retrying in {wait_time} seconds (attempt {self.current_retry + 1}/{self.max_retries})")
                await asyncio.sleep(wait_time)
                return await self._fetch_page_sync(url)
            return ""

    def get_each_elements(self, elements: bs4.element.ResultSet) -> list[dict[str, str]]:
        """
        Extract search results from a list of elements.

        Args:
            elements: List of BeautifulSoup elements

        Returns:
            List of dictionaries containing search results
        """
        elements_list: list[dict[str, str]] = []

        for elm in elements[:10]:
            try:
                title = self.get_title(elm) or ""
                link = self.get_link(elm) or ""
                snippet = self.get_snippet(elm) or ""

                if link:  # Only add results with a valid link
                    elements_list.append(
                        {
                            "title": title,
                            "link": link,
                            "snippet": snippet,
                        },
                    )
            except Exception as e:
                logger.debug(f"Error processing element: {e}")
                continue

        return elements_list

    def scrapy_splash_request(self, entry_point: str) -> str:
        """
        Use Splash to render JavaScript before scraping.

        Args:
            entry_point: URL to scrape

        Returns:
            HTML content as string
        """
        try:
            splash_url = f"{SPLASH_SCRAP_URL}/render.html?url={entry_point}&timeout=10&wait=0.5"
            return requests.get(splash_url, timeout=30).text
        except Exception as e:
            logger.error(f"Error using Splash: {e}")
            return ""

    def get_html_content(self, url: str) -> str:
        """
        Get HTML content from a URL using requests.

        Args:
            url: URL to fetch

        Returns:
            HTML content as string
        """
        return fetch_scraper_html(url, proxy_config=self._get_proxy_config())

    async def fetch_async(self, entry_point: str) -> list[dict[str, str]]:
        """
        Fetch and parse search results from an entry point URL asynchronously.

        Args:
            entry_point: URL to fetch

        Returns:
            List of dictionaries containing search results
        """
        try:
            html_parser = await self.parse_entry_point_async(entry_point)
            if html_parser:
                # Use ** unpacking to handle various BeautifulSoup attribute types
                elements = html_parser.find_all(self.container_element[0], attrs=dict(self.container_element[1]))
                return self.get_each_elements(elements)
            return []
        except Exception as e:
            logger.error(f"Error fetching results: {e}")
            return []

    def fetch(self, entry_point: str) -> list[dict[str, str]]:
        """
        Fetch and parse search results from an entry point URL.

        Args:
            entry_point: URL to fetch

        Returns:
            List of dictionaries containing search results
        """
        try:
            html_parser = self.parse_entry_point(entry_point)
            if html_parser:
                # Use ** unpacking to handle various BeautifulSoup attribute types
                elements = html_parser.find_all(self.container_element[0], attrs=dict(self.container_element[1]))
                return self.get_each_elements(elements)
            return []
        except Exception as e:
            logger.error(f"Error fetching results: {e}")
            return []

    def get_url(self, query: str) -> str:
        """
        Get the search URL for a query.

        Args:
            query: Search query

        Returns:
            URL string
        """
        msg = "Subclasses must implement get_url"
        raise NotImplementedError(msg)

    def get_title(self, elm: bs4.element.Tag) -> str:
        """
        Extract the title from a search result element.

        Args:
            elm: BeautifulSoup element

        Returns:
            Title string
        """
        msg = "Subclasses must implement get_title"
        raise NotImplementedError(msg)
        # Unreachable code removed

    def get_link(self, elm: bs4.element.Tag) -> str:
        """
        Extract the link from a search result element.

        Args:
            elm: BeautifulSoup element

        Returns:
            Link URL string
        """
        msg = "Subclasses must implement get_link"
        raise NotImplementedError(msg)
        # Unreachable code removed

    def get_snippet(self, elm: bs4.element.Tag) -> str:
        """
        Extract the snippet from a search result element.

        Args:
            elm: BeautifulSoup element

        Returns:
            Snippet text string
        """
        msg = "Subclasses must implement get_snippet"
        raise NotImplementedError(msg)
        # Unreachable code removed

    def search(self, query: str, pages: str = "") -> list[dict[str, str]]:
        """
        Search for a query and return results synchronously.

        Args:
            query: Search query
            pages: Optional pagination parameter

        Returns:
            List of dictionaries containing search results
        """
        self.current_query = query
        url = self.get_url(query)
        if pages:
            url += f"&{pages}"

        return self.fetch(url)

    async def search_async(self, query: str, pages: str = "") -> list[dict[str, str]]:
        """
        Search for a query and return results asynchronously.

        Args:
            query: Search query
            pages: Optional pagination parameter

        Returns:
            List of dictionaries containing search results
        """
        try:
            self.current_query = query
            url = self.get_url(query)
            if pages:
                url += f"&{pages}"

            return await self.fetch_async(url)
        finally:
            # Clean up resources
            await self._close_browser()

    async def close(self) -> None:
        """Close browser resources."""
        await self._close_browser()
