"""Following a workflow to every file it reaches (design 4.2 step 1)."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pytest

from agenteval.language.loader import STD_PATH, load_reachable

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "meta-statistician"

AGENT = "agent: a\nentry: python:m:C\n"
USER = "user: u\n"
DEFINE = "define:\n  w:\n    body:\n      output:\n        exists: true\n"


def project(tmp_path: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return tmp_path


def names(files: Mapping[Path, object], root: Path) -> set[str]:
    return {str(p.relative_to(root)) if p.is_relative_to(root) else p.name for p in files}


def test_example_workflow_reaches_every_file() -> None:
    files, problems = load_reachable(EXAMPLE / "workflows" / "quick.yaml", EXAMPLE)
    assert problems == []
    assert names(files, EXAMPLE.resolve()) == {
        "workflows/quick.yaml",
        "agents/meta-statistician.yaml",
        "agents/ignores-leaks.yaml",
        "agents/never-asks.yaml",
        "users/scripted-modeller.yaml",
        "suites/meta-statistician-basic.yaml",
        "checks/statistics.yaml",
    }


def test_paths_are_read_from_the_working_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = project(tmp_path, {"w.yaml": "workflow: w\nagent: a\nrun: s\n", "a.yaml": AGENT,
                              "s.yaml": "group: s\n"})  # fmt: skip
    monkeypatch.chdir(root)
    files, problems = load_reachable(Path("w.yaml"))
    assert problems == [] and len(files) == 3


def test_references_from_groups_tests_and_libraries(tmp_path: Path) -> None:
    root = project(
        tmp_path,
        {
            "suites/s.yaml": """\
group: s
use:
  - std
  - checks/a.yaml
  - file: checks/b.yml
    as: b
agent: agents/a
tests:
  inner:
    user: users/u.yaml
    tests:
      t:
        agent: agents/other
""",
            "checks/a.yaml": DEFINE,
            "checks/b.yml": DEFINE,
            "agents/a.yaml": AGENT,
            "agents/other.yaml": AGENT,
            "users/u.yaml": USER,
        },
    )
    files, problems = load_reachable(root / "suites" / "s.yaml", root)
    assert problems == []
    assert names(files, root.resolve()) == {
        "suites/s.yaml", "checks/a.yaml", "checks/b.yml", "agents/a.yaml",
        "agents/other.yaml", "users/u.yaml", STD_PATH.name,
    }  # fmt: skip
    assert STD_PATH in files


def test_each_file_is_loaded_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = project(
        tmp_path,
        {
            "w.yaml": "workflow: w\nagent: a\nrun: s\ncontrols:\n  - a\n  - a.yaml\n",
            "a.yaml": AGENT,
            "s.yaml": "group: s\nagent: a\ntests:\n  t:\n    agent: ./a\n",
        },
    )
    calls: list[Path] = []
    from agenteval.language import loader

    real = loader.load_file

    def counting(path: Path) -> loader.LoadedFile:
        calls.append(path)
        return real(path)

    monkeypatch.setattr(loader, "load_file", counting)
    files, problems = load_reachable(root / "w.yaml", root)
    assert problems == [] and len(files) == 3
    assert len(calls) == 3 and len(set(calls)) == 3


def test_missing_file_is_reported_where_it_is_referenced(tmp_path: Path) -> None:
    root = project(
        tmp_path,
        {
            "w.yaml": "workflow: w\nagent: agents/a\nrun: s\ncontrols:\n  - agents/brokn\n",
            "agents/a.yaml": AGENT,
            "agents/broken.yaml": AGENT,
            "s.yaml": "group: s\nuse:\n  - checks/missing.yaml\n",
        },
    )
    files, problems = load_reachable(root / "w.yaml", root)
    assert len(files) == 3  # w, agents/a, s
    found = {(p.location.file.name, p.location.line, p.location.field): p for p in problems}
    assert set(found) == {("w.yaml", 5, "controls.0"), ("s.yaml", 3, "use.0")}
    control = found[("w.yaml", 5, "controls.0")]
    assert "'agents/brokn' does not exist" in control.message
    assert "agents/brokn.yaml" in control.message
    assert control.hint == "Did you mean 'agents/broken'?"
    assert "'checks/missing.yaml' does not exist" in found[("s.yaml", 3, "use.0")].message


def test_wrong_kind_of_file(tmp_path: Path) -> None:
    root = project(tmp_path, {"w.yaml": "workflow: w\nagent: s\nrun: s\n", "s.yaml": "group: s\n"})
    _, problems = load_reachable(root / "w.yaml", root)
    [problem] = problems
    assert problem.location.field == "agent" and problem.location.line == 2
    assert problem.message == "s.yaml is a group file, but 'agent' needs an agent file."


def test_cycle_in_use_ends(tmp_path: Path) -> None:
    # Group files using each other: wrong kind, but loading must still end.
    root = project(tmp_path, {"a.yaml": "group: a\nuse:\n  - b.yaml\n",
                              "b.yaml": "group: b\nuse:\n  - a.yaml\n"})  # fmt: skip
    files, problems = load_reachable(root / "a.yaml", root)
    assert len(files) == 2
    assert [p.location.file.name for p in problems] == ["a.yaml", "b.yaml"]
    assert all("needs a define file" in p.message for p in problems)


@pytest.mark.parametrize(
    "target,message",
    [
        ("https://example.com/words.yaml", "not a local file"),
        ("github:org/repo/words.yaml", "not a local file"),
        ("../outside.yaml", "outside the project"),
    ],
)
def test_libraries_must_be_in_the_project(tmp_path: Path, target: str, message: str) -> None:
    root = project(tmp_path / "proj", {"s.yaml": f"group: s\nuse:\n  - {target}\n"})
    (tmp_path / "outside.yaml").write_text(DEFINE)
    files, problems = load_reachable(root / "s.yaml", root)
    [problem] = problems
    assert message in problem.message and problem.location.field == "use.0"
    assert len(files) == 1


def test_problems_in_reached_files_are_collected(tmp_path: Path) -> None:
    root = project(
        tmp_path,
        {"w.yaml": "workflow: w\nagent: a\nuser: u\nrun: s\n", "a.yaml": "agent: a\nentry: bad\n",
         "u.yaml": "user: u\ntype: robot\n", "s.yaml": "group: s\n"},
    )  # fmt: skip
    files, problems = load_reachable(root / "w.yaml", root)
    assert names(files, root.resolve()) == {"w.yaml", "s.yaml"}
    assert sorted(p.location.file.name for p in problems) == ["a.yaml", "u.yaml"]


def test_missing_start_file(tmp_path: Path) -> None:
    files, problems = load_reachable(tmp_path / "nope.yaml", tmp_path)
    assert files == {} and len(problems) == 1
