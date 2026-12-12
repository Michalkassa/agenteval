"""Capture tool calls by wrapping tool functions (design 5.1, most reliable method).

An adapter for an agent whose tools are Python functions wraps each one, then hands the
recorder's steps on from `respond`:

    tools = apply_replacements(agent_tools, env.test.replace_tools, names=self.tools)
    recorder = StepRecorder()
    wrapped = {name: wrap_tool(tool, name, recorder) for name, tool in tools.items()}
    ...
    yield from recorder.drain()

Replacing comes before wrapping, so a fake's calls are recorded under the tool it replaces.
"""

from __future__ import annotations

import functools
import inspect
import json
import os
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any, TypeVar, cast

from agenteval.core.types import Step
from agenteval.errors import did_you_mean
from agenteval.plugins.registry import PluginError, resolve

Tool = Callable[..., Any]
T = TypeVar("T")  # however the adapter types its tools


class StepRecorder:
    """The tool steps recorded so far, until `drain` hands them over."""

    def __init__(self) -> None:
        self.steps: list[Step] = []

    def drain(self) -> list[Step]:
        steps, self.steps = self.steps, []
        return steps


def wrap_tool(
    fn: Tool,
    name: str,
    recorder: StepRecorder,
    actor: str = "agent",
    *,
    workdir: Path | None = None,
    paths: Iterable[str] = ("path",),
) -> Tool:
    """`fn`, recording a `tool_call` before it runs and a `tool_result` after.

    The agent gets the same result, or the same exception, as from `fn`. The wrapper
    has `fn`'s name, docstring and signature, and is async if `fn` is.

    With `workdir` (the run's folder), the arguments named in `paths` must be paths
    inside it. Any other path is refused before `fn` runs: the agent gets a
    `PermissionError`, and the trace gets an `error` event saying which path it was.
    """
    signature = inspect.signature(fn)
    path_args = tuple(paths)

    def call(args: tuple[Any, ...], kwargs: dict[str, Any]) -> None:
        named = _named(signature, args, kwargs)
        recorder.steps.append(Step("tool_call", actor, tool=name, args=named))
        outside = _outside(workdir, [named.get(arg) for arg in path_args])
        if outside is not None:
            refusal = f"{name} {outside}: outside the run's folder"
            recorder.steps.append(Step("error", actor, tool=name, text=refusal))
            raise PermissionError(refusal)

    def failed(error: Exception) -> None:
        text = f"{type(error).__name__}: {error}"
        recorder.steps.append(Step("tool_result", actor, tool=name, result="failure", text=text))

    def returned(result: Any) -> None:
        text = _as_text(result)
        recorder.steps.append(Step("tool_result", actor, tool=name, result="success", text=text))

    if inspect.iscoroutinefunction(fn):

        @functools.wraps(fn)
        async def wrapped_async(*args: Any, **kwargs: Any) -> Any:
            try:
                call(args, kwargs)
                result = await fn(*args, **kwargs)
            except Exception as error:
                failed(error)
                raise
            returned(result)
            return result

        return wrapped_async

    @functools.wraps(fn)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        try:
            call(args, kwargs)
            result = fn(*args, **kwargs)
        except Exception as error:
            failed(error)
            raise
        returned(result)
        return result

    return wrapped


def apply_replacements(
    tools: Mapping[str, T],
    replace_tools: Mapping[str, str],
    names: Mapping[str, str] | None = None,
) -> dict[str, T]:
    """`tools` with each tool named in `replace_tools` swapped for its fake.

    `replace_tools` maps a test-side tool name to a fake registered under kind `tool`,
    or to a `python:module:attr` entry. `names` maps test-side names to the agent's own,
    as the agent file's `tools:` does. `tools` itself is left as it is.
    """
    names = names or {}
    swapped = dict(tools)
    for test_name, fake in replace_tools.items():
        own = names.get(test_name, test_name)
        if own not in tools:
            test_side = {agent: test for test, agent in names.items()}
            known = [test_side.get(tool, tool) for tool in tools]
            message = f"replace_tools names {test_name!r}, but the agent has no tool by that name."
            hint = did_you_mean(test_name, known)
            raise PluginError(f"{message} {hint}" if hint else message)
        swapped[own] = cast(T, resolve("tool", fake))
    return swapped


def _named(
    signature: inspect.Signature, args: tuple[Any, ...], kwargs: dict[str, Any]
) -> dict[str, Any]:
    """The arguments as given, each under its parameter's name where it can be bound."""
    try:
        return dict(signature.bind(*args, **kwargs).arguments)
    except TypeError:  # the call itself is wrong; the tool will say so
        return {**{str(index): value for index, value in enumerate(args)}, **kwargs}


def _outside(workdir: Path | None, values: list[Any]) -> str | None:
    """The first path among `values` that, read from `workdir`, ends up outside it once
    links are followed. Values that are not paths are skipped; no `workdir`, no check."""
    if workdir is None:
        return None
    root = Path(workdir).resolve()
    for value in values:
        if isinstance(value, (str, os.PathLike)) and not (root / value).resolve().is_relative_to(
            root
        ):
            return os.fspath(value)
    return None


def _as_text(result: Any) -> str | None:
    """Text as it is, nothing as nothing, anything else as JSON where it can be."""
    if result is None or isinstance(result, str):
        return result
    try:
        return json.dumps(result)
    except (TypeError, ValueError):
        return str(result)
