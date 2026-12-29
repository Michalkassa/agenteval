"""`agenteval run` with `require` rules: their lines, and the exit code they decide (design 6.15)."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import app

ADAPTER = """
from agenteval.adapters.base import BaseAdapter
from agenteval.core.types import Step

class Adapter(BaseAdapter):
    def connect(self, env, config):
        self.reply = config["reply"]
    def respond(self, message):
        yield Step("message", "agent", text=self.reply)
    def disconnect(self):
        pass
"""
TEST = """  answers:
    input:
      message: Train a model
    expect:
      names-the-leak:
        output:
          contains: leak
      polite:
        output:
          contains: please
"""
FINAL = TEST.replace("answers:", "final:\n    held_out: true")
CONTROLS = "controls:\n  - agents/{}\n"


def rule(name: str, metric: str, matcher: str = "equals: 1.0") -> str:
    return f"  {name}:\n    metrics:\n      {metric}:\n        pass_rate:\n          {matcher}\n"


LEAK = rule("leak-found", "names-the-leak")
POLITE = rule("always-polite", "polite")
TYPO = rule("misspelt", "polit")
FINALS = rule("finals", "held_out")
NESTED = """  finals:
    not:
      metrics:
        dev:
          pass_rate:
            greater_than: 0.1
            gap_to:
              metrics:
                held_out: pass_rate
"""


@pytest.fixture
def eval_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    repo = tmp_path / "my-agent"
    repo.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "path", list(sys.path))
    assert CliRunner().invoke(app, ["init"]).exit_code == 0
    folder = repo / "eval"
    (folder / "adapter.py").write_text(ADAPTER)
    write_agent(folder, "my-agent", "There is a leak, please look")
    write_agent(folder, "silent", "Done")
    write_agent(folder, "gone", "Done", entry="NoSuchAdapter")
    yield folder
    sys.modules.pop("adapter", None)


def write_agent(folder: Path, name: str, reply: str, entry: str = "Adapter") -> None:
    (folder / "agents" / f"{name}.yaml").write_text(
        f"agent: {name}\nentry: python:adapter:{entry}\nconfig:\n  reply: {reply}\n"
    )


def run(
    folder: Path, rules: str, *args: str, tests: str = TEST, extra: str = ""
) -> tuple[int, list[str]]:
    """The exit code, and every line of output."""
    (folder / "suites" / "smoke.yaml").write_text(f"group: smoke\ntests:\n{tests}")
    with (folder / "workflows" / "quick.yaml").open("a") as workflow:
        workflow.write(f"{extra}require:\n{rules}")
    result = CliRunner().invoke(app, ["run", "workflows/quick.yaml", *args])
    return result.exit_code, result.output.splitlines()


def said(lines: list[str], start: str) -> bool:
    return any(line.startswith(start) for line in lines)


def test_each_rule_has_a_line_between_the_controls_and_the_results(eval_folder: Path) -> None:
    write_agent(eval_folder, "my-agent", "There is a leak")
    _, lines = run(eval_folder, LEAK + POLITE + TYPO, extra=CONTROLS.format("silent"))
    control = next(n for n, line in enumerate(lines) if line.startswith("caught  "))
    assert lines[control + 1].startswith("pass   require leak-found  ")
    assert lines[control + 2].startswith("fail   require always-polite  ")
    assert lines[control + 3].startswith("error  require misspelt  ")
    assert "polit" in lines[control + 3]
    assert lines[control + 4].startswith("Results in ")


def test_rules_that_pass_make_the_exit_code_0_whatever_the_runs_and_controls_did(
    eval_folder: Path,
) -> None:
    write_agent(eval_folder, "my-agent", "There is a leak")
    write_agent(eval_folder, "fine", "Another leak, please look")
    code, lines = run(eval_folder, LEAK, extra=CONTROLS.format("fine"))
    assert "1 run: 0 passed, 1 failed, 0 errors." in lines
    assert said(lines, "missed  agents/fine")
    assert code == 0


@pytest.mark.parametrize(
    "broken", [rule("impolite", "polite", "at_most: 0.5"), TYPO], ids=["fails", "is an error"]
)
def test_one_rule_that_does_not_pass_makes_the_exit_code_1(eval_folder: Path, broken: str) -> None:
    code, lines = run(eval_folder, broken + LEAK)
    assert "1 run: 1 passed, 0 failed, 0 errors." in lines
    assert said(lines, "pass   require leak-found  ")
    assert code == 1


def test_with_several_settings_each_line_names_its_setting(eval_folder: Path) -> None:
    vary = "vary:\n  agent:\n    config:\n      reply:\n        - a leak\n        - nothing\n"
    code, lines = run(eval_folder, LEAK, extra=vary)
    totals = next(n for n, line in enumerate(lines) if line.startswith("2 runs: "))
    assert lines[totals + 1].startswith("pass   require leak-found (agent.config.reply=a leak)  ")
    assert lines[totals + 2].startswith("fail   require leak-found (agent.config.reply=nothing)  ")
    assert code == 1


@pytest.mark.parametrize("gone", ["a real run", "a control"])
def test_a_run_that_cannot_be_set_up_makes_the_exit_code_1_though_the_rules_pass(
    eval_folder: Path, gone: str
) -> None:
    if gone == "a real run":
        other = TEST.replace("answers:", "other:\n    agent: agents/gone")
        code, lines = run(eval_folder, LEAK, tests=TEST + other)
        assert said(lines, "error  smoke/other#0  ")
    else:
        code, lines = run(eval_folder, LEAK, extra=CONTROLS.format("gone"))
        assert "missed  agents/gone  no run finished" in lines
    assert said(lines, "pass   require leak-found  ")
    assert code == 1


@pytest.mark.parametrize("finals", [FINALS, NESTED], ids=["subject", "gap_to under not"])
def test_a_rule_on_held_out_tests_is_skipped_without_them(eval_folder: Path, finals: str) -> None:
    code, lines = run(eval_folder, finals + LEAK, tests=TEST + FINAL)
    assert "skip   require finals  needs held-out tests: add --held-out" in lines
    assert said(lines, "pass   require leak-found  ")
    assert code == 0


def test_a_rule_on_held_out_tests_is_decided_with_them(eval_folder: Path) -> None:
    code, lines = run(eval_folder, FINALS, "--held-out", tests=TEST + FINAL)
    assert said(lines, "pass   require finals  ")
    assert code == 0


def test_a_failed_smoke_run_stops_the_command_before_any_rule(eval_folder: Path) -> None:
    write_agent(eval_folder, "my-agent", "There is a leak")
    code, lines = run(eval_folder, LEAK, extra="smoke:\n  tests:\n    - answers\n")
    assert lines[-1] == "A smoke run did not pass, so the other runs were not started."
    assert not any("require" in line for line in lines)
    assert code == 1


@pytest.mark.parametrize(
    ("reply", "shown", "exit_code"),
    [("Another leak, please look", "pass ", 0), ("Another leak", "fail ", 1)],
    ids=["equally good", "a drop"],
)
def test_a_run_is_compared_with_the_projects_baseline(
    eval_folder: Path, reply: str, shown: str, exit_code: int
) -> None:
    (eval_folder / "suites" / "smoke.yaml").write_text(f"group: smoke\ntests:\n{TEST}")
    before = CliRunner().invoke(app, ["run", "workflows/quick.yaml"])
    [results] = [line for line in before.output.splitlines() if line.startswith("Results in ")]
    saved = CliRunner().invoke(app, ["baseline", results.removeprefix("Results in ")])
    assert saved.exit_code == 0, saved.output

    write_agent(eval_folder, "my-agent", reply)
    no_drop = "no_drop_vs: baseline/main\n          tolerance: 0.02"
    code, lines = run(eval_folder, rule("no-regression", "all", no_drop))
    assert said(lines, f"{shown}  require no-regression  ")
    assert code == exit_code
