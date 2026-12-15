"""This project's own code judges (design 5).

A check that has an exact answer is better as code than as a judge-model question.
The suite names this one through the `numbers_traceable` word in checks/statistics.yaml:

    code_judge: python:code_judges:NumbersTraceable
"""

from __future__ import annotations

from agenteval.core.types import Run, Score
from agenteval.evaluation.transforms import apply

CHECK = "numbers_traceable"


class NumbersTraceable:
    """Every number in the final answer appears in some tool result, so none is made up."""

    def judge(self, run: Run) -> Score:
        answers = [s.text for s in run.trace if s.type == "message" and s.actor == "agent"]
        if not answers or answers[-1] is None:
            return Score(CHECK, None, 0.0, "there is no final answer")
        said = apply("numbers", answers[-1])
        if not said:
            return Score(CHECK, True, 1.0, "the answer has no numbers")
        found = {
            number
            for step in run.trace
            if step.type == "tool_result" and step.result
            for number in apply("numbers", step.result)
        }
        missing = list(dict.fromkeys(str(n) for n in said if n not in found))
        if missing:
            verb = "is" if len(missing) == 1 else "are"
            explanation = f"{', '.join(missing)} {verb} in no tool result"
            return Score(CHECK, False, 1 - len(missing) / len(said), explanation)
        return Score(CHECK, True, 1.0, "every number in the answer is in a tool result")
