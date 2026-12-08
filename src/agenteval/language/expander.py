"""Expander (design 4.1, 6.11, 14).

Resolves `use:` libraries, applies group inheritance, then expands every
defined word until only built-in grammar remains. Tests cannot copy each other
(no `extends`); each test is complete as written.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from agenteval.core.types import Test
from agenteval.language.grammar import MAX_EXPANSION_DEPTH
from agenteval.language.schema.define import Definition
from agenteval.language.schema.group import GroupBody, GroupSpec, TestSpec


class Vocabulary:
    """All words visible in a scope, keyed by name (with `as:` prefixes applied)."""

    def __init__(self, words: dict[str, Definition] | None = None):
        self.words: dict[str, Definition] = dict(words or {})

    def lookup(self, name: str) -> Definition | None:
        return self.words.get(name)

    def suggest(self, name: str) -> str | None:
        """Closest known word, for 'Did you mean ...?' messages."""
        raise NotImplementedError


# Settings a group passes to everything inside it (6.6), in the order they are shown.
FLOWING = ("use", "agent", "user", "input", "expect", "review", "replace_tools")
# Settings only a test has; they never flow.
_TEST_ONLY = ("description", "tags", "held_out")
# Maps whose entries are replaced whole rather than merged: a check with the same
# name replaces the outer check, it is not merged into it.
_REPLACE_ENTRIES = ("expect",)


def merge_down(outer: dict[str, Any], inner: dict[str, Any]) -> dict[str, Any]:
    """Flow a group's settings into an inner group or test (6.6).

    Maps merge key by key (so `expect` checks add up, and a same-named check
    replaces the outer one whole); lists and plain values are replaced.
    """
    merged = dict(outer)
    for key, value in inner.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            if key in _REPLACE_ENTRIES:
                merged[key] = {**merged[key], **value}
            else:
                merged[key] = merge_down(merged[key], value)
        else:
            merged[key] = value
    return merged


def effective_settings(group: GroupSpec) -> dict[str, dict[str, Any]]:
    """Every test in a suite with the settings that apply to it, after flowing down.

    Keys are test ids, the names from the top group down joined by `/`, such as
    `statistics-review/leakage/leaky-feature`. Values are plain data in the order of
    FLOWING, with the test's own description, tags and held_out first. Group
    `description`s describe the group and do not flow. Words are not expanded yet.
    """
    found: dict[str, dict[str, Any]] = {}

    def walk(body: GroupBody, prefix: str, outer: dict[str, Any]) -> None:
        here = merge_down(outer, _settings(body, FLOWING))
        for name, child in body.tests.items():
            path = f"{prefix}/{name}"
            if isinstance(child, TestSpec):
                own = _settings(child, _TEST_ONLY)
                merged = merge_down(here, _settings(child, FLOWING))
                found[path] = {**own, **{k: merged[k] for k in FLOWING if k in merged}}
            else:
                walk(child, path, here)

    walk(group, group.group, {})
    return found


def format_settings(settings: dict[str, dict[str, Any]]) -> str:
    """Effective settings as block-style YAML, one test after another, for people to read."""
    from io import StringIO

    from ruamel.yaml import YAML

    yaml = YAML(typ="rt")  # round-trip mode keeps keys in the order written
    yaml.default_flow_style = False
    yaml.indent(mapping=2, sequence=4, offset=2)
    out = StringIO()
    yaml.dump(settings, out)
    return out.getvalue()


def _settings(model: BaseModel, keys: tuple[str, ...]) -> dict[str, Any]:
    """The fields of `model` named in `keys` that were written, as plain data."""
    return {key: _data(getattr(model, key)) for key in keys if key in model.model_fields_set}


def _data(value: Any) -> Any:
    """Plain dicts, lists and scalars, for models and ruamel containers alike."""
    if isinstance(value, BaseModel):
        return _data(value.model_dump(exclude_none=True, by_alias=True))
    if isinstance(value, dict):
        return {key: _data(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_data(item) for item in value]
    return value


def flatten_group(group: GroupSpec, vocab: Vocabulary) -> list[Test]:
    """Walk nested groups, flowing settings down (6.6), and return expanded tests."""
    raise NotImplementedError


def substitute(body: Any, args: dict[str, Any]) -> Any:
    """Replace `$name` with arguments. Only ever called on definition bodies."""
    raise NotImplementedError


def expand_check(check: Any, vocab: Vocabulary, depth: int = 0, stack: tuple[str, ...] = ()) -> Any:
    """Expand words recursively, with depth limit and cycle detection."""
    if depth > MAX_EXPANSION_DEPTH:
        raise RecursionError(f"expansion deeper than {MAX_EXPANSION_DEPTH}: {' -> '.join(stack)}")
    raise NotImplementedError


def explain(word: str, vocab: Vocabulary) -> Any:
    """Full expansion of one word down to built-in grammar (`agenteval explain`)."""
    raise NotImplementedError
