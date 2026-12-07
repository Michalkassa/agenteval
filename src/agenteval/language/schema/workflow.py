"""`workflow:` files: when to run and what must pass (design 6.15)."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import AfterValidator, Field

from agenteval.language.schema.common import NamedChecks, Review, Strict


class When(Strict):
    """When the workflow runs."""

    schedule: str | None = None
    """A cron expression, in UTC."""
    manual: bool | None = None
    """Can be started by hand."""
    changes: list[str] | None = None
    """Path patterns; runs when a matching file changes."""


class Smoke(Strict):
    """Optional quick check: some of the suite's own tests, run first; stop if they fail."""

    tests: list[str] = Field(min_length=1)
    """Names of the suite's own tests to run first."""
    repeats: int = Field(default=1, ge=1)
    """Runs per smoke test."""


def _check_vary(tree: dict[str, Any]) -> dict[str, Any]:
    """Settings nest as mappings (agent -> config -> model) and end in lists of values."""

    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            if not node:
                raise ValueError(f"vary.{path} is empty")
            for key, value in node.items():
                walk(value, f"{path}.{key}" if path else str(key))
        elif isinstance(node, list):
            if not node:
                raise ValueError(f"vary.{path} lists no values")
        else:
            raise ValueError(  # noqa: TRY004  pydantic reports only ValueError
                f"vary.{path} must list the values to compare, one per line starting with '- '"
            )

    walk(tree, "")
    return tree


Vary = Annotated[dict[str, Any], AfterValidator(_check_vary)]


class WorkflowFile(Strict):
    """When to run and what must pass (design 6.15)."""

    workflow: str
    """Name."""
    when: When | None = None
    """`schedule` (cron, UTC), `manual`, `changes` (path patterns)."""
    agent: str
    """The agent file to test."""
    user: str | None = None
    """The simulated user file."""
    run: str
    """The group of tests to run."""
    smoke: Smoke | None = None
    """Optional: a few of the suite's tests to run first; stop if they fail."""
    vary: Vary | None = None
    """Agent settings to compare, one run per combination (`agent` -> `config` -> `model`)."""
    repeats: int = Field(default=1, ge=1)
    """Runs per test."""
    review: Review | None = None
    """Human review defaults."""
    controls: list[str] = Field(default_factory=list)
    """Deliberately broken agents that must fail."""
    require: NamedChecks = Field(default_factory=dict)
    """Named pass rules on metrics, using the same matchers."""
