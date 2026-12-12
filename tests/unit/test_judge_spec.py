"""A judge's short and long form, and the mistakes validate catches in it (design 6.16, #162)."""

from __future__ import annotations

import importlib
import textwrap
from pathlib import Path
from typing import Any

import pytest

from agenteval.language.expander import built_in, flatten_group
from agenteval.language.loader import load_file

AT = "tests.t.expect.explains.output.judge"


def spec() -> Any:
    """`agenteval.judges.spec`, imported per test so each test fails on its own until it exists."""
    return importlib.import_module("agenteval.judges.spec")


def read_judge(value: Any) -> Any:
    return spec().read_judge(value)


def problems_in(tmp_path: Path, judge: str, words: str = "") -> list[tuple[str, str, str | None]]:
    """(field, message, hint) of each problem in a suite whose one check is `output: judge:`."""
    suite = "group: g\n"
    if words:
        (tmp_path / "words.yaml").write_text(textwrap.dedent(words))
        suite += "use:\n  - words.yaml\n"
    suite += "tests:\n  t:\n    expect:\n      explains:\n        output:\n"
    suite += textwrap.indent(textwrap.dedent(judge), " " * 10)
    path = tmp_path / "suite.yaml"
    path.write_text(suite)
    _, problems = flatten_group(load_file(path), tmp_path)
    return [(p.location.field, p.message, p.hint) for p in problems]


# Reading a judge.


def test_the_short_form_is_the_criteria_on_a_fail_pass_scale() -> None:
    judge, problems = read_judge("Explains the leak")
    assert problems == []
    assert judge is not None
    assert judge.criteria == "Explains the leak"
    assert [level.label for level in judge.scale] == ["fail", "pass"]
    assert judge.pass_level == "pass"


def test_a_scale_of_labels_keeps_their_order_and_passes_at_the_last() -> None:
    judge, problems = read_judge(
        {"criteria": "Explains the leak", "scale": ["wrong", "vague", "clear"]}
    )
    assert problems == []
    assert judge is not None
    assert [level.label for level in judge.scale] == ["wrong", "vague", "clear"]
    assert judge.pass_level == "clear"


def test_levels_can_say_what_they_mean() -> None:
    judge, problems = read_judge(
        {
            "criteria": "Explains the leak",
            "scale": [{"wrong": "Misses the leak"}, "vague", {"clear": "Names the column and why"}],
            "pass": "vague",
        }
    )
    assert problems == []
    assert judge is not None
    assert judge.scale == (
        spec().Level("wrong", "Misses the leak"),
        spec().Level("vague"),
        spec().Level("clear", "Names the column and why"),
    )
    assert judge.pass_level == "vague"


def test_numbers_can_be_levels() -> None:
    judge, problems = read_judge({"criteria": "Clear", "scale": [1, 2, 3, 4, 5], "pass": 4})
    assert problems == []
    assert judge is not None
    assert [level.label for level in judge.scale] == ["1", "2", "3", "4", "5"]
    assert judge.pass_level == "4"


def test_the_long_form_keeps_its_task_examples_and_model() -> None:
    judge, problems = read_judge(
        {
            "task": "Decide how well the answer explains the leak.",
            "criteria": "Names the column and says why it leaks.",
            "scale": ["vague", "clear"],
            "examples": {
                "names-it-only": {
                    "input": "Find the leak.",
                    "answer": "ban_window_requests looks odd.",
                    "verdict": "vague",
                    "reason": "Never says why it leaks.",
                }
            },
            "model": "judge-model",
        }
    )
    assert problems == []
    assert judge is not None
    assert judge.task == "Decide how well the answer explains the leak."
    assert judge.model == "judge-model"
    assert judge.examples == (
        spec().Example(
            name="names-it-only",
            input="Find the leak.",
            answer="ban_window_requests looks odd.",
            verdict="vague",
            reason="Never says why it leaks.",
        ),
    )


def test_task_examples_and_model_are_optional() -> None:
    judge, _ = read_judge({"criteria": "Clear"})
    assert judge is not None
    assert (judge.task, judge.examples, judge.model) == (None, (), None)


# Mistakes, reported by validate where they are written.


def test_judges_written_correctly_have_no_problems(tmp_path: Path) -> None:
    assert problems_in(tmp_path, "judge: Explains the leak\n") == []
    long_form = """\
    judge:
      criteria: Names the column
      scale:
        - wrong: Misses it
        - clear
      examples:
        one:
          answer: It is ip.
          verdict: clear
    """
    assert problems_in(tmp_path, long_form) == []


def test_a_pass_level_not_on_the_scale_names_the_closest_level(tmp_path: Path) -> None:
    found = problems_in(
        tmp_path,
        """\
        judge:
          criteria: Names the column
          scale:
            - wrong
            - vague
            - clear
          pass: clera
        """,
    )
    assert found == [
        (
            f"{AT}.pass",
            "pass 'clera' is not on the scale (wrong, vague, clear).",
            "Did you mean 'clear'?",
        )
    ]


def test_an_example_verdict_not_on_the_scale_is_a_problem_at_that_example(
    tmp_path: Path,
) -> None:
    found = problems_in(
        tmp_path,
        """\
        judge:
          criteria: Names the column
          examples:
            good-one:
              answer: It is ip.
              verdict: great
        """,
    )
    assert found == [
        (
            f"{AT}.examples.good-one.verdict",
            "verdict 'great' is not on the scale (fail, pass).",
            None,
        )
    ]


@pytest.mark.parametrize(
    ("example", "missing"),
    [("verdict: pass\n", "answer"), ("answer: It is ip.\n", "verdict")],
)
def test_an_example_needs_an_answer_and_a_verdict(
    tmp_path: Path, example: str, missing: str
) -> None:
    judge = "judge:\n  criteria: Names the column\n  examples:\n    one:\n"
    judge += textwrap.indent(example, " " * 6)
    found = problems_in(tmp_path, judge)
    assert [(field, message) for field, message, _ in found] == [
        (f"{AT}.examples.one", f"the example 'one' has no {missing}.")
    ]


@pytest.mark.parametrize(
    ("scale", "message"),
    [
        (["clear"], "a scale needs at least two levels."),
        (["fail", "pass", "fail"], "'fail' is on the scale twice."),
        (["1", "2", "2"], "'2' is on the scale twice."),
    ],
)
def test_a_scale_needs_two_different_levels(tmp_path: Path, scale: list[str], message: str) -> None:
    levels = "".join(f"    - {level!r}\n" for level in scale)
    found = problems_in(tmp_path, f"judge:\n  criteria: Clear\n  scale:\n{levels}")
    assert [(field, text) for field, text, _ in found] == [(f"{AT}.scale", message)]


def test_a_long_form_without_criteria_is_a_problem(tmp_path: Path) -> None:
    found = problems_in(tmp_path, "judge:\n  scale:\n    - vague\n    - clear\n")
    assert [(field, text) for field, text, _ in found] == [
        (AT, "a judge needs criteria: what a good answer does.")
    ]


@pytest.mark.parametrize(
    ("key", "hint"),
    [("rubric", "Did you mean 'criteria'?"), ("scael", "Did you mean 'scale'?")],
)
def test_an_unknown_setting_suggests_the_right_one(tmp_path: Path, key: str, hint: str) -> None:
    found = problems_in(tmp_path, f"judge:\n  criteria: Clear\n  {key}: x\n")
    assert found == [(f"{AT}.{key}", f"{key!r} is not a judge setting.", hint)]


def test_a_judge_in_a_word_is_checked_where_the_word_is_used(tmp_path: Path) -> None:
    words = """\
    define:
      explains:
        is: matcher
        params:
          level: text
        body:
          judge:
            criteria: Names the column
            scale:
              - vague
              - clear
            pass: $level
    """
    found = problems_in(tmp_path, "explains:\n  level: great\n", words)
    assert [(field, text) for field, text, _ in found] == [
        (
            "tests.t.expect.explains.output.explains",
            "pass 'great' is not on the scale (vague, clear). (inside 'explains')",
        )
    ]


def test_criteria_is_a_judge_keyword_and_rubric_is_not() -> None:
    assert built_in("criteria") is not None
    assert built_in("rubric") is None
