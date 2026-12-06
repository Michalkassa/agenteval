"""Scripted user: replies matched in order by event pattern (repeatable)."""

from __future__ import annotations

from agenteval.core.types import Step, Test
from agenteval.language.schema.user import UserFile
from agenteval.plugins.registry import register


@register("user", "scripted")
class ScriptedUser:
    def __init__(self, spec: UserFile):
        self.spec = spec
        self.turns = 0

    def next_message(self, test: Test, trace: list[Step]) -> str | None:
        """First turn: the test's input message. Then the first reply whose `when`
        matches the latest event; None after `max_turns` or when the agent is done."""
        raise NotImplementedError
