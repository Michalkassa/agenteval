"""Shared schema pieces."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    Tag,
    ValidatorFunctionWrapHandler,
    WrapValidator,
    model_validator,
)

Severity = Literal["critical", "major", "minor"]

# A duration such as 30m, 48h or 7d.
Duration = Annotated[str, Field(pattern=r"^[1-9][0-9]*(s|m|h|d)$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class UseFile(Strict):
    file: str
    as_: str | None = Field(default=None, alias="as")


def _library_kind(entry: Any) -> str:
    return "<file>" if isinstance(entry, (dict, UseFile)) else "<name>"


# `std` or a path, or a mapping with `file` and `as`. Tags in <angle brackets> are
# dropped from error paths (see schema_problems).
UseEntry = Annotated[
    Annotated[str, Tag("<name>")] | Annotated[UseFile, Tag("<file>")],
    Discriminator(_library_kind),
]


class Review(Strict):
    """Human review settings (design 8).

    Fields left unset are filled from the enclosing group or workflow as settings
    flow down; `resolved()` fills whatever is still unset with the defaults.
    """

    sample: float | None = Field(default=None, ge=0, le=1)  # share of runs reviewed
    always: list[str] | None = None  # runs always reviewed, e.g. failed, critical
    reviewers: int | None = Field(default=None, ge=1)
    blind: bool | None = None
    deadline: Duration | None = None

    def resolved(self) -> Review:
        """This review with every unset field taken from REVIEW_DEFAULTS."""
        return REVIEW_DEFAULTS.model_copy(update=self.model_dump(exclude_none=True))


REVIEW_DEFAULTS = Review(sample=0.1, always=["failed"], reviewers=1, blind=True, deadline="48h")


class Limits(Strict):
    max_steps: int | None = Field(default=None, ge=1)
    max_tokens: int | None = Field(default=None, ge=1)
    max_seconds: float | None = Field(default=None, gt=0)


class Scoring(Strict):
    """Scoring fields any named check can carry (design 6.12)."""

    dimension: str | None = None  # None: taken from the word's definition
    severity: Severity = "major"
    weight: float = Field(default=1, ge=0)
    partial: bool = False
    review: Review | None = None  # None: taken from the group
    explain: bool = True


SCORING_FIELDS = frozenset(Scoring.model_fields)


def scoring_of(check: Any) -> Scoring:
    """The scoring fields of one named check, with defaults for those left out."""
    if not isinstance(check, dict):
        return Scoring()
    return Scoring.model_validate({k: v for k, v in check.items() if k in SCORING_FIELDS})


class _ScoredCheck(Scoring):
    """A named check as written: its scoring fields plus the check itself."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    @model_validator(mode="after")
    def _has_a_check(self) -> _ScoredCheck:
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
NamedChecks = dict[str, Annotated[_ScoredCheck, WrapValidator(_keep_raw)]]
CheckTree = NamedChecks  # older name
