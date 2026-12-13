"""A compare judge's file never reaches the run's folder, so the agent can't read it (#168)."""

from __future__ import annotations

from pathlib import Path

from agenteval.core.types import Test
from agenteval.environments.tempdir import TempDirEnvironment

NOTES = b"Release notes.\n"


def test_a_compare_file_is_left_out_of_a_folder_of_input_files(tmp_path: Path) -> None:
    (tmp_path / "answers").mkdir()
    (tmp_path / "answers" / "gt-01-v0.3.md").write_text("churn_date looks suspicious.\n")
    (tmp_path / "answers" / "notes.md").write_bytes(NOTES)
    judge = {"criteria": "Explains the leak better", "compare": {"file": "answers/gt-01-v0.3.md"}}
    checks = {"no-worse": {"output": {"judge": judge}}}
    env = TempDirEnvironment(tmp_path)
    env.reset(Test(id="t", message="go", files=[Path("answers")], context={}, checks=checks))
    try:
        assert env.read_files() == {"answers/notes.md": NOTES}
    finally:
        env.cleanup()
