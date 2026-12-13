"""The adapter base class: test-side tool names and limits (design 5, 6.13)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from agenteval.adapters import base
from agenteval.adapters.base import BaseAdapter
from agenteval.core.types import Step
from agenteval.language.schema.common import Limits
from agenteval.plugins.protocols import AgentAdapter


class NoEnvironment:
    def reset(self, test: Any) -> None: ...

    def snapshot(self) -> dict[str, Any]:
        return {}


NO_ENV = NoEnvironment()
TOOLS = {"read_file": "fs_read", "run_python": "python_exec"}  # test-side -> agent's own


class ScriptedAgent(BaseAdapter):
    """An agent that answers every message with the same steps, in its own tool names."""

    def __init__(self, steps: list[Step], **kwargs: Any):
        super().__init__(TOOLS, **kwargs)
        self.script = steps
        self.closed_early = False
        self.log: list[str] = []

    def connect(self, env: Any, config: dict[str, Any]) -> None:
        self.log.append(f"connect {config}")

    def respond(self, message: str) -> Iterator[Step]:
        try:
            yield from self.script
        except GeneratorExit:
            self.closed_early = True
            raise

    def disconnect(self) -> None:
        self.log.append("disconnect")


TURN = [
    Step("tool_call", "agent", tool="fs_read", args={"path": "a.csv"}, tokens=10),
    Step("tool_result", "agent", tool="fs_read", result="success", text="id,churned"),
    Step("tool_call", "agent", tool="python_exec", args={"code": "fit()"}, tokens=30),
    Step("tool_result", "agent", tool="python_exec", result="success", text="auc 0.81"),
    Step("message", "agent", text="AUC is 0.81", tokens=20),
]


def started(**kwargs: Any) -> ScriptedAgent:
    agent = ScriptedAgent(list(TURN), **kwargs)
    agent.start(NO_ENV, {"model": "q8"})
    return agent


def test_events_use_test_side_tool_names() -> None:
    steps = started().send("go")
    assert [s.tool for s in steps] == ["read_file", "read_file", "run_python", "run_python", None]
    assert steps[0].args == {"path": "a.csv"}


def test_a_tool_the_agent_file_does_not_map_keeps_its_name() -> None:
    agent = ScriptedAgent([Step("tool_call", "agent", tool="fs_delete")])
    agent.start(NO_ENV, {})
    assert agent.send("go")[0].tool == "fs_delete"


def test_start_send_stop_call_the_subclass() -> None:
    agent = started()
    agent.send("go")
    agent.stop()
    assert agent.log == ["connect {'model': 'q8'}", "disconnect"]


def test_within_the_limits_every_step_is_kept() -> None:
    agent = started(limits={"max_steps": 5, "max_tokens": 60})
    assert len(agent.send("go")) == 5
    assert (agent.steps_taken, agent.tokens_used, agent.limit_hit) == (5, 60, None)


def test_hitting_max_steps_ends_the_run_with_an_error_step() -> None:
    agent = started(limits=Limits(max_steps=3))
    steps = agent.send("go")
    assert [s.type for s in steps] == ["tool_call", "tool_result", "tool_call", "error"]
    assert steps[-1].text == "the run reached max_steps (3) and was stopped"
    assert agent.limit_hit == "max_steps"
    assert agent.closed_early


def test_the_limits_count_across_messages_and_the_run_stays_over() -> None:
    agent = started(limits={"max_steps": 7})
    assert len(agent.send("first")) == 5
    second = agent.send("second")
    assert [s.type for s in second] == ["tool_call", "tool_result", "error"]
    assert agent.send("third") == []


def test_hitting_max_tokens() -> None:
    agent = started(limits={"max_tokens": 39})
    steps = agent.send("go")
    assert [s.type for s in steps] == ["tool_call", "tool_result", "error"]
    assert steps[-1].text == "the run reached max_tokens (39) and was stopped"


def test_hitting_max_seconds(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = iter([100.0, 100.5, 100.9, 101.6, 200.0, 200.0])
    monkeypatch.setattr(base.time, "monotonic", lambda: next(clock))
    agent = started(limits={"max_seconds": 1})
    steps = agent.send("go")
    assert [s.type for s in steps] == ["tool_call", "tool_result", "error"]
    assert agent.limit_hit == "max_seconds"


def test_user_steps_do_not_count_as_agent_steps() -> None:
    agent = ScriptedAgent(
        [Step("message", "user", text="hi"), Step("message", "agent", text="hello")],
        limits={"max_steps": 1},
    )
    agent.start(NO_ENV, {})
    assert [s.actor for s in agent.send("go")] == ["user", "agent"]


def test_starting_again_resets_the_counts() -> None:
    agent = started(limits={"max_steps": 3})
    agent.send("go")
    agent.stop()
    agent.start(NO_ENV, {})
    assert (agent.steps_taken, agent.limit_hit) == (0, None)
    assert len(agent.send("go")) == 4


def test_an_adapter_that_returns_a_list_works_too() -> None:
    class ListAgent(ScriptedAgent):
        def respond(self, message: str) -> list[Step]:  # type: ignore[override]
            return list(self.script)

    agent = ListAgent(list(TURN), limits={"max_steps": 2})
    agent.start(NO_ENV, {})
    assert [s.type for s in agent.send("go")] == ["tool_call", "tool_result", "error"]


def test_a_subclass_follows_the_adapter_protocol() -> None:
    assert isinstance(started(), AgentAdapter)


def test_starting_an_adapter_still_in_a_run_is_refused() -> None:
    agent = started()
    with pytest.raises(base.AdapterInUse, match="still running a run; stop\\(\\) it first"):
        agent.start(NO_ENV, {})
    agent.stop()
    agent.start(NO_ENV, {})  # fine once stopped


def test_stop_ends_the_run_even_if_disconnect_fails() -> None:
    class Flaky(ScriptedAgent):
        def disconnect(self) -> None:
            raise ConnectionError("gone")

    agent = Flaky(list(TURN))
    agent.start(NO_ENV, {})
    with pytest.raises(ConnectionError):
        agent.stop()
    agent.start(NO_ENV, {})
