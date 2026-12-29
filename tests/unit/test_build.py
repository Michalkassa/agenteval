"""Building the copy of agenteval that goes into an agent's eval folder (design 4.3)."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
VERSION = "9.8.7"  # not the real one, so that only the built copy can print it
BUILD_INPUTS = ["__main__.py", "requirements.txt", "LICENSE", ".gitignore", "scripts/build.py"]


def git(repo: Path, *args: str) -> str:
    settings = ["user.name=t", "user.email=t@example.com", "commit.gpgsign=false"]
    options = [word for setting in settings for word in ("-c", setting)]
    command = ["git", *options, *args]
    return subprocess.run(command, cwd=repo, capture_output=True, text=True, check=True).stdout


@pytest.fixture
def source(tmp_path: Path) -> Path:
    """A clean, committed repository with the files of agenteval that a build needs."""
    source = tmp_path / "agenteval-source"
    shutil.copytree(
        ROOT / "src" / "agenteval",
        source / "src" / "agenteval",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    (source / "scripts").mkdir()
    for name in BUILD_INPUTS:
        if (ROOT / name).exists():  # without the script, each test fails on its exit code
            shutil.copy(ROOT / name, source / name)
    (source / "README.md").write_text("Not part of the copy.\n")
    (source / "src" / "agenteval" / "__init__.py").write_text(f'__version__ = "{VERSION}"\n')
    git(source, "init", "--quiet")
    git(source, "add", "--all")
    git(source, "commit", "--quiet", "--message", "start")
    return source


@pytest.fixture
def eval_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "my-agent" / "eval"
    folder.mkdir(parents=True)
    return folder


def python(*args: str | Path, cwd: Path) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, *map(str, args)]
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True, check=False)


def build(source: Path, folder: Path | str) -> subprocess.CompletedProcess[str]:
    """Run the script from the folder above both, with only the standard library to import."""
    return python("-I", "-S", source / "scripts" / "build.py", folder, cwd=source.parent)


def built(source: Path, folder: Path) -> Path:
    result = build(source, folder)
    assert result.returncode == 0, result.stderr
    return folder / "agenteval"


def files(folder: Path) -> dict[str, bytes]:
    paths = [path for path in folder.rglob("*") if path.is_file() and ".git" not in path.parts]
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in paths}


def test_the_copy_holds_only_what_running_agenteval_needs(source: Path, eval_folder: Path) -> None:
    package = files(source / "src" / "agenteval")
    for cache in (source / "src/agenteval/__pycache__", source / "src/agenteval/std/__pycache__"):
        cache.mkdir()
        (cache / "old.cpython-311.pyc").write_bytes(b"old")

    copy = built(source, eval_folder)

    top = {"__main__.py", "requirements.txt", "LICENSE", "VERSION", "src"}
    assert {path.name for path in copy.iterdir()} == top
    assert [path.name for path in (copy / "src").iterdir()] == ["agenteval"]
    assert files(copy / "src" / "agenteval") == package
    assert not list(copy.rglob("__pycache__"))
    for name in ("requirements.txt", "LICENSE"):
        assert (copy / name).read_bytes() == (source / name).read_bytes()


def test_a_missing_eval_folder_is_created_in_the_working_folder_and_named(
    source: Path, tmp_path: Path
) -> None:
    result = build(source, "other-agent/checks/evals")
    assert result.returncode == 0, result.stderr
    assert "other-agent/checks/evals/agenteval" in result.stdout
    assert (tmp_path / "other-agent/checks/evals/agenteval/VERSION").is_file()


def test_version_names_the_version_and_the_commit(source: Path, eval_folder: Path) -> None:
    text = (built(source, eval_folder) / "VERSION").read_text()
    assert VERSION in text
    assert git(source, "rev-parse", "HEAD").strip() in text
    assert "uncommitted changes" not in text


@pytest.mark.parametrize("name", ["requirements.txt", "src/agenteval/new.py"])
def test_version_says_when_a_changed_or_new_file_is_not_committed(
    source: Path, eval_folder: Path, name: str
) -> None:
    with (source / name).open("a") as file:
        file.write("# changed\n")
    assert "uncommitted changes" in (built(source, eval_folder) / "VERSION").read_text()


def test_the_copy_sets_up_and_runs_an_evaluation_with_its_own_code(
    source: Path, eval_folder: Path
) -> None:
    built(source, eval_folder)
    repo = eval_folder.parent
    for args in (["init"], ["run", "workflows/quick.yaml"]):
        result = python("eval/agenteval", *args, cwd=repo)
        assert result.returncode == 0, result.stdout + result.stderr
    assert VERSION in python("eval/agenteval", "--version", cwd=repo).stdout


def test_building_again_replaces_the_copy_and_nothing_else(source: Path, eval_folder: Path) -> None:
    copy = built(source, eval_folder)
    first = files(eval_folder)
    (copy / "src" / "agenteval" / "stale.py").write_text("")
    (copy / "LICENSE").write_text("edited")
    (eval_folder / "adapter.py").write_text("mine")
    built(source, eval_folder)
    assert files(eval_folder) == {**first, "adapter.py": b"mine"}


def assert_refused(source: Path, folder: Path, named: Path) -> None:
    before = sorted(source.parent.rglob("*")), files(source.parent)
    result = build(source, folder)
    assert result.returncode == 1, result.stderr
    assert str(named) in result.stderr
    assert "Traceback" not in result.stderr
    assert (sorted(source.parent.rglob("*")), files(source.parent)) == before


def test_a_folder_that_is_not_a_copy_of_agenteval_is_kept(source: Path, eval_folder: Path) -> None:
    other = eval_folder / "agenteval"
    other.mkdir()
    (other / "notes.txt").write_text("keep me")
    assert_refused(source, eval_folder, named=other)


@pytest.mark.parametrize("inside", [".", "checks/evals", "src"])
def test_an_eval_folder_in_agentevals_own_repository_is_refused(source: Path, inside: str) -> None:
    # `src` already holds src/agenteval, which a build must never replace.
    assert_refused(source, source / inside, named=source / inside)
