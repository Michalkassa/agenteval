"""Name registry so YAML can refer to plug-ins (design section 5).

    @register("judge", "numbers_traceable")
    class NumbersTraceable: ...
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

KINDS = ("adapter", "environment", "user", "judge", "tool")

T = TypeVar("T")

_registry: dict[str, dict[str, object]] = {kind: {} for kind in KINDS}


def register(kind: str, name: str) -> Callable[[T], T]:
    if kind not in _registry:
        raise ValueError(f"unknown plug-in kind {kind!r}; expected one of {KINDS}")

    def decorator(obj: T) -> T:
        if name in _registry[kind]:
            raise ValueError(f"{kind} {name!r} is already registered")
        _registry[kind][name] = obj
        return obj

    return decorator


def get(kind: str, name: str) -> object:
    try:
        return _registry[kind][name]
    except KeyError:
        raise KeyError(f"no {kind} registered as {name!r}") from None


def registered(kind: str) -> dict[str, object]:
    return dict(_registry[kind])


def load_entry(entry: str) -> object:
    """Import an `entry:` value of the form `python:module:Class`."""
    import importlib

    scheme, _, rest = entry.partition(":")
    if scheme != "python" or ":" not in rest:
        raise ValueError(f"entry must look like python:module:Class, got {entry!r}")
    module_name, _, attr = rest.partition(":")
    return getattr(importlib.import_module(module_name), attr)
