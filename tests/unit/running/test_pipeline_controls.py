"""`agenteval run` with control agents: which were caught, and the exit code (design 9.2)."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.traces.store import ResultsStore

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
SUITE = """
group: smoke
tests:
  answers:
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
REPLIES = {
    "my-agent": "There is a leak, please look",
    "fine": "Another leak, please look",
    "broken": "All good, please look",
    "silent": "Done",
}


@pytest.fixture
def eval_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    repo = tmp_path / "my-agent"
    repo.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "path", list(sys.path))
    assert CliRunner().invoke(app, ["init"]).exit_code == 0
    folder = repo / "eval"
    (folder / "adapter.py").write_text(ADAPTER)
    (folder / "suites" / "smoke.yaml").write_text(SUITE)
    for name, reply in REPLIES.items():
        write_agent(folder, name, reply)
    yield folder
    sys.modules.pop("adapter", None)


def write_agent(folder: Path, name: str, reply: str, entry: str = "Adapter") -> None:
    (folder / "agents" / f"{name}.yaml").write_text(
        f"agent: {name}\nentry: python:adapter:{entry}\nconfig:\n  reply: {reply}\n"
    )


def run(folder: Path, *controls: str) -> tuple[int, list[str]]:
    """The exit code, and the output from the `N runs:` line on."""
    if controls:
        with (folder / "workflows" / "quick.yaml").open("a") as workflow:
            workflow.write("controls:\n" + "".join(f"  - agents/{name}\n" for name in controls))
    result = CliRunner().invoke(app, ["run", "workflows/quick.yaml"])
    lines = result.output.splitlines()
    starts = [n for n, line in enumerate(lines) if " passed, " in line]
    assert starts, result.output
    return result.exit_code, lines[starts[0] :]


def test_caught_controls_are_listed_and_do_not_fail_the_command(eval_folder: Path) -> None:
    code, lines = run(eval_folder, "broken", "silent")
    assert lines[:3] == [
        "1 run: 1 passed, 0 failed, 0 errors.",
        "caught  agents/broken  failed: names-the-leak; did not fail: polite",
        "caught  agents/silent  failed: names-the-leak, polite",
    ]
    assert code == 0


def test_a_missed_control_fails_the_command(eval_folder: Path) -> None:
    code, lines = run(eval_folder, "broken", "fine")
    assert lines[0] == "1 run: 1 passed, 0 failed, 0 errors."
    assert lines[2] == "missed  agents/fine  did not fail: names-the-leak, polite"
    assert code == 1


def test_a_failed_real_run_fails_the_command_though_the_control_is_caught(
    eval_folder: Path,
) -> None:
    write_agent(eval_folder, "my-agent", "Done")
    code, lines = run(eval_folder, "silent")
    assert lines[:2] == [
        "1 run: 0 passed, 1 failed, 0 errors.",
        "caught  agents/silent  failed: names-the-leak, polite",
    ]
    assert code == 1


def test_a_control_that_cannot_be_set_up_is_missed(eval_folder: Path) -> None:
    write_agent(eval_folder, "gone", "Done", entry="NoSuchAdapter")
    code, lines = run(eval_folder, "gone")
    assert lines[:2] == [
        "1 run: 1 passed, 0 failed, 0 errors.",
        "missed  agents/gone  no run finished",
    ]
    assert code == 1


def test_without_controls_nothing_is_said_about_them(eval_folder: Path) -> None:
    code, lines = run(eval_folder)
    assert lines[0] == "1 run: 1 passed, 0 failed, 0 errors."
    assert lines[1].startswith("Results in ")
    assert code == 0


def test_control_runs_are_saved_with_their_control(eval_folder: Path) -> None:
    run(eval_folder, "broken", "silent")
    [results] = [p for p in (eval_folder / "results").iterdir() if p.is_dir()]
    assert [(r.id, r.control) for r in ResultsStore(results).load_runs()] == [
        ("smoke/answers#0", None),
        ("smoke/answers#0@control:agents/broken", "agents/broken"),
        ("smoke/answers#0@control:agents/silent", "agents/silent"),
    ]
