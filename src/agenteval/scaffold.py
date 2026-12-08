"""`agenteval init`: set up an eval folder in an agent's repository (design 4.3)."""

from __future__ import annotations

import secrets
from pathlib import Path

INIT = Path(__file__).parent / "templates" / "init"
RENAMED = {"gitkeep": ".gitkeep", "gitignore": ".gitignore", "adapter.py.template": "adapter.py"}


class ScaffoldError(Exception):
    """The folder already has some of the files; nothing was written."""


def planned(folder: Path, name: str, canary: str | None = None) -> dict[Path, str]:
    """Every file `init` writes, with its text. `canary`: a new random one if not given."""
    canary = canary or secrets.token_hex(16)
    files = {}
    for template in sorted(INIT.rglob("*")):
        if template.is_file():
            relative = template.relative_to(INIT)
            target = relative.with_name(
                RENAMED.get(relative.name, relative.name.replace("NAME", name))
            )
            text = template.read_text(encoding="utf-8")
            files[folder / target] = text.replace("NAME", name).replace("CANARY", canary)
    return files


def init_project(folder: Path, name: str) -> list[Path]:
    """Write the eval folder's starting files. Writes nothing if any of them exists."""
    files = planned(folder, name)
    existing = [path for path in files if path.exists()]
    if existing:
        raise ScaffoldError(
            "these files already exist, so nothing was written: "
            + ", ".join(str(p) for p in existing)
        )
    for path, text in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return list(files)
