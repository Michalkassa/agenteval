"""`workflow:` files: when to run and what must pass (design 6.15)."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from agenteval.language.schema.common import CheckTree, Review, Strict


class When(Strict):
    schedule: str | None = None  # cron, UTC
    manual: bool | None = None
    changes: list[str] | None = None  # path patterns


class Smoke(Strict):
    """Optional quick check: some of the suite's own tests, run first; stop if they fail."""

    tests: list[str]
    repeats: int = 1


class WorkflowFile(Strict):
    workflow: str
    when: When | None = None
    agent: str
    user: str | None = None
    run: str
    smoke: Smoke | None = None  # optional
    vary: dict[str, Any] | None = None  # agent -> config -> model -> list of values
    repeats: int = 1
    review: Review | None = None
    controls: list[str] = Field(default_factory=list)
    require: CheckTree = Field(default_factory=dict)
