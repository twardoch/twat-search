# this_file: tests/test_cli_boundary.py
"""Offline checks through the CLI and the HTTPX transport."""

import asyncio
import json
import logging
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from twat_search.web import cli
from twat_search.web.config import Config, EngineConfig, ProxyConfig


@pytest.fixture
def command(monkeypatch: pytest.MonkeyPatch) -> cli.SearchCLI:
    monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: None)
    for name in ("twat_search.cli", "twat_search.web.api", "twat_search.web.engines", "httpx"):
        logger = logging.getLogger(name)
        monkeypatch.setattr(logger, "level", logger.level)
    return cli.SearchCLI()


@pytest.mark.parametrize("verb", ["brave", "q"])
def test_literal_search_query(
    command: cli.SearchCLI, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], verb: str
) -> None:
    query = "how to close [/url] in BBCode"
    url = "https://example.org/"
    search = AsyncMock(return_value=[Mock(source="brave", url=url, title="BBCode", snippet="")])
    monkeypatch.setattr(cli, "get_engine_function", lambda engine: search)
    monkeypatch.setattr(cli, "search", search)
    monkeypatch.setattr("sys.argv", ["twat-search-web", verb, query])
    cli.main()
    search.assert_awaited_once()
    assert search.await_args.kwargs["query"] == query
    out = capsys.readouterr().out
    assert url in out
    if verb == "brave":
        assert query in out


@pytest.mark.parametrize("flags", [[], ["--plain"], ["--json"]])
@pytest.mark.parametrize(
    ("engine", "diagnostic"),
    [
        ("duckduckgo", "not available"),
        ("brave", "API key is required"),
        ("brave", "ConnectError"),
        ("duckduckgo", "Could not load engine"),
    ],
)
def test_engine_failure(
    command: cli.SearchCLI,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    flags: list[str],
    engine: str,
    diagnostic: str,
) -> None:
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    if engine == "duckduckgo":
        lookup = Mock(return_value=None) if diagnostic == "not available" else Mock(side_effect=ImportError)
        monkeypatch.setattr(cli, "get_engine_function", lookup)
    elif diagnostic == "ConnectError":
        monkeypatch.setenv("BRAVE_API_KEY", "offline")
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    send = AsyncMock(side_effect=httpx.ConnectError("offline"))
    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    monkeypatch.setattr("sys.argv", ["twat-search-web", engine, "fonts", *flags])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    out, err = capsys.readouterr()
    assert exc.value.code == 1
    assert out == ("[]\n" if "--json" in flags else "")
    assert diagnostic in err
    assert send.called == (diagnostic == "ConnectError")


@pytest.mark.parametrize("verb", ["brave", "info", "q"])
@pytest.mark.parametrize("value", ["maybe", "(false)"])
def test_cli_rejects_invalid_bool(
    verb: str, value: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    args = [verb] if verb == "info" else [verb, "query"]
    monkeypatch.setattr("sys.argv", ["twat-search-web", *args, f"--json={value}"])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    assert "--json" in capsys.readouterr().err


@pytest.mark.parametrize(("engine", "param"), [("google_serpapi", "api_key"), ("google_cse", "key")])
@pytest.mark.parametrize("flags", [["--json"], ["--json", "--verbose"], ["--jsonl", "--explain", "--verbose"]])
def test_failure_output(
    command: cli.SearchCLI,
    engine: str,
    param: str,
    flags: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    key = "CANARY_KEY_1234"
    config = Config(
        engines={engine: EngineConfig(enabled=True, api_key=key, default_params={"cx": "offline"})},
        request_policy={"retries": 1, "retry_delay": 0},
    )
    monkeypatch.setattr(cli, "Config", lambda: config)
    monkeypatch.setattr("twat_search.web.api.Config", lambda: config)
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    requests = []

    async def offline(self: httpx.AsyncHTTPTransport, request: httpx.Request) -> httpx.Response:
        requests.append(request.url.params[param])
        return httpx.Response(401)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", offline)
    caplog.set_level(logging.DEBUG)
    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", [*root.handlers, command.log_handler])
    monkeypatch.setattr("sys.argv", ["twat-search-web", "q", "test", "--engine", engine, *flags])
    cli.main()
    out, err = capsys.readouterr()
    assert len(requests) >= 2 and set(requests) == {key}
    assert "retrying" in caplog.text
    assert "CANA" not in out + err + caplog.text
    if "--json" in flags:
        assert json.loads(out) == {}
        assert "401" in err
    else:
        records = [json.loads(line) for line in out.splitlines()]
        assert records[-1]["type"] == "explain"
        assert "401" in out


def test_success_proxy(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    proxy = "http://USER_CANARY:PASS_CANARY@proxy.invalid:8080"
    config = Config(
        engines={"google_cse": EngineConfig(enabled=True, api_key="offline", default_params={"cx": "test"})},
        proxies=ProxyConfig(enabled=True, url=proxy, min_delay=0),
    )

    async def offline(self: httpx.AsyncHTTPTransport, request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"items": [{"title": "test", "link": "https://example.org/"}]})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", offline)
    caplog.set_level(logging.DEBUG)
    canary = "TOKEN_CANARY"
    response = asyncio.run(
        cli.search_detailed(
            "test", engines=["google_cse"], config=config, google_cse_proxy_url=proxy, access_token=canary
        )
    )
    assert response.results
    explain = cli._build_explain_payload(response, None, config)
    assert "CANARY" not in response.model_dump_json() + json.dumps(explain) + caplog.text


def test_falla_cli_boolean(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from twat_search.web.engines.lib_falla import main  # noqa: PLC0415
    from twat_search.web.engines.lib_falla.utils import ENGINES_MAP  # noqa: PLC0415

    monkeypatch.setattr("sys.argv", ["falla", "--version=false", "--list=TrUe"])
    main.main()
    assert capsys.readouterr().out.splitlines() == sorted(ENGINES_MAP)


def test_falla_async_json(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from twat_search.web.engines.lib_falla import main  # noqa: PLC0415

    search = AsyncMock(return_value=[{"title": "test"}])
    monkeypatch.setattr(main, "get_results_async", search)
    monkeypatch.setattr("sys.argv", ["falla", "--engine=Google", "--query=2024_01", "--use-async", "--json"])
    main.main()
    search.assert_awaited_once_with("Google", "2024_01", 10)
    assert json.loads(capsys.readouterr().out) == search.return_value


def test_fetch_page_cli(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from twat_search.web.engines.lib_falla.core import fetch_page  # noqa: PLC0415

    fetch = AsyncMock(return_value="<body>test</body>")
    monkeypatch.setattr(fetch_page, "fetch_page", fetch)
    monkeypatch.setattr("sys.argv", ["fetch_page", "https://example.org", "--wait-for=body"])
    fetch_page.main()
    fetch.assert_awaited_once_with("https://example.org", "body")
    assert capsys.readouterr().out.strip() == fetch.return_value


@pytest.mark.parametrize("flags", [[], ["--verbose"], ["--plain"]])
def test_literal_provider_result(
    command: cli.SearchCLI, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], flags: list[str]
) -> None:
    url = "https://example.org/[/url]"
    result = Mock(source="[b]web[/b]", url=url, title="[/url]", snippet="")
    search = AsyncMock(return_value=[result])
    monkeypatch.setattr(cli, "get_engine_function", lambda engine: search)
    monkeypatch.setattr("sys.argv", ["twat-search-web", "brave", "fonts", *flags])
    cli.main()
    out = capsys.readouterr().out
    assert url in out
    if "--plain" not in flags:
        assert result.source in out
    if "--verbose" in flags:
        assert result.title in out


def test_literal_unknown_engine(command: cli.SearchCLI, capsys: pytest.CaptureFixture[str]) -> None:
    command.info("unknown[/url]")
    assert "unknown[/url]" in capsys.readouterr().out


def test_literal_diagnostic(capsys: pytest.CaptureFixture[str]) -> None:
    message = "error [extra] :smile:"
    cli._display_errors([message])
    assert message in capsys.readouterr().err
