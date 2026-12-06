"""Local review page behind `agenteval review <results>` (design 8, 14).

Shows one run (trace, files, final answer) and each check in plain words, but
not the automatic verdict or the run's settings.
"""

from __future__ import annotations

from pathlib import Path


def serve(results: Path, reviewer: str, host: str = "127.0.0.1", port: int = 8765) -> None:
    raise NotImplementedError
