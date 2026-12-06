"""Subjects: what a check looks at (design 6.7). Raises MissingSubjectError when absent."""

from __future__ import annotations

from typing import Any

from agenteval.core.types import Run


def resolve(path: list[str], run: Run) -> Any:
    """Resolve a nested subject path such as ["files", "report.md"] or ["usage", "steps"]."""
    raise NotImplementedError


def usage(run: Run) -> dict[str, float]:
    """tokens, steps, seconds, cost, turns."""
    raise NotImplementedError


def agent_share(run: Run, role: str) -> Run:
    """One sub-agent's share of the run (multi-agent systems)."""
    raise NotImplementedError
