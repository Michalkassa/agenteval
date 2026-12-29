"""Setting up one run's adapter, user and environment (design 4.2, 5)."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from agenteval.core.types import Test
from agenteval.environments.tempdir import TempDirEnvironment
from agenteval.language.schema.agent import AgentFile
from agenteval.language.schema.project import JudgeSettings
from agenteval.language.schema.user import UserFile
from agenteval.language.schema.workflow import WorkflowFile
from agenteval.planning.planner import PlannedRun
from agenteval.running.setup import RunSetupError, agent_for, apply_setting, build_parts, user_for
from agenteval.users.llm import LLMUser
from agenteval.users.scripted import ScriptedUser

ADAPTER = """
from agenteval.adapters.base import BaseAdapter

class Adapter(BaseAdapter):
    def connect(self, env, config):
        self.config = config
    def respond(self, message):
        return []
    def disconnect(self):
        pass
"""
AGENT = AgentFile.model_validate(
    {
        "agent": "stats",
        "entry": "python:setup_adapter:Adapter",
        "tools": {"read_file": "fs_read"},
        "config": {"model": "q4", "reviewer": {"on": True}},
        "limits": {"max_steps": 5},
    }
)
USER = UserFile.model_validate(
    {"user": "u", "replies": {"r": {"when": {"actor": "agent"}, "reply": "ok"}}}
)
WORKFLOW = WorkflowFile.model_validate(
    {"workflow": "w", "agent": "agents/stats", "user": "users/u", "run": "suites/s"}
)


def planned(setting: dict[str, Any] | None = None, **test: Any) -> PlannedRun:
    return PlannedRun(
        Test(id="t", message="m", files=[], context={}, checks={}, **test), setting or {}, 0, 7
    )


@pytest.fixture(autouse=True)
def adapter_module(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    (tmp_path / "setup_adapter.py").write_text(ADAPTER)
    monkeypatch.syspath_prepend(str(tmp_path))
    yield
    sys.modules.pop("setup_adapter", None)


def test_the_parts_of_one_run(tmp_path: Path) -> None:
    parts = build_parts(planned({"agent.config.model": "q8"}), AGENT, USER, tmp_path)
    assert parts.config == {"model": "q8", "reviewer": {"on": True}}
    assert AGENT.config["model"] == "q4"  # the agent file is unchanged
    assert parts.adapter.tools == {"read_file": "fs_read"}  # type: ignore[attr-defined]
    assert parts.adapter.limits.max_steps == 5  # type: ignore[attr-defined]
    assert parts.env.source_root == tmp_path.resolve()
    assert parts.user.next_message(planned().test, []) == "m"


def test_settings_go_into_nested_config() -> None:
    config = {"reviewer": {"on": True}}
    assert apply_setting(
        config, {"agent.config.reviewer.model": "q8", "agent.config.temperature": 0.2}
    ) == {
        "reviewer": {"on": True, "model": "q8"},
        "temperature": 0.2,
    }
    assert config == {"reviewer": {"on": True}}


@pytest.mark.parametrize(
    ("setting", "message"),
    [
        (
            {"agent.limits.max_steps": 3},
            "vary can only set agent → config values, not 'agent.limits.max_steps'",
        ),
        (
            {"agent.config.model.size": 8},
            "cannot set 'agent.config.model.size': 'model' in the agent's config is not a mapping",
        ),
    ],
)
def test_settings_that_cannot_be_applied(setting: dict[str, Any], message: str) -> None:
    with pytest.raises(RunSetupError, match=message):
        apply_setting({"model": "q4"}, setting)


def test_which_agent_and_user_a_run_uses() -> None:
    assert (agent_for(planned(), WORKFLOW), user_for(planned(), WORKFLOW)) == (
        "agents/stats",
        "users/u",
    )
    own = planned(agent="agents/other", user="users/strict")
    assert (agent_for(own, WORKFLOW), user_for(own, WORKFLOW)) == ("agents/other", "users/strict")
    control = PlannedRun(own.test, {}, 0, 7, control="agents/broken")
    assert agent_for(control, WORKFLOW) == "agents/broken"


def test_no_user_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(RunSetupError, match="test t has no user"):
        build_parts(planned(), AGENT, None, tmp_path)


def test_the_user_file_s_type_decides_who_plays_the_user(tmp_path: Path) -> None:
    llm = UserFile.model_validate({"user": "p", "type": "llm", "persona": "a busy analyst"})
    judge = JudgeSettings(model="llama3.1:8b")
    assert isinstance(build_parts(planned(), AGENT, llm, tmp_path, judge).user, LLMUser)
    assert isinstance(build_parts(planned(), AGENT, llm, tmp_path).user, LLMUser)
    assert isinstance(build_parts(planned(), AGENT, USER, tmp_path, judge).user, ScriptedUser)


def contained(**container: Any) -> AgentFile:
    return AgentFile.model_validate(
        {"agent": "a", "entry": AGENT.entry, "container": {"image": "alpine:3", **container}}
    )


def test_without_a_container_the_run_gets_a_temp_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", "")  # Docker isn't needed
    parts = build_parts(planned(), AGENT, USER, tmp_path, None, tmp_path, tmp_path / "results")
    assert type(parts.env) is TempDirEnvironment


def test_a_container_hides_the_project_folder_from_its_parent_by_default(
    docker: None, tmp_path: Path
) -> None:
    project = tmp_path.resolve() / "eval"
    (project / "results").mkdir(parents=True)
    env = build_parts(planned(), contained(), USER, project).env
    try:
        env.reset(planned().test)
        command = env.command(["ls", str(project.parent), str(project)])
        listed = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)
    finally:
        env.cleanup()
    assert "setup_adapter.py" in listed.stdout  # the agent's code is there
    assert "results" not in listed.stdout and listed.returncode == 0


def test_a_container_without_docker_installed_is_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "bin").mkdir()
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    with pytest.raises(RunSetupError, match="Docker"):
        build_parts(planned(), contained(), USER, tmp_path / "eval")


def test_a_container_without_docker_running_is_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = tmp_path / "bin" / "docker"
    fake.parent.mkdir()
    fake.write_text("#!/bin/sh\necho 'cannot connect to the daemon' >&2\nexit 1\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", str(fake.parent))
    with pytest.raises(RunSetupError, match="Docker"):
        build_parts(planned(), contained(), USER, tmp_path / "eval")
