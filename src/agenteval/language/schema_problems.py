"""Turn pydantic validation errors into Problems at file:line:col (design 13).

Error paths from pydantic are cleaned of union tags (written `<like-this>` in the
schemas), placed in the source with `locate`, and their messages rewritten in plain
words, with a "Did you mean" for misspelt keywords and choices.
"""

from __future__ import annotations

import types
from pathlib import Path
from typing import Annotated, Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel, ValidationError
from pydantic_core import ErrorDetails

from agenteval.errors import Problem, did_you_mean
from agenteval.language.positions import NodePath, locate
from agenteval.language.schema.common import AS_WRITTEN

# Hints for fields whose text must have a particular form.
_FORMAT_HINTS = {
    "entry": "Write it as python:module:Class, for example python:my_agent.adapter:Adapter.",
    "deadline": "Write a duration such as 30m, 48h or 7d.",
    "as": "Write one name without dots or spaces, such as safety.",
}


def problems_from_validation(
    exc: ValidationError, raw: Any, path: Path, model: type[BaseModel]
) -> list[Problem]:
    """One Problem per distinct error in `exc`, raised validating `raw` (from `path`)."""
    problems: list[Problem] = []
    seen: set[tuple[tuple[str | int, ...], str]] = set()
    for error in exc.errors():
        node_path = clean_path(error["loc"])
        message, hint = _describe(error, node_path, model)
        if (node_path, message) in seen:
            continue
        seen.add((node_path, message))
        problems.append(Problem(location=locate(raw, node_path, path), message=message, hint=hint))
    return problems


def clean_path(loc: tuple[str | int, ...]) -> tuple[str | int, ...]:
    """The error path without union tags such as `<test>` or `<group>`."""
    return tuple(part for part in loc if not _is_tag(part))


def _is_tag(part: str | int | None) -> bool:
    return isinstance(part, str) and part.startswith("<") and part.endswith(">")


def _describe(
    error: ErrorDetails, node_path: NodePath, model: type[BaseModel]
) -> tuple[str, str | None]:
    kind = error["type"]
    field = str(node_path[-1]) if node_path else ""
    given = error.get("input")
    ctx = error.get("ctx") or {}

    if kind == "extra_forbidden":
        allowed = keywords_at(model, error["loc"][:-1])
        hint = did_you_mean(field, allowed) if allowed else None
        if hint is None and allowed:
            hint = "Allowed here: " + ", ".join(sorted(allowed)) + "."
        return f"{field!r} is not a keyword here.", hint
    if kind == "missing":
        return f"{field!r} is missing.", None
    if kind == "literal_error":
        expected = str(ctx.get("expected", ""))
        choices = [c.strip(" '") for c in expected.replace(" or ", ", ").split(",")]
        hint = did_you_mean(str(given), choices) if isinstance(given, str) else None
        return f"{given!r} is not allowed for {field!r}; use {expected}.", hint
    if kind == "string_pattern_mismatch":
        return f"{given!r} is not in the right form for {field!r}.", _FORMAT_HINTS.get(field)
    if kind == AS_WRITTEN:
        return str(error["msg"]), None
    if kind == "value_error":
        message = error["msg"].removeprefix("Value error, ")
        return message[:1].upper() + message[1:] + (
            "" if message.endswith((".", "?")) else "."
        ), None
    if kind in ("model_type", "dict_type"):
        return f"{field!r} must hold named entries, indented below it.", None
    if kind == "list_type":
        return f"{field!r} must be a list, one item per line starting with '- '.", None
    message = error["msg"]
    return f"{field!r}: {message[:1].lower()}{message[1:]}.", None


def keywords_at(model: type[BaseModel], loc: tuple[str | int, ...]) -> set[str]:
    """The keywords allowed in the mapping at `loc` (a pydantic error path), if a model."""
    current: Any = model
    for part in loc:
        current = _step(current, part)
        if current is None:
            return set()
    current = _unwrap(current, None)
    if isinstance(current, type) and issubclass(current, BaseModel):
        return {f.alias or name for name, f in current.model_fields.items()}
    return set()


def _step(annotation: Any, part: str | int) -> Any:
    annotation = _unwrap(annotation, part)
    if _is_tag(part):
        return annotation
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        for name, field in annotation.model_fields.items():
            if part in (name, field.alias):
                return field.annotation
        return None
    origin = get_origin(annotation)
    if origin is dict:
        return get_args(annotation)[1]
    if origin is list:
        return get_args(annotation)[0]
    return None


def _unwrap(annotation: Any, tag: str | int | None) -> Any:
    """Strip Annotated and Optional; pick a union member by tag, or the only model."""
    while True:
        origin = get_origin(annotation)
        if origin is Annotated:
            args = get_args(annotation)
            if _is_tag(tag) and any(getattr(m, "tag", None) == tag for m in args[1:]):
                return args[0]
            annotation = args[0]
        elif origin in (Union, types.UnionType):
            members = [a for a in get_args(annotation) if a is not type(None)]
            tagged = [m for m in members if _tag_of(m) == tag]
            if tagged:
                annotation = tagged[0]
            elif len(members) == 1:
                annotation = members[0]
            else:
                models = [m for m in members if _is_model(_unwrap(m, None))]
                if len(models) != 1:
                    return annotation
                annotation = models[0]
        elif origin is Literal:
            return annotation
        else:
            return annotation


def _tag_of(annotation: Any) -> str | None:
    if get_origin(annotation) is Annotated:
        for meta in get_args(annotation)[1:]:
            tag = getattr(meta, "tag", None)
            if tag is not None:
                return str(tag)
    return None


def _is_model(annotation: Any) -> bool:
    return isinstance(annotation, type) and issubclass(annotation, BaseModel)
