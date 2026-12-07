"""Loader (design 4.1, 13, 14).

Parses every YAML file with ruamel.yaml (to keep line numbers), rejects tabs and
flow style ({}, []) per the style rules (6.1), identifies its kind by its first
key (6.2) and validates it against the pydantic schema for that kind.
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
    return parse_text(path.read_text(encoding="utf-8"), path)


def parse_text(text: str, path: Path = _UNKNOWN) -> Any:
    """Parse YAML text as `parse_yaml` does; `path` is used only in problems."""
    from ruamel.yaml import YAML
    from ruamel.yaml.error import MarkedYAMLError, YAMLError

    yaml = YAML(typ="rt")
    try:
        return yaml.load(text)
    except MarkedYAMLError as exc:
        mark = exc.problem_mark or exc.context_mark
        line, column = (mark.line, mark.column) if mark is not None else (0, 0)
        message = " ".join(part for part in (exc.context, exc.problem) if part) or str(exc)
        location = Location(file=path, line=line + 1, column=column + 1, field="")
        raise LoadError([Problem(location=location, message=message)]) from exc
    except YAMLError as exc:
        location = Location(file=path, line=1, column=1, field="")
        raise LoadError([Problem(location=location, message=str(exc))]) from exc


def find_tabs(text: str, path: Path = _UNKNOWN) -> list[Problem]:
    """Report every line containing a tab character (6.1 rule 1), once per line.

    YAML forbids tabs for indentation and its own error for them is cryptic, so
    this runs on the raw text before parsing. Tabs anywhere else are reported too:
    the house style is spaces only; write `\\t` in a double-quoted string for a
    literal tab.
    """
    problems = []
    for number, line in enumerate(text.splitlines(), start=1):
        column = line.find("\t")
        if column < 0:
            continue
        indent = len(line) - len(line.lstrip(" \t"))
        where = "in the indentation" if column < indent else "in the line"
        problems.append(
            Problem(
                location=Location(file=path, line=number, column=column + 1, field=""),
                message=f"tab character {where}; files are indented with two spaces per level",
                hint="set your editor's Tab key to insert two spaces, and replace the tabs",
            )
        )
    return problems


def find_flow_style(raw: Any, path: Path = _UNKNOWN) -> list[Problem]:
    """Report every `{ }` / `[ ]` node; the language forbids brackets (6.1 rule 3).

    Each problem points at the opening bracket and, unless the node is empty,
    suggests the same value written in block style. Nodes inside a reported node
    are not reported again.
    """
    problems: list[Problem] = []

    def visit(node: Any, node_path: tuple[str | int, ...], line: int, column: int) -> None:
        if not isinstance(node, (dict, list)):
            return
        fa = getattr(node, "fa", None)
        # Block style has no way to write an empty container, so an empty one in a
        # parsed file was written as {} or [] (ruamel does not mark those as flow).
        if fa is not None and (fa.flow_style() or not node):
            location = Location(
                file=path, line=line + 1, column=column + 1, field=_field(node_path)
            )
            problems.append(_flow_problem(node, node_path, location))
            return
        lc = getattr(node, "lc", None)
        if isinstance(node, dict):
            for key, value in node.items():
                pos = lc.value(key) if lc is not None else (line, column)
                visit(value, (*node_path, key), pos[0], pos[1])
        else:
            for index, value in enumerate(node):
                pos = lc.item(index) if lc is not None else (line, column)
                visit(value, (*node_path, index), pos[0], pos[1])

    visit(raw, (), *_start(raw))
    return problems


def _flow_problem(node: Any, node_path: tuple[str | int, ...], location: Location) -> Problem:
    brackets = "{ }" if isinstance(node, dict) else "[ ]"
    message = f"brackets {brackets} are not allowed; write nesting with indentation"
    if not node:
        what = "mapping" if isinstance(node, dict) else "list"
        return Problem(
            location=location,
            message=f"empty {what} {brackets}: {message}",
            hint="leave the entry out, or write its contents indented on the next lines",
        )
    return Problem(location=location, message=message, hint=_block_rewrite(node, node_path))


def _block_rewrite(node: Any, node_path: tuple[str | int, ...]) -> str:
    """The node written in block style, under its own key, as a suggestion."""
    import textwrap
    from io import StringIO

    from ruamel.yaml import YAML

    wrapped: Any = _plain(node)
    if node_path and isinstance(node_path[-1], str):
        wrapped = {node_path[-1]: wrapped}
    elif node_path:
        wrapped = [wrapped]
    yaml = YAML(typ="safe", pure=True)
    yaml.default_flow_style = False
    yaml.indent(mapping=2, sequence=4, offset=2)
    out = StringIO()
    yaml.dump(wrapped, out)
    block = textwrap.dedent(out.getvalue().rstrip("\n"))
    body = textwrap.indent(block, "  ")
    return "write it in block style:\n" + body


def _plain(node: Any) -> Any:
    """Copy ruamel containers to plain dicts and lists, keeping key order."""
    if isinstance(node, dict):
        return {key: _plain(value) for key, value in node.items()}
    if isinstance(node, list):
        return [_plain(value) for value in node]
    return node


def load_file(path: Path) -> LoadedFile:
    """Parse, check style, detect kind and validate one file.

    Tabs are reported before parsing. Flow-style and first-key problems are
    reported together, so one run shows them all.
    """
    text = path.read_text(encoding="utf-8")
    tabs = find_tabs(text, path)
    if tabs:
        raise LoadError(tabs)
    raw = parse_text(text, path)
    problems = find_flow_style(raw, path)
    try:
        kind = detect_kind(raw, path)
    except LoadError as exc:
        raise LoadError(exc.problems + problems) from None
    if problems:
        raise LoadError(problems)
    # TODO: map pydantic errors to Problems with line numbers (#8).
    model = SCHEMAS[kind].model_validate(raw)
    return LoadedFile(path=path, kind=kind, raw=raw, model=model)


def load_reachable(root: Path) -> dict[Path, LoadedFile]:
    """Load a workflow (or group) and every file it reaches via use/agent/user/run/controls."""
    raise NotImplementedError
