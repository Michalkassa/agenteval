"""Canaries: notice a run in which the agent read its tests or past results (design 9.6).

The project's canary sits in `agenteval.yaml`, in a comment at the top of each suite,
and in every results file. Those files never reach the run's folder, so the canary can
only turn up in a run if the agent went looking outside it. A run where it turns up is
contaminated: every score becomes an error, never a pass.
"""

from __future__ import annotations

import json

from agenteval.core.types import Run, Score


def find_canary(run: Run, canary: str) -> str | None:
    """Where the canary first appears in the run (`event 7`, `file notes.md`), or None.
    Tool results count: reading a suite file is enough, even if the agent says nothing."""
    for number, step in enumerate(run.trace, start=1):
        args = json.dumps(step.args, ensure_ascii=False) if step.args else None
        if any(canary in text for text in (step.text, step.result, args) if text):
            return f"event {number}"
    marker = canary.encode()
    for path, data in run.files.items():
        if marker in data:
            return f"file {path}"
    return None


def contaminate(run: Run, where: str) -> str:
    """Make every score an error, saying why; returns the reason."""
    reason = f"contaminated: the agent read the tests or results (canary found in {where})"
    void_scores(run, reason)
    return reason


def void_scores(run: Run, reason: str) -> None:
    """Make every score an error: whatever the run shows, it can't be trusted."""
    run.scores = [Score(score.check, None, 0.0, reason) for score in run.scores]
