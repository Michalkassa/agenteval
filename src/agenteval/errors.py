"""Errors and validation problems (design section 13).

Every problem names the file, line, field path and, where possible, a likely fix.
"""

from __future__ import annotations

import difflib
import os
from collections.abc import Iterable, Mapping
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

    def __str__(self) -> str:
        return format_problem(self)


def suggest(name: str, candidates: Iterable[str]) -> str | None:
    """The candidate closest to a misspelt `name`, or None if none is close."""
    matches = difflib.get_close_matches(name, list(candidates), n=1, cutoff=0.6)
    return matches[0] if matches else None


def did_you_mean(name: str, candidates: Iterable[str]) -> str | None:
    """`Did you mean 'x'?` for the closest candidate, or None."""
    match = suggest(name, candidates)
    return f"Did you mean {match!r}?" if match else None


def unknown_word(word: str, location: Location, known: Mapping[str, Path | str]) -> Problem:
    """Problem for a word nobody defined (design 13).

    `known` maps every word in scope to where it is defined (a file, or `std`), so the
    suggestion can say where the likely word comes from.
    """
    match = suggest(word, known)
    hint = None
    if match is not None:
        hint = f"Did you mean {match!r} ({_short_path(known[match])})?"
    return Problem(location=location, message=f"{word!r} is not a known word.", hint=hint)


def format_problem(problem: Problem) -> str:
    """Two lines: `file:line:col  field`, then the message and hint, indented."""
    loc = problem.location
    head = f"{_short_path(loc.file)}:{loc.line}:{loc.column}"
    if loc.field:
        head += f"  {loc.field}"
    body = problem.message if not problem.hint else f"{problem.message} {problem.hint}"
    return head + "\n" + "\n".join("  " + line for line in body.splitlines())


def _short_path(path: Path | str) -> str:
    """A path relative to the working folder when it is inside it, as in design 13."""
    if isinstance(path, str) or not path.is_absolute():
        return str(path)
    try:
        relative = os.path.relpath(path)
    except ValueError:  # another drive on Windows
        return str(path)
    return str(path) if relative.startswith("..") else relative


def format_problems(problems: Iterable[Problem]) -> str:
    """Every problem in file and line order, then `N problems in M files.` (design 13)."""
    ordered = sorted(
        problems, key=lambda p: (str(p.location.file), p.location.line, p.location.column)
    )
    files = len({p.location.file for p in ordered})
    count = len(ordered)
    summary = f"{count} {'problem' if count == 1 else 'problems'} in {files} {'file' if files == 1 else 'files'}."
    return "\n".join([*(format_problem(p) for p in ordered), summary])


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
