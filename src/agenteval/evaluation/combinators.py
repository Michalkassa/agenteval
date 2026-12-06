"""Combinators (design 6.9): all, any, none, not, at_least, at_most, exactly, if/then/else."""

from __future__ import annotations

from typing import Any

from agenteval.core.types import Score


def combine(kind: str, spec: dict[str, Any], children: list[Score]) -> Score:
    """Errors propagate: a combinator over an errored child is an error unless the
    result is already decided without it."""
    raise NotImplementedError
