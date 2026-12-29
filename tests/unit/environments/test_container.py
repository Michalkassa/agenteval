"""An agent in a Docker container can't see its tests or past results (design 9.6, #144, #37).

Tests that take the `docker` fixture start real containers; they are skipped without Docker.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from agenteval.core.types import Test
from agenteval.environments.container import ContainerEnvironment
from agenteval.environments.tempdir import SetupError
from agenteval.language.schema.agent import ContainerSettings

IMAGE = "alpine:3"
SECRET = "the-answer-is-42"
NAMED, UNNAMED = "AGENT_TEST_KEY", "AGENT_TEST_OTHER"


def make_repo(root: Path) -> Path:
    """An agent's repository, with SECRET in every file the agent must not read."""
    for name in ("eval/suites/answers.yaml", "eval/results/r.jsonl", "results/r.jsonl", ".git/x"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(SECRET)
    (root / "agent.py").write_text("the agent's code\n")
    (root / "eval" / "task.txt").write_text("the task\n")
    return root


def environment(
    repo: Path, agent_root: Path | None = None, **settings: Any
) -> ContainerEnvironment:
    container = ContainerSettings.model_validate({"image": IMAGE, **settings})
    return ContainerEnvironment(repo / "eval", container, agent_root or repo, repo / "results")


def start(env: ContainerEnvironment) -> None:
    env.reset(Test(id="t", message="go", files=[Path("task.txt")], context={}, checks={}))


def inside(env: ContainerEnvironment, script: str) -> subprocess.CompletedProcess[str]:
    """Runs a shell script the way an adapter runs its agent."""
    command = env.command(["sh", "-c", script])
    return subprocess.run(
        command, cwd=env.workdir, capture_output=True, text=True, timeout=60, check=False
    )


def containers(repo: Path) -> list[str]:
    """The agenteval containers, running or not, that mount `repo`: only this test's own."""
    filters = ["--filter", "label=agenteval", "--filter", f"volume={repo}"]
    done = subprocess.run(
        ["docker", "ps", "-aq", *filters], capture_output=True, text=True, check=True
    )
    return done.stdout.split()


def fake_docker(folder: Path, monkeypatch: pytest.MonkeyPatch, script: str) -> None:
    """Puts a stand-in `docker` command alone on the PATH."""
    folder.mkdir()
    (folder / "docker").write_text(f"#!/bin/sh\n{script}\n")
    (folder / "docker").chmod(0o755)
    monkeypatch.setenv("PATH", str(folder))


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return make_repo(tmp_path.resolve() / "repo")


@pytest.fixture
def temp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty folder that runs' folders are made in, to see that none is left behind."""
    (tmp_path / "temp").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "temp"))
    return tmp_path / "temp"


@pytest.fixture(scope="module")
def box(docker: None, tmp_path_factory: pytest.TempPathFactory) -> Iterator[ContainerEnvironment]:
    """One started container for the tests that only look around in it."""
    env = environment(make_repo(tmp_path_factory.mktemp("box").resolve() / "repo"), env=[NAMED])
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv(NAMED, "named-value")
        patch.setenv(UNNAMED, "unnamed-value")
        try:
            start(env)
            yield env
        finally:
            env.cleanup()


def test_a_command_runs_in_the_runs_folder_at_the_same_path(box: ContainerEnvironment) -> None:
    assert box.workdir is not None and box.workdir == box.workdir.resolve()
    assert inside(box, "pwd; cat task.txt").stdout == f"{box.workdir}\nthe task\n"


def test_a_command_gets_its_arguments_and_stdin_unchanged(box: ContainerEnvironment) -> None:
    script = 'cat; printf "%s" "$1"; echo oops >&2; exit 3'
    argument = 'it\'s "$HOME"\n*'
    command = box.command(["sh", "-c", script, "sh", argument])
    done = subprocess.run(command, input=b"typed\n", capture_output=True, timeout=60, check=False)
    assert done.stdout == b"typed\n" + argument.encode()
    assert (done.stderr, done.returncode) == (b"oops\n", 3)


def test_the_agents_code_can_be_read(box: ContainerEnvironment) -> None:
    code = box.source_root.parent / "agent.py"
    assert inside(box, f"cat {code}").stdout == "the agent's code\n"


@pytest.mark.parametrize("hidden", ["eval", "results", ".git"])
def test_tests_results_and_history_look_empty(box: ContainerEnvironment, hidden: str) -> None:
    folder = box.source_root.parent / hidden
    assert (folder.is_dir(), any(folder.iterdir())) == (True, True)  # it is there on the host
    listed = inside(box, f"ls -A {folder}")
    assert (listed.stdout, listed.returncode) == ("", 0)


def test_no_file_in_the_repository_shows_a_secret(box: ContainerEnvironment) -> None:
    repo = box.source_root.parent
    assert inside(box, f"grep -rl agent {repo}").stdout == f"{repo}/agent.py\n"
    assert inside(box, f"grep -r {SECRET} {repo}").stdout == ""


@pytest.mark.parametrize("folder", ["", "eval", "results", ".git", "/var/tmp"])
def test_only_the_runs_folder_and_tmp_can_be_written(
    box: ContainerEnvironment, folder: str
) -> None:
    assert inside(box, "echo x > /tmp/x && cat /tmp/x").stdout == "x\n"
    target = box.source_root.parent / folder / "written"
    assert inside(box, f"echo x > {target}").returncode != 0
    assert not target.exists()


def test_only_named_variables_are_visible(box: ContainerEnvironment) -> None:
    seen = inside(box, "env").stdout
    assert f"{NAMED}=named-value" in seen.splitlines()
    assert UNNAMED not in seen and "unnamed-value" not in seen


def test_there_is_no_network_by_default(box: ContainerEnvironment) -> None:
    routes = inside(box, "ip route")
    assert (routes.stdout, routes.returncode) == ("", 0)


def test_what_the_agent_writes_is_seen_and_belongs_to_the_host_user(
    box: ContainerEnvironment,
) -> None:
    done = inside(box, """mkdir -p out; echo hi > out/a.txt; echo '{"n": 1}' > state.json; id -u""")
    assert done.stdout == f"{os.getuid()}\n"
    assert box.read_files()["out/a.txt"] == b"hi\n"
    assert box.snapshot() == {"n": 1}
    assert box.workdir is not None
    assert (box.workdir / "out" / "a.txt").stat().st_uid == os.getuid()
    shutil.rmtree(box.workdir / "out")


def test_network_true_gives_a_network(docker: None, repo: Path) -> None:
    env = environment(repo, network=True)
    try:
        start(env)
        assert "default" in inside(env, "ip route").stdout
    finally:
        env.cleanup()


def test_a_worktrees_git_file_cannot_be_read(docker: None, repo: Path) -> None:
    shutil.rmtree(repo / ".git")
    (repo / ".git").write_text(f"gitdir: /{SECRET}\n")
    env = environment(repo)
    try:
        start(env)
        assert inside(env, f"cat {repo}/agent.py").returncode == 0
        assert SECRET not in inside(env, f"cat {repo}/.git").stdout
    finally:
        env.cleanup()


def test_a_repository_without_git_or_results_yet_works(docker: None, repo: Path) -> None:
    shutil.rmtree(repo / ".git")
    shutil.rmtree(repo / "results")
    env = environment(repo)
    try:
        start(env)
        assert inside(env, f"cat {repo}/agent.py").stdout == "the agent's code\n"
    finally:
        env.cleanup()


def test_an_agent_in_a_folder_inside_eval_sees_only_that_folder(docker: None, repo: Path) -> None:
    agent = repo / "eval" / "agent"
    agent.mkdir()
    (agent / "stub.py").write_text("stub\n")
    env = environment(repo, agent_root=agent)
    try:
        start(env)
        assert inside(env, f"cat {agent}/stub.py").stdout == "stub\n"
        assert inside(env, f"grep -r {SECRET} {repo}").stdout == ""
        assert inside(env, f"cat {repo}/eval/suites/answers.yaml").returncode != 0
    finally:
        env.cleanup()


def test_reset_replaces_the_container_and_cleanup_removes_it(docker: None, repo: Path) -> None:
    env = environment(repo)
    try:
        start(env)
        first, folder = containers(repo), env.workdir
        assert folder is not None and len(first) == 1
        inside(env, "echo x > /tmp/kept")
        start(env)
        second, new_folder = containers(repo), env.workdir
        assert len(second) == 1 and second != first
        assert not folder.exists() and new_folder is not None
        assert inside(env, "ls /tmp/kept").returncode != 0
        env.cleanup()
        assert containers(repo) == [] and not new_folder.exists()
        env.cleanup()  # a second time does nothing
    finally:
        env.cleanup()


def test_an_image_docker_refuses_leaves_nothing_behind(
    docker: None, repo: Path, temp: Path
) -> None:
    env = environment(repo, image="agenteval/NoSuchImage")  # refused without asking a registry
    with pytest.raises(SetupError, match="must be lowercase"):
        start(env)
    assert containers(repo) == [] and list(temp.iterdir()) == []


def test_a_long_docker_error_is_cut(
    repo: Path, temp: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_docker(tmp_path / "bin", monkeypatch, f"echo {'~' * 1000} >&2; exit 125")
    with pytest.raises(SetupError) as raised:
        start(environment(repo))
    assert 0 < str(raised.value).count("~") <= 300
    assert list(temp.iterdir()) == []


def test_a_variable_that_is_not_set_is_named(
    repo: Path, temp: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_docker(tmp_path / "bin", monkeypatch, "exit 0")
    monkeypatch.delenv(NAMED, raising=False)
    with pytest.raises(SetupError, match=NAMED):
        start(environment(repo, env=[NAMED]))
    assert list(temp.iterdir()) == []


def test_the_eval_folder_cannot_be_the_agents_code(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_docker(tmp_path / "bin", monkeypatch, "exit 0")
    with pytest.raises(SetupError, match=r"agent_root.*outside the eval folder"):
        start(environment(repo, agent_root=repo / "eval"))


def test_a_command_before_reset_is_an_error(repo: Path) -> None:
    with pytest.raises(SetupError):
        environment(repo).command(["true"])
