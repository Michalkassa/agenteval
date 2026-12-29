"""Base class for agent adapters (design 5, 6.13).

Write an adapter by subclassing `BaseAdapter` and filling in three methods:

    connect(env, config)   start the agent, or reach it, pointed at env's folder
    respond(message)       yield the steps the agent takes for one message, using the
                           agent's own tool names
    disconnect()           stop it

The base class gives the `start`, `send` and `stop` the runner calls (design 5). On the
way out it renames each tool from the agent's name to the test-side name in the agent
file's `tools:`, so events always use test-side names. It also enforces the agent
file's `limits:`. A step that would go past `max_steps` or `max_tokens`, or that comes
after `max_seconds`, is not recorded. Instead an `error` step ends the run, `limit_hit`
says which limit it was, and the agent's step generator is closed.

A step that doesn't say how many `seconds` it took is timed: from the message, or from the
step before it, to when it arrives.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping
from dataclasses import replace
from typing import Any

from agenteval.core.types import Step
from agenteval.language.schema.common import Limits
from agenteval.plugins.protocols import Environment


class AdapterInUse(RuntimeError):
    """An adapter was started again while still in a run."""


class BaseAdapter(ABC):
    version: str = "0"
    # Where the agent's tool events come from, kept in the run record (design 5.1): "log"
    # for its own log or message history, "wrapped" for tools wrapped by the adapter.
    tools_from: str | None = None
    _running: bool = False  # between start() and stop()
    steps_taken: int
    tokens_used: int
    limit_hit: str | None  # which limit ended the run, if one did
    _started: float | None

    def __init__(
        self,
        tools: Mapping[str, str] | None = None,
        limits: Limits | Mapping[str, Any] | None = None,
    ):
        # test-side name -> agent's own name, as in the agent file, and the reverse
        self.tools = dict(tools or {})
        self._to_test_name = {agent: test for test, agent in self.tools.items()}
        self.limits = limits if isinstance(limits, Limits) else Limits.model_validate(limits or {})
        self._reset()

    # What a subclass writes.

    @abstractmethod
    def connect(self, env: Environment, config: dict[str, Any]) -> None: ...

    @abstractmethod
    def respond(self, message: str) -> Iterable[Step]: ...

    @abstractmethod
    def disconnect(self) -> None: ...

    # What the runner calls (the AgentAdapter protocol).

    def start(self, env: Environment, config: dict[str, Any]) -> None:
        """Begin a run. An adapter still in a run must be stopped first: each run gets
        its own agent, so nothing it remembers carries over (design 9.6)."""
        if self._running:
            raise AdapterInUse("this adapter is still running a run; stop() it first")
        self._reset()
        self._running = True
        self._started = time.monotonic()
        self.connect(env, config)

    def send(self, message: str) -> list[Step]:
        """The steps the agent took for `message`, in test-side names, within the limits.

        Once a limit is hit the run is over, and later messages get no steps.
        """
        if self.limit_hit is not None:
            return []
        steps: list[Step] = []
        last = time.monotonic()
        produced = self.respond(message)
        try:
            for step in produced:
                now = time.monotonic()
                taken, last = now - last, now
                hit = self._limit_for(step)
                if hit is not None:
                    self.limit_hit = hit
                    steps.append(
                        Step(
                            "error",
                            "agent",
                            text=_LIMIT_TEXT[hit].format(getattr(self.limits, hit)),
                            seconds=taken,
                        )
                    )
                    break
                self.steps_taken += step.actor != "user"
                self.tokens_used += step.tokens
                steps.append(replace(self._renamed(step), seconds=step.seconds or taken))
        finally:
            close = getattr(produced, "close", None)
            if close is not None:
                close()  # lets a generator-based agent clean up after a limit
        return steps

    def stop(self) -> None:
        try:
            self.disconnect()
        finally:
            self._running = False

    # Helpers.

    @property
    def seconds_used(self) -> float:
        return 0.0 if self._started is None else time.monotonic() - self._started

    def test_tool_name(self, agent_name: str) -> str:
        """The test-side name for one of the agent's tools; unmapped names stay as they are."""
        return self._to_test_name.get(agent_name, agent_name)

    def _renamed(self, step: Step) -> Step:
        if step.tool is None:
            return step
        return replace(step, tool=self.test_tool_name(step.tool))

    def _limit_for(self, step: Step) -> str | None:
        """The limit this step would go past, if any."""
        limits = self.limits
        counts = step.actor != "user"
        if limits.max_steps is not None and counts and self.steps_taken + 1 > limits.max_steps:
            return "max_steps"
        if limits.max_tokens is not None and self.tokens_used + step.tokens > limits.max_tokens:
            return "max_tokens"
        if limits.max_seconds is not None and self.seconds_used > limits.max_seconds:
            return "max_seconds"
        return None

    def _reset(self) -> None:
        self.steps_taken = 0
        self.tokens_used = 0
        self.limit_hit = None
        self._started: float | None = None


_LIMIT_TEXT = {
    "max_steps": "the run reached max_steps ({}) and was stopped",
    "max_tokens": "the run reached max_tokens ({}) and was stopped",
    "max_seconds": "the run reached max_seconds ({}) and was stopped",
}
