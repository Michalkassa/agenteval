"""Capture tool calls from the agent's own message history or logs (design 5.1, quickest start).

An adapter whose agent keeps an OpenAI-style message list converts the messages added
since the last reply, and yields the steps from `respond`:

    new = agent.messages[self.seen:]
    self.seen = len(agent.messages)
    yield from steps_from_openai_messages(new)

Steps keep the agent's own tool names; `BaseAdapter` renames them to test-side names.
A log does not say whether a tool call succeeded, so tool results have no `result`.
"""

from __future__ import annotations

import json
from typing import Any

from agenteval.core.types import Step

ROLES = ("system", "user", "assistant", "tool")


def steps_from_openai_messages(messages: list[Any], actor: str = "agent") -> list[Step]:
    """The events in an OpenAI-style message list, in order. System messages are left out.

    Each tool result is matched to its call by `tool_call_id`. `actor` is the role the
    agent's own steps are given, such as a sub-agent's. A message that cannot be read
    is a `ValueError` saying which one it is.
    """
    steps: list[Step] = []
    calls: dict[Any, str | None] = {}  # tool_call_id -> tool name, as the log has them
    for index, message in enumerate(messages):
        role = _role(index, message)
        text = _text(message.get("content"))
        if role == "user":
            steps.append(Step("message", "user", text=text))
        elif role == "assistant":
            if text:
                steps.append(Step("message", actor, text=text))
            steps += _tool_calls(message, actor, calls)
        elif role == "tool":
            tool = calls.get(message.get("tool_call_id"))
            steps.append(Step("tool_result", actor, tool=tool, text=text))
    return steps


def _tool_calls(message: dict[str, Any], actor: str, calls: dict[Any, str | None]) -> list[Step]:
    """A reply's tool calls, each noted in `calls` so its result can be matched to it."""
    steps = []
    for call in message.get("tool_calls") or []:
        function = call.get("function") or {}
        name = function.get("name")
        calls[call.get("id")] = name
        steps.append(
            Step("tool_call", actor, tool=name, args=_arguments(function.get("arguments")))
        )
    return steps


def _role(index: int, message: Any) -> str:
    if not isinstance(message, dict):
        raise ValueError(f"message {index} is not a mapping.")  # noqa: TRY004  one error for any bad log
    role = message.get("role")
    if role is None:
        raise ValueError(f"message {index} has no role.")
    if role not in ROLES:
        raise ValueError(f"message {index} has role {role!r}; the roles are {', '.join(ROLES)}.")
    return str(role)


def _text(content: Any) -> str | None:
    """Content as text: as it is, or its text parts joined by line breaks."""
    if isinstance(content, list):
        parts = [part.get("text") for part in content if isinstance(part, dict)]
        return "\n".join(part for part in parts if isinstance(part, str)) or None
    return content if isinstance(content, str) else None


def _arguments(raw: Any) -> dict[str, Any]:
    """A call's arguments, from the JSON text the model wrote; kept as text if it isn't JSON."""
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        parsed = None
    return parsed if isinstance(parsed, dict) else {"arguments": raw}
