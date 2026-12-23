#!/usr/bin/env python
# this_file: tests/conftest.py
"""
Pytest configuration for twat_search tests.

This module provides fixtures and configuration for pytest.
"""

from __future__ import annotations

import asyncio
import os
import socket
import sys
import threading
from types import ModuleType
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest
from pytest import MonkeyPatch

from twat_search.web.provider_catalog import list_provider_metadata

if TYPE_CHECKING:
    from twat_search.web.engines.lib_falla.core.duckduckgo import DuckDuckGo


@pytest.fixture
def playwright_factory(monkeypatch: MonkeyPatch) -> MagicMock:
    """Ensure browser tests never launch Playwright, even if installed."""
    factory = MagicMock()
    monkeypatch.setitem(sys.modules, "playwright", ModuleType("playwright"))
    monkeypatch.setitem(sys.modules, "playwright.async_api", MagicMock(async_playwright=factory))
    return factory


@pytest.fixture
def duckduckgo(playwright_factory: MagicMock) -> DuckDuckGo:
    from twat_search.web.engines.lib_falla.core.duckduckgo import DuckDuckGo  # noqa: PLC0415

    return DuckDuckGo()


@pytest.fixture(autouse=True)
def block_network(monkeypatch: MonkeyPatch) -> None:
    """Fail before DNS or a connection if a test misses a transport mock."""

    def blocked(*args: object, **kwargs: object) -> None:
        pytest.fail("Tests must mock network access")

    # Windows has no native socketpair: asyncio opens every event loop with a
    # loopback pair. Only connections made inside socketpair() are let through.
    connect, socketpair = socket.socket.connect, socket.socketpair
    pairing = threading.local()

    def connect_pair(sock: socket.socket, address: object) -> None:
        if not getattr(pairing, "active", False):
            blocked()
        connect(sock, address)

    def make_pair(*args: object, **kwargs: object) -> tuple[socket.socket, socket.socket]:
        pairing.active = True
        try:
            return socketpair(*args, **kwargs)
        finally:
            pairing.active = False

    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    monkeypatch.setattr(socket, "socketpair", make_pair)
    monkeypatch.setattr(socket.socket, "connect", connect_pair)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    if sys.platform == "win32":
        # The default Windows event loop connects without calling socket.connect.
        monkeypatch.setattr(asyncio.IocpProactor, "connect", blocked)


@pytest.fixture(autouse=True)
def isolate_env_vars(monkeypatch: MonkeyPatch) -> None:
    """
    Automatically isolate environment variables for all tests.

    This fixture ensures each test runs with a clean environment,
    preventing real API keys or config from affecting test results.
    """
    # Clear all environment variables that might affect tests
    provider_env_vars = {
        env_var for provider in list_provider_metadata(include_planned=True) for env_var in provider.env_api_key_names
    }
    for env_var in list(os.environ.keys()):
        if (
            any(env_var.endswith(suffix) for suffix in ["_API_KEY", "_ENABLED", "_DEFAULT_PARAMS"])
            or "_API_KEY_" in env_var
            or env_var in provider_env_vars
            or env_var.startswith(("TWAT_SEARCH_", "WEBSHARE_"))
        ):
            monkeypatch.delenv(env_var, raising=False)

    # Add special marker for test environment to bypass auto-loading in Config
    monkeypatch.setenv("_TEST_ENGINE", "true")


@pytest.fixture
def env_vars_for_brave(monkeypatch: MonkeyPatch) -> None:
    """
    Set environment variables for the brave search engine.

    This fixture sets up environment variables for tests that need
    to verify the Config class can correctly read from environment.
    """
    # Set environment variables
    monkeypatch.setenv("BRAVE_API_KEY", "test_brave_key")
    monkeypatch.setenv("BRAVE_ENABLED", "true")
    monkeypatch.setenv("BRAVE_DEFAULT_PARAMS", '{"count": 10}')

    # Unset the test marker to allow loading env variables
    monkeypatch.delenv("_TEST_ENGINE", raising=False)
