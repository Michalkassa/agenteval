"""Base class for agent adapters (design 5, 14).

An adapter starts the agent, sends messages, reports every step as a standard
`Step` (using test-side tool names from the agent file's `tools:`), and stops it.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from agenteval.core.types import Step
from agenteval.plugins.protocols import Environment


class BaseAdapter(ABC):
    version: str = "0"

    def __init__(self, tools: dict[str, str] | None = None):
        # test-side name -> agent's own name, and the reverse for reporting
        self.tools = dict(tools or {})
        self._to_test_name = {v: k for k, v in self.tools.items()}

    def test_tool_name(self, agent_name: str) -> str:
        return self._to_test_name.get(agent_name, agent_name)

    @abstractmethod
    def start(self, env: Environment, config: dict) -> None: ...

    @abstractmethod
    def send(self, message: str) -> list[Step]: ...

    @abstractmethod
    def stop(self) -> None: ...
