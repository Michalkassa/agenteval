"""Name registry so YAML can refer to plug-ins (design section 5).

A plug-in is one small class, registered under a kind and a name:

    @register("judge", "numbers_traceable")
    class NumbersTraceable: ...

YAML refers to it by that name, or by an `entry:` that imports it from any package
on the Python path, `python:module:Class` (how an agent file names its adapter).
"""

from __future__ import annotations

import importlib
import inspect
import re
from collections.abc import Callable
from typing import TypeVar

from agenteval.errors import did_you_mean
from agenteval.plugins.protocols import AgentAdapter, Environment, Judge, UserSimulator

KINDS = ("adapter", "environment", "user", "judge", "tool")

# The protocol each kind must follow, checked when an entry is loaded. Tools are
# plain callables (fakes for `replace_tools:`), so they have none.
PROTOCOLS: dict[str, type] = {
    "adapter": AgentAdapter,
    "environment": Environment,
    "user": UserSimulator,
    "judge": Judge,
}

# Modules whose plug-ins register themselves on import, loaded before any lookup.
BUILT_IN = (
    "agenteval.environments.tempdir",
    "agenteval.environments.docker",
    "agenteval.users.scripted",
    "agenteval.users.llm",
    "agenteval.judges.std",
)

ENTRY = re.compile(r"^python:(?P<module>[A-Za-z_][\w.]*):(?P<attr>[A-Za-z_]\w*)$")
ENTRY_EXAMPLE = "python:my_agent.adapter:Adapter"

T = TypeVar("T")

_registry: dict[str, dict[str, object]] = {kind: {} for kind in KINDS}
_built_in_loaded = False


class PluginError(Exception):
    """A plug-in that cannot be found or loaded, with what to do about it."""


def register(kind: str, name: str) -> Callable[[T], T]:
    _check_kind(kind)

    def decorator(obj: T) -> T:
        if name in _registry[kind]:
            raise PluginError(f"{kind} {name!r} is already registered")
        _registry[kind][name] = obj
        return obj

    return decorator


def get(kind: str, name: str) -> object:
    """The plug-in registered as `name`, with the closest name suggested if there is none."""
    _check_kind(kind)
    _load_built_in()
    try:
        return _registry[kind][name]
    except KeyError:
        message = f"no {kind} is registered as {name!r}."
        hint = did_you_mean(name, _registry[kind])
        raise PluginError(f"{message} {hint}" if hint else message) from None


def registered(kind: str) -> dict[str, object]:
    _check_kind(kind)
    _load_built_in()
    return dict(_registry[kind])


def resolve(kind: str, ref: str) -> object:
    """A plug-in from a registered name or a `python:module:Class` entry."""
    return load_entry(ref, kind) if ref.startswith("python:") else get(kind, ref)


def load_entry(entry: str, kind: str | None = None) -> object:
    """Import an `entry:` value, `python:module:Class`, from any package on the path.

    With `kind`, the class must also have the methods of that kind's protocol, so a
    wrong class is caught when it is loaded rather than halfway through a run.
    """
    found = ENTRY.match(entry)
    if found is None:
        raise PluginError(
            f"entry {entry!r} is not of the form python:module:Class, for example {ENTRY_EXAMPLE}."
        )
    module_name, attr = found["module"], found["attr"]
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as e:
        if e.name is not None and _is_part_of(e.name, module_name):
            raise PluginError(
                f"entry {entry!r}: there is no module {module_name!r}. "
                "Install the package that has it, or run from the folder that holds it."
            ) from None
        raise PluginError(f"entry {entry!r}: importing {module_name!r} failed: {e}") from e
    except Exception as e:
        raise PluginError(
            f"entry {entry!r}: importing {module_name!r} failed: {type(e).__name__}: {e}"
        ) from e
    if not hasattr(module, attr):
        public = [name for name in vars(module) if not name.startswith("_")]
        message = f"entry {entry!r}: module {module_name!r} has no {attr!r}."
        hint = did_you_mean(attr, public)
        raise PluginError(f"{message} {hint}" if hint else message)
    obj = getattr(module, attr)
    if kind is not None:
        _check_follows(obj, kind, entry)
    return obj


def required_methods(kind: str) -> tuple[str, ...]:
    """The methods a plug-in of `kind` must have, from its protocol."""
    _check_kind(kind)
    protocol = PROTOCOLS.get(kind)
    if protocol is None:
        return ()
    return tuple(
        name
        for name, value in vars(protocol).items()
        if callable(value) and not name.startswith("_")
    )


def _check_follows(obj: object, kind: str, entry: str) -> None:
    _check_kind(kind)
    if kind == "tool":
        if not callable(obj):
            raise PluginError(f"entry {entry!r} is not callable, so it cannot be a tool.")
        return
    if not inspect.isclass(obj):
        raise PluginError(f"entry {entry!r} is not a class; {_a(kind)} is a class (design 5).")
    needed = required_methods(kind)
    missing = [name for name in needed if not callable(getattr(obj, name, None))]
    if missing:
        plural = "s" if len(missing) > 1 else ""
        raise PluginError(
            f"entry {entry!r} is not {_a(kind)}: it has no {_words(missing)} method{plural}. "
            f"{_a(kind).capitalize()} needs {_words(needed)} (design 5)."
        )


def _check_kind(kind: str) -> None:
    if kind not in KINDS:
        message = f"{kind!r} is not a kind of plug-in; the kinds are {', '.join(KINDS)}."
        hint = did_you_mean(kind, KINDS)
        raise PluginError(f"{message} {hint}" if hint else message)


def _load_built_in() -> None:
    global _built_in_loaded
    if not _built_in_loaded:
        _built_in_loaded = True
        for module in BUILT_IN:
            importlib.import_module(module)


def _is_part_of(missing: str, module: str) -> bool:
    """Whether the module that was not found is `module` or one of its parents."""
    return module == missing or module.startswith(missing + ".")


def _words(names: list[str] | tuple[str, ...]) -> str:
    quoted = [f"'{name}'" for name in names]
    if len(quoted) == 1:
        return quoted[0]
    return ", ".join(quoted[:-1]) + " and " + quoted[-1]


def _a(kind: str) -> str:
    return ("an " if kind[0] in "aeiou" else "a ") + kind
