"""`project:` files: `agenteval.yaml`, which marks an agent's eval folder (design 4.3)."""

from __future__ import annotations

from agenteval.language.schema.common import Strict

PROJECT_FILE = "agenteval.yaml"


class ProjectFile(Strict):
    """Marks the project folder, usually the `eval/` folder in an agent's repository (design 4.3)."""

    project: str
    """Name."""
    agent_root: str = ".."
    """The agent's repository, from this folder; put on the Python path for the adapter."""
    results: str = "results"
    """Where results go, from this folder."""
    canary: str | None = None
    """A random marker planted in the tests and results. A run whose trace or files hold
    it read them, and is marked contaminated (design 9.6). `agenteval init` writes one."""
