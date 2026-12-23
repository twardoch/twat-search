# this_file: tests/unit/web/test_api_transport_secrets.py
"""API request diagnostics must never include provider credentials."""

import logging
import traceback

import httpx
import pytest

from twat_search.web.api_transport import execute_api_request
from twat_search.web.exceptions import EngineError


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["401", "ConnectError"])
async def test_request_secrets_stay_out_of_logs_and_tracebacks(
    failure: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)

    async def offline(self: httpx.AsyncHTTPTransport, request: httpx.Request) -> httpx.Response:
        if failure == "ConnectError":
            raise httpx.ConnectError(request.headers["Authorization"], request=request)
        return httpx.Response(401)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", offline)
    with pytest.raises(EngineError) as caught:
        await execute_api_request(
            engine_code="demo",
            url="https://example.invalid/search",
            params=dict.fromkeys(["key", "api_key", "apikey", "token", "access_token"], "QUERY_CANARY"),
            headers={"Authorization": "Bearer HEADER_CANARY"},
            retries=1,
            retry_delay=0,
        )

    assert "retrying" in caplog.text
    assert failure in str(caught.value)
    assert failure in caplog.text
    assert "CANARY" not in caplog.text
    assert "CANARY" not in "".join(traceback.format_exception(caught.value))
