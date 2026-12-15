"""Human verdicts, kept in reviews.jsonl in a results folder (design 8, 14).

One JSON line per verdict, appended and never rewritten, so every verdict survives a
restart. A reviewer who changes their mind adds a line; `latest` keeps the newest per
run, check and reviewer, by the order saved. A line that cannot be read is an error
naming it, so no verdict is dropped without a word. Only a last line cut off mid-write
is skipped, and the next save removes that fragment before adding its own line.
"""

from __future__ import annotations

import json
import threading
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from agenteval.core.types import Judged

REVIEWS_FILE = "reviews.jsonl"  # in the results folder, beside the runs
TEXT_FIELDS = ("run_id", "check", "reviewer", "note")

_saving = threading.Lock()  # reviewers saving at the same time each get their own line


class ReviewFileError(ValueError):
    """A line in reviews.jsonl that cannot be read: the message names the file and line."""


@dataclass(frozen=True)
class Verdict:
    """One reviewer's verdict on one check of one run."""

    run_id: str
    check: str
    reviewer: str
    passed: bool
    note: str
    at: datetime
    judged: tuple[Judged, ...] = ()  # the judge whose verdict was reviewed; none for code (6.16)


def save(results: Path, verdict: Verdict) -> None:
    """Add `verdict` to the results folder's reviews.jsonl."""
    path = results / REVIEWS_FILE
    line = json.dumps({**asdict(verdict), "at": verdict.at.isoformat()}, ensure_ascii=False)
    with _saving:
        results.mkdir(parents=True, exist_ok=True)
        _drop_cut_off_line(path)
        with path.open("a", encoding="utf-8") as file:
            file.write(line + "\n")


def load(results: Path) -> list[Verdict]:
    """Every verdict in the results folder, in the order saved."""
    path = results / REVIEWS_FILE
    if not path.is_file():
        return []
    # Every whole line ends in a newline, so the last piece is empty or cut off mid-write.
    lines = path.read_text(encoding="utf-8").split("\n")[:-1]
    return [_read(line, f"{path}:{number}") for number, line in enumerate(lines, 1) if line]


def latest(verdicts: list[Verdict]) -> list[Verdict]:
    """Each reviewer's last-saved verdict per run and check."""
    current: dict[tuple[str, str, str], Verdict] = {}
    for verdict in verdicts:
        current[verdict.run_id, verdict.check, verdict.reviewer] = verdict
    return list(current.values())


def _drop_cut_off_line(path: Path) -> None:
    """Remove a last line left without its newline by a write that never finished."""
    if not path.is_file():
        return
    data = path.read_bytes()
    if data and not data.endswith(b"\n"):
        with path.open("r+b") as file:
            file.truncate(data.rfind(b"\n") + 1)


def _read(line: str, where: str) -> Verdict:
    try:
        data = json.loads(line)
    except ValueError as e:
        raise ReviewFileError(f"{where} is not JSON: {e}") from None
    if not isinstance(data, dict):
        raise ReviewFileError(f"{where} is not a JSON object.")
    return Verdict(
        **{name: _text(data, name, where) for name in TEXT_FIELDS},
        passed=_passed(data, where),
        at=_at(data, where),
        judged=_judged(data, where),
    )


def _text(data: dict[str, Any], name: str, where: str) -> str:
    value = data.get(name)
    if not isinstance(value, str):
        raise ReviewFileError(f"{where}: {name} must be text.")
    return value


def _passed(data: dict[str, Any], where: str) -> bool:
    value = data.get("passed")
    if not isinstance(value, bool):
        raise ReviewFileError(f"{where}: passed must be true or false.")
    return value


def _judged(data: dict[str, Any], where: str) -> tuple[Judged, ...]:
    """The judge reviewed; verdicts saved before judges were kept have none."""
    value = data.get("judged", [])
    whole = isinstance(value, list) and all(
        isinstance(j, dict)
        and isinstance(j.get("model"), str)
        and isinstance(j.get("prompt_hash"), str)
        for j in value
    )
    if not whole:
        raise ReviewFileError(f"{where}: judged must be a list of {{model, prompt_hash}}.")
    return tuple(Judged(j["model"], j["prompt_hash"]) for j in value)


def _at(data: dict[str, Any], where: str) -> datetime:
    text = _text(data, "at", where)
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        message = f"{where}: at must be a time such as 2026-12-15T21:30:00+00:00."
        raise ReviewFileError(message) from None
