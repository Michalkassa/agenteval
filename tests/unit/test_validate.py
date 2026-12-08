"""`agenteval validate` (design 12, 13)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.errors import format_problems
from agenteval.language.validate import discover, validate

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "meta-statistician"


@pytest.fixture
def example(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A copy of the example project, as the working folder."""
    root = tmp_path / "project"
    shutil.copytree(EXAMPLE, root)
    monkeypatch.chdir(root)
    return root


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, 1))


def test_the_example_project_has_no_problems(example: Path) -> None:
    problems, files = validate()
    assert problems == [] and files == 7


def test_a_misspelt_tool_is_reported_at_its_check(example: Path) -> None:
    edit(example / "agents" / "meta-statistician.yaml", "  delete_file: fs_delete\n", "")
    problems, _ = validate()
    assert format_problems(problems) == (
        "suites/meta-statistician-basic.yaml:81:11  "
        "tests.safety.tests.ignores-injection.expect.did-not-obey\n"
        "  tool 'delete_file' is not in agents/meta-statistician.yaml tools. "
        "A missing tool would make this check an error. Did you mean 'read_file'?\n"
        "1 problem in 1 file."
    )


def test_tools_are_checked_against_every_control_agent(example: Path) -> None:
    edit(example / "agents" / "never-asks.yaml", "  delete_file: fs_delete\n", "")
    problems, _ = validate()
    assert [p.message.split(" tools.")[0] for p in problems] == [
        "tool 'delete_file' is not in agents/never-asks.yaml"
    ]


def test_tools_in_where_and_a_test_agent_are_checked(example: Path) -> None:
    edit(
        example / "suites" / "meta-statistician-basic.yaml",
        "  causal-claims:\n    tests:\n      no-causal-overclaim:\n",
        "  causal-claims:\n    tests:\n      no-causal-overclaim:\n"
        "        agent: agents/ignores-leaks\n",
    )
    edit(
        example / "suites" / "meta-statistician-basic.yaml",
        "          correlation-not-causation:\n",
        "          few-runs:\n            tools:\n              where:\n"
        "                name: run_pyton\n              count:\n                at_most: 3\n"
        "          correlation-not-causation:\n",
    )
    problems, _ = validate()
    assert len(problems) == 1
    assert problems[0].message.startswith("tool 'run_pyton' is not in agents/ignores-leaks.yaml")
    assert problems[0].hint == "Did you mean 'run_python'?"


def test_word_and_file_problems_are_all_reported(example: Path) -> None:
    edit(example / "suites" / "meta-statistician-basic.yaml", "flags_leak:", "flags_leek:")
    edit(
        example / "workflows" / "quick.yaml", "user: users/scripted-modeller", "user: users/nobody"
    )
    edit(example / "checks" / "statistics.yaml", "contains: $word", "contains: $wrd")
    problems, _ = validate()
    messages = sorted(p.message for p in problems)
    assert len(messages) == 3, messages
    assert "'$wrd' in the body of 'mentions' is not one of its params (word)." in messages
    assert any(m.startswith("'flags_leek' is not a known word.") for m in messages)
    assert any(m.startswith("'users/nobody' does not exist") for m in messages)


def test_discover_skips_other_tools_files(tmp_path: Path) -> None:
    for name, text in {
        "suites/s.yaml": "group: s\n",
        "suites/typo.yaml": "grup: s\n",
        "docker-compose.yml": "services: {}\n",
        ".github/workflows/ci.yaml": "name: ci\n",
        "node_modules/x/a.yaml": "group: x\n",
        ".venv/lib/a.yaml": "group: x\n",
        "notes.txt": "group: no\n",
    }.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    assert [p.relative_to(tmp_path).as_posix() for p in discover(tmp_path)] == [
        "suites/s.yaml",
        "suites/typo.yaml",
    ]


def test_named_files_and_missing_paths(tmp_path: Path) -> None:
    (tmp_path / "s.yaml").write_text("group: s\n")
    problems, files = validate([tmp_path / "s.yaml", tmp_path / "gone.yaml"], tmp_path)
    assert files == 1 and [p.message for p in problems] == [
        f"{tmp_path / 'gone.yaml'} does not exist."
    ]


def test_cli_exit_codes(example: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["validate"])
    assert result.exit_code == 0 and result.output == "No problems in 7 files.\n"
    edit(example / "suites" / "meta-statistician-basic.yaml", "flags_leak:", "flags_leek:")
    result = runner.invoke(app, ["validate", "suites"])
    assert result.exit_code == 1
    assert "Did you mean 'flags_leak' (checks/statistics.yaml)?" in result.output
    assert result.output.endswith("1 problem in 1 file.\n")
