"""Loader (design 4.1, 13, 14).

Parses every YAML file with ruamel.yaml (to keep line numbers), identifies its
kind by its first key, rejects flow style ({}, []) and validates it against
the pydantic schema for that kind.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from agenteval.errors import Problem
from agenteval.language.grammar import FILE_KINDS
from agenteval.language.schema import SCHEMAS


@dataclass
class LoadedFile:
    path: Path
    kind: str  # one of FILE_KINDS
    raw: Any  # ruamel CommentedMap, keeps .lc line/column info
    model: BaseModel


def detect_kind(data: Any) -> str:
    """Return the file kind from the first key of a mapping."""
    if not isinstance(data, dict) or not data:
        raise ValueError(
            "a file must be a mapping whose first key is one of " + ", ".join(FILE_KINDS)
        )
    first = next(iter(data))
    if first not in FILE_KINDS:
        raise ValueError(f"unknown first key {first!r}; expected one of {', '.join(FILE_KINDS)}")
    return first


def parse_yaml(path: Path) -> Any:
    """Parse YAML in round-trip mode so line numbers survive."""
    from ruamel.yaml import YAML

    yaml = YAML(typ="rt")
    with path.open() as fh:
        return yaml.load(fh)


def find_flow_style(raw: Any, path: Path) -> list[Problem]:
    """Report every `{ }` / `[ ]` node; the language forbids brackets (6.1 rule 3)."""
    raise NotImplementedError


def load_file(path: Path) -> LoadedFile:
    """Parse, check style, detect kind and validate one file."""
    raw = parse_yaml(path)
    kind = detect_kind(raw)
    # TODO: run find_flow_style, map pydantic errors to Problems with line numbers.
    model = SCHEMAS[kind].model_validate(raw)
    return LoadedFile(path=path, kind=kind, raw=raw, model=model)


def load_reachable(root: Path) -> dict[Path, LoadedFile]:
    """Load a workflow (or group) and every file it reaches via use/agent/user/run/controls."""
    raise NotImplementedError
