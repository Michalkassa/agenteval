"""Markdown report (design 10).

From one results folder: a summary per setting; per setting the checks and dimensions,
each with its judge-human agreement, marked until confirmed; coverage; warnings (contaminated runs,
files changed outside a run's folder); the worst runs with every check's explanation; and
the run record. Then where human review stands and how far reviewers agree. Baseline
comparison, cost, controls and the held-out log come later (#155).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from agenteval.core.types import Run, setting_name
from agenteval.metrics.coverage import coverage
from agenteval.metrics.engine import compute
from agenteval.review.status import Status, agreement, statuses
from agenteval.review.store import Verdict, load
from agenteval.traces.store import ResultsStore

REPORT = "report.md"
WORST = 5  # failure examples shown
SPLITS = ("all", "critical", "dev", "held_out")


def build(
    results: Path,
    out: Path | None = None,
    baseline: Path | None = None,
    now: datetime | None = None,
) -> Path:
    """Write the report for a results folder; `out` defaults to `report.md` inside it.

    `now` decides which review deadlines have passed; default the current time."""
    out = out or results / REPORT
    store = ResultsStore(results)
    runs = store.load_runs()
    verdicts = load(results)
    text = render(results.name, runs, verdicts)
    if runs:
        text += _review(runs, verdicts, store.made(), now or datetime.now(UTC))
    out.write_text(text, encoding="utf-8")
    return out


def render(title: str, runs: list[Run], verdicts: Iterable[Verdict] = ()) -> str:
    if not runs:
        return f"# {title}\n\nNo runs were saved.\n"
    metrics = compute(runs, verdicts)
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
            "| Check | Pass rate (95% CI) | Errors | pass@k | pass^k | Human agreement |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for name, r in found["checks"].items():
            k = r["k"]
            lines.append(
                f"| {name} | {_rate(r)} | {r['errors']} | {_pct(r['pass_at_k'])} (k={k}) | {_pct(r['pass_all_k'])} (k={k}) | {_agreement(r)} |"
            )
        lines += [
            "",
            "| Dimension | Score | Checks | Human agreement |",
            "| --- | --- | --- | --- |",
        ]
        for name, d in found["dimensions"].items():
            score = "—" if d["score"] is None else _pct(d["score"])
            lines.append(f"| {name} | {score} | {d['checks']} | {_agreement(d)} |")
    lines += _coverage(runs) + _warnings(runs) + _worst(runs) + _record(runs)
    return "\n".join(lines) + "\n"


def _coverage(runs: list[Run]) -> list[str]:
    """How often each check passed and failed, and which never failed (design 9.4)."""
    rows = coverage(runs)
    if not rows:
        return []
    controls = any(run.is_control for run in runs)
    lines = [
        "",
        "## Coverage",
        "",
        "| Check | Passed | Failed | Errors | Failed on controls |",
        "| --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        caught = r.control_failed if controls else "—"
        lines.append(f"| {r.check} | {r.passed} | {r.failed} | {r.errored} | {caught} |")
    never = [r.check for r in rows if r.never_failed]
    if never:
        lines += ["", f"Never failed, so probably testing nothing: {', '.join(never)}."]
    return lines


def _review(runs: list[Run], verdicts: list[Verdict], made: datetime | None, now: datetime) -> str:
    """The human review sections: review status per check, and agreement between reviewers."""
    lines = []
    found = statuses(runs, verdicts, made)
    if found:
        lines += ["", "## Human review", "", "| Check | Reviewed | Status |", "| --- | --- | --- |"]
        for s in found:
            reviewed = f"{s.reviewed} of {_count(s.picked, 'run')}"
            lines.append(f"| {s.check} | {reviewed} | {_status(s, now)} |")
    agreed = agreement(runs, verdicts)
    if agreed:
        lines += [
            "",
            "## Reviewer agreement",
            "",
            "| Check | Runs judged by 2+ | Agreed | Kappa |",
            "| --- | --- | --- | --- |",
        ]
        lines += [f"| {a.check} | {a.runs} | {_pct(a.agreed)} | {a.kappa:.2f} |" for a in agreed]
    return "\n".join(lines) + "\n" if lines else ""


def _status(status: Status, now: datetime) -> str:
    if status.reviewed == status.picked:
        return "reviewed"
    if status.deadline is None:
        return "under review"
    when = status.deadline.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
    if now <= status.deadline:
        return f"under review until {when}"
    return f"unconfirmed: not reviewed by the deadline ({when})"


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


def _agreement(found: dict[str, Any]) -> str:
    """Kappa against the reviewers, marked until the metric is confirmed (design 8)."""
    kappa = found["human_agreement"]
    shown = "—" if kappa is None else f"{kappa:.2f}"
    return shown if found["confirmed"] else f"{shown} (unconfirmed)"


def _pct(value: float) -> str:
    return f"{value * 100:.0f}%"


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"
