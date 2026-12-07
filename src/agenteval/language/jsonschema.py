"""Publish the language as JSON Schema for editor autocompletion (design 13).

The schemas are generated from the same pydantic models the loader uses, so they
cannot disagree with it. `agenteval schema` writes:

- `agenteval.schema.json`: every kind of file; the first key picks the kind (6.2)
- `<kind>.schema.json`: one kind only, for editors set up per folder

The generated files are checked in under `schema/`; a unit test fails when they
no longer match the models (`agenteval schema --check` does the same).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic.json_schema import models_json_schema

from agenteval.language.schema import SCHEMAS

DIALECT = "https://json-schema.org/draft/2020-12/schema"
COMBINED = "agenteval.schema.json"


def combined_schema() -> dict[str, Any]:
    """One schema for every kind of file, chosen by the file's first key."""
    keys, defs = models_json_schema(
        [(model, "validation") for model in SCHEMAS.values()], ref_template="#/$defs/{model}"
    )
    refs = {kind: keys[(model, "validation")]["$ref"] for kind, model in SCHEMAS.items()}
    return {
        "$schema": DIALECT,
        "title": "agenteval file",
        "description": "The first key says what the file is: " + ", ".join(SCHEMAS) + ".",
        "type": "object",
        "anyOf": [{"required": [kind]} for kind in SCHEMAS],
        "allOf": [{"if": _is_kind(kind), "then": {"$ref": ref}} for kind, ref in refs.items()],
        "$defs": defs["$defs"],
    }


def _is_kind(kind: str) -> dict[str, Any]:
    """A condition true for files of this kind.

    JSON Schema cannot see which key comes first, so a kind's key must be present and
    no key of a kind that also allows it as a field (`agent:` inside a workflow is
    the workflow's agent, not an agent file).
    """
    containers = [
        other for other, model in SCHEMAS.items() if other != kind and kind in model.model_fields
    ]
    condition: dict[str, Any] = {"required": [kind]}
    if containers:
        condition["not"] = {"anyOf": [{"required": [other]} for other in containers]}
    return condition


def kind_schema(kind: str) -> dict[str, Any]:
    """The schema for one kind of file."""
    return {"$schema": DIALECT, **SCHEMAS[kind].model_json_schema()}


def render() -> dict[str, str]:
    """File name -> text of every schema file."""
    files = {COMBINED: combined_schema()}
    files.update({f"{kind}.schema.json": kind_schema(kind) for kind in SCHEMAS})
    return {
        name: json.dumps(schema, indent=2, ensure_ascii=False) + "\n"
        for name, schema in files.items()
    }


def generate(out_dir: Path) -> list[Path]:
    """Write every schema file into `out_dir`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, text in render().items():
        path = out_dir / name
        path.write_text(text, encoding="utf-8")
        written.append(path)
    return written


def check(out_dir: Path) -> list[Path]:
    """Schema files in `out_dir` that are missing or differ from the models."""
    stale = []
    for name, text in render().items():
        path = out_dir / name
        if not path.is_file() or path.read_text(encoding="utf-8") != text:
            stale.append(path)
    return stale
