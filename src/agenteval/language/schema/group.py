"""`group:` files: tests nested in groups (design 6.5, 6.6)."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import ConfigDict, Discriminator, Field, GetJsonSchemaHandler, Tag, model_validator
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import CoreSchema

from agenteval.language.schema.common import NamedChecks, Review, Strict, UseEntry


class Input(Strict):
    """What the agent is given. A plain line of text alone means the message."""

    message: str | None = None
    """The first message to the agent."""
    files: list[str] | None = None
    """Copied into a fresh environment before every run."""
    context: dict[str, Any] | None = None
    """Extra data handed to the adapter."""

    @classmethod
    def __get_pydantic_json_schema__(
        cls, core_schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        # Editors should accept the plain-text form too (see _plain_text_is_message).
        schema = handler(core_schema)
        return {"anyOf": [{"type": "string", "description": "The message."}, schema]}

    @model_validator(mode="before")
    @classmethod
    def _plain_text_is_message(cls, data: Any) -> Any:
        # A plain line of text alone means the message.
        return {"message": data} if isinstance(data, str) else data


class TestSpec(Strict):
    """One test, always written out in full: there is no `extends` (design 6.5)."""

    __test__ = False  # not a pytest class

    description: str | None = None
    """One line, shown in reports and generated docs."""
    tags: list[str] | None = None
    """Words to filter with `--tags`."""
    input: Input | None = None
    """`message`, `files`, `context`; a plain line of text alone means the message."""
    expect: NamedChecks | None = None
    """Named checks; all must hold, unless combined otherwise."""
    held_out: bool = False
    """Kept back for final results only (design 9.1)."""
    replace_tools: dict[str, str] | None = None
    """Test tool name -> fake tool, for this test."""
    # Not in the 6.5 table: a test may override the group's defaults (6.6).
    agent: str | None = None
    """The agent file, instead of the group's."""
    user: str | None = None
    """The simulated user file, instead of the group's."""
    review: Review | None = None
    """Human review settings, instead of the group's."""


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
    """One line, shown in reports and generated docs."""
    use: list[UseEntry] | None = None
    """Libraries of words: `std` or local files."""
    agent: str | None = None
    """Default agent file for the tests inside."""
    user: str | None = None
    """Default simulated user file for the tests inside."""
    input: Input | None = None
    """Shared input, such as data files."""
    expect: NamedChecks | None = None
    """Checks every test inside must also pass."""
    review: Review | None = None
    """Human review defaults."""
    replace_tools: dict[str, str] | None = None
    """Fake tools for everything inside."""
    tests: dict[str, TestOrGroup] = Field(default_factory=dict)
    """Named tests and groups. An entry with its own `tests:` is a group."""


class InnerGroup(GroupBody):
    """A nested group, named by its key."""

    # In the JSON Schema a group must have `tests`, so editors can tell it from a test.
    model_config = ConfigDict(json_schema_extra={"required": ["tests"]})


class GroupSpec(GroupBody):
    """The top group (a suite)."""

    group: str
    """The top group's name (inner groups are named by their key)."""


GroupBody.model_rebuild()
InnerGroup.model_rebuild()
GroupSpec.model_rebuild()
