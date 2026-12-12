"""The run record: exactly what was run (design 9.5).

Every run stores the agent's commit, model name, config, adapter version, seed and
agenteval's version, so a result can always be traced back and repeated.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from agenteval import __version__
from agenteval.core.types import RunRecord


def make_record(agent_root: Path, config: dict[str, Any], adapter: object, seed: int) -> RunRecord:
    """The record for one run. `config` is the agent file's config with any `vary` applied."""
    model = config.get("model")
    version = getattr(adapter, "version", None)
    tools_from = getattr(adapter, "tools_from", None)
    return RunRecord(
        agent_commit=agent_commit(agent_root),
        model=str(model) if model is not None else None,
        config=dict(config),
        adapter_version=str(version) if version is not None else None,
        seed=seed,
        framework_version=__version__,
        tools_from=str(tools_from) if tools_from is not None else None,
    )


def agent_commit(agent_root: Path) -> str | None:
    """The agent's git commit, with `+dirty` when it has uncommitted changes; None
    when the agent is not in a git repository or git is not installed."""
    head = _git(agent_root, "rev-parse", "HEAD")
    if head is None:
        return None
    changes = _git(agent_root, "status", "--porcelain", "--untracked-files=no")
    return head + ("+dirty" if changes else "")


def _git(folder: Path, *args: str) -> str | None:
    try:
        done = subprocess.run(
            ["git", "-C", str(folder), *args],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None
