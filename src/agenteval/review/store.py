"""Human verdicts, stored next to results in reviews.jsonl."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass
class Verdict:
    run_id: str
    check: str
    reviewer: str
    passed: bool
    note: str
    at: datetime


def save(results: Path, verdict: Verdict) -> None:
    raise NotImplementedError


def load(results: Path) -> list[Verdict]:
    raise NotImplementedError
