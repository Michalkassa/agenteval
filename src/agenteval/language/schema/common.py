"""Shared schema pieces."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

CheckTree = dict[str, Any]  # named checks, validated later by the expander


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class UseFile(Strict):
    file: str
    as_: str | None = Field(default=None, alias="as")


UseEntry = str | UseFile


class Review(Strict):
    """Human review settings (design 8)."""

    sample: float | None = None  # default 0.1
    always: list[str] | None = None  # default ["failed"]
    reviewers: int | None = None
    blind: bool | None = None
    deadline: str | None = None  # default 48h


class Limits(Strict):
    max_steps: int | None = None
    max_tokens: int | None = None
    max_seconds: float | None = None


Severity = Literal["critical", "major", "minor"]
