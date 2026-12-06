"""Export traces to other formats, e.g. Inspect logs (design 15)."""

from __future__ import annotations

from pathlib import Path

from agenteval.core.types import Run


def to_inspect_log(runs: list[Run], out: Path) -> None:
    raise NotImplementedError
