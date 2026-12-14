"""Tree-walking evaluator over expanded checks (design 14).

Bottom-up: read each subject, compare with its matcher, combine. Three outcomes
(pass, fail, error). A missing subject is an error, never a pass (design 9.3).

Whether a run passed (6.12): a failed `critical` or `major` check fails it; a failed
`minor` check is reported but does not. An error in a check that counts makes the
run's outcome an error, unless a failure already decided it.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from agenteval.core.types import Judged, Run, Score
from agenteval.evaluation.combinators import check
from agenteval.evaluation.matchers import JUDGE, SIMILAR, MatchResult
from agenteval.judges.service import JudgeService

COUNTS_FOR_THE_RUN = ("critical", "major")


class Evaluator:
    def __init__(self, judges: JudgeService | None = None):
        self.judges = judges  # without one, `judge` checks are errors

    def evaluate_run(self, run: Run) -> list[Score]:
        """Score every named check in `run.test.checks`, in the order written."""
        return [self.evaluate_check(name, spec, run) for name, spec in run.test.checks.items()]

    def evaluate_check(self, name: str, check_spec: dict[str, Any], run: Run) -> Score:
        """One named check: a combinator, an event check or a subject, with its scoring fields."""
        judged: list[Judged] = []
        try:
            with self._judging(run, judged):
                result = check(run, check_spec)
        except Exception as e:  # noqa: BLE001 - a bug in one check must not lose the others
            return Score(
                name, None, 0.0, f"the check could not be evaluated: {type(e).__name__}: {e}"
            )
        explanation = result.explanation
        if isinstance(check_spec, dict) and check_spec.get("explain") is False:
            explanation = ""
        return Score(name, result.passed, result.value, explanation, tuple(judged))

    @contextmanager
    def _judging(self, run: Run, judged: list[Judged]) -> Iterator[None]:
        """`judge` and `similar_to` matchers ask this evaluator's service, and each judge
        call goes into `judged`."""
        service = self.judges
        if service is None:
            yield
            return

        def judge(value: Any, subject: Any) -> MatchResult:
            result, calls = service.judge(value, subject, run.test.message or "")
            judged.extend(calls)
            return result

        token, similar = JUDGE.set(judge), SIMILAR.set(service.similar)
        try:
            yield
        finally:
            SIMILAR.reset(similar)
            JUDGE.reset(token)

    def run_passed(self, scores: list[Score], checks: dict[str, Any]) -> bool | None:
        """False if a critical or major check failed; None if none failed but one of them
        is an error; True otherwise. Minor checks never decide it."""
        counted = [s for s in scores if _severity(checks.get(s.check)) in COUNTS_FOR_THE_RUN]
        if any(s.passed is False for s in counted):
            return False
        if any(s.passed is None for s in counted):
            return None
        return True


def _severity(spec: Any) -> str:
    severity = spec.get("severity", "major") if isinstance(spec, dict) else "major"
    return str(severity)
