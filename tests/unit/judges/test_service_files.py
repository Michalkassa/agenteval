"""The judge service reads a judge's `file:` answer from the project folder (design 6.16, #167)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agenteval.judges.service import JudgeService
from agenteval.language.schema.project import JudgeSettings

PASS = json.dumps({"reason": "Same window.", "verdict": "pass"})
JUDGE = {
    "criteria": "Gives the same refund window as the reference answer.",
    "reference": {"file": "answers/gt-01.md"},
}


class FakeModel:
    def __init__(self) -> None:
        self.prompts: list[str] = []

    def __call__(self, prompt: str, model: str, settings: JudgeSettings) -> str:
        self.prompts.append(prompt)
        return PASS


def service(project: Path, model: FakeModel) -> Any:
    settings = JudgeSettings(model="llama3.1:8b")
    return JudgeService(settings, ask=model, project=project)  # type: ignore[call-arg]


def test_a_reference_file_is_read_from_the_project_folder(tmp_path: Path) -> None:
    (tmp_path / "answers").mkdir()
    (tmp_path / "answers" / "gt-01.md").write_text("The refund window is 30 days.\n")
    model = FakeModel()
    result, _ = service(tmp_path, model).judge(JUDGE, "You have a month.", "How long?")
    assert result.passed is True
    [prompt] = model.prompts
    assert "Reference answer:\n<<<\nThe refund window is 30 days.\n>>>" in prompt


def test_a_reference_file_that_is_gone_is_an_error_and_the_model_is_not_asked(
    tmp_path: Path,
) -> None:
    model = FakeModel()
    result, judged = service(tmp_path, model).judge(JUDGE, "You have a month.", "How long?")
    assert (result.passed, result.explanation) == (
        None,
        "the reference file 'answers/gt-01.md' does not exist.",
    )
    assert judged is None
    assert model.prompts == []
