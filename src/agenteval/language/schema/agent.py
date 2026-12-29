"""`agent:` files: how to talk to the system under test (design 6.13)."""

from __future__ import annotations

from typing import Any

from pydantic import Field, field_validator
from pydantic_core import PydanticCustomError

from agenteval.language.schema.common import AS_WRITTEN, VARIABLE_NAME, Limits, Strict


class ContainerSettings(Strict):
    """The Docker container the agent runs in, where it cannot see its tests (design 9.6)."""

    image: str
    """The Docker image, holding what the agent needs to run."""
    show: list[str] | None = None
    """The only files and folders of the agent's repository that the container sees, from
    `agent_root`. Default: all of it but the eval folder, the results and `.git`."""
    network: bool = False
    """Whether the agent can reach the network, such as a model server."""
    env: list[str] = Field(default_factory=list)
    """Environment variables of this machine that the agent may see, by name; never values."""

    @field_validator("env")
    @classmethod
    def _variable_names(cls, names: list[str]) -> list[str]:
        if not all(VARIABLE_NAME.match(name) for name in names):
            # Never echo the value: it may be a key pasted by mistake.
            raise PydanticCustomError(
                AS_WRITTEN,
                "env lists names of environment variables, such as OPENAI_API_KEY, "
                "not their values.",
            )
        return names


class AgentFile(Strict):
    """How to talk to the system under test (design 6.13)."""

    agent: str
    """Name."""
    entry: str = Field(pattern=r"^python:[A-Za-z_][\w.]*:[A-Za-z_]\w*$")
    """The Python adapter, `python:module:Class`."""
    tools: dict[str, str] = Field(default_factory=dict)
    """Test-side tool names mapped to the agent's own names, so tests stay portable."""
    config: dict[str, Any] = Field(default_factory=dict)
    """Handed to the adapter; `vary` can override any of it."""
    container: ContainerSettings | None = None
    """Runs the agent in a Docker container that cannot see its tests."""
    limits: Limits | None = None
    """`max_steps`, `max_tokens`, `max_seconds`."""
