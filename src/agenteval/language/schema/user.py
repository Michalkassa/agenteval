"""`user:` files: who plays the human (design 6.14)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from agenteval.language.schema.common import Strict


class Reply(Strict):
    """One scripted reply."""

    when: dict[str, Any]
    """An event pattern; the first reply whose pattern matches is used."""
    reply: str
    """What the user says."""


class UserFile(Strict):
    """Who plays the human (design 6.14)."""

    user: str
    """Name."""
    type: Literal["scripted", "llm"] = "scripted"
    """`scripted` (repeatable) or `llm` (more realistic, adds variance)."""
    replies: dict[str, Reply] = Field(default_factory=dict)
    """Named replies, each with `when` and `reply`; matched in order."""
    persona: str | None = None
    """For `llm` users: who the user is and how they behave."""
    model: str | None = None
    """For `llm` users: the model that plays the user."""
    max_turns: int | None = Field(default=None, ge=1)
    """Ends long conversations."""

    @model_validator(mode="after")
    def _persona_only_for_llm(self) -> UserFile:
        if self.type == "llm" and not self.persona:
            raise ValueError("an llm user needs a persona: who it plays and how it behaves")
        if self.type == "scripted" and (self.persona or self.model):
            raise ValueError("persona and model are for llm users; a scripted user uses replies")
        return self
