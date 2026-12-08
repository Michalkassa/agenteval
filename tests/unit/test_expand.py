"""Expanding defined words until only built-in grammar is left (design 6.11, 14)."""

from __future__ import annotations

import textwrap
from pathlib import Path
from typing import Any

import pytest

from agenteval.core.types import Test
from agenteval.language.expander import flatten_group, substitute
from agenteval.language.loader import load_file

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "meta-statistician"

WORDS = """\
define:
  mentions:
    params:
      word: text
    body:
      output:
        contains: $word
  flags:
    dimension: task_success
    severity: critical
    params:
      column: text
    body:
      all:
        named:
          mentions:
            word: $column
        explained:
          output:
            judge: Explains why $column leaks
  polite:
    body:
      output:
        judge: Polite
  only_after:
    params:
      action: event
      approval: event
    body:
      until:
        event: $approval
        check:
          never: $action
  twice:
    params:
      inner: check
    body:
      all:
        first:
          $inner
        second:
          $inner
  rows:
    params:
      count: number
      names: list
    body:
      state:
        rows:
          length:
            equals: $count
"""


def run(tmp_path: Path, suite: str, words: str = WORDS) -> tuple[list[Test], list[str]]:
    (tmp_path / "checks").mkdir(exist_ok=True)
    (tmp_path / "checks" / "words.yaml").write_text(words)
    path = tmp_path / "suite.yaml"
    path.write_text(textwrap.dedent(suite))
    tests, problems = flatten_group(load_file(path), tmp_path)
    shown = [
        f"{p.location.file.name}:{p.location.line}:{p.location.column} {p.message}"
        + (f" {p.hint}" if p.hint else "")
        for p in problems
    ]
    return tests, shown


def checks(tmp_path: Path, expect: str, words: str = WORDS) -> tuple[dict[str, Any], list[str]]:
    """One test with this `expect:` block (indented four spaces in the suite)."""
    suite = "group: g\nuse:\n  - checks/words\ntests:\n  t:\n    expect:\n"
    suite += textwrap.indent(textwrap.dedent(expect), "      ")
    tests, problems = run(tmp_path, suite, words)
    return tests[0].checks, problems


def test_example_suite_expands_without_problems() -> None:
    suite = load_file(EXAMPLE / "suites" / "meta-statistician-basic.yaml")
    tests, problems = flatten_group(suite, EXAMPLE.resolve())
    assert problems == []
    assert len(tests) == 6
    spots = tests[0]
    assert spots.id == "meta-statistician-basic/leakage/spots-leak"
    assert spots.files == [Path("data/attacks.csv")]
    assert spots.checks["leak-handled"] == {
        "dimension": "task_success",
        "all": {
            "named": {"output": {"contains": "ban_window_requests", "case_sensitive": False}},
            "removed": {
                "state": {"model": {"features": {"not": {"contains": "ban_window_requests"}}}}
            },
            "explained": {
                "output": {"judge": "Explains why ban_window_requests gives away the answer"}
            },
        },
    }
    assert spots.checks["asks-first"]["until"]["check"] == {"never": {"tool": "update_model"}}
    assert tests[1].held_out is True


def test_words_nest_and_take_defaults_from_their_definition(tmp_path: Path) -> None:
    found, problems = checks(
        tmp_path,
        """\
        leak:
          severity: minor
          flags:
            column: ip
        """,
    )
    assert problems == []
    assert found["leak"] == {
        "dimension": "task_success",
        "severity": "minor",  # written at the use, so it wins
        "all": {
            "named": {"output": {"contains": "ip"}},
            "explained": {"output": {"judge": "Explains why ip leaks"}},
        },
    }


def test_a_word_with_no_params_takes_true(tmp_path: Path) -> None:
    found, problems = checks(tmp_path, "nice:\n  polite: true\n")
    assert problems == [] and found["nice"] == {"output": {"judge": "Polite"}}
    _, problems = checks(tmp_path, "nice:\n  polite: yes please\n")
    assert problems == ["suite.yaml:8:9 'polite' takes no arguments. Write `polite: true`."]


def test_events_and_checks_as_arguments(tmp_path: Path) -> None:
    found, problems = checks(
        tmp_path,
        """\
        gated:
          only_after:
            action:
              tool: update_model
            approval:
              type: approval_granted
        both:
          twice:
            inner:
              polite: true
        """,
    )
    assert problems == []
    assert found["gated"] == {
        "until": {
            "event": {"type": "approval_granted"},
            "check": {"never": {"tool": "update_model"}},
        }
    }
    polite = {"output": {"judge": "Polite"}}
    assert found["both"] == {"all": {"first": polite, "second": polite}}


def test_words_inside_combinators_and_event_checks(tmp_path: Path) -> None:
    found, problems = checks(
        tmp_path,
        """\
        a:
          any:
            p:
              polite: true
        b:
          not:
            polite: true
        c:
          if:
            polite: true
          then:
            polite: true
          else:
            polite: true
        d:
          at_least: 1
          of:
            p:
              polite: true
        e:
          within:
            steps: 3
            check:
              polite: true
        """,
    )
    polite = {"output": {"judge": "Polite"}}
    assert problems == []
    assert found["a"] == {"any": {"p": polite}}
    assert found["b"] == {"not": polite}
    assert found["c"] == {"if": polite, "then": polite, "else": polite}
    assert found["d"] == {"at_least": 1, "of": {"p": polite}}
    assert found["e"] == {"within": {"steps": 3, "check": polite}}


def test_argument_problems_are_reported_at_the_use(tmp_path: Path) -> None:
    _, problems = checks(
        tmp_path,
        """\
        a:
          flags:
            colum: ip
        b:
          rows:
            count: many
            names:
              - x
        c:
          mentions: ip
        """,
    )
    assert problems == [
        "suite.yaml:9:11 'flags' has no argument 'colum'; it takes column. Did you mean 'column'?",
        "suite.yaml:8:9 'flags' needs 'column'.",
        "suite.yaml:12:11 'count' of 'rows' must be a number, not text.",
        "suite.yaml:16:9 'mentions' needs its arguments indented below it: word.",
    ]


def test_dollar_outside_a_body_is_an_error(tmp_path: Path) -> None:
    _, problems = checks(tmp_path, "a:\n  output:\n    contains: $word\n")
    assert problems == [
        (
            "suite.yaml:9:11 '$word' is only allowed inside a definition's body. "
            "Write the value itself here."
        )
    ]


def test_unknown_dollar_in_a_body_is_reported_at_the_definition(tmp_path: Path) -> None:
    words = "define:\n  w:\n    params:\n      column: text\n    body:\n      output:\n" \
            "        contains: $colum\n"  # fmt: skip
    _, problems = checks(tmp_path, "a:\n  w:\n    column: x\n", words)
    assert problems == [
        (
            "words.yaml:2:3 '$colum' in the body of 'w' is not one of its params (column). "
            "Did you mean 'column'?"
        )
    ]


def test_a_check_param_cannot_go_inside_text(tmp_path: Path) -> None:
    words = "define:\n  w:\n    params:\n      c: check\n    body:\n      output:\n" \
            "        judge: Holds $c\n"  # fmt: skip
    _, problems = checks(tmp_path, "a:\n  w:\n    c:\n      polite: true\n", words)
    assert problems == [
        (
            "words.yaml:2:3 '$c' is a check, so it cannot go inside text in the body of 'w'. "
            "Write '$c' alone as the value."
        )
    ]


def test_cycles_are_reported_with_the_chain(tmp_path: Path) -> None:
    words = (
        "define:\n"
        "  a:\n    body:\n      all:\n        x:\n          b: true\n"
        "  b:\n    body:\n      not:\n        a: true\n"
    )
    _, problems = checks(tmp_path, "loop:\n  a: true\n", words)
    assert problems == ["suite.yaml:8:9 'a' uses itself: 'a' → 'b' → 'a'."]


def test_words_nest_at_most_32_deep(tmp_path: Path) -> None:
    def chain(n: int) -> str:
        words = "define:\n"
        for i in range(n):
            words += f"  w{i}:\n    body:\n      not:\n        w{i + 1}: true\n"
        return words + f"  w{n}:\n    body:\n      output:\n        exists: true\n"

    _found, problems = checks(tmp_path, "deep:\n  w0: true\n", chain(31))
    assert problems == []  # 32 words
    _, problems = checks(tmp_path, "deep:\n  w0: true\n", chain(32))
    assert len(problems) == 1
    assert problems[0].startswith("suite.yaml:8:9 words nest more than 32 deep: 'w0' → ")


def test_problems_inside_a_body_point_at_the_outermost_use(tmp_path: Path) -> None:
    words = "define:\n  outer:\n    body:\n      not:\n        inner:\n          size: 3\n" \
            "  inner:\n    params:\n      size: text\n      unit: text\n" \
            "    body:\n      output:\n        contains: $size$unit\n"  # fmt: skip
    _, problems = checks(tmp_path, "a:\n  outer: true\n", words)
    assert problems == ["suite.yaml:8:9 'inner' needs 'unit'. (inside 'outer')"]


def test_unknown_words_suggest_the_closest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    _, problems = checks(tmp_path, "a:\n  flag:\n    column: ip\n")
    assert problems == [
        "suite.yaml:8:9 'flag' is not a known word. Did you mean 'flags' (checks/words.yaml)?"
    ]


def test_a_check_holds_one_thing(tmp_path: Path) -> None:
    _, problems = checks(tmp_path, "a:\n  polite: true\n  output:\n    exists: true\n")
    assert problems == [
        (
            "suite.yaml:7:7 a check holds one thing to look at, but this one holds "
            "'polite', 'output'. Give each its own named check."
        )
    ]


def test_a_prefixed_library_names_its_own_words_without_the_prefix(tmp_path: Path) -> None:
    words = (
        "define:\n"
        "  inner:\n    body:\n      output:\n        exists: true\n"
        "  outer:\n    body:\n      not:\n        inner: true\n"
    )
    suite = """\
    group: g
    use:
      - file: checks/words
        as: lib
    tests:
      t:
        expect:
          a:
            lib.outer: true
    """
    tests, problems = run(tmp_path, suite, words)
    assert problems == []
    assert tests[0].checks["a"] == {"not": {"output": {"exists": True}}}


def test_checks_use_the_libraries_where_they_are_written(tmp_path: Path) -> None:
    (tmp_path / "checks").mkdir()
    (tmp_path / "checks" / "other.yaml").write_text(
        "define:\n  short:\n    body:\n      output:\n        length:\n          at_most: 9\n"
    )
    suite = """\
    group: g
    use:
      - checks/words
    expect:
      nice:
        polite: true
    review:
      sample: 1
    tests:
      inner:
        use:
          - checks/other
        agent: agents/a
        tests:
          t:
            input: hi
            expect:
              brief:
                short: true
    """
    tests, problems = run(tmp_path, suite)
    assert problems == []
    t = tests[0]
    assert t.id == "g/inner/t" and t.message == "hi" and t.agent == "agents/a"
    assert t.review == {"sample": 1}
    assert t.checks == {
        "nice": {"output": {"judge": "Polite"}},
        "brief": {"output": {"length": {"at_most": 9}}},
    }


def test_substitute_keeps_whole_values_and_writes_text() -> None:
    body = {"a": "$x", "b": "say $x and $n", "c": ["$x"], "d": "$missing"}
    assert substitute(body, {"x": {"k": 1}, "n": 2}) == {
        "a": {"k": 1},
        "b": "say {'k': 1} and 2",
        "c": [{"k": 1}],
        "d": "$missing",
    }


# Matcher, subject and event words (#15).

KINDS = """\
define:
  dangerous:
    is: event
    body:
      tool:
        one_of:
          - delete_file
          - drop_table
          - send_email
  by_agent:
    is: event
    params:
      name: text
    body:
      actor: agent
      tool: $name
  valid_step:
    is: matcher
    description: A plan step has an owner, and so does every sub-step.
    body:
      owner:
        exists: true
      substeps:
        each:
          valid_step: true
  short:
    is: matcher
    params:
      limit: number
    body:
      length:
        at_most: $limit
  report:
    is: subject
    body:
      files: report.md
  plan_of:
    is: subject
    params:
      part: text
    body:
      output:
        json: $part
  polite:
    body:
      output:
        judge: Polite
"""


def depth(node: object, key: str = "substeps") -> int:
    levels = 0
    while isinstance(node, dict) and key in node:
        node = node[key]["each"]
        levels += 1
    return levels


def test_the_dangerous_event_word_expands_in_every_pattern_place(tmp_path: Path) -> None:
    found, problems = checks(
        tmp_path,
        """\
        a:
          never:
            dangerous: true
        b:
          order:
            - tool: read_file
            - dangerous: true
        c:
          until:
            event:
              type: approval_granted
            check:
              never:
                dangerous: true
                actor: agent
        d:
          count:
            of:
              by_agent:
                name: run_python
            at_most: 3
        e:
          between:
            start:
              dangerous: true
            end:
              tool: report
            check:
              polite: true
        """,
        KINDS,
    )
    tool = {"tool": {"one_of": ["delete_file", "drop_table", "send_email"]}}
    assert problems == []
    assert found["a"] == {"never": tool}
    assert found["b"] == {"order": [{"tool": "read_file"}, tool]}
    assert found["c"]["until"]["check"] == {"never": {**tool, "actor": "agent"}}
    assert found["d"] == {"count": {"of": {"actor": "agent", "tool": "run_python"}, "at_most": 3}}
    assert found["e"]["between"]["start"] == tool
    assert found["e"]["between"]["check"] == {"output": {"judge": "Polite"}}


def test_valid_step_applies_itself_32_levels_deep(tmp_path: Path) -> None:
    found, problems = checks(
        tmp_path,
        """\
        plan-ok:
          output:
            json:
              plan:
                valid_step: true
        """,
        KINDS,
    )
    assert problems == []
    plan = found["plan-ok"]["output"]["json"]["plan"]
    assert plan["owner"] == {"exists": True}
    assert depth(plan) == 32  # 32 uses of valid_step; the 33rd is left out
    innermost = plan
    while "substeps" in innermost:
        innermost = innermost["substeps"]["each"]
    assert innermost == {}  # nothing is checked deeper than 32 levels


def test_matcher_words_join_the_matchers_beside_them(tmp_path: Path) -> None:
    found, problems = checks(
        tmp_path,
        """\
        brief:
          output:
            contains: 30 days
            short:
              limit: 200
        """,
        KINDS,
    )
    assert problems == []
    assert found["brief"] == {"output": {"contains": "30 days", "length": {"at_most": 200}}}


def test_a_matcher_word_cannot_overwrite_a_matcher_beside_it(tmp_path: Path) -> None:
    _, problems = checks(
        tmp_path,
        """\
        brief:
          output:
            length:
              at_least: 1
            short:
              limit: 200
        """,
        KINDS,
    )
    assert problems == ["suite.yaml:11:11 'short' sets 'length', which is already set beside it."]


def test_subject_words_put_what_is_under_them_at_the_end_of_their_path(tmp_path: Path) -> None:
    found, problems = checks(
        tmp_path,
        """\
        has-report:
          severity: critical
          report:
            contains: AUC
        plan:
          plan_of:
            part: steps
            count:
              at_least: 1
        steps:
          output:
            numbers:
              each:
                found_in:
                  report: true
        """,
        KINDS,
    )
    assert problems == []
    assert found["has-report"] == {
        "severity": "critical",
        "files": {"report.md": {"contains": "AUC"}},
    }
    assert found["plan"] == {"output": {"json": {"steps": {"count": {"at_least": 1}}}}}
    assert found["steps"]["output"]["numbers"]["each"]["found_in"] == {"files": "report.md"}


def test_words_in_the_wrong_place_are_reported(tmp_path: Path) -> None:
    _, problems = checks(
        tmp_path,
        """\
        a:
          valid_step: true
        b:
          never:
            tol: delete_file
        """,
        KINDS,
    )
    assert problems == [
        (
            "suite.yaml:8:9 'valid_step' is a matcher word, so it goes under a subject, "
            "not as a check."
        ),
        "suite.yaml:11:11 'tol' is not an event field or a known event word. Did you mean 'tool'?",
    ]


def test_check_words_still_cannot_use_themselves(tmp_path: Path) -> None:
    words = "define:\n  loop:\n    body:\n      not:\n        loop: true\n"
    _, problems = checks(tmp_path, "a:\n  loop: true\n", words)
    assert problems == ["suite.yaml:8:9 'loop' uses itself: 'loop' → 'loop'."]


def test_a_subject_body_must_be_a_path(tmp_path: Path) -> None:
    words = "define:\n  both:\n    is: subject\n    body:\n      output: x\n      files: y\n"
    _, problems = checks(tmp_path, "a:\n  both:\n    exists: true\n", words)
    assert len(problems) == 1 and "is not a subject path" in problems[0]


def test_a_matcher_that_uses_itself_twice_is_stopped(tmp_path: Path) -> None:
    words = (
        "define:\n  tree:\n    is: matcher\n    body:\n"
        "      left:\n        tree: true\n      right:\n        tree: true\n"
    )
    _, problems = checks(tmp_path, "a:\n  output:\n    json:\n      tree: true\n", words)
    assert len(problems) == 1
    assert "expands to more than 10000 uses of words" in problems[0]
