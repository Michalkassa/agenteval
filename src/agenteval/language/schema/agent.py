"""`agent:` files: how to talk to the system under test (design 6.13)."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from agenteval.language.schema.common import Limits, Strict


class AgentFile(Strict):
    agent: str
    entry: str = Field(pattern=r"^python:[A-Za-z_][\w.]*:[A-Za-z_]\w*$")  # python:module:Class
    tools: dict[str, str] = Field(default_factory=dict)  # test-side name -> agent's own name
    config: dict[str, Any] = Field(default_factory=dict)  # `vary` can override any of it
    limits: Limits | None = None
