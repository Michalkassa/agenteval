"""Run orchestration (design 4.2, 14: asyncio with a concurrency limit)."""

from __future__ import annotations

from agenteval.core.types import Run
from agenteval.planning.planner import Plan, PlannedRun
from agenteval.traces.store import ResultsStore


async def run_one(planned: PlannedRun, store: ResultsStore) -> Run:
    """For one run:
    1. reset the environment to the test's starting files, with a fixed seed;
    2. start the agent through its adapter (applying `replace_tools`);
    3. loop: user simulator message -> adapter.send -> steps, until the user
       ends the run or a limit (max_steps / max_tokens / max_seconds) is hit;
    4. save the trace, final files, state and run record.
    """
    raise NotImplementedError


async def run_plan(plan: Plan, store: ResultsStore, concurrency: int = 4) -> list[Run]:
    """If the plan has smoke runs, run them first and stop if any fails; then every run,
    at most `concurrency` at a time."""
    raise NotImplementedError
