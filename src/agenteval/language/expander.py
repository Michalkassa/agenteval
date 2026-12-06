"""Expander (design 4.1, 6.11, 14).

Resolves `use:` libraries, applies group inheritance, then expands every
defined word until only built-in grammar remains. Tests cannot copy each other
(no `extends`); each test is complete as written.
"""

from __future__ import annotations

from typing import Any

from agenteval.core.types import Test
from agenteval.language.grammar import MAX_EXPANSION_DEPTH
from agenteval.language.schema.define import Definition
from agenteval.language.schema.group import GroupSpec


class Vocabulary:
    """All words visible in a scope, keyed by name (with `as:` prefixes applied)."""

    def __init__(self, words: dict[str, Definition] | None = None):
        self.words: dict[str, Definition] = dict(words or {})

    def lookup(self, name: str) -> Definition | None:
        return self.words.get(name)

    def suggest(self, name: str) -> str | None:
        """Closest known word, for 'Did you mean ...?' messages."""
        raise NotImplementedError


def merge_down(outer: dict[str, Any], inner: dict[str, Any]) -> dict[str, Any]:
    """Flow a group's settings into an inner group or test (6.6).

    Maps merge key by key (so `expect` checks add up, and a same-named check
    replaces the outer one); lists and plain values are replaced.
    """
    merged = dict(outer)
    for key, value in inner.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = merge_down(merged[key], value)
        else:
            merged[key] = value
    return merged


def flatten_group(group: GroupSpec, vocab: Vocabulary) -> list[Test]:
    """Walk nested groups, flowing settings down (6.6), and return expanded tests."""
    raise NotImplementedError


def substitute(body: Any, args: dict[str, Any]) -> Any:
    """Replace `$name` with arguments. Only ever called on definition bodies."""
    raise NotImplementedError


def expand_check(check: Any, vocab: Vocabulary, depth: int = 0, stack: tuple[str, ...] = ()) -> Any:
    """Expand words recursively, with depth limit and cycle detection."""
    if depth > MAX_EXPANSION_DEPTH:
        raise RecursionError(f"expansion deeper than {MAX_EXPANSION_DEPTH}: {' -> '.join(stack)}")
    raise NotImplementedError


def explain(word: str, vocab: Vocabulary) -> Any:
    """Full expansion of one word down to built-in grammar (`agenteval explain`)."""
    raise NotImplementedError
