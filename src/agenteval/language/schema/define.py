"""`define:` files: your own words (design 6.11)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from agenteval.language.schema.common import Severity, Strict

ParamType = Literal["text", "number", "list", "check", "matcher", "event", "subject"]


class Examples(Strict):
    """Recorded runs this word must pass and fail; run as self-tests by `agenteval validate`."""

    with_: dict[str, Any] | None = Field(default=None, alias="with")
    """The arguments the word is given for its examples, one per param."""
    pass_: list[str] = Field(default_factory=list, alias="pass")
    """Traces on which the word must hold."""
    fail: list[str] = Field(default_factory=list)
    """Traces on which the word must not hold; one that passes means the word is too loose."""


class Definition(Strict):
    """A word: a name for a check, matcher, subject or event, built from other words."""

    is_: Literal["check", "matcher", "subject", "event"] = Field(default="check", alias="is")
    """What the name stands for."""
    description: str | None = None
    """One line; becomes the generated documentation."""
    params: dict[str, ParamType] = Field(default_factory=dict)
    """Named arguments, each with a type."""
    body: Any
    """The expansion. The only place `$` appears: `$name` stands for the argument given."""
    examples: Examples | None = None
    """`pass` and `fail` lists of recorded runs."""
    dimension: str | None = None
    """Default dimension for checks using this word (design 7)."""
    severity: Severity | None = None
    """Default severity for checks using this word."""


class DefineFile(Strict):
    """Your own words, built from the grammar or from other words (design 6.11)."""

    define: dict[str, Definition]
    """Named words."""
