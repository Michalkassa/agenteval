"""`group:` files: tests nested in groups (design 6.5, 6.6)."""

from __future__ import annotations

from typing import Any

from pydantic import Field, model_validator

from agenteval.language.schema.common import CheckTree, Review, Strict, UseEntry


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
    expect: CheckTree | None = None
    held_out: bool | None = None
    replace_tools: dict[str, str] | None = None
    agent: str | None = None
    user: str | None = None
    review: Review | None = None


class GroupBody(Strict):
    """Settings that flow down to everything inside a group."""

    description: str | None = None
    use: list[UseEntry] | None = None
    agent: str | None = None
    user: str | None = None
    input: Input | None = None
    expect: CheckTree | None = None
    review: Review | None = None
    replace_tools: dict[str, str] | None = None
    tests: dict[str, TestSpec | InnerGroup] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _split_tests_and_groups(cls, data: Any) -> Any:
        # Under `tests:`, an entry with its own `tests:` is a group; anything else is a test.
        if isinstance(data, dict) and isinstance(data.get("tests"), dict):
            data = dict(data)
            data["tests"] = {
                name: (
                    InnerGroup.model_validate(entry)
                    if isinstance(entry, dict) and "tests" in entry
                    else TestSpec.model_validate(entry)
                )
                for name, entry in data["tests"].items()
            }
        return data


class InnerGroup(GroupBody):
    """A nested group, named by its key."""


class GroupSpec(GroupBody):
    """The top group (a suite)."""

    group: str


GroupBody.model_rebuild()
InnerGroup.model_rebuild()
GroupSpec.model_rebuild()
