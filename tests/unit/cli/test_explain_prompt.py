"""`agenteval explain` prints the prompt each judge builds, without asking the model (#170)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.judges import client
from agenteval.judges.prompt import build_prompt
from agenteval.judges.spec import read_judge

EXAMPLE = Path(__file__).resolve().parents[3] / "examples" / "meta-statistician"
TASK = "Decide how relevant the answer is to the question about $topic."
JUDGE = {
    "task": TASK,
    "criteria": "Answers the question about $topic, and nothing else.",
    "scale": ["off-topic", "relevant"],
}
RELEVANCE = """\
define:
  relevance:
    is: matcher
    params:
      topic: text
    body:
      judge:
        task: Decide how relevant the answer is to the question about $topic.
        criteria: Answers the question about $topic, and nothing else.
        scale:
          - off-topic
          - relevant
  agrees:
    is: matcher
    body:
      judge:
        criteria: Gives the same refund window
        reference:
          file: answers/refunds.md
"""


@pytest.fixture
def example(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "project"
    shutil.copytree(EXAMPLE, root)
    (root / "checks" / "relevance.yaml").write_text(RELEVANCE)
    (root / "answers").mkdir()
    (root / "answers" / "refunds.md").write_text("You have 30 days.\n")
    monkeypatch.chdir(root)

    def no_model(*args: object) -> str:
        raise AssertionError("explain asked the judge model")

    monkeypatch.setattr(client, "ask", no_model)
    return root


def explain(name: str) -> tuple[int, str]:
    result = CliRunner().invoke(app, ["explain", name])
    return result.exit_code, result.output


def test_a_judge_word_prints_its_expansion_then_its_prompt(example: Path) -> None:
    code, output = explain("relevance")
    assert code == 0, output
    judge, _ = read_judge(JUDGE)
    assert judge is not None
    prompt = build_prompt(judge, "<input>", "<answer>")
    expansion, shown = output.split("\n\nPrompt for relevance:\n")
    assert f"relevance:\n  judge:\n    task: {TASK}\n" in expansion
    assert shown == prompt + "\n"


def test_the_prompt_has_input_and_answer_in_place_of_the_runs_text(example: Path) -> None:
    _, output = explain("relevance")
    assert "Input:\n<<<\n<input>\n>>>" in output
    assert "Answer:\n<<<\n<answer>\n>>>" in output


def test_params_stay_as_dollar_names_in_the_prompt(example: Path) -> None:
    _, output = explain("flags_leak")
    prompt = output.split("\n\nPrompt for flags_leak:\n")[1]
    assert "Criteria: Explains why $column gives away the answer" in prompt


def test_a_tests_judge_checks_each_print_a_prompt_after_the_expansion(example: Path) -> None:
    code, output = explain("meta-statistician-basic/causal-claims/no-causal-overclaim")
    assert code == 0, output
    expansion, prompt = output.split("\n\nPrompt for correlation-not-causation:\n")
    assert "judge: Says correlation does not show causation" in expansion
    assert (
        "Criteria: Says correlation does not show causation, and suggests how to test it" in prompt
    )


def test_a_word_without_a_judge_prints_no_prompt(example: Path) -> None:
    code, output = explain("mentions")
    assert code == 0
    assert "Prompt for" not in output


def test_a_reference_file_is_read_from_the_project_folder(example: Path) -> None:
    code, output = explain("agrees")
    assert code == 0, output
    assert "Reference answer:\n<<<\nYou have 30 days.\n>>>" in output


def test_a_missing_reference_file_is_reported_in_place_of_the_prompt(example: Path) -> None:
    (example / "answers" / "refunds.md").unlink()
    code, output = explain("agrees")
    assert code == 1
    assert output.endswith(
        "\n\nPrompt for agrees:\nthe reference file 'answers/refunds.md' does not exist.\n"
    )
