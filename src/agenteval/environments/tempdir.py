"""Temporary-folder environment (design 14: first implementation).

Copies only the test's input files into a fresh folder. The tests folder
never reaches the agent (design 9).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agenteval.core.types import Test
from agenteval.plugins.registry import register


@register("environment", "tempdir")
class TempDirEnvironment:
    def __init__(self, source_root: Path):
        self.source_root = source_root
        self.workdir: Path | None = None

    def reset(self, test: Test) -> None:
        raise NotImplementedError

    def snapshot(self) -> dict[str, Any]:
        raise NotImplementedError

    def read_files(self) -> dict[str, bytes]:
        """Final files, for the `files` subject."""
        raise NotImplementedError

    def cleanup(self) -> None:
        raise NotImplementedError
