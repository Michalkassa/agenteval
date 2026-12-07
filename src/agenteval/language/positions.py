"""Positions of nodes in parsed YAML files (design 13)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from agenteval.errors import Location

# A path to a node inside a parsed file: mapping keys and list indexes, from the root.
NodePath = Sequence[str | int]

_UNKNOWN = Path("<input>")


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
