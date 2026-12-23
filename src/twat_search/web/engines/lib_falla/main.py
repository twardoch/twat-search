#!/usr/bin/env python3
# this_file: src/twat_search/web/engines/lib_falla/main.py
"""Command-line interface for the Falla search engine scraper."""

import asyncio
import json as json_lib
import logging

from twat.common.cli import run_cli

from twat_search.web.engines.lib_falla.utils import get_results, get_results_async, list_engines

__version__ = "0.2.0"


def _search(
    *,
    engine: str | None = None,
    query: str | None = None,
    num: int = 10,
    list: bool = False,  # noqa: A002
    version: bool = False,
    json: bool = False,
    use_async: bool = False,
) -> str | list[str] | list[dict[str, str]]:
    """Search with --engine and --query, or show available engines with --list."""
    if version:
        return __version__
    if list:
        return list_engines()
    if not engine or not query:
        msg = "Search requires --engine and --query"
        raise ValueError(msg)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    results = asyncio.run(get_results_async(engine, query, num)) if use_async else get_results(engine, query, num)
    return json_lib.dumps(results) if json else results


def main() -> None:
    run_cli(_search, name="falla")


if __name__ == "__main__":
    main()
