"""`group:` files: tests nested in groups (design 6.5, 6.6)."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import Discriminator, Field, Tag, model_validator

from agenteval.language.schema.common import NamedChecks, Review, Strict, UseEntry


class Input(Strict):
    message: str | None = None
    files: list[str] | None = None
    context: dict[str, Any] | None = None

    @model_validator(mode="before")
    @classmethod
    def _plain_text_is_message(cls, data: Any) -> Any:
        # A plain line of text alone means the message.
        return {"message": data} if isinstance(data, str) else data


class TestSpec(Strict):
    """One test, always written out in full: there is no `extends` (design 6.5)."""

    __test__ = False  # not a pytest class

    description: str | None = None
    tags: list[str] | None = None
    input: Input | None = None
    expect: NamedChecks | None = None
    held_out: bool = False
    replace_tools: dict[str, str] | None = None
    # Not in the 6.5 table: a test may override the group's defaults (6.6).
    agent: str | None = None
    user: str | None = None
    review: Review | None = None


def _test_or_group(entry: Any) -> str:
    # Under `tests:`, an entry with its own `tests:` is a group; anything else is a test.
    # Tags are in <angle brackets> so error paths can drop them (see schema_problems).
    if isinstance(entry, dict):
        return "<group>" if "tests" in entry else "<test>"
    return "<group>" if isinstance(entry, InnerGroup) else "<test>"


TestOrGroup = Annotated[
    Annotated[TestSpec, Tag("<test>")] | Annotated["InnerGroup", Tag("<group>")],
    Discriminator(_test_or_group),
]


class GroupBody(Strict):
    """Settings that flow down to everything inside a group."""

    description: str | None = None
    use: list[UseEntry] | None = None
    agent: str | None = None
    user: str | None = None
    input: Input | None = None
    expect: NamedChecks | None = None
    review: Review | None = None
    replace_tools: dict[str, str] | None = None
    tests: dict[str, TestOrGroup] = Field(default_factory=dict)


class InnerGroup(GroupBody):
    """A nested group, named by its key."""


class GroupSpec(GroupBody):
    """The top group (a suite)."""

    group: str


GroupBody.model_rebuild()
InnerGroup.model_rebuild()
GroupSpec.model_rebuild()
