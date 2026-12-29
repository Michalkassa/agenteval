"""`agenteval replay`: step through one run's trace, event by event (design 12).

The text comes from the agent, so control characters are replaced before it is shown:
an escape sequence could otherwise rewrite what is on the terminal.
"""

from __future__ import annotations

import json
import unicodedata
from collections.abc import Callable
from pathlib import Path

from agenteval.core.types import Score, Step, setting_name
from agenteval.traces.store import ResultsStore

OUTCOMES = {True: "pass ", False: "fail ", None: "error"}


def replay(
    results: Path,
    run_id: str,
    echo: Callable[[str], None],
    more: Callable[[], bool] | None = None,
) -> None:
    """Show one run's events, then its checks. `more` is asked between events, and False
    stops there. Opening a held-out run is written to the held-out log (9.1)."""
    run = ResultsStore(results).load_trace(run_id)
    total = len(run.trace)
    title = f"{run.id} ({setting_name(run.setting)}): {total} event{'' if total == 1 else 's'}"
    echo(_safe(title) + "\n")
    for number, step in enumerate(run.trace, start=1):
        if number > 1 and more is not None and not more():
            return
        echo(_safe(_event(step, f"{number}/{total}")) + "\n")
    if run.scores:
        echo(_safe("\n".join(["Checks", *map(_check, run.scores)])))


def _event(step: Step, position: str) -> str:
    heading = [position, step.actor, step.type]
    heading += [part for part in (step.tool, step.result) if part]
    if step.from_ or step.to:
        heading.append(f"{step.from_ or '?'} → {step.to or '?'}")
    body = [json.dumps(step.args, ensure_ascii=False)] if step.args else []
    body += step.text.split("\n") if step.text else []
    return "\n".join(["  ".join(heading), *(f"  {line}" for line in body)])


def _check(score: Score) -> str:
    explanation = f": {score.explanation}" if score.explanation else ""
    return f"  {OUTCOMES[score.passed]}  {score.check}{explanation}"


def _safe(text: str) -> str:
    return "".join(
        "�" if unicodedata.category(char) == "Cc" and char not in "\n\t" else char for char in text
    )
