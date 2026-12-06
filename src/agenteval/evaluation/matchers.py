"""Matchers: how a check compares (design 6.8). Several under one subject must all hold."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass
class MatchResult:
    passed: bool
    value: float
    explanation: str


MatcherFn = Callable[[Any, Any, dict[str, Any]], MatchResult]  # (actual, expected, modifiers)
MATCHERS: dict[str, MatcherFn] = {}


def matcher(name: str) -> Callable[[MatcherFn], MatcherFn]:
    def decorator(fn: MatcherFn) -> MatcherFn:
        MATCHERS[name] = fn
        return fn

    return decorator


def match_all(actual: Any, spec: dict[str, Any]) -> MatchResult:
    """Apply every matcher in `spec`; keys that are not matchers go into that field."""
    raise NotImplementedError


# TODO: text, numbers, presence, membership, lists, each-item, structure,
# change and comparison families. `judge` and `similar_to` go to JudgeService.
