# this_file: src/twat_search/__main__.py
"""CLI entry point for twat-search."""

from __future__ import annotations

from twat.common.cli import run_cli


def _version() -> str:
    """Print the installed package version."""
    from twat_search.__version__ import __version__  # noqa: PLC0415

    return __version__


def _list_engines() -> None:
    """List all known search engines and their availability."""
    from twat_search.web.cli import SearchCLI  # noqa: PLC0415

    SearchCLI().info()


def main() -> None:
    """Top-level dispatcher for twat-search and twat search."""
    from twat_search.web.cli import SearchCLI  # noqa: PLC0415

    run_cli({"version": _version, "list-engines": _list_engines, "web": SearchCLI}, name="twat-search")


def cmd_version() -> None:
    """Entry point for twat-search-version."""
    run_cli(_version, name="twat-search-version")


def cmd_list_engines() -> None:
    """Entry point for twat-search-list-engines."""
    run_cli(_list_engines, name="twat-search-list-engines")


def cmd_web() -> None:
    """Entry point for twat-search-web (also used as the legacy twat-search-web script)."""
    from twat_search.web.cli import main as web_main  # noqa: PLC0415

    web_main()


if __name__ == "__main__":
    main()
