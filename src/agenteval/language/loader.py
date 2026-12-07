"""Loader (design 4.1, 13, 14).

Parses every YAML file with ruamel.yaml (to keep line numbers), identifies its
kind by its first key, rejects flow style ({}, []) and validates it against
the pydantic schema for that kind.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from agenteval.errors import LoadError, Location, Problem
from agenteval.language.grammar import FILE_KINDS
from agenteval.language.schema import SCHEMAS

# A path to a node inside a parsed file: mapping keys and list indexes, from the root.
NodePath = Sequence[str | int]

_UNKNOWN = Path("<input>")


@dataclass
class LoadedFile:
    path: Path
    kind: str  # one of FILE_KINDS
    raw: Any  # ruamel CommentedMap, keeps .lc line/column info
    model: BaseModel

    def locate(self, node_path: NodePath) -> Location:
        """Return file:line:col of the node at `node_path` in this file."""
        return locate(self.raw, node_path, self.path)


def _field(node_path: NodePath) -> str:
    return ".".join(str(part) for part in node_path)


def locate(raw: Any, node_path: NodePath, file: Path = _UNKNOWN) -> Location:
    """Return the 1-based line and column of the node at `node_path`.

    A mapping entry points at its key, a list item at the item. If the path leaves
    the parsed tree (or a value has no position, as in a plain dict), the location
    of the deepest node that has one is returned instead.
    """
    line, column = _start(raw)
    node = raw
    for part in node_path:
        lc = getattr(node, "lc", None)
        try:
            child = node[part]
        except (KeyError, IndexError, TypeError):
            break
        if lc is not None:
            try:
                pos = lc.key(part) if isinstance(node, dict) else lc.item(part)
            except (KeyError, IndexError, TypeError):
                pos = None
            if pos is not None:
                line, column = pos[0], pos[1]
        node = child
    return Location(file=file, line=line + 1, column=column + 1, field=_field(node_path))


def _start(node: Any) -> tuple[int, int]:
    lc = getattr(node, "lc", None)
    if lc is None or lc.line is None:
        return 0, 0
    return lc.line, lc.col


def _yaml_type(data: Any) -> str:
    if isinstance(data, list):
        return "list"
    if isinstance(data, str):
        return "text"
    return type(data).__name__


def detect_kind(data: Any, path: Path = _UNKNOWN) -> str:
    """Return the file kind from the first key of a mapping (design 6.2).

    Raises LoadError naming the allowed first keys if the file is empty, is not a
    mapping, or starts with any other key.
    """
    allowed = ", ".join(f"'{kind}'" for kind in FILE_KINDS)
    if not isinstance(data, dict) or not data:
        what = "empty" if data is None or data == {} else f"a {_yaml_type(data)}"
        raise LoadError(
            [
                Problem(
                    location=locate(data, (), path),
                    message=f"the file is {what}; it must be a mapping whose first key "
                    f"says what it is",
                    hint=f"start the file with one of {allowed}",
                )
            ]
        )
    first = next(iter(data))
    if first not in FILE_KINDS:
        raise LoadError(
            [
                Problem(
                    location=locate(data, (first,), path),
                    message=f"unknown first key {first!r}; the first key says what the file is",
                    hint=f"use one of {allowed}",
                )
            ]
        )
    return str(first)


def parse_yaml(path: Path) -> Any:
    """Parse YAML in round-trip mode so every node keeps its line and column.

    A syntax error (or duplicate key) becomes a LoadError pointing at the place
    ruamel reports.
    """
    from ruamel.yaml import YAML
    from ruamel.yaml.error import MarkedYAMLError, YAMLError

    yaml = YAML(typ="rt")
    try:
        with path.open(encoding="utf-8") as fh:
            return yaml.load(fh)
    except MarkedYAMLError as exc:
        mark = exc.problem_mark or exc.context_mark
        line, column = (mark.line, mark.column) if mark is not None else (0, 0)
        message = " ".join(part for part in (exc.context, exc.problem) if part) or str(exc)
        location = Location(file=path, line=line + 1, column=column + 1, field="")
        raise LoadError([Problem(location=location, message=message)]) from exc
    except YAMLError as exc:
        location = Location(file=path, line=1, column=1, field="")
        raise LoadError([Problem(location=location, message=str(exc))]) from exc


def find_flow_style(raw: Any, path: Path) -> list[Problem]:
    """Report every `{ }` / `[ ]` node; the language forbids brackets (6.1 rule 3)."""
    raise NotImplementedError


def load_file(path: Path) -> LoadedFile:
    """Parse, check style, detect kind and validate one file."""
    raw = parse_yaml(path)
    kind = detect_kind(raw, path)
    # TODO: run find_flow_style, map pydantic errors to Problems with line numbers.
    model = SCHEMAS[kind].model_validate(raw)
    return LoadedFile(path=path, kind=kind, raw=raw, model=model)


def load_reachable(root: Path) -> dict[Path, LoadedFile]:
    """Load a workflow (or group) and every file it reaches via use/agent/user/run/controls."""
    raise NotImplementedError
