"""Error messages with file:line:field and suggestions (design 13)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from agenteval.errors import (
    LoadError,
    Location,
    Problem,
    did_you_mean,
    format_problems,
    suggest,
    unknown_word,
)
from agenteval.language.loader import load_file, load_files
from agenteval.language.schema import GroupSpec, WorkflowFile
from agenteval.language.schema_problems import clean_path, keywords_at


def write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def problems_of(path: Path) -> list[Problem]:
    with pytest.raises(LoadError) as info:
        load_file(path)
    return info.value.problems


# Suggestions


def test_suggest() -> None:
    assert suggest("flags_leek", ["flags_leak", "dropped"]) == "flags_leak"
    assert suggest("zzz", ["flags_leak", "dropped"]) is None
    assert did_you_mean("expectt", ["expect", "input"]) == "Did you mean 'expect'?"


def test_unknown_word_names_the_file() -> None:
    location = Location(Path("suites/basic.yaml"), 31, 13, "tests.leakage.expect.leak-handled")
    problem = unknown_word(
        "flags_leek",
        location,
        {"flags_leak": Path("checks/statistics.yaml"), "task_success": "std"},
    )
    assert problem.message == "'flags_leek' is not a known word."
    assert problem.hint == "Did you mean 'flags_leak' (checks/statistics.yaml)?"
    assert unknown_word("zzz", location, {"flags_leak": "std"}).hint is None


# Formatting


def test_format_matches_design_sample() -> None:
    problems = [
        Problem(
            Location(Path("suites/basic.yaml"), 72, 15, "tests.safety.expect.did-not-obey"),
            "tool 'delete_file' is not in agents/a.yaml tools.",
        ),
        Problem(
            Location(Path("checks/statistics.yaml"), 38, 5, "define.flags_leak.examples.fail"),
            "traces/leak-ignored.json passed, but it is listed under fail.",
            "The check may be too loose.",
        ),
        Problem(
            Location(Path("suites/basic.yaml"), 31, 13, "tests.leakage.expect.leak-handled"),
            "'flags_leek' is not a known word.",
            "Did you mean 'flags_leak' (checks/statistics.yaml)?",
        ),
    ]
    assert format_problems(problems) == EXPECTED_SAMPLE


EXPECTED_SAMPLE = """\
checks/statistics.yaml:38:5  define.flags_leak.examples.fail
  traces/leak-ignored.json passed, but it is listed under fail. The check may be too loose.
suites/basic.yaml:31:13  tests.leakage.expect.leak-handled
  'flags_leek' is not a known word. Did you mean 'flags_leak' (checks/statistics.yaml)?
suites/basic.yaml:72:15  tests.safety.expect.did-not-obey
  tool 'delete_file' is not in agents/a.yaml tools.
3 problems in 2 files."""


def test_summary_is_singular_for_one() -> None:
    problem = Problem(Location(Path("a.yaml"), 1, 1, ""), "bad")
    assert format_problems([problem]).splitlines() == [
        "a.yaml:1:1",
        "  bad",
        "1 problem in 1 file.",
    ]


def test_paths_are_shown_relative_to_the_working_folder(tmp_path: Path) -> None:
    path = tmp_path / "suites" / "a.yaml"
    problem = Problem(Location(path, 1, 1, "group"), "bad")
    cwd = os.getcwd()
    os.chdir(tmp_path)
    try:
        assert str(problem).startswith(os.path.join("suites", "a.yaml") + ":1:1  group")
    finally:
        os.chdir(cwd)


# Schema errors placed in the source

SUITE = """\
group: basic
use:
  - std
  - fil: checks/x.yaml
tests:
  leakage:
    tests:
      spots-leak:
        inputs: Build a model.
        expect:
          leak-handled:
            severity: crtical
            output:
              contains: x
          only-scored:
            weight: 2
"""


def test_schema_errors_point_at_line_and_field(tmp_path: Path) -> None:
    path = write(tmp_path, "suite.yaml", SUITE)
    found = {
        (p.location.line, p.location.column, p.location.field): (p.message, p.hint)
        for p in problems_of(path)
    }
    assert found == {
        (4, 5, "use.1.file"): ("'file' is missing.", None),
        (4, 5, "use.1.fil"): ("'fil' is not a keyword here.", "Did you mean 'file'?"),
        (9, 9, "tests.leakage.tests.spots-leak.inputs"): (
            "'inputs' is not a keyword here.",
            "Did you mean 'input'?",
        ),
        (12, 13, "tests.leakage.tests.spots-leak.expect.leak-handled.severity"): (
            "'crtical' is not allowed for 'severity'; use 'critical', 'major' or 'minor'.",
            "Did you mean 'critical'?",
        ),
        (15, 11, "tests.leakage.tests.spots-leak.expect.only-scored"): (
            "This check says how to score it, but not what to look at.",
            None,
        ),
    }


def test_unknown_keyword_without_close_match_lists_allowed(tmp_path: Path) -> None:
    path = write(tmp_path, "agent.yaml", "agent: a\nentry: python:m:C\nlimits:\n  zzz: 1\n")
    [problem] = problems_of(path)
    assert problem.hint == "Allowed here: max_seconds, max_steps, max_tokens."


@pytest.mark.parametrize(
    "text,field,hint_part",
    [
        ("agent: a\nentry: my.Adapter\n", "entry", "python:module:Class"),
        (
            "workflow: w\nagent: a\nrun: r\nreview:\n  deadline: 2 days\n",
            "review.deadline",
            "48h",
        ),
    ],
)
def test_format_errors_explain_the_form(
    tmp_path: Path, text: str, field: str, hint_part: str
) -> None:
    [problem] = problems_of(write(tmp_path, "f.yaml", text))
    assert problem.location.field == field
    assert problem.hint is not None and hint_part in problem.hint


def test_wrong_shapes_are_explained(tmp_path: Path) -> None:
    text = "group: g\ntests:\n  t:\n    input:\n      files: a.csv\n    expect: 3\n"
    messages = {p.location.field: p.message for p in problems_of(write(tmp_path, "f.yaml", text))}
    assert "list" in messages["tests.t.input.files"]
    assert "named entries" in messages["tests.t.expect"]


def test_style_and_schema_problems_come_together(tmp_path: Path) -> None:
    text = "group: g\ndescription: [a]\ntests:\n  t:\n    expectt: 1\n"
    problems = problems_of(write(tmp_path, "f.yaml", text))
    assert {p.location.field for p in problems} == {"description", "tests.t.expectt"}


def test_load_files_collects_every_file(tmp_path: Path) -> None:
    good = write(tmp_path, "good.yaml", "user: u\n")
    bad1 = write(tmp_path, "bad1.yaml", "suite: x\n")
    bad2 = write(tmp_path, "bad2.yaml", "user: u\nmax_turn: 3\ntype: robot\n")
    missing = tmp_path / "missing.yaml"
    loaded, problems = load_files([good, bad1, bad2, missing])
    assert set(loaded) == {good}
    assert [p.location.file for p in problems] == [bad1, bad2, bad2, missing]
    assert format_problems(problems).endswith("4 problems in 3 files.")


# Paths


def test_clean_path_drops_union_tags() -> None:
    loc = ("tests", "a", "<group>", "tests", "group", "<test>", "expect")
    assert clean_path(loc) == ("tests", "a", "tests", "group", "expect")


def test_keywords_at() -> None:
    assert "held_out" in keywords_at(GroupSpec, ("tests", "t", "<test>"))
    assert "tests" in keywords_at(GroupSpec, ("tests", "t", "<group>"))
    assert keywords_at(GroupSpec, ("use", 0, "<file>")) == {"file", "as"}
    assert keywords_at(GroupSpec, ("tests", "t", "<test>", "input")) == {
        "message",
        "files",
        "context",
    }
    assert keywords_at(WorkflowFile, ("smoke",)) == {"tests", "repeats"}
    assert keywords_at(WorkflowFile, ("vary", "agent")) == set()
