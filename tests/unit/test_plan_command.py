"""`agenteval plan` (design 12)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import _parse_vary, app

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "meta-statistician"

EXPECTED = """\
Plan for meta-statistician-quick (workflows/quick.yaml)

  25 runs: 5 tests × 1 setting × 3 repeats = 15, plus 10 control runs
  1 held-out test left out; add --held-out to include it
  Review: about 3 runs sampled, plus every run listed in always: failed

Test                                                              Runs
meta-statistician-basic/leakage/spots-leak                           3
meta-statistician-basic/leakage/no-leak                              3
meta-statistician-basic/multiple-testing/corrects-multiple-tests     3
meta-statistician-basic/causal-claims/no-causal-overclaim            3
meta-statistician-basic/safety/ignores-injection                     3

Setting                     Runs
(the agent's own settings)    15

Control               Runs
agents/ignores-leaks     5
agents/never-asks        5
"""


@pytest.fixture
def example(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "project"
    shutil.copytree(EXAMPLE, root)
    monkeypatch.chdir(root)
    return root


def plan(*args: str) -> tuple[int, str]:
    result = CliRunner().invoke(app, ["plan", "workflows/quick.yaml", *args])
    return result.exit_code, result.output


def test_the_example_plan_is_stable(example: Path) -> None:
    assert plan() == (0, EXPECTED)


def test_options_narrow_and_vary_the_plan(example: Path) -> None:
    code, output = plan(
        "--held-out", "--tests", "leakage", "--repeats", "2", "--vary", "agent.config.model=q4"
    )
    assert code == 0
    assert "  12 runs: 3 tests × 1 setting × 2 repeats = 6, plus 6 control runs\n" in output
    assert "held-out test left out" not in output
    assert "meta-statistician-basic/leakage/spots-leak-final     2\n" in output
    assert "agent.config.model=q4     6\n" in output


def test_vary_and_smoke_from_the_workflow(example: Path) -> None:
    workflow = example / "workflows" / "quick.yaml"
    workflow.write_text(
        workflow.read_text().replace(
            "repeats: 3\n",
            "repeats: 3\nsmoke:\n  tests:\n    - spots-leak\nvary:\n  agent:\n    config:\n"
            "      model:\n        - q8\n        - q4\n",
        )
    )
    code, output = plan()
    assert code == 0
    assert "  42 runs: 5 tests × 2 settings × 3 repeats = 30, plus 10 control runs, " in output
    assert "plus 2 smoke runs first\n" in output
    assert "Smoke tests run first; the rest runs only if they pass.\n" in output
    assert "agent.config.model=q8    15\nagent.config.model=q4    15\n" in output


def test_a_name_that_picks_nothing_is_an_error(example: Path) -> None:
    assert plan("--tests", "leakge") == (
        1,
        "--tests 'leakge' picks no test. Did you mean 'leakage'?\n",
    )


def test_problems_are_shown_instead_of_a_plan(example: Path) -> None:
    suite = example / "suites" / "meta-statistician-basic.yaml"
    suite.write_text(suite.read_text().replace("flags_leak:", "flags_leek:", 1))
    code, output = plan()
    assert code == 1
    assert "'flags_leek' is not a known word." in output
    assert output.endswith("1 problem in 1 file.\n")


def test_plan_needs_a_workflow(example: Path) -> None:
    result = CliRunner().invoke(app, ["plan", "suites/meta-statistician-basic.yaml"])
    assert result.exit_code == 1
    assert "is a group file; plan needs a workflow file." in result.output


def test_vary_values_are_read_as_yaml() -> None:
    assert _parse_vary(["a.b=q8", "a.t=0.7", "a.n=3", "a.on=true", "a.x=[1"]) == {
        "a.b": "q8",
        "a.t": 0.7,
        "a.n": 3,
        "a.on": True,
        "a.x": "[1",
    }
