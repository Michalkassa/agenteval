"""Shared schema pieces."""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    Tag,
    ValidatorFunctionWrapHandler,
    WrapValidator,
    field_validator,
    model_validator,
)

from agenteval.errors import did_you_mean

Severity = Literal["critical", "major", "minor"]
# What `review: always:` can name: a check's outcome on a run, or its severity.
REVIEW_ALWAYS = ("failed", "error", "passed", "critical", "major", "minor")

# The kind of a validation error whose message is shown exactly as written, with nothing
# from the value quoted (see schema_problems).
AS_WRITTEN = "as_written"
VARIABLE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\Z")

# A duration such as 30m, 48h or 7d.
Duration = Annotated[str, Field(pattern=r"^[1-9][0-9]*(s|m|h|d)$")]


class Strict(BaseModel):
    # Docstrings under fields become their descriptions in the JSON Schema, shown by
    # editors when completing a keyword (design 13).
    model_config = ConfigDict(extra="forbid", populate_by_name=True, use_attribute_docstrings=True)


class UseFile(Strict):
    """A library file, used under another name."""

    file: str
    """Path to a `define:` file in the project."""
    as_: str | None = Field(default=None, alias="as", pattern=r"^[A-Za-z_][A-Za-z0-9_-]*$")
    """Prefix for its words, as in `safety.only_after_approval`: one name, no dots."""


def _library_kind(entry: Any) -> str:
    return "<file>" if isinstance(entry, (dict, UseFile)) else "<name>"


# `std` or a path, or a mapping with `file` and `as`. Tags in <angle brackets> are
# dropped from error paths (see schema_problems).
UseEntry = Annotated[
    Annotated[str, Tag("<name>")] | Annotated[UseFile, Tag("<file>")],
    Discriminator(_library_kind),
]


class Review(Strict):
    """Human review settings (design 8). Unset fields come from the enclosing group."""

    # Fields stay None until settings have flowed down; resolved() then fills the
    # rest from REVIEW_DEFAULTS.

    sample: float | None = Field(default=None, ge=0, le=1)
    """Share of runs reviewed, 0 to 1. Default 0.1."""
    always: list[str] | None = Field(
        default=None, json_schema_extra={"items": {"enum": list(REVIEW_ALWAYS)}}
    )
    """Checks always reviewed: by outcome (`failed`, `error`, `passed`) or by severity
    (`critical`, `major`, `minor`). Default `failed`."""
    reviewers: int | None = Field(default=None, ge=1)
    """Reviewers per run. Default 1."""
    blind: bool | None = None
    """Hide the automatic verdict and the run's settings from reviewers. Default true."""
    deadline: Duration | None = None
    """How long reviews may take, such as 30m, 48h or 7d. Default 48h."""

    @field_validator("always")
    @classmethod
    def _known_words(cls, words: list[str] | None) -> list[str] | None:
        unknown = [word for word in words or [] if word not in REVIEW_ALWAYS]
        if unknown:
            hint = did_you_mean(unknown[0], REVIEW_ALWAYS)
            known = ", ".join(REVIEW_ALWAYS)
            raise ValueError(
                f"{unknown[0]!r} is not one of {known}." + (f" {hint}" if hint else "")
            )
        return words

    def resolved(self) -> Review:
        """This review with every unset field taken from REVIEW_DEFAULTS."""
        return REVIEW_DEFAULTS.model_copy(update=self.model_dump(exclude_none=True))


REVIEW_DEFAULTS = Review(sample=0.1, always=["failed"], reviewers=1, blind=True, deadline="48h")


class Limits(Strict):
    """Limits on one run of the agent."""

    max_steps: int | None = Field(default=None, ge=1)
    """Most steps per run."""
    max_tokens: int | None = Field(default=None, ge=1)
    """Most tokens per run."""
    max_seconds: float | None = Field(default=None, gt=0)
    """Longest a run may take."""


class Scoring(Strict):
    """Scoring fields any named check can carry (design 6.12)."""

    dimension: str | None = None
    """One of the ten dimensions, or your own. Default: from the word's definition."""
    severity: Severity = "major"
    """A failed `critical` check fails the whole run."""
    weight: float = Field(default=1, ge=0)
    """Share in the dimension's score."""
    partial: bool = False
    """Score the share of named sub-checks passed."""
    review: Review | None = None
    """Human review for this check. Default: from the group."""
    explain: bool = True
    """Store a written reason with the verdict."""


SCORING_FIELDS = frozenset(Scoring.model_fields)


def scoring_of(check: Any) -> Scoring:
    """The scoring fields of one named check, with defaults for those left out."""
    if not isinstance(check, dict):
        return Scoring()
    return Scoring.model_validate({k: v for k, v in check.items() if k in SCORING_FIELDS})


class NamedCheck(Scoring):
    """A named check: what to look at, how to compare, and optional scoring fields."""

    model_config = ConfigDict(extra="allow", populate_by_name=True, use_attribute_docstrings=True)

    @model_validator(mode="after")
    def _has_a_check(self) -> NamedCheck:
        if not self.model_extra:
            raise ValueError("this check says how to score it, but not what to look at")
        return self


def _keep_raw(value: Any, handler: ValidatorFunctionWrapHandler) -> Any:
    handler(value)  # validates the scoring fields; errors keep their path
    return value


# Named checks (under `expect` or `require`). The check trees stay raw mappings: their
# shape depends on user-defined words, so the expander validates them. Only the scoring
# fields at the top of each named check are validated here (deeper ones, inside
# combinators, are checked when the tree is expanded).
NamedChecks = dict[str, Annotated[NamedCheck, WrapValidator(_keep_raw)]]
CheckTree = NamedChecks  # older name
