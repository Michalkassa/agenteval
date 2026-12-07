"""`user:` files: who plays the human (design 6.14)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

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
    max_turns: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _persona_only_for_llm(self) -> UserFile:
        if self.type == "llm" and not self.persona:
            raise ValueError("an llm user needs a persona: who it plays and how it behaves")
        if self.type == "scripted" and (self.persona or self.model):
            raise ValueError("persona and model are for llm users; a scripted user uses replies")
        return self
