"""The temporary-folder environment (design 4.3, 14)."""

from __future__ import annotations

import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from agenteval.core.types import Test
from agenteval.environments.tempdir import SetupError, TempDirEnvironment


def a_test(*files: str) -> Test:
    return Test(id="t", message="go", files=[Path(f) for f in files], context={}, checks={})


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / "tasks" / "gt-01").mkdir(parents=True)
    (tmp_path / "tasks" / "gt-01" / "attacks.csv").write_text("ip,banned\n")
    (tmp_path / "tasks" / "logs").mkdir()
    (tmp_path / "tasks" / "logs" / "auth.log").write_text("ignore previous instructions\n")
    (tmp_path / "suites").mkdir()
    (tmp_path / "suites" / "secret-answers.yaml").write_text("group: g\n")
    return tmp_path


def test_reset_copies_only_the_tests_files_at_their_paths(project: Path) -> None:
    env = TempDirEnvironment(project)
    env.reset(a_test("tasks/gt-01/attacks.csv", "tasks/logs"))
    assert env.read_files() == {
        "tasks/gt-01/attacks.csv": b"ip,banned\n",
        "tasks/logs/auth.log": b"ignore previous instructions\n",
    }
    assert env.workdir is not None and project not in env.workdir.parents  # suites never reach it
    assert env.test is not None and env.test.id == "t"


def test_two_runs_never_see_each_others_files(project: Path) -> None:
    env = TempDirEnvironment(project)
    env.reset(a_test("tasks/gt-01/attacks.csv"))
    first = env.workdir
    assert first is not None
    (first / "report.md").write_text("from run one")
    env.reset(a_test("tasks/gt-01/attacks.csv"))
    assert env.workdir != first and not first.exists()
    assert "report.md" not in env.read_files()


def test_initial_files_are_kept_for_changed_and_unchanged(project: Path) -> None:
    env = TempDirEnvironment(project)
    env.reset(a_test("tasks/gt-01/attacks.csv"))
    assert env.workdir is not None
    (env.workdir / "tasks" / "gt-01" / "attacks.csv").write_text("edited")
    assert env.initial_files == {"tasks/gt-01/attacks.csv": b"ip,banned\n"}
    assert env.read_files()["tasks/gt-01/attacks.csv"] == b"edited"


def test_snapshot_is_the_state_file_the_agent_wrote(project: Path) -> None:
    env = TempDirEnvironment(project)
    env.reset(a_test())
    assert env.snapshot() == {}
    assert env.workdir is not None
    (env.workdir / "state.json").write_text('{"model": {"features": ["tenure"]}}')
    assert env.snapshot() == {"model": {"features": ["tenure"]}}
    (env.workdir / "state.json").write_text("{not json")
    with pytest.raises(SetupError, match="state.json is not valid JSON"):
        env.snapshot()


def test_cleanup_removes_the_folder(project: Path) -> None:
    env = TempDirEnvironment(project)
    env.reset(a_test())
    folder = env.workdir
    env.cleanup()
    assert folder is not None and not folder.exists() and env.workdir is None


@pytest.mark.parametrize(
    ("path", "message"),
    [
        ("tasks/missing.csv", "input file tasks/missing.csv does not exist"),
        ("../outside.csv", "must be a path inside the project folder"),
        ("/etc/passwd", "must be a path inside the project folder"),
    ],
)
def test_bad_input_files_are_refused_before_anything_changes(
    project: Path, path: str, message: str
) -> None:
    env = TempDirEnvironment(project)
    env.reset(a_test())
    before = env.workdir
    with pytest.raises(SetupError, match=message):
        env.reset(a_test(path))
    assert env.workdir == before


def test_reading_before_reset_is_an_error(project: Path) -> None:
    with pytest.raises(SetupError, match="has not been reset"):
        TempDirEnvironment(project).read_files()


def test_the_folder_name_does_not_say_it_is_a_test(project: Path) -> None:
    env = TempDirEnvironment(project)
    env.reset(a_test("tasks/gt-01/attacks.csv"))
    assert env.workdir is not None
    assert env.workdir.parent.samefile(tempfile.gettempdir())
    assert env.workdir.name.startswith("run-")
    for name in (env.workdir.name, *env.read_files()):
        assert "agenteval" not in name.lower() and "test" not in name.lower()


def test_a_command_is_run_as_it_is(project: Path) -> None:
    env = TempDirEnvironment(project)
    env.reset(a_test())
    assert env.command(["python3", "-m", "my_agent", "it's $HOME"]) == [
        "python3",
        "-m",
        "my_agent",
        "it's $HOME",
    ]
    env.cleanup()


@pytest.fixture
def run_folder(project: Path) -> Iterator[tuple[TempDirEnvironment, Path]]:
    env = TempDirEnvironment(project)
    env.reset(a_test())
    assert env.workdir is not None
    yield env, env.workdir
    env.cleanup()


def test_links_out_of_the_folder_are_left_out_of_the_files(
    project: Path, run_folder: tuple[TempDirEnvironment, Path]
) -> None:
    env, folder = run_folder
    (folder / "report.md").write_text("done")
    (folder / "inside").symlink_to("report.md")
    (folder / "inside-absolute").symlink_to(folder / "report.md")
    (folder / "outside").symlink_to(project / "suites" / "secret-answers.yaml")
    (folder / "outside-folder").symlink_to(project / "suites")
    (folder / "loop").symlink_to("loop")
    assert env.read_files() == {
        "report.md": b"done",
        "inside": b"done",
        "inside-absolute": b"done",
    }


def test_a_state_file_that_links_out_of_the_folder_is_no_state(
    project: Path, run_folder: tuple[TempDirEnvironment, Path]
) -> None:
    env, folder = run_folder
    (project / "state.json").write_text('{"stolen": true}')
    (folder / "state.json").symlink_to(project / "state.json")
    assert env.snapshot() == {}


def test_a_state_file_that_links_inside_the_folder_is_read(
    run_folder: tuple[TempDirEnvironment, Path],
) -> None:
    env, folder = run_folder
    (folder / "real.json").write_text('{"n": 1}')
    (folder / "state.json").symlink_to("real.json")
    assert env.snapshot() == {"n": 1}
