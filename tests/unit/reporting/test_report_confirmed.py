"""Human agreement and unconfirmed metrics in the report's check and dimension tables (design 8)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agenteval.core.types import Run, RunRecord, Score, Test
from agenteval.reporting.markdown import build, render
from agenteval.review.store import Verdict, save
from agenteval.traces.store import ResultsStore

CHECKS: dict[str, Any] = {
    "leak-handled": {"output": {}, "dimension": "correctness"},
    "wrote-report": {"files": {}, "dimension": "correctness"},
}
HALF = [True] * 5 + [False] * 5


def runs_with(outcomes: list[bool]) -> list[Run]:
    """One run per outcome, which both checks give; every check is picked for review."""
    test = Test("churn/leak", "m", [], {}, CHECKS, review={"sample": 1})
    return [
        Run(
            f"churn/leak#{n}",
            test,
            {},
            n,
            False,
            RunRecord(None, None, {}, None, n, "0"),
            scores=[Score(name, passed, 1.0 if passed else 0.0, "") for name in CHECKS],
        )
        for n, passed in enumerate(outcomes)
    ]


def reviews(check: str, verdicts: list[bool]) -> list[Verdict]:
    at = datetime(2026, 12, 15, tzinfo=UTC)
    return [Verdict(f"churn/leak#{n}", check, "ana", v, "", at) for n, v in enumerate(verdicts)]


def cell(text: str, name: str) -> str:
    """The last cell of the row for a check or dimension, in the tables under `## Checks:`."""
    section = text.split("\n## Checks: ", 1)[1].split("\n## ", 1)[0]
    [row] = [line for line in section.splitlines() if line.startswith(f"| {name} |")]
    return row.split("|")[-2].strip()


def test_both_tables_have_a_human_agreement_column() -> None:
    lines = render("r", runs_with([True, False])).splitlines()

    checks = lines.index(
        "| Check | Pass rate (95% CI) | Errors | pass@k | pass^k | Human agreement |"
    )
    assert lines[checks + 1] == "| --- | --- | --- | --- | --- | --- |"
    dimensions = lines.index("| Dimension | Score | Checks | Human agreement |")
    assert lines[dimensions + 1] == "| --- | --- | --- | --- |"


def test_a_confirmed_check_shows_kappa_to_two_decimals() -> None:
    verdicts = reviews("leak-handled", [False, *HALF[1:]])

    text = render("r", runs_with(HALF), verdicts)

    assert cell(text, "leak-handled") == "0.80"  # observed 0.9, chance 0.5


def test_a_check_with_low_agreement_is_unconfirmed() -> None:
    verdicts = reviews("leak-handled", [True, False, False, False])

    text = render("r", runs_with([True, True, False, False]), verdicts)

    assert cell(text, "leak-handled") == "0.50 (unconfirmed)"  # observed 0.75, chance 0.5


def test_a_check_with_picked_runs_left_to_review_is_unconfirmed() -> None:
    text = render("r", runs_with([True, False, True]), reviews("leak-handled", [True, False]))

    assert cell(text, "leak-handled") == "1.00 (unconfirmed)"


def test_a_check_nobody_reviewed_has_no_agreement() -> None:
    text = render("r", runs_with([True, False]), reviews("leak-handled", [True, False]))

    assert cell(text, "wrote-report") == "— (unconfirmed)"


def test_a_dimension_is_unconfirmed_until_all_its_checks_are_confirmed() -> None:
    runs = runs_with([True, False])
    one = reviews("leak-handled", [True, False])
    both = one + reviews("wrote-report", [True, False])

    assert cell(render("r", runs, one), "correctness") == "1.00 (unconfirmed)"
    assert cell(render("r", runs, both), "correctness") == "1.00"


def test_the_built_report_uses_the_saved_reviews(tmp_path: Path) -> None:
    store = ResultsStore.create(tmp_path, "careful")
    for run in runs_with([True, False]):
        store.save_run(run)
    for verdict in reviews("leak-handled", [True, False]):
        save(store.root, verdict)

    lines = build(store.root).read_text(encoding="utf-8").splitlines()

    assert "| leak-handled | 50% (9%–91%) | 0 | 100% (k=2) | 0% (k=2) | 1.00 |" in lines
    assert "| correctness | 50% | 2 | 1.00 (unconfirmed) |" in lines
