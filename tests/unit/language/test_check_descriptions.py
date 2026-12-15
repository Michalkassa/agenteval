"""Each named check in plain words, for reviewers (design 8): kept on the expanded test."""

from __future__ import annotations

import textwrap
from pathlib import Path

from agenteval.core.types import Test
from agenteval.language.expander import flatten_group
from agenteval.language.loader import load_file

WORDS = """\
define:
  flags_leak:
    description: Names the leaky column and drops it from the model.
    params:
      column: text
    body:
      output:
        contains: $column
  names:
    description: Names $column in the answer.
    params:
      column: text
    body:
      output:
        contains: $column
  polite:
    description: Thanks the user.
    body:
      output:
        contains: thanks
  quiet:
    body:
      output:
        not:
          contains: "!"
  report:
    is: subject
    description: The report the agent writes.
    body:
      files: report.md
  explains_leak:
    is: matcher
    description: Explains why the column leaks.
    body:
      judge: Explains why the column leaks
"""


def run(tmp_path: Path, suite: str) -> tuple[list[Test], list[str]]:
    (tmp_path / "checks").mkdir(exist_ok=True)
    (tmp_path / "checks" / "words.yaml").write_text(WORDS)
    path = tmp_path / "suite.yaml"
    path.write_text(textwrap.dedent(suite))
    tests, problems = flatten_group(load_file(path), tmp_path)
    return tests, [p.message for p in problems]


def descriptions(tmp_path: Path, expect: str) -> dict[str, str]:
    """The plain words of each check in one test with this `expect:` block."""
    suite = "group: g\nuse:\n  - checks/words\ntests:\n  t:\n    expect:\n"
    suite += textwrap.indent(textwrap.dedent(expect), "      ")
    tests, problems = run(tmp_path, suite)
    assert problems == []
    return tests[0].descriptions


def test_a_word_gives_its_description_and_the_values_it_was_given(tmp_path: Path) -> None:
    found = descriptions(tmp_path, "leak-handled:\n  flags_leak:\n    column: churn_date\n")

    assert found == {
        "leak-handled": "Names the leaky column and drops it from the model. (column: churn_date)"
    }


def test_a_value_named_in_the_description_is_filled_in_there(tmp_path: Path) -> None:
    found = descriptions(tmp_path, "named:\n  names:\n    column: churn_date\n")

    assert found == {"named": "Names churn_date in the answer."}


def test_a_word_with_no_params_gives_its_description_alone(tmp_path: Path) -> None:
    found = descriptions(tmp_path, "nice:\n  polite: true\n")

    assert found == {"nice": "Thanks the user."}


def test_scoring_fields_are_left_out(tmp_path: Path) -> None:
    expect = """\
    nice:
      severity: critical
      dimension: tone
      review:
        sample: 1
      polite: true
    """

    assert descriptions(tmp_path, expect) == {"nice": "Thanks the user."}


def test_a_subject_word_gives_its_description_and_its_matchers(tmp_path: Path) -> None:
    found = descriptions(tmp_path, "wrote-report:\n  report:\n    contains: churn_date\n")

    assert found == {"wrote-report": "The report the agent writes. (contains: churn_date)"}


def test_a_matcher_word_under_a_subject_gives_the_matchers_description(tmp_path: Path) -> None:
    found = descriptions(tmp_path, "explains:\n  output:\n    explains_leak: true\n")

    assert found == {"explains": "Explains why the column leaks."}


def test_a_short_judge_gives_what_it_asks(tmp_path: Path) -> None:
    expect = """\
    careful:
      output:
        judge: Says correlation does not show causation
    """

    assert descriptions(tmp_path, expect) == {"careful": "Says correlation does not show causation"}


def test_a_long_judge_gives_its_task_then_its_criteria(tmp_path: Path) -> None:
    expect = """\
    explains:
      output:
        judge:
          task: Decide how well the answer explains why churn_date leaks.
          criteria: Names churn_date and says what to do about it.
          scale:
            - wrong
            - clear
          pass: clear
    """

    assert descriptions(tmp_path, expect) == {
        "explains": "Decide how well the answer explains why churn_date leaks.\n"
        "Names churn_date and says what to do about it."
    }


def test_any_other_check_is_given_as_written(tmp_path: Path) -> None:
    expect = """\
    names-a-correction:
      severity: major
      output:
        contains_any:
          - bonferroni
          - holm
    """

    assert descriptions(tmp_path, expect) == {
        "names-a-correction": "output:\n  contains_any:\n    - bonferroni\n    - holm"
    }


def test_a_word_without_a_description_is_given_as_written(tmp_path: Path) -> None:
    found = descriptions(tmp_path, "calm:\n  quiet: true\n")

    assert found == {"calm": "quiet: true"}


def test_checks_from_the_group_are_described_too(tmp_path: Path) -> None:
    suite = """\
    group: g
    use:
      - checks/words
    expect:
      nice:
        polite: true
    tests:
      t:
        expect:
          named:
            names:
              column: churn_date
    """
    tests, problems = run(tmp_path, suite)

    assert problems == []
    assert tests[0].descriptions == {
        "nice": "Thanks the user.",
        "named": "Names churn_date in the answer.",
    }
