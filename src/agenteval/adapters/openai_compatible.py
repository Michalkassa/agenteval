"""Reference adapter for a simple tool-calling agent behind an OpenAI-compatible server
(e.g. vLLM; design 17). The one Python adapter of roadmap v0.1."""

from __future__ import annotations

from agenteval.adapters.base import BaseAdapter
from agenteval.core.types import Step
from agenteval.plugins.protocols import Environment
from agenteval.plugins.registry import register


@register("adapter", "openai_compatible")
class OpenAICompatibleAdapter(BaseAdapter):
    def start(self, env: Environment, config: dict) -> None:
        raise NotImplementedError

    def send(self, message: str) -> list[Step]:
        raise NotImplementedError

    def stop(self) -> None:
        raise NotImplementedError
