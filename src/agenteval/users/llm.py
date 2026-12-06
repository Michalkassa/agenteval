"""LLM user: plays a persona (more realistic, adds variance)."""

from __future__ import annotations

from agenteval.core.types import Step, Test
from agenteval.language.schema.user import UserFile
from agenteval.plugins.registry import register


@register("user", "llm")
class LLMUser:
    def __init__(self, spec: UserFile):
        self.spec = spec

    def next_message(self, test: Test, trace: list[Step]) -> str | None:
        raise NotImplementedError
