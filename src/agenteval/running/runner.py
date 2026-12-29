"""Run orchestration (design 4.2, 14).

`run_one` does one run: reset the environment, start the agent, let the user and the
agent take turns until the user is done or a limit is hit, then collect the trace,
files, state and run record, and save the run, even after a crash. Running many runs
at once comes with `run_plan`.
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
    """`suite/group/test#repeat`, with the setting and `@control:<agent>` when there are any,
    so every planned run has its own id."""
    name = f"{planned.test.id}#{planned.repeat}"
    if planned.setting:
        name += "[" + ",".join(f"{k}={v}" for k, v in sorted(planned.setting.items())) + "]"
    return name + (f"@control:{planned.control}" if planned.control else "")


def converse(
    test: Test, adapter: AgentAdapter, user: UserSimulator, trace: list[Step] | None = None
) -> list[Step]:
    """Turns until the user has nothing more to say, or the adapter hit a limit. Steps
    go into `trace` as they happen, so a crash keeps everything before it."""
    trace = [] if trace is None else trace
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


def adapter_snapshot(adapter: AgentAdapter) -> dict[str, Any] | None:
    """The agent's state as its adapter reads it from the agent's real store, if the
    adapter has a `snapshot()`; None otherwise. Preferred over `state.json`, which the
    agent writes itself (design 9.6)."""
    snapshot = getattr(adapter, "snapshot", None)
    if not callable(snapshot):
        return None
    state = snapshot()
    return state if isinstance(state, dict) else {"value": state}


def _state_now(adapter: AgentAdapter, env: Environment) -> dict[str, Any]:
    """The state as it is now: from the adapter if it has a snapshot, else state.json."""
    state = adapter_snapshot(adapter)
    if state is not None:
        return state
    return {} if callable(getattr(adapter, "snapshot", None)) else env.snapshot()


def run_one(
    planned: PlannedRun,
    env: Environment,
    adapter: AgentAdapter,
    user: UserSimulator,
    config: dict[str, Any],
    agent_root: Path,
    store: ResultsStore | None = None,
) -> Run:
    """One run of `planned.test`. `config` is the agent's config with the setting applied.

    A crash in the agent, its adapter or the user ends the run with an `error` event,
    and the run is still collected and saved to `store`, so it is evaluated, not lost.
    The environment is cleaned up afterwards either way.
    """
    trace: list[Step] = []
    initial: dict[str, bytes] = {}
    was_reset = False
    adapter_state: dict[str, Any] | None = None
    initial_state: dict[str, Any] = {}
    try:
        env.reset(planned.test)
        was_reset = True
        if hasattr(env, "seed"):
            env.seed = planned.seed  # the same in every setting, so comparisons are paired
        initial = dict(getattr(env, "initial_files", {}))
        adapter.start(env, config)
        try:
            initial_state = _state_now(adapter, env)  # for changed / unchanged
            converse(planned.test, adapter, user, trace)
        finally:
            try:
                adapter_state = adapter_snapshot(adapter)  # while the agent is still there
            finally:
                adapter.stop()
    except Exception as e:  # noqa: BLE001 - any crash is recorded, never lost
        trace.append(Step("error", "agent", text=f"the run crashed: {type(e).__name__}: {e}"))
    run = Run(
        id=run_id(planned),
        test=planned.test,
        setting=planned.setting,
        repeat=planned.repeat,
        is_control=planned.control is not None,
        record=make_record(agent_root, config, adapter, planned.seed),
        trace=trace,
        initial_files=initial,
        initial_state=initial_state,
        control=planned.control,
    )
    try:
        if was_reset:
            read_files = getattr(env, "read_files", None)
            run.files = read_files() if read_files is not None else {}
            if adapter_state is not None:
                run.state, run.record.state_from = adapter_state, "adapter"
            # An adapter with a snapshot that failed never falls back to state.json.
            elif not callable(getattr(adapter, "snapshot", None)):
                run.state = env.snapshot()
                run.record.state_from = "state.json" if run.state else None
    except Exception as e:  # noqa: BLE001
        run.trace.append(
            Step("error", "agent", text=f"the end state could not be read: {type(e).__name__}: {e}")
        )
    finally:
        cleanup = getattr(env, "cleanup", None)
        if cleanup is not None:
            cleanup()
    if store is not None:
        store.save_run(run)
    return run


async def run_plan(plan: Plan, store: ResultsStore, concurrency: int = 4) -> list[Run]:
    """If the plan has smoke runs, run them first and stop if any fails; then every run,
    at most `concurrency` at a time."""
    raise NotImplementedError
