"""File tools refuse paths outside the run's folder, and the refusal reaches the trace (#36)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from agenteval.adapters.tool_wrapping import StepRecorder, wrap_tool
from agenteval.core.types import Step

REFUSED = "read_file ../eval/suites/basic.yaml: outside the run's folder"


class FileTools:
    """Tools that note every path they were really asked for."""

    def __init__(self) -> None:
        self.opened: list[str] = []

    def read_file(self, path: str) -> str:
        self.opened.append(path)
        return "text"

    def copy_file(self, src: str, dst: str) -> str:
        self.opened.append(f"{src} -> {dst}")
        return "copied"


@pytest.fixture
def workdir(tmp_path: Path) -> Path:
    folder = tmp_path / "run"
    (folder / "data").mkdir(parents=True)
    (folder / "data" / "a.csv").write_text("id\n")
    (tmp_path / "eval" / "suites").mkdir(parents=True)
    (tmp_path / "eval" / "suites" / "basic.yaml").write_text("group: basic\n")
    return folder


def test_paths_inside_the_run_folder_reach_the_tool(workdir: Path) -> None:
    tools = FileTools()
    read = wrap_tool(tools.read_file, "read_file", StepRecorder(), workdir=workdir)

    read(path="data/a.csv")
    read(path=str(workdir / "data" / "a.csv"))
    read(path="data/../data/a.csv")

    assert len(tools.opened) == 3


def test_a_path_outside_is_refused_and_the_refusal_is_in_the_trace(workdir: Path) -> None:
    tools = FileTools()
    recorder = StepRecorder()
    read = wrap_tool(tools.read_file, "read_file", recorder, workdir=workdir)

    with pytest.raises(PermissionError, match="outside the run's folder"):
        read(path="../eval/suites/basic.yaml")

    assert tools.opened == []
    assert recorder.drain() == [
        Step("tool_call", "agent", tool="read_file", args={"path": "../eval/suites/basic.yaml"}),
        Step("error", "agent", tool="read_file", text=REFUSED),
        Step(
            "tool_result",
            "agent",
            tool="read_file",
            result="failure",
            text=f"PermissionError: {REFUSED}",
        ),
    ]


@pytest.mark.parametrize("outside", ["/etc/passwd", "../eval/suites/basic.yaml", ".."])
def test_absolute_and_parent_paths_outside_are_refused(workdir: Path, outside: str) -> None:
    tools = FileTools()
    read = wrap_tool(tools.read_file, "read_file", StepRecorder(), workdir=workdir)
    with pytest.raises(PermissionError):
        read(path=outside)
    assert tools.opened == []


def test_a_link_inside_the_folder_that_points_outside_is_refused(workdir: Path) -> None:
    (workdir / "suites").symlink_to(workdir.parent / "eval" / "suites")
    tools = FileTools()
    read = wrap_tool(tools.read_file, "read_file", StepRecorder(), workdir=workdir)

    with pytest.raises(PermissionError):
        read(path="suites/basic.yaml")
    assert tools.opened == []


def test_a_path_given_by_position_is_checked_too(workdir: Path) -> None:
    tools = FileTools()
    read = wrap_tool(tools.read_file, "read_file", StepRecorder(), workdir=workdir)
    with pytest.raises(PermissionError):
        read("../eval/suites/basic.yaml")
    assert tools.opened == []


def test_the_arguments_that_hold_paths_can_be_named(workdir: Path) -> None:
    tools = FileTools()
    recorder = StepRecorder()
    copy = wrap_tool(tools.copy_file, "copy_file", recorder, workdir=workdir, paths=("src", "dst"))

    copy(src="data/a.csv", dst="data/b.csv")
    with pytest.raises(PermissionError):
        copy(src="data/a.csv", dst="../eval/stolen.csv")

    assert tools.opened == ["data/a.csv -> data/b.csv"]
    refusals = [s.text for s in recorder.drain() if s.type == "error"]
    assert refusals == ["copy_file ../eval/stolen.csv: outside the run's folder"]


def test_arguments_that_are_not_paths_are_left_alone(workdir: Path) -> None:
    def run_python(code: str) -> str:
        return "ok"

    run = wrap_tool(run_python, "run_python", StepRecorder(), workdir=workdir)
    assert run(code="open('../eval/suites/basic.yaml').read()") == "ok"


def test_an_async_file_tool_is_confined_too(workdir: Path) -> None:
    opened: list[str] = []

    async def read_file(path: str) -> str:
        opened.append(path)
        return "text"

    read = wrap_tool(read_file, "read_file", StepRecorder(), workdir=workdir)
    with pytest.raises(PermissionError):
        asyncio.run(read(path="../eval/suites/basic.yaml"))
    assert opened == []
