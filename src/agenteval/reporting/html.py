"""Static HTML report, same content as the Markdown report."""

from __future__ import annotations

from pathlib import Path


def build(results: Path, out: Path, baseline: Path | None = None) -> Path:
    raise NotImplementedError
