# this_file: tests/test_cli.py
"""CLI smoke tests for twat-search entry points.

Exercise the launcher in-process to verify that:
- --help exits 0 and prints usage to stdout
- version leaf exits 0 and prints a semver string
- each dashed-entry --help exits 0
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import sys
from collections.abc import Callable
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from twat.__main__ import main as twat_main

import twat_search
from twat_search import __main__ as cli
from twat_search.web.models import SearchResult
from twat_search.web.provider_catalog import get_provider_metadata


@pytest.fixture(autouse=True)
def cli_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("", "twat_search.cli", "twat_search.web.api", "twat_search.web.engines", "httpx"):
        logger = logging.getLogger(name)
        monkeypatch.setattr(logger, "level", logger.level)
    monkeypatch.delenv("_TEST_ENGINE", raising=False)
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")


def _run(*args: str, entry: Callable[[], None] = cli.main) -> subprocess.CompletedProcess[str]:
    stdout, stderr = StringIO(), StringIO()
    code = 0
    with (
        patch.object(sys, "argv", ["twat-search", *args]),
        patch.object(logging.getLogger(), "handlers", []),
        redirect_stdout(stdout),
        redirect_stderr(stderr),
    ):
        try:
            entry()
        except SystemExit as exc:
            code = exc.code or 0
    return subprocess.CompletedProcess(args, code, stdout.getvalue(), stderr.getvalue())


@pytest.fixture
def free_engines(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    selected = []

    def make_engine(name: str, *args: object, **kwargs: object) -> AsyncMock:
        selected.append(name)
        engine = AsyncMock()
        engine.search.return_value = [
            SearchResult(title="Fonts", snippet="Fonts", url="https://example.org", source=name)
        ]
        return engine

    monkeypatch.setattr("twat_search.web.api.get_engine", make_engine)
    return selected


# ---------------------------------------------------------------------------
# Top-level dispatcher tests
# ---------------------------------------------------------------------------


def test_help_exits_zero() -> None:
    """twat-search --help should exit 0."""
    result = _run("--help")
    assert result.returncode == 0, f"Expected exit 0, got {result.returncode}\nstderr: {result.stderr}"


def test_help_lists_subcommands() -> None:
    """--help output should mention known subcommands."""
    result = _run("--help")
    combined = result.stdout + result.stderr
    assert "version" in combined.lower() or "web" in combined.lower(), (
        f"Expected subcommand listing in help output.\nOutput: {combined}"
    )


def test_version_exits_zero() -> None:
    """twat-search version should exit 0."""
    result = _run("version")
    assert result.returncode == 0, f"Expected exit 0, got {result.returncode}\nstderr: {result.stderr}"


def test_version_prints_semver() -> None:
    """twat-search version should print a semver-like string."""
    result = _run("version")
    combined = result.stdout + result.stderr
    assert re.search(r"\d+\.\d+", combined), f"Expected semver in output, got: {combined!r}"


# ---------------------------------------------------------------------------
# Leaf: list-engines
# ---------------------------------------------------------------------------


def test_list_engines_help_exits_zero() -> None:
    """twat-search list-engines --help should exit 0."""
    result = _run("list-engines", "--help")
    assert result.returncode == 0, f"Expected exit 0, got {result.returncode}\nstderr: {result.stderr}"


# ---------------------------------------------------------------------------
# Group: web
# ---------------------------------------------------------------------------


def test_web_help_exits_zero() -> None:
    """twat-search web --help should exit 0."""
    result = _run("web", "--help")
    assert result.returncode == 0, f"Expected exit 0, got {result.returncode}\nstderr: {result.stderr}"


def test_web_help_lists_subcommands() -> None:
    """twat-search web --help should mention q or info."""
    result = _run("web", "--help")
    combined = result.stdout + result.stderr
    assert all(name not in combined for name in ("console", "logger", "log_handler", "log-handler"))
    assert any(sub in combined for sub in ("q", "info", "brave", "duckduckgo")), (
        f"Expected web subcommands in help output.\nOutput: {combined}"
    )


@pytest.mark.parametrize("args", [(), ("fonts", "--engine=brave", "--json")])
def test_query_help_does_not_dispatch(args: tuple[str, ...]) -> None:
    with patch("twat_search.web.cli.SearchCLI.__init__", return_value=None) as init:
        result = _run("web", "q", *args, "--help")
    init.assert_not_called()
    assert result.returncode == 0
    assert "--json" in result.stdout
    assert "FIRE_METADATA" not in result.stdout


@pytest.mark.parametrize("verb", ["q", "brave"])
@pytest.mark.parametrize("flag", ["--unknown", "-e", "-n"])
def test_web_rejects_unknown_option_before_dispatch(verb: str, flag: str) -> None:
    with (
        patch("twat_search.web.cli.SearchCLI._run_search", return_value=[]) as search,
        patch("twat_search.web.cli.SearchCLI._search_engine", return_value=[]) as engine,
    ):
        result = _run(verb, "fonts", "--json", flag, "1", entry=cli.cmd_web)
    search.assert_not_called()
    engine.assert_not_called()
    assert result.returncode == 2
    assert flag in result.stderr


@pytest.mark.parametrize("query", ["2024_01", "false"])
def test_plugin_preserves_query_and_false_flags(query: str) -> None:
    with patch("twat_search.web.cli.SearchCLI._run_search", return_value=[]) as search:
        result = _run(
            "web", "q", query, "--plain=TRUE", "--safe-search=fAlSe", "--rewrite_query=false", entry=twat_search.main
        )
    assert result.returncode == 0, result.stderr
    assert search.await_args.args[0] == query
    assert search.await_args.kwargs["safe_search"] is False
    assert search.await_args.kwargs["rewrite_query"] is False


def test_web_info_json_outputs_engine_metadata() -> None:
    """twat-search web info --json should emit machine-readable provider metadata."""
    result = _run("web", "info", "--json")
    assert result.returncode == 0, f"Expected exit 0, got {result.returncode}\nstderr: {result.stderr}"

    data = json.loads(result.stdout)
    assert data["brave"]["transport"] == "api"
    assert data["brave"]["status"] == "implemented"
    assert data["brave"]["proxy_policy"] == "none"


def test_twat_search_dispatcher_matches_twat_search_entry() -> None:
    """`twat search ...` should expose the same web behavior as `twat-search ...`."""
    direct = _run("web", "info", "--json")
    dispatched = _run("search", "web", "info", "--json", entry=twat_main)

    assert direct.returncode == 0, f"Expected exit 0, got {direct.returncode}\nstderr: {direct.stderr}"
    assert dispatched.returncode == 0, f"Expected exit 0, got {dispatched.returncode}\nstderr: {dispatched.stderr}"
    assert direct.stderr == ""
    assert dispatched.stderr == ""
    assert json.loads(dispatched.stdout) == json.loads(direct.stdout)


def test_web_q_free_preset_uses_catalog_filter(free_engines: list[str]) -> None:
    """The free preset should not expand to API-key-only providers."""
    result = _run("web", "q", "catalog smoke", "--engine", "free", "--json")
    assert result.returncode == 0, f"Expected exit 0, got {result.returncode}\nstderr: {result.stderr}"

    combined = result.stdout + result.stderr
    assert "API key is required" not in combined
    assert free_engines and all(not get_provider_metadata(name).requires_api_key for name in free_engines)


def test_web_q_explain_json_outputs_search_metadata(free_engines: list[str]) -> None:
    """twat-search web q --explain --json should include explain metadata."""
    result = _run("web", "q", "catalog smoke", "--engine", "free", "--explain", "--json")
    assert result.returncode == 0, f"Expected exit 0, got {result.returncode}\nstderr: {result.stderr}"

    data = json.loads(result.stdout)
    assert "explain" in data
    assert "results" in data
    assert "selected_engines" in data["explain"]
    assert "proxy" in data["explain"]
    assert "llm_steps" in data["explain"]


def test_web_providers_json_outputs_catalog_records() -> None:
    """twat-search web providers --json should emit provider catalog records."""
    result = _run("web", "providers", "--json")
    assert result.returncode == 0, f"Expected exit 0, got {result.returncode}\nstderr: {result.stderr}"

    data = json.loads(result.stdout)
    brave = next(provider for provider in data["providers"] if provider["code"] == "brave")
    assert brave["transport"] == "api"
    assert brave["requires_api_key"] is True


def test_web_routes_json_outputs_selected_engines() -> None:
    """twat-search web routes --json should emit route policies and selections."""
    result = _run("web", "routes", "--json")
    assert result.returncode == 0, f"Expected exit 0, got {result.returncode}\nstderr: {result.stderr}"

    data = json.loads(result.stdout)
    route_names = {route["name"] for route in data["routes"]}
    assert {"best", "fast", "cheap", "resilient", "deep", "browser", "api-only"}.issubset(route_names)


def test_web_doctor_json_outputs_readiness_payload() -> None:
    """twat-search web doctor --json should emit local readiness diagnostics."""
    result = _run("web", "doctor", "--json")
    assert result.returncode == 0, f"Expected exit 0, got {result.returncode}\nstderr: {result.stderr}"

    data = json.loads(result.stdout)
    assert data["counts"]["implemented_providers"] > 0
    assert "proxy" in data
    assert "routes" in data
    assert isinstance(data["issues"], list)


def test_web_fetch_json_rejects_invalid_url_without_network() -> None:
    """twat-search web fetch --json should validate URL shape before network I/O."""
    result = _run("web", "fetch", "not-a-url", "--json")
    assert result.returncode == 0, f"Expected exit 0, got {result.returncode}\nstderr: {result.stderr}"

    data = json.loads(result.stdout)
    assert data["ok"] is False
    assert data["exception_type"] == "ValueError"
    assert "http://" in data["error"]


def test_web_q_jsonl_outputs_machine_readable_failure_records() -> None:
    """twat-search web q --jsonl should emit newline-delimited JSON records."""
    result = _run("web", "q", "catalog smoke", "--engine", "does-not-exist", "--jsonl")
    assert result.returncode == 0, f"Expected exit 0, got {result.returncode}\nstderr: {result.stderr}"

    lines = [line for line in result.stdout.splitlines() if line.strip()]
    records = [json.loads(line) for line in lines]

    assert [record["type"] for record in records] == ["request", "engine", "failure"]
    assert records[0]["request"]["query"] == "catalog smoke"
    assert records[1]["engine"] == "does_not_exist"
    assert records[1]["status"] == "failed"
    assert records[2]["failure"]["kind"] == "initialization"


def test_provider_sweep_shell_command_uses_plain_engine_listing() -> None:
    """The documented provider sweep shell loop has a stable engine source."""
    result = _run("web", "info", "--plain")
    assert result.returncode == 0, f"Expected exit 0, got {result.returncode}\nstderr: {result.stderr}"

    engines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    assert "brave" in engines

    smoke_commands = [
        f'twat-search web q --engine "{engine}" "Adam Twardoch" --num-results 1 --json --verbose'
        for engine in engines[:3]
    ]

    assert smoke_commands
    assert all(command.startswith('twat-search web q --engine "') for command in smoke_commands)
    assert all(command.endswith('"Adam Twardoch" --num-results 1 --json --verbose') for command in smoke_commands)


@pytest.mark.parametrize(
    ("args", "expected_key"),
    [
        (("q", "--engine", "brave", "Fonts", "--num-results", "1"), "offline"),
        (("brave", "Fonts"), "offline"),
        (("brave", "Fonts", "--api-key=override"), "override"),
    ],
)
def test_brave_smoke_command(monkeypatch: pytest.MonkeyPatch, args: tuple[str, ...], expected_key: str) -> None:
    """Run the Brave CLI against a local response, regardless of the user environment."""
    monkeypatch.setenv("BRAVE_API_KEY", "offline")
    item = {"title": "Fonts", "url": "https://example.org/", "description": "Tools"}
    response = httpx.Response(
        200, request=httpx.Request("GET", "https://example.org"), json={"web": {"results": [item]}}
    )
    with patch.object(httpx.AsyncClient, "send", return_value=response) as send:
        result = _run("web", *args, "--json", "--verbose")
    send.assert_awaited_once()
    assert send.await_args.args[0].headers["X-Subscription-Token"] == expected_key
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert len(data["brave"]["results"]) == 1


def _run_cmd(fn_name: str) -> subprocess.CompletedProcess[str]:
    return _run("--help", entry=getattr(cli, fn_name))


def test_cmd_version_help_exits_zero() -> None:
    """cmd_version --help should exit 0."""
    result = _run_cmd("cmd_version")
    assert result.returncode == 0, f"Expected exit 0, got {result.returncode}\nstderr: {result.stderr}"


def test_cmd_list_engines_help_exits_zero() -> None:
    """cmd_list_engines --help should exit 0."""
    result = _run_cmd("cmd_list_engines")
    assert result.returncode == 0, f"Expected exit 0, got {result.returncode}\nstderr: {result.stderr}"


def test_cmd_web_help_exits_zero() -> None:
    """cmd_web --help should exit 0 (legacy twat-search-web entry point)."""
    result = _run_cmd("cmd_web")
    assert result.returncode == 0, f"Expected exit 0, got {result.returncode}\nstderr: {result.stderr}"
