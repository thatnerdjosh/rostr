"""Pytest configuration and fixtures for rostr tests."""

import os
import sys
import tempfile
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def reset_rostr_home(tmp_path, monkeypatch):
    """Reset ROSTR_HOME for each test and ensure proper directory structure."""
    # Set ROSTR_HOME to temp directory
    monkeypatch.setenv("ROSTR_HOME", str(tmp_path))

    # Create required directories
    (tmp_path / "inventory" / "groups").mkdir(parents=True)
    (tmp_path / "generated").mkdir()
    (tmp_path / "backups").mkdir()
    (tmp_path / "logs").mkdir()

    # Clear any cached imports of rostr.cli and reimport
    # This ensures the module picks up the new ROSTR_HOME
    if "rostr.cli" in sys.modules:
        del sys.modules["rostr.cli"]
    if "rostr" in sys.modules:
        del sys.modules["rostr"]

    yield tmp_path


@pytest.fixture
def runner():
    """Create a CLI test runner."""
    from click.testing import CliRunner
    return CliRunner()
