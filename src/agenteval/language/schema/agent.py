"""`agent:` files: how to talk to the system under test (design 6.13)."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from agenteval.language.schema.common import Limits, Strict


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
    limits: Limits | None = None
    """`max_steps`, `max_tokens`, `max_seconds`."""
