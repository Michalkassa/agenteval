"""Capture tool calls from the agent's own message history or logs (design 5.1, quickest start)."""

from __future__ import annotations

from typing import Any

from agenteval.core.types import Step


def steps_from_openai_messages(messages: list[dict[str, Any]],
                               tool_names: dict[str, str]) -> list[Step]:
    raise NotImplementedError
