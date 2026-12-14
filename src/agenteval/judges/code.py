"""Code judges: a check decided by a team's own Python class (design 5).

`code_judge: python:module:Class` (or a registered name) loads the class, makes one with
no arguments and calls `judge(run)`. The check takes the `Score`'s verdict, value and
explanation, and keeps its own name. Anything that goes wrong is an error.
"""

from __future__ import annotations

from typing import Any

from agenteval.core.types import Run, Score
from agenteval.evaluation.matchers import MatchResult, error
from agenteval.language.grammar import CODE_JUDGE
from agenteval.plugins.registry import PluginError, resolve


def code_judge(ref: Any, run: Run) -> MatchResult:
    """The verdict of the code judge `ref` names on `run`."""
    if not isinstance(ref, str):
        return error(
            f"'{CODE_JUDGE}' names a judge: a registered name or python:module:Class, not {ref!r}"
        )
    try:
        judge_class = resolve("judge", ref)
    except PluginError as failed:
        return error(f"{CODE_JUDGE}: {failed}")
    try:
        score = judge_class().judge(run)  # type: ignore[operator]
    except Exception as e:  # noqa: BLE001 - a team's judge failing is the check's error
        return error(f"{CODE_JUDGE} {ref!r}: the judge raised {type(e).__name__}: {e}")
    if not isinstance(score, Score):
        return error(f"{CODE_JUDGE} {ref!r}: judge() gave {score!r}, not a Score")
    if score.passed is None:
        return error(score.explanation)
    return MatchResult(score.passed, score.value, score.explanation)
