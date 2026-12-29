"""The pieces of one run: adapter, user, environment and config (design 4.2, 5).

The pipeline loads the agent and user files a run names (`agent_for`, `user_for`) and
hands them here; `build_parts` gives what `run_one` needs.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agenteval.adapters.base import BaseAdapter
from agenteval.environments.container import ContainerEnvironment
from agenteval.environments.tempdir import SetupError, TempDirEnvironment
from agenteval.language.schema.agent import AgentFile
from agenteval.language.schema.project import JudgeSettings
from agenteval.language.schema.user import UserFile
from agenteval.language.schema.workflow import WorkflowFile
from agenteval.planning.planner import PlannedRun
from agenteval.plugins.protocols import AgentAdapter, UserSimulator
from agenteval.plugins.registry import load_entry
from agenteval.users.llm import LLMUser
from agenteval.users.scripted import ScriptedUser

CONFIG = "agent.config."


class RunSetupError(Exception):
    """A run cannot be set up, and why."""


@dataclass
class RunParts:
    adapter: AgentAdapter
    user: UserSimulator
    env: TempDirEnvironment
    config: dict[str, Any]


def agent_for(planned: PlannedRun, workflow: WorkflowFile) -> str:
    """The agent file a run uses: its control agent, else the test's own, else the workflow's."""
    return planned.control or planned.test.agent or workflow.agent


def user_for(planned: PlannedRun, workflow: WorkflowFile) -> str | None:
    """The user file a run uses: the test's own, else the workflow's."""
    return planned.test.user or workflow.user


def apply_setting(config: dict[str, Any], setting: dict[str, Any]) -> dict[str, Any]:
    """A copy of `config` with each `agent.config.a.b` value set; `config` is unchanged."""
    result = copy.deepcopy(config)
    for path, value in setting.items():
        if not path.startswith(CONFIG) or path == CONFIG:
            raise RunSetupError(f"vary can only set agent → config values, not {path!r}")
        *parents, last = path.removeprefix(CONFIG).split(".")
        target = result
        for name in parents:
            child = target.setdefault(name, {})
            if not isinstance(child, dict):
                raise RunSetupError(
                    f"cannot set {path!r}: {name!r} in the agent's config is not a mapping"
                )
            target = child
        target[last] = value
    return result


def build_parts(
    planned: PlannedRun,
    agent: AgentFile,
    user: UserFile | None,
    project: Path,
    judge: JudgeSettings | None = None,
    agent_root: Path | None = None,
    results: Path | None = None,
) -> RunParts:
    """Everything one run needs. Nothing is started yet. `judge` says which server, and by
    default which model, plays an llm user. A container shows the agent's code in
    `agent_root` (default: the folder above the project) but neither project nor `results`."""
    if user is None:
        raise RunSetupError(
            f"test {planned.test.id} has no user: set `user:` in the workflow or the test"
        )
    cls = load_entry(agent.entry, "adapter")
    if isinstance(cls, type) and issubclass(cls, BaseAdapter):
        adapter: Any = cls(agent.tools, agent.limits)
    elif callable(cls):
        adapter = cls()
    else:
        raise RunSetupError(f"agent {agent.agent}: entry {agent.entry!r} is not a class")
    return RunParts(
        adapter=adapter,
        user=LLMUser(user, judge) if user.type == "llm" else ScriptedUser(user),
        env=_environment(agent, project, agent_root or project.parent, results),
        config=apply_setting(agent.config, planned.setting),
    )


def _environment(
    agent: AgentFile, project: Path, agent_root: Path, results: Path | None
) -> TempDirEnvironment:
    if agent.container is None:
        return TempDirEnvironment(project)
    try:
        ContainerEnvironment.check()
        return ContainerEnvironment(
            project, agent.container, agent_root, results or project / "results"
        )
    except SetupError as e:
        raise RunSetupError(f"agent {agent.agent}: {e}") from None
