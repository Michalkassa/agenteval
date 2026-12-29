"""How often a judge model agrees with verdicts that are already known (design 6.16).

A judge word holds such verdicts twice: the examples in its prompt, and the runs recorded
under its own `examples`. Each prompt example is judged with itself left out of the prompt,
so that the model can't read its verdict there. A verdict is right when it is on the same
side of the pass level as the known one, since that is what a check counts.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agenteval.errors import Location
from agenteval.evaluation.evaluator import Evaluator
from agenteval.judges.service import JudgeService
from agenteval.judges.spec import Example, Judge, judge_name, judges_in, model_for, read_judge
from agenteval.language.examples import read_example_run, use_in_examples
from agenteval.language.expander import expand_checks
from agenteval.language.libraries import Vocabulary, Word
from agenteval.language.loader import STD_PATH

SIDES = {True: "pass", False: "fail"}


@dataclass(frozen=True)
class Known:
    """One verdict asked for again: what it should be, and what the model said."""

    name: str  # the example's, or the recorded run's path
    expected: bool
    passed: bool | None  # None: no usable answer
    said: str

    @property
    def right(self) -> bool:
        return self.passed is self.expected

    def __str__(self) -> str:
        said = "no verdict" if self.passed is None else SIDES[self.passed]
        return f"{self.name}: expected {SIDES[self.expected]}, got {said}: {self.said}"


class JudgeWord:
    """A word that holds a judge, ready to be asked with one model."""

    def __init__(self, word: Word, vocab: Vocabulary, project: Path, model: str | None = None):
        self.name = word.name
        self.definition = word.definition
        self.folder = STD_PATH.parent if word.library == STD_PATH else project
        nowhere = Location(file=word.library, line=1, column=1, field="")
        used = {self.name: use_in_examples(self.name, self.definition)}
        expanded, problems = expand_checks(used, vocab, lambda _: nowhere)
        self.problem = problems[0].message if problems else None  # why it can't be asked
        self.check = {} if problems else _with_model(expanded[self.name], model)

    def models(self, service: JudgeService) -> set[str | None]:
        """The models that would be asked, as verdicts name them; None where none is set."""
        found = {model_for(read_judge(j)[0], service.settings) for j in judges_in(self.check)}
        return {judge_name(model, service.settings) if model else None for model in found}

    def ask(self, service: JudgeService) -> Iterator[Known]:
        """Every known verdict of the word, asked for again."""
        for written in judges_in(self.check):
            judge, _ = read_judge(written)
            if judge is not None:
                for example in judge.examples:
                    yield _ask_example(written, judge, example, service)
        recorded = self.definition.examples
        if recorded is None:
            return
        nowhere = Location(file=self.folder, line=1, column=1, field="")
        for paths, expected in ((recorded.pass_, True), (recorded.fail, False)):
            for path in paths:
                run, problem = read_example_run(path, nowhere, self.folder)
                if problem is not None:
                    yield Known(path, expected, None, problem.message)
                    continue
                score = Evaluator(judges=service).evaluate_check(self.name, self.check, run)
                yield Known(path, expected, score.passed, score.explanation)


def _ask_example(written: Any, judge: Judge, example: Example, service: JudgeService) -> Known:
    """One example of the prompt, judged with every other example still in it."""
    others = {name: e for name, e in written["examples"].items() if str(name) != example.name}
    asked = {**written, "examples": others}
    if example.reference is not None:
        asked["reference"] = example.reference
    if example.other is not None:
        asked["compare"] = example.other
    labels = [level.label for level in judge.scale]
    expected = labels.index(example.verdict) >= labels.index(judge.pass_level)
    result, _ = service.judge(asked, example.answer, example.input or "")
    return Known(example.name, expected, result.passed, result.explanation)


def _with_model(node: Any, model: str | None) -> Any:
    """`node` with every judge in it asking `model`, when one is given."""
    if model is None:
        return node
    if isinstance(node, list):
        return [_with_model(item, model) for item in node]
    if not isinstance(node, dict):
        return node
    return {
        key: {**({"criteria": value} if isinstance(value, str) else value), "model": model}
        if key == "judge"
        else _with_model(value, model)
        for key, value in node.items()
    }
