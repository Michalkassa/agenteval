"""Plug-in protocols (design section 5)."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from agenteval.core.types import Run, Score, Step, Test


@runtime_checkable
class Environment(Protocol):
    """The agent's world, reset before every run."""

    def reset(self, test: Test) -> None: ...
    def snapshot(self) -> dict[str, Any]: ...  # becomes the `state` subject


@runtime_checkable
class AgentAdapter(Protocol):
    """Connects the framework to one agent. Reports every step as a standard event."""

    def start(self, env: Environment, config: dict) -> None: ...
    def send(self, message: str) -> list[Step]: ...  # the steps the agent took
    def stop(self) -> None: ...


@runtime_checkable
class UserSimulator(Protocol):
    """Plays the human: scripted replies or an LLM persona."""

    def next_message(self, test: Test, trace: list[Step]) -> str | None: ...  # None ends the run


@runtime_checkable
class Judge(Protocol):
    """A code judge, used where an exact answer exists."""

    def judge(self, run: Run) -> Score: ...
