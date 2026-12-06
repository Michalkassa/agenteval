"""Publish the language as JSON Schema for editor autocompletion (design 13)."""

from __future__ import annotations

import json
from pathlib import Path

from agenteval.language.schema import SCHEMAS


def generate(out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for kind, model in SCHEMAS.items():
        path = out_dir / f"{kind}.schema.json"
        path.write_text(json.dumps(model.model_json_schema(), indent=2))
        written.append(path)
    return written
