"""`define:` files: your own words (design 6.11)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from agenteval.language.schema.common import Severity, Strict

ParamType = Literal["text", "number", "list", "check", "matcher", "event", "subject"]


class Examples(Strict):
    pass_: list[str] = Field(default_factory=list, alias="pass")
    fail: list[str] = Field(default_factory=list)


class Definition(Strict):
    is_: Literal["check", "matcher", "subject", "event"] = Field(default="check", alias="is")
    description: str | None = None
    params: dict[str, ParamType] = Field(default_factory=dict)
    body: Any  # required: the expansion, a check, matcher, subject or event
    examples: Examples | None = None
    # Scoring defaults a word can carry (6.12)
    dimension: str | None = None
    severity: Severity | None = None


class DefineFile(Strict):
    define: dict[str, Definition]
