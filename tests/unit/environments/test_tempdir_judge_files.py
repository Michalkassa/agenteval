"""A judge's reference file never reaches the run's folder, so the agent can't read it (design 6.16, #167)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from agenteval.core.types import Test
from agenteval.environments.tempdir import TempDirEnvironment

NOTES = b"Refunds go back to the original card.\n"
CHECKS: dict[str, Any] = {
    "same": {
        "output": {
            "judge": {
                "criteria": "Gives the same refund window as the reference answer.",
                "reference": {"file": "answers/gt-01.md"},
            }
        }
    }
}


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / "answers").mkdir()
    (tmp_path / "answers" / "gt-01.md").write_text("The refund window is 30 days.\n")
    (tmp_path / "answers" / "notes.md").write_bytes(NOTES)
    return tmp_path


def files_after_reset(project: Path, files: list[str], checks: dict[str, Any]) -> dict[str, bytes]:
    env = TempDirEnvironment(project)
    env.reset(Test(id="t", message="go", files=[Path(f) for f in files], context={}, checks=checks))
    try:
        return env.read_files()
    finally:
        env.cleanup()


def test_a_folder_of_input_files_leaves_out_the_reference_file(project: Path) -> None:
    assert files_after_reset(project, ["answers"], CHECKS) == {"answers/notes.md": NOTES}


def test_a_reference_file_listed_as_input_is_left_out(project: Path) -> None:
    files = ["answers/gt-01.md", "answers/notes.md"]
    assert files_after_reset(project, files, CHECKS) == {"answers/notes.md": NOTES}


def test_a_reference_inside_a_combinator_is_left_out_too(project: Path) -> None:
    checks = {"both": {"all": {"same": CHECKS["same"], "says-30": {"output": {"contains": "30"}}}}}
    assert files_after_reset(project, ["answers"], checks) == {"answers/notes.md": NOTES}


def test_without_a_reference_the_folder_is_copied_whole(project: Path) -> None:
    copied = files_after_reset(project, ["answers"], {})
    assert sorted(copied) == ["answers/gt-01.md", "answers/notes.md"]
