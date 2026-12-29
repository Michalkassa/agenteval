"""`container: show:` names the only parts of the agent's repository its container sees (9.6).

Tests that take the `docker` fixture start real containers; they are skipped without Docker.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from agenteval.environments.container import ContainerEnvironment
from agenteval.environments.tempdir import SetupError
from unit.environments.test_container import (
    SECRET,
    environment,
    fake_docker,
    inside,
    make_repo,
    start,
)
from unit.language.schema.test_agent_container import problems

SHOW = ["agent.py", "lib", "tools/fs.py"]


def make_agent(root: Path) -> Path:
    """`make_repo`, with SECRET also in the files that SHOW leaves out."""
    make_repo(root)
    for name in ("lib/a.py", "tools/fs.py", "tools/other.py", "tests/test_a.py", "README.md"):
        (root / name).parent.mkdir(exist_ok=True)
        (root / name).write_text(f"{name}\n" if name in ("lib/a.py", "tools/fs.py") else SECRET)
    (root / "lib" / "link").symlink_to("../README.md")
    return root


@pytest.fixture(scope="module")
def box(docker: None, tmp_path_factory: pytest.TempPathFactory) -> Iterator[ContainerEnvironment]:
    """One started container that shows only SHOW."""
    env = environment(make_agent(tmp_path_factory.mktemp("show").resolve() / "repo"), show=SHOW)
    try:
        start(env)
        yield env
    finally:
        env.cleanup()


@pytest.mark.parametrize(
    ("folder", "names"), [("", ["agent.py", "lib", "tools"]), ("tools", ["fs.py"])]
)
def test_only_the_listed_names_exist(
    box: ContainerEnvironment, folder: str, names: list[str]
) -> None:
    listed = inside(box, f"ls -A {box.agent_root / folder}")
    assert sorted(listed.stdout.split()) == names


def test_listed_files_are_read_at_their_host_paths(box: ContainerEnvironment) -> None:
    repo = box.agent_root
    shown = inside(box, f"cat {repo}/agent.py {repo}/lib/a.py {repo}/tools/fs.py")
    assert shown.stdout == "the agent's code\nlib/a.py\ntools/fs.py\n"


def test_a_link_in_a_listed_folder_does_not_reach_a_hidden_file(box: ContainerEnvironment) -> None:
    link = box.agent_root / "lib" / "link"
    assert link.read_text() == SECRET  # it can be read on the host
    assert inside(box, f"cat {box.agent_root}/lib/a.py").returncode == 0
    read = inside(box, f"cat {link}")
    assert (read.stdout, read.returncode != 0) == ("", True)


@pytest.mark.parametrize("name", ["agent.py", "tools/fs.py", "lib/new", "new"])
def test_only_the_runs_folder_can_be_written(box: ContainerEnvironment, name: str) -> None:
    assert inside(box, "echo x > made && cat made").stdout == "x\n"
    assert inside(box, f"echo x >> {box.agent_root / name}").returncode != 0


@pytest.mark.parametrize(
    "entry",
    [
        *("missing.py", "{repo}/agent.py", "../outside", "lib/../../outside"),
        *("eval", "results", ".git", "eval/task.txt", "results/r.jsonl", ".git/x", "lib/../eval"),
        *(".", "to-eval", "to-a-test", "to-results", "to-git", "to-outside", "to-repo"),
    ],
)
def test_an_entry_that_cannot_be_shown_is_refused_before_a_container_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entry: str
) -> None:
    repo = make_agent(tmp_path.resolve() / "repo")
    (tmp_path / "outside").write_text("outside\n")
    links = {"eval": "eval", "a-test": "eval/suites/answers.yaml", "results": "results"}
    for name, target in {**links, "git": ".git", "outside": "../outside", "repo": "."}.items():
        (repo / f"to-{name}").symlink_to(target)
    entry = entry.format(repo=repo)
    fake_docker(tmp_path / "bin", monkeypatch, f'echo "$1" >> {tmp_path}/calls')
    with pytest.raises(SetupError) as raised:
        start(environment(repo, show=["agent.py", entry]))
    start_of_message, _, rest = str(raised.value).partition("container → show: ")
    assert start_of_message == "" and entry in rest
    assert not (tmp_path / "calls").exists()


def test_a_folder_that_contains_the_eval_folder_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = make_agent(tmp_path.resolve() / "repo")
    fake_docker(tmp_path / "bin", monkeypatch, "exit 0")
    with pytest.raises(SetupError, match=r"^container → show: .*repo"):
        start(environment(repo, agent_root=repo.parent, show=["repo"]))


def test_a_list_of_paths_is_accepted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    show = "container:\n  image: x\n  show:\n    - agent.py\n    - tools/fs.py\n"
    assert problems(tmp_path, monkeypatch, show) == []


@pytest.mark.parametrize("show", ["lib", "\n    - 3", "\n    lib: x"])
def test_show_must_be_a_list_of_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, show: str
) -> None:
    [problem] = problems(tmp_path, monkeypatch, f"container:\n  image: x\n  show: {show}\n")
    assert str(problem.location.field).startswith("container.show")
    assert "not a keyword" not in problem.message
