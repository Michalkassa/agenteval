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


class Clock:
    """Stands in for `time.monotonic`; only an agent's work or a test moves it."""

    now = 100.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(base.time, "monotonic", clock)
    return clock


class TimedAgent(ScriptedAgent):
    """Works for the next number of seconds in `work` before each step."""

    def __init__(self, clock: Clock, work: list[float], steps: list[Step], **kwargs: Any):
        super().__init__(steps, **kwargs)
        self.clock, self.work = clock, work
        self.start(NO_ENV, {})

    def respond(self, message: str) -> Iterator[Step]:
        for seconds, step in zip(self.work, self.script, strict=True):
            self.clock.now += seconds
            yield step


def test_hitting_max_seconds(clock: Clock) -> None:
    agent = TimedAgent(clock, [0.4] * 5, TURN, limits={"max_seconds": 1})
    steps = agent.send("go")
    assert [s.type for s in steps] == ["tool_call", "tool_result", "error"]
    assert agent.limit_hit == "max_seconds"


def test_a_step_without_seconds_gets_the_time_since_the_step_before(clock: Clock) -> None:
    steps = TimedAgent(clock, [2, 0.5, 4, 1, 3], TURN).send("go")
    assert [s.seconds for s in steps] == [2, 0.5, 4, 1, 3]
    assert steps[0].tool == "read_file"
    assert [s.seconds for s in TURN] == [0] * 5  # the agent's own steps are left alone


def test_a_step_with_its_own_seconds_keeps_them(clock: Clock) -> None:
    script = [Step("message", "agent", seconds=9), Step("message", "agent")]
    assert [s.seconds for s in TimedAgent(clock, [2, 3], script).send("go")] == [9, 3]


def test_time_outside_send_is_not_counted(clock: Clock) -> None:
    agent = TimedAgent(clock, [2], [Step("message", "agent")])
    clock.now += 50
    trace = agent.send("first")
    clock.now += 50
    trace += agent.send("second")
    assert [s.seconds for s in trace] == [2, 2]


def test_work_done_before_a_list_of_steps_is_returned_is_timed(clock: Clock) -> None:
    class ListAgent(TimedAgent):
        def respond(self, message: str) -> list[Step]:  # type: ignore[override]
            return list(super().respond(message))

    steps = ListAgent(clock, [2, 3], [Step("message", "agent")] * 2).send("go")
    assert [s.seconds for s in steps] == [5, 0]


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
