"""A word's `examples`: recorded runs it must pass and fail, run by `validate` (design 6.11, 9).

Each word is checked the way it is used: a check word as a check, a matcher word on
`output`, an event word as `happened`, and a subject word as `exists: true`. A word with
params is given the arguments under `examples` → `with`. A judge is asked through the
judge service; without a judge model its examples are skipped, never passed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agenteval.errors import Location, Problem, did_you_mean
from agenteval.evaluation.evaluator import Evaluator
from agenteval.judges.service import JudgeService
from agenteval.judges.spec import judges_in, model_for, read_judge
from agenteval.language.expander import expand_checks
from agenteval.language.libraries import Vocabulary, resolve_use
from agenteval.language.loader import LoadedFile, _shown
from agenteval.language.schema import DefineFile
from agenteval.language.schema.define import Definition
from agenteval.traces.recorded import RecordedRunError, read_recorded_run

NO_JUDGE_MODEL = "it needs a judge model, and none is set."
SET_JUDGE_MODEL = "Set one under judge → model in agenteval.yaml."


@dataclass(frozen=True)
class ExampleResults:
    """What running a library's examples found: problems, and examples not run."""

    problems: list[Problem] = field(default_factory=list)
    skipped: list[Problem] = field(default_factory=list)


def run_examples(
    file: LoadedFile,
    project: Path,
    judges: JudgeService,
    loaded: dict[Path, LoadedFile] | None = None,
) -> ExampleResults:
    """Run each word's `pass` and `fail` traces as self-tests.

    A `fail` trace that passes means the check may be too loose; a `pass` trace that
    fails, that it may be too strict. A trace that can't be read or checked is a
    problem too. One that needs a judge model when none is set is skipped.
    """
    assert isinstance(file.model, DefineFile)
    nowhere = Location(file=file.path, line=1, column=1, field="")
    # Problems with the file itself are reported when it is validated, not here.
    vocab, _ = resolve_use([_shown(file.path, project)], lambda _: nowhere, project, loaded)
    found = [
        _word_examples(file, name, vocab, project, judges)
        for name, definition in file.model.define.items()
        if definition.examples is not None
    ]
    return ExampleResults(
        problems=[p for results in found for p in results.problems],
        skipped=[p for results in found for p in results.skipped],
    )


def _word_examples(
    file: LoadedFile, name: str, vocab: Vocabulary, project: Path, judges: JudgeService
) -> ExampleResults:
    """One word's examples, or the problems with the arguments they give it."""
    definition = vocab.words[name].definition
    examples = definition.examples
    assert examples is not None
    at = ("define", name, "examples")
    named = {name: use_in_examples(name, definition)}
    expanded, found = expand_checks(named, vocab, lambda _: file.locate(at))
    if found:
        return ExampleResults(problems=found)  # can't be run without the word's arguments
    check = expanded[name]
    skipping = _needs_judge_model(check, judges)
    problems: list[Problem] = []
    skipped: list[Problem] = []
    for kind, paths in (("pass", examples.pass_), ("fail", examples.fail)):
        location = file.locate((*at, kind))
        for path in paths:
            run, problem = read_example_run(path, location, project)
            if problem is not None:
                problems.append(problem)
            elif skipping:
                message = f"{path} was skipped: {NO_JUDGE_MODEL}"
                skipped.append(Problem(location, message, SET_JUDGE_MODEL))
            else:
                problems += _verdict(name, check, run, path, kind, location, judges)
    return ExampleResults(problems, skipped)


def _needs_judge_model(check: Any, judges: JudgeService) -> bool:
    """Whether a judge in `check` has no model to ask: its own, or the project's."""
    return any(model_for(read_judge(j)[0], judges.settings) is None for j in judges_in(check))


def use_in_examples(name: str, definition: Definition) -> Any:
    """The word as a check, given its examples' arguments."""
    arguments = definition.examples.with_ if definition.examples is not None else None
    given: dict[str, Any] | bool = arguments or ({} if definition.params else True)
    if definition.is_ == "matcher":
        return {"output": {name: given}}
    if definition.is_ == "event":
        return {"happened": {name: given}}
    if definition.is_ == "subject":
        return {name: {**(given if isinstance(given, dict) else {}), "exists": True}}
    return {name: given}


def read_example_run(path: str, location: Location, project: Path) -> tuple[Any, Problem | None]:
    """The run recorded at `path`, or the problem with it."""
    target = (project / path).resolve()
    if not target.is_relative_to(project):
        message = (
            f"the trace {path!r} is outside the project; "
            "examples are read only from the project folder."
        )
        return None, Problem(location=location, message=message)
    if not target.is_file():
        message = f"the trace {path!r} does not exist."
        return None, Problem(location, message, closest_file(path, project))
    try:
        return read_recorded_run(target.read_text(encoding="utf-8"), path), None
    except RecordedRunError as e:
        return None, Problem(location=location, message=str(e), hint=e.hint)
    except (OSError, UnicodeDecodeError) as e:
        return None, Problem(location=location, message=f"{path} cannot be read: {e}")


def _verdict(
    name: str, check: Any, run: Any, path: str, kind: str, location: Location, judges: JudgeService
) -> list[Problem]:
    """The problem, if any, with how one run did against the list it is under."""
    score = Evaluator(judges=judges).evaluate_check(name, check, run)
    if score.passed is None:
        message = f"{path} could not be checked: {score.explanation}"
    elif kind == "fail" and score.passed:
        message = f"{path} passed, but it is listed under fail. The check may be too loose."
    elif kind == "pass" and not score.passed:
        message = (
            f"{path} failed, but it is listed under pass ({score.explanation}). "
            "The check may be too strict."
        )
    else:
        return []
    return [Problem(location=location, message=message)]


def closest_file(path: str, project: Path) -> str | None:
    """'Did you mean ...?' for a file that doesn't exist, from the files beside it."""
    folder = (project / path).resolve().parent
    nearby = folder.iterdir() if folder.is_dir() else ()
    return did_you_mean(path, [_shown(p, project) for p in nearby if p.is_file()])
