"""Transforms reshape a subject (design 6.7): json, yaml, csv, lines, words,
numbers, code, count, length, first, last, text, where."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

TRANSFORMS: dict[str, Callable[[Any], Any]] = {}


def transform(name: str) -> Callable[[Callable[[Any], Any]], Callable[[Any], Any]]:
    def decorator(fn: Callable[[Any], Any]) -> Callable[[Any], Any]:
        TRANSFORMS[name] = fn
        return fn

    return decorator


def apply(name: str, value: Any) -> Any:
    raise NotImplementedError
