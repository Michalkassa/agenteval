"""Tree-walking evaluator over expanded checks (design 14).

Bottom-up: read each subject, compare with its matcher, combine. Three outcomes
(pass, fail, error). A missing subject is an error, never a pass (design 9.3).
A failed `critical` check fails the whole run (6.12).
"""

from __future__ import annotations

from typing import Any

from agenteval.core.types import Run, Score
from agenteval.judges.service import JudgeService


class Evaluator:
    def __init__(self, judges: JudgeService):
        self.judges = judges

    def evaluate_run(self, run: Run) -> list[Score]:
        """Score every named check in `run.test.checks`."""
        raise NotImplementedError

    def evaluate_check(self, name: str, check: dict[str, Any], run: Run) -> Score:
        """Dispatch on the check's key: combinator, event check, or subject."""
        raise NotImplementedError

    def run_passed(self, scores: list[Score], checks: dict[str, Any]) -> bool:
        raise NotImplementedError
