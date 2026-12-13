"""Judge service: scores `judge` checks by asking the judge model (design 4.1, 6.16, 14).

For each judge check it reads the judge as written, builds its prompt from the run's
input message and the subject as text, asks the model and reads the verdict. Every
failure is an error, never a pass or a fail. Each call is recorded as the model and a
hash of the prompt, which the score keeps.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agenteval.core.types import Judged
from agenteval.evaluation.matchers import MatchResult, error
from agenteval.evaluation.transforms import apply as apply_transform
from agenteval.judges import client
from agenteval.judges.prompt import build_prompt
from agenteval.judges.spec import FromFile, load_files, model_for, read_judge
from agenteval.judges.verdict import read_verdict
from agenteval.language.schema.project import JudgeSettings

Ask = Callable[[str, str, JudgeSettings], str]  # (prompt, model, settings) → the reply
NO_MODEL = (
    "no judge model is set: set one under judge → model in agenteval.yaml, "
    "or as model on the judge."
)


class JudgeService:
    def __init__(
        self, settings: JudgeSettings | None, ask: Ask = client.ask, project: Path | None = None
    ):
        self.settings = settings  # the project's `judge` settings, if it has any
        self.ask = ask  # a fake model in tests, never the network
        self.project = project or Path.cwd()  # where a judge's `file:` answers are read from

    def judge(self, value: Any, subject: Any, input: str) -> tuple[MatchResult, Judged | None]:
        """The verdict of the judge written as `value` on `subject`, and the call made, if any."""
        judge, problems = read_judge(value)
        if judge is None:
            return error(f"the judge is written wrong: {problems[0].message}"), None
        model = model_for(judge, self.settings)
        if model is None:
            return error(NO_MODEL), None
        for answer, what in ((judge.reference, "reference"), (judge.compare, "compare")):
            if isinstance(answer, FromFile) and not (self.project / answer.path).is_file():
                return error(f"the {what} file {answer.path!r} does not exist."), None
        judge = load_files(judge, self.project)
        prompt = build_prompt(judge, input, apply_transform("text", subject))
        judged = Judged(model, hashlib.sha256(prompt.encode()).hexdigest())
        try:
            reply = self.ask(prompt, model, self.settings or JudgeSettings())
        except client.JudgeError as failed:
            return error(str(failed)), judged
        return read_verdict(judge, reply), judged
