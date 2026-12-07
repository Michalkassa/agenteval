"""`workflow:` files: when to run and what must pass (design 6.15)."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import AfterValidator, Field

from agenteval.language.schema.common import NamedChecks, Review, Strict


class When(Strict):
    schedule: str | None = None  # cron, UTC
    manual: bool | None = None
    changes: list[str] | None = None  # path patterns


class Smoke(Strict):
    """Optional quick check: some of the suite's own tests, run first; stop if they fail."""

    tests: list[str] = Field(min_length=1)
    repeats: int = Field(default=1, ge=1)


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
    workflow: str
    when: When | None = None
    agent: str
    user: str | None = None
    run: str
    smoke: Smoke | None = None  # optional
    vary: Vary | None = None  # agent -> config -> model -> list of values
    repeats: int = Field(default=1, ge=1)
    review: Review | None = None
    controls: list[str] = Field(default_factory=list)
    require: NamedChecks = Field(default_factory=dict)
