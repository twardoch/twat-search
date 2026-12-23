# this_file: tests/test_twat_search.py
"""Smoke tests for the twat_search package contract."""

from __future__ import annotations

import runpy
import sys
from importlib import metadata

import pytest

import twat_search
from twat_search.web.cli import SearchCLI


def test_version() -> None:
    """Verify package exposes version."""
    assert twat_search.__version__


def test_public_contract_exports() -> None:
    """The package exposes the public API used by the twat host."""
    assert callable(twat_search.main)
    assert "__version__" in twat_search.__all__
    assert "main" in twat_search.__all__


def test_installed_entry_points() -> None:
    """Installed metadata exposes direct and host-dispatched CLIs."""
    console_scripts = metadata.entry_points(group="console_scripts")
    scripts = {entry_point.name: entry_point.value for entry_point in console_scripts}
    assert scripts["twat-search"] == "twat_search.__main__:main"

    plugin_entries = metadata.entry_points(group="twat.plugins")
    plugins = {entry_point.name: entry_point.value for entry_point in plugin_entries}
    assert plugins["search"] == "twat_search"


def test_python_module_help_smoke(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Execute the module entry point without launching a subprocess."""
    monkeypatch.setattr(sys, "argv", ["twat-search", "--help"])
    monkeypatch.delitem(sys.modules, "twat_search.__main__", raising=False)
    monkeypatch.setattr(SearchCLI, "_configure_logging", lambda self: None)
    with pytest.raises(SystemExit) as exc:
        runpy.run_module("twat_search", run_name="__main__")
    assert exc.value.code == 0
    out, err = capsys.readouterr()
    help_text = out + err
    assert "twat-search" in help_text
    assert "version" in help_text
