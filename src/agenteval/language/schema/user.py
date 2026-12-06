"""`user:` files: who plays the human (design 6.14)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from agenteval.language.schema.common import Strict


class Reply(Strict):
    when: dict[str, Any]  # an event pattern
    reply: str


class UserFile(Strict):
    user: str
    type: Literal["scripted", "llm"] = "scripted"
    replies: dict[str, Reply] = Field(default_factory=dict)  # matched in order
    persona: str | None = None  # for llm users
    model: str | None = None
    max_turns: int | None = None
