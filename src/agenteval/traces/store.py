"""Results store: JSON lines per run, never overwritten; traces as separate files.

Layout (proposed):
    results/<timestamp>-<workflow>/
        plan.json
        runs.jsonl              one line per run: id, test, setting, repeat, record, scores
        traces/<run-id>.json    the full trace
        files/<run-id>/...      final files
        reviews.jsonl           human verdicts
        held_out_log.jsonl      who ran / opened held-out traces, and when
"""

from __future__ import annotations

from pathlib import Path

from agenteval.core.types import Run


class ResultsStore:
    def __init__(self, root: Path):
        self.root = root

    @classmethod
    def create(cls, base: Path, workflow: str) -> ResultsStore:
        raise NotImplementedError

    def save_run(self, run: Run) -> None:
        raise NotImplementedError

    def load_runs(self) -> list[Run]:
        raise NotImplementedError

    def load_trace(self, run_id: str, *, who: str | None = None) -> Run:
        """Load one run; opening a held-out trace is written to the held-out log."""
        raise NotImplementedError
