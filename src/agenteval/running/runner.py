"""Run orchestration (design 4.2, 14).

`run_one` does one run: reset the environment, start the agent, let the user and the
agent take turns until the user is done or a limit is hit, then collect the trace,
files, state and run record. Saving the run and surviving a crash come next (#130);
running many runs at once comes with `run_plan`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agenteval.core.types import Run, Step, Test
from agenteval.planning.planner import Plan, PlannedRun
from agenteval.plugins.protocols import AgentAdapter, Environment, UserSimulator
from agenteval.running.record import make_record
from agenteval.traces.store import ResultsStore
from agenteval.users.scripted import user_steps

MAX_TURNS = 100  # a user with no max_turns still ends somewhere


def run_id(planned: PlannedRun) -> str:
    """`suite/group/test#repeat`, with the setting and `@control` when there are any,
    so every planned run has its own id."""
    name = f"{planned.test.id}#{planned.repeat}"
    if planned.setting:
        name += "[" + ",".join(f"{k}={v}" for k, v in sorted(planned.setting.items())) + "]"
    return name + ("@control" if planned.control else "")


def converse(test: Test, adapter: AgentAdapter, user: UserSimulator) -> list[Step]:
    """Turns until the user has nothing more to say, or the adapter hit a limit."""
    trace: list[Step] = []
    for _ in range(MAX_TURNS):
        message = user.next_message(test, trace)
        if message is None:
            return trace
        trace += user_steps(message, trace)
        trace += adapter.send(message)
        if getattr(adapter, "limit_hit", None) is not None:
            return trace
    trace.append(
        Step("error", "user", text=f"the run reached {MAX_TURNS} user turns and was stopped")
    )
    return trace


def run_one(
    planned: PlannedRun,
    env: Environment,
    adapter: AgentAdapter,
    user: UserSimulator,
    config: dict[str, Any],
    agent_root: Path,
) -> Run:
    """One run of `planned.test`. `config` is the agent's config with the setting applied."""
    env.reset(planned.test)
    initial: dict[str, bytes] = dict(getattr(env, "initial_files", {}))
    adapter.start(env, config)
    try:
        trace = converse(planned.test, adapter, user)
    finally:
        adapter.stop()
    read_files = getattr(env, "read_files", None)
    return Run(
        id=run_id(planned),
        test=planned.test,
        setting=planned.setting,
        repeat=planned.repeat,
        is_control=planned.control is not None,
        record=make_record(agent_root, config, adapter, planned.seed),
        trace=trace,
        files=read_files() if read_files is not None else {},
        initial_files=initial,
        state=env.snapshot(),
    )


async def run_plan(plan: Plan, store: ResultsStore, concurrency: int = 4) -> list[Run]:
    """If the plan has smoke runs, run them first and stop if any fails; then every run,
    at most `concurrency` at a time."""
    raise NotImplementedError
