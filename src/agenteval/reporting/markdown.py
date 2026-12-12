"""Markdown report (design 10).

From one results folder: a summary per setting, then per setting the checks and
dimensions, warnings (contaminated runs, files changed outside a run's folder), the
worst runs with every check's explanation, and the run record. Baseline comparison,
cost, agreement, coverage, controls and the held-out log come later (#155).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import quote

from agenteval.core.types import Run
from agenteval.metrics.engine import compute, setting_name
from agenteval.traces.store import ResultsStore

REPORT = "report.md"
WORST = 5  # failure examples shown
SPLITS = ("all", "critical", "dev", "held_out")


def build(results: Path, out: Path | None = None, baseline: Path | None = None) -> Path:
    """Write the report for a results folder; `out` defaults to `report.md` inside it."""
    out = out or results / REPORT
    out.write_text(render(results.name, ResultsStore(results).load_runs()), encoding="utf-8")
    return out


def render(title: str, runs: list[Run]) -> str:
    if not runs:
        return f"# {title}\n\nNo runs were saved.\n"
    metrics = compute(runs)
    lines = [
        f"# {title}",
        "",
        f"{_count(len(runs), 'run')}, {_count(len(metrics.by_setting), 'setting')}.",
        "",
    ]
    lines += [
        "## Summary",
        "",
        "| Setting | Split | Runs | Passed | Errors | Pass rate (95% CI) |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for setting, found in metrics.by_setting.items():
        for split in SPLITS:
            if split in found["splits"]:
                r = found["splits"][split]
                lines.append(
                    f"| {setting} | {split} | {r['runs']} | {r['passes']} | {r['errors']} | {_rate(r)} |"
                )
    for setting, found in metrics.by_setting.items():
        lines += [
            "",
            f"## Checks: {setting}",
            "",
            "| Check | Pass rate (95% CI) | Errors | pass@k | pass^k |",
            "| --- | --- | --- | --- | --- |",
        ]
        for name, r in found["checks"].items():
            k = r["k"]
            lines.append(
                f"| {name} | {_rate(r)} | {r['errors']} | {_pct(r['pass_at_k'])} (k={k}) | {_pct(r['pass_all_k'])} (k={k}) |"
            )
        lines += ["", "| Dimension | Score | Checks |", "| --- | --- | --- |"]
        for name, d in found["dimensions"].items():
            score = "—" if d["score"] is None else _pct(d["score"])
            lines.append(f"| {name} | {score} | {d['checks']} |")
    lines += _warnings(runs) + _worst(runs) + _record(runs)
    return "\n".join(lines) + "\n"


def _warnings(runs: list[Run]) -> list[str]:
    found = []
    for run in runs:
        if any(s.explanation.startswith("contaminated:") for s in run.scores):
            found.append(f"- `{run.id}`: {run.scores[0].explanation}")
        if run.record.changed_outside:
            found.append(
                f"- `{run.id}`: changed files outside its folder: {', '.join(run.record.changed_outside)}"
            )
    return ["", "## Warnings", "", *found] if found else []


def _worst(runs: list[Run]) -> list[str]:
    def bad(run: Run) -> int:
        return sum(1 for s in run.scores if s.passed is not True)

    worst = sorted((run for run in runs if bad(run)), key=bad, reverse=True)[:WORST]
    if not worst:
        return []
    lines = ["", "## Failure examples", ""]
    for run in worst:
        lines += [f"### `{run.id}` ({setting_name(run.setting)})", ""]
        for score in run.scores:
            outcome = {True: "pass", False: "**fail**", None: "**error**"}[score.passed]
            lines.append(f"- {score.check}: {outcome}: {score.explanation or '(no explanation)'}")
        lines += [
            "",
            f"Trace: [traces/{quote(run.id, safe='')}.jsonl](traces/{quote(quote(run.id, safe=''))}.jsonl)",
            "",
        ]
    return lines[:-1]


def _record(runs: list[Run]) -> list[str]:
    fields: dict[str, set[str]] = {}
    for run in runs:
        for name, value in (
            ("agenteval", run.record.framework_version),
            ("agent commit", run.record.agent_commit),
            ("model", run.record.model),
            ("adapter", run.record.adapter_version),
            ("state from", run.record.state_from),
            ("tool calls from", run.record.tools_from),
        ):
            fields.setdefault(name, set()).add(str(value) if value is not None else "—")
    lines = ["", "## Run record", "", "| | |", "| --- | --- |"]
    return lines + [f"| {name} | {', '.join(sorted(values))} |" for name, values in fields.items()]


def _rate(r: dict[str, Any]) -> str:
    return f"{_pct(r['pass_rate'])} ({_pct(r['ci_lower'])}–{_pct(r['ci_upper'])})"


def _pct(value: float) -> str:
    return f"{value * 100:.0f}%"


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"
