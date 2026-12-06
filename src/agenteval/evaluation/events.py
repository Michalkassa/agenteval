"""Event patterns and event checks (design 6.10).

Checks: happened, never, count, order, before, within, first, last, until, between.
"""

from __future__ import annotations

from typing import Any

from agenteval.core.types import Step


def matches_pattern(step: Step, pattern: dict[str, Any]) -> bool:
    """Every field in the pattern must hold; any field can hold a matcher."""
    raise NotImplementedError


def window(
    trace: list[Step], start: dict[str, Any] | None, end: dict[str, Any] | None
) -> list[Step]:
    """The slice of the trace used by `until` and `between`."""
    raise NotImplementedError


def evaluate_event_check(kind: str, spec: dict[str, Any], trace: list[Step]) -> bool:
    raise NotImplementedError
