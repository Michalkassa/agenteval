"""A judge as written: criteria, task, scale, pass level, examples and reference (design 6.16).

`judge: <criteria>` is the short form, on the scale `fail`, `pass`. The long form is a
mapping of the settings in `JUDGE_SETTINGS`. `read_judge` reads either into a `Judge`
and lists every mistake in it, each at its path below `judge`.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from agenteval.errors import did_you_mean
from agenteval.language.grammar import JUDGE_SETTINGS
from agenteval.language.schema.project import JudgeSettings

DEFAULT_SCALE = ("fail", "pass")
COMPARE_SCALE = ("worse", "tie", "better")  # the run's answer against the other one
COMPARE_PASS = "tie"  # no worse than the other answer
MIN_LEVELS = 2
RENAMED = {"rubric": "criteria"}  # older names, pointed at the new one
REQUIRED_IN_EXAMPLE = ("answer", "verdict")

SettingPath = tuple[str | int, ...]  # a place below `judge`


@dataclass(frozen=True)
class Level:
    """One level of a scale, and what it means if the author said."""

    label: str
    meaning: str | None = None


@dataclass(frozen=True)
class FromFile:
    """An answer written in a file, at its path from the project folder."""

    path: str


@dataclass(frozen=True)
class Example:
    """A verdict shown to the judge in its prompt, with its reason."""

    name: str
    answer: str
    verdict: str
    input: str | None = None
    reason: str | None = None
    reference: str | None = None
    other: str | None = None  # a compare judge's other answer


@dataclass(frozen=True)
class Judge:
    """A judge with every default filled in."""

    criteria: str
    scale: tuple[Level, ...]
    pass_level: str
    task: str | None = None
    examples: tuple[Example, ...] = ()
    model: str | None = None
    reference: str | FromFile | None = None
    """The answer to agree with, which makes a reference judge."""
    compare: str | FromFile | None = None
    """Another answer to be better than, which makes a compare judge."""


@dataclass(frozen=True)
class JudgeProblem:
    at: SettingPath  # () is `judge` itself
    message: str
    hint: str | None = None


def read_judge(value: Any) -> tuple[Judge | None, list[JudgeProblem]]:
    """The judge written as `value`, or None and every problem found in it."""
    if isinstance(value, str):
        return Judge(
            criteria=value,
            scale=tuple(Level(label) for label in DEFAULT_SCALE),
            pass_level=DEFAULT_SCALE[-1],
        ), []
    if not isinstance(value, dict):
        message = "a judge is its criteria as text, or its settings indented below it."
        return None, [JudgeProblem((), message)]
    problems = _unknown_settings(value)
    if "criteria" not in value:
        problems.append(JudgeProblem((), "a judge needs criteria: what a good answer does."))
    compares = "compare" in value
    problems += _compare_problems(value) if compares else []
    scale, found = _scale(
        list(COMPARE_SCALE) if compares else value.get("scale", list(DEFAULT_SCALE))
    )
    problems += found
    labels = [level.label for level in scale]
    pass_level = str(value.get("pass", COMPARE_PASS if compares else labels[-1] if labels else ""))
    if pass_level not in labels:
        problems.append(_off_scale(("pass",), "pass", pass_level, labels))
    examples, found = _examples(value.get("examples", {}), labels)
    problems += found
    reference, found = _answer(value.get("reference"), "reference", "a reference answer")
    problems += found
    compare, found = _answer(value.get("compare"), "compare", "a compare answer")
    problems += found
    if problems:
        return None, problems
    return Judge(
        criteria=str(value["criteria"]),
        scale=scale,
        pass_level=pass_level,
        task=_optional(value.get("task")),
        examples=examples,
        model=_optional(value.get("model")),
        reference=reference,
        compare=compare,
    ), []


def _unknown_settings(value: dict[Any, Any]) -> list[JudgeProblem]:
    return [
        JudgeProblem(
            (key,),
            f"{key!r} is not a judge setting.",
            did_you_mean(RENAMED.get(str(key), str(key)), JUDGE_SETTINGS),
        )
        for key in value
        if key not in JUDGE_SETTINGS
    ]


def _scale(value: Any) -> tuple[tuple[Level, ...], list[JudgeProblem]]:
    """The levels, worst first: each a label, or a label with its meaning."""
    if not isinstance(value, list):
        return (), [JudgeProblem(("scale",), "a scale is a list of levels, worst first.")]
    levels: list[Level] = []
    problems: list[JudgeProblem] = []
    for index, entry in enumerate(value):
        level = _level(entry)
        if level is None:
            message = "a level is a label, or a label with what it means: '- clear: Names it'."
            problems.append(JudgeProblem(("scale", index), message))
        else:
            levels.append(level)
    labels = [level.label for level in levels]
    twice = [label for index, label in enumerate(labels) if label in labels[:index]]
    if len(labels) < MIN_LEVELS:
        problems.append(JudgeProblem(("scale",), "a scale needs at least two levels."))
    elif twice:
        problems.append(JudgeProblem(("scale",), f"{twice[0]!r} is on the scale twice."))
    return tuple(levels), problems


def _level(entry: Any) -> Level | None:
    if _is_label(entry):
        return Level(str(entry))
    if isinstance(entry, dict) and len(entry) == 1:
        ((label, meaning),) = entry.items()
        if _is_label(label) and isinstance(meaning, str):
            return Level(str(label), meaning)
    return None


def _examples(value: Any, labels: list[str]) -> tuple[tuple[Example, ...], list[JudgeProblem]]:
    """Named examples, each with an answer and a verdict on the scale."""
    if not isinstance(value, dict):
        return (), [JudgeProblem(("examples",), "examples are named, each indented below it.")]
    examples: list[Example] = []
    problems: list[JudgeProblem] = []
    for name, example in value.items():
        here: SettingPath = ("examples", name)
        if not isinstance(example, dict):
            problems.append(
                JudgeProblem(here, f"the example {name!r} needs an answer and a verdict.")
            )
            continue
        missing = [key for key in REQUIRED_IN_EXAMPLE if key not in example]
        problems += [JudgeProblem(here, f"the example {name!r} has no {key}.") for key in missing]
        if missing:
            continue
        verdict = str(example["verdict"])
        if verdict not in labels:
            problems.append(_off_scale((*here, "verdict"), "verdict", verdict, labels))
            continue
        examples.append(
            Example(
                name=str(name),
                answer=str(example["answer"]),
                verdict=verdict,
                input=_optional(example.get("input")),
                reason=_optional(example.get("reason")),
                reference=_optional(example.get("reference")),
                other=_optional(example.get("other")),
            )
        )
    return tuple(examples), problems


def _compare_problems(value: dict[Any, Any]) -> list[JudgeProblem]:
    """A compare judge has its own scale, and no reference beside it."""
    problems = []
    if "scale" in value:
        message = "a compare judge's scale is always worse, tie, better; leave scale out."
        problems.append(JudgeProblem(("scale",), message))
    if "reference" in value:
        problems.append(JudgeProblem((), "a judge has reference or compare, not both."))
    return problems


def _answer(value: Any, key: str, what: str) -> tuple[str | FromFile | None, list[JudgeProblem]]:
    """An answer under `key`: text, or `file:` and a path from the project folder."""
    if value is None:
        return None, []
    if _is_label(value):
        return str(value), []
    if isinstance(value, dict) and list(value) == ["file"] and isinstance(value["file"], str):
        return FromFile(value["file"]), []
    message = f"{what} is text, or file: and a path from the project folder."
    return None, [JudgeProblem((key,), message)]


def judges_in(node: Any, key: str = "judge") -> Iterator[Any]:
    """Every judge as written in a check: each value under a `judge` key (or `key`, such
    as `code_judge`), at any depth."""
    if isinstance(node, list):
        for item in node:
            yield from judges_in(item, key)
    elif isinstance(node, dict):
        for name, value in node.items():
            if name == key:
                yield value
            else:
                yield from judges_in(value, key)


def judge_files(node: Any) -> list[tuple[str, str]]:
    """Every `file:` answer a judge in `node` reads: `reference` or `compare`, and its path."""
    found = []
    for value in judges_in(node):
        judge = read_judge(value)[0]
        if judge is None:
            continue
        for kind, answer in (("reference", judge.reference), ("compare", judge.compare)):
            if isinstance(answer, FromFile):
                found.append((kind, answer.path))
    return found


def missing_file(judge: Judge, project: Path) -> str | None:
    """Why `judge` can't be asked: a `file:` answer that isn't in `project`; None if none."""
    for answer, what in ((judge.reference, "reference"), (judge.compare, "compare")):
        if isinstance(answer, FromFile) and not (project / answer.path).is_file():
            return f"the {what} file {answer.path!r} does not exist."
    return None


def load_files(judge: Judge, project: Path) -> Judge:
    """`judge` with each `file:` answer replaced by the file's text, read from `project`.

    The file's final newlines are dropped. The file is only read, never copied anywhere.
    """
    return replace(
        judge,
        reference=_read(judge.reference, project),
        compare=_read(judge.compare, project),
    )


def _read(answer: str | FromFile | None, project: Path) -> str | None:
    if not isinstance(answer, FromFile):
        return answer
    return (project / answer.path).read_text(encoding="utf-8").rstrip("\n")


def _off_scale(at: SettingPath, what: str, label: str, labels: list[str]) -> JudgeProblem:
    message = f"{what} {label!r} is not on the scale ({', '.join(labels)})."
    return JudgeProblem(at, message, did_you_mean(label, labels))


def _is_label(value: Any) -> bool:
    """Text or a number: `clear`, `4`; never true or false."""
    return isinstance(value, (str, int, float)) and not isinstance(value, bool)


def _optional(value: Any) -> str | None:
    return None if value is None else str(value)


def model_for(judge: Judge | None, settings: JudgeSettings | None) -> str | None:
    """The model that decides this judge: its own `model`, else the project's, if any.
    A judge that could not be read (None) has no model of its own."""
    own = judge.model if judge is not None else None
    return own or (settings.model if settings is not None else None)


def judge_name(model: str, settings: JudgeSettings | None) -> str:
    """The model as its verdicts name it. The same model thinking more or less is another judge."""
    effort = settings.reasoning_effort if settings is not None else None
    return model if effort is None else f"{model} (reasoning_effort: {effort})"
