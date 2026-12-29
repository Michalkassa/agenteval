"""Fixtures shared by every folder of tests."""

from __future__ import annotations

import subprocess

import pytest


@pytest.fixture(scope="session")
def docker() -> None:
    """Skips a test when Docker isn't running on this machine."""
    try:
        done = subprocess.run(["docker", "version"], capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        pytest.skip("Docker is not installed or does not answer")
    if done.returncode != 0:
        pytest.skip("Docker is not running")
