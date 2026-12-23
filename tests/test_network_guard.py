# this_file: tests/test_network_guard.py
"""The network guard blocks every connection except asyncio's own socket pair."""

from __future__ import annotations

import asyncio
import socket
from collections.abc import Iterator

import pytest

BLOCKED = "Tests must mock network access"


@pytest.fixture
def listener() -> Iterator[tuple[str, int]]:
    """A reachable address, so only the guard can stop a connection."""
    with socket.create_server(("127.0.0.1", 0)) as server:
        yield server.getsockname()


def test_socketpair_when_guarded_then_event_loops_still_start() -> None:
    left, right = socket.socketpair()
    with left, right:
        left.sendall(b"x")
        assert right.recv(1) == b"x"


@pytest.mark.parametrize("method", ["connect", "connect_ex"])
def test_connect_when_address_is_reachable_then_blocked(listener: tuple[str, int], method: str) -> None:
    for end in socket.socketpair():
        end.close()
    with socket.socket() as client, pytest.raises(pytest.fail.Exception, match=BLOCKED):
        getattr(client, method)(listener)


def test_asyncio_connect_when_address_is_numeric_then_blocked(listener: tuple[str, int]) -> None:
    # A numeric address skips getaddrinfo, so this reaches the event loop's own connect.
    async def connect() -> None:
        await asyncio.open_connection(*listener)

    with pytest.raises(pytest.fail.Exception, match=BLOCKED):
        asyncio.run(connect())
