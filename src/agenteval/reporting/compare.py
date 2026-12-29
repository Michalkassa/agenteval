"""`agenteval compare <a> <b>`: paired comparison with significance (design 10, 12)."""

from __future__ import annotations

import math
from pathlib import Path

from agenteval.core.types import Run
from agenteval.metrics.paired import Row, compare_runs
from agenteval.metrics.win_rate import Tally, WinRate
from agenteval.traces.store import ResultsStore


def compare(a: Path, b: Path) -> str:
    """The comparison of two results folders, as Markdown."""
    runs_a, runs_b = ResultsStore(a).load_runs(), ResultsStore(b).load_runs()
    return f"# {a.name} → {b.name}\n\n{comparison(runs_a, runs_b)}\n"


def comparison(a: list[Run], b: list[Run]) -> str:
    """The pairs and the table, which the report shows too."""
    found = compare_runs(a, b)
    pairs = f"{found.pairs} pair{'' if found.pairs == 1 else 's'} of runs."
    lines = [
        f"{pairs} Only in the first: {found.only_a}. Only in the second: {found.only_b}.",
        "",
        "| Check | Pairs | Before | After | Change | p | |",
        "| --- | --- | --- | --- | --- | --- | --- |",
        _line(found.overall, f"**{found.overall.name}**"),
        *(_line(row, row.name) for row in found.checks),
    ]
    return "\n".join(lines)


def preference(word: str, found: WinRate) -> str:
    """Which set's answers the judge word prefers, as Markdown (design 6.16)."""
    lines = [
        f"## Which answers does {word} prefer?",
        "",
        "| Test | First wins | Ties | Second wins | Errors | Win rate of the first (95% CI) |",
        "| --- | --- | --- | --- | --- | --- |",
        _tally(found.overall, f"**{found.overall.name}**"),
        *(_tally(test, test.name) for test in found.tests),
    ]
    return "\n".join(lines) + "\n"


def _tally(tally: Tally, name: str) -> str:
    rate = "—"
    if tally.rate is not None and tally.interval is not None:
        low, high = tally.interval
        rate = f"{tally.rate * 100:.0f}% ({low * 100:.0f}%–{high * 100:.0f}%)"
    return f"| {name} | {tally.wins} | {tally.ties} | {tally.losses} | {tally.errors} | {rate} |"


def _line(row: Row, name: str) -> str:
    p = "<0.001" if row.p < 0.001 else f"{row.p:.3f}"
    return (
        f"| {name} | {row.pairs} | {row.a * 100:.0f}% | {row.b * 100:.0f}% "
        f"| {_points(row.b - row.a)} | {p} | {row.verdict} |"
    )


def _points(change: float) -> str:
    """Percentage points, halves rounded away from zero: `+25`, `-13`, `0`."""
    points = math.floor(abs(change) * 100 + 0.5)
    return f"{'+' if change > 0 else '-'}{points}" if points else "0"
