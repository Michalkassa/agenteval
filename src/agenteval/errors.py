"""Errors and validation problems (design section 13).

Every problem names the file, line, field path and, where possible, a likely fix.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Location:
    file: Path
    line: int
    column: int
    field: str  # dotted path for display only, e.g. "tests.leakage.tests.spots-leak.expect"

    def __str__(self) -> str:
        return f"{self.file}:{self.line}:{self.column}  {self.field}"


@dataclass(frozen=True)
class Problem:
    location: Location
    message: str
    hint: str | None = None


class AgentEvalError(Exception):
    """Base class for all framework errors."""


class LoadError(AgentEvalError):
    """A YAML file could not be parsed or does not match its schema."""

    def __init__(self, problems: list[Problem]):
        self.problems = problems
        super().__init__(f"{len(problems)} problem(s)")


class ExpansionError(AgentEvalError):
    """A word could not be expanded (unknown word, cycle, depth over 32, bad argument)."""


class MissingSubjectError(AgentEvalError):
    """A check looked at something that does not exist in the run (design 9.3).

    Turns the check into an error, never a pass.
    """
