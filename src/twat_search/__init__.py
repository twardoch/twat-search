# this_file: src/twat_search/__init__.py
"""twat-search: Tools for web search and information retrieval."""

from __future__ import annotations

from twat_search.__version__ import __version__

__all__: list[str] = ["__version__"]

# Import submodules if available
try:
    from twat_search import web

    __all__.append("web")
except ImportError:
    pass


def main() -> None:
    """CLI entry point for twat-search and ``twat search`` dispatch."""
    from twat_search.__main__ import main as cli_main  # noqa: PLC0415

    cli_main()


__all__.append("main")
