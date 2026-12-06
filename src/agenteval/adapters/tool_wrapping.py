"""Capture tool calls by wrapping tool functions (design 5.1, most reliable method).

Also implements `replace_tools:`, swapping in fake tools for a test.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agenteval.core.types import Step


class StepRecorder:
    def __init__(self) -> None:
        self.steps: list[Step] = []

    def drain(self) -> list[Step]:
        steps, self.steps = self.steps, []
        return steps


def wrap_tool(fn: Callable[..., Any], test_name: str, recorder: StepRecorder,
              actor: str = "agent") -> Callable[..., Any]:
    """Return a function that records a tool_call and tool_result Step around `fn`."""
    raise NotImplementedError


def apply_replacements(tools: dict[str, Callable[..., Any]],
                       replace_tools: dict[str, str]) -> dict[str, Callable[..., Any]]:
    """Swap tools for fakes registered under kind "tool"."""
    raise NotImplementedError
