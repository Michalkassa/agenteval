"""The coverage section of the Markdown report (design 9.4, 10)."""

from __future__ import annotations

from agenteval.reporting.markdown import render
from unit.metrics.test_controls import make_run

HEADER = """
## Coverage

| Check | Passed | Failed | Errors | Failed on controls |
| --- | --- | --- | --- | --- |
"""
REAL = [
    make_run(None, {"names-the-leak": True, "polite": True}),
    make_run(None, {"names-the-leak": True, "polite": True}),
    make_run(None, {"names-the-leak": False, "polite": True}),
]


def test_the_report_has_a_row_per_check_and_names_the_check_that_never_failed() -> None:
    text = render("r", [*REAL, make_run("agents/rude", {"names-the-leak": False, "polite": None})])
    assert (
        HEADER
        + """| names-the-leak | 2 | 1 | 0 | 1 |
| polite | 3 | 0 | 0 | 0 |

Never failed, so probably testing nothing: polite.

## """
        in text
    )


def test_without_control_runs_the_last_column_is_a_dash() -> None:
    rows = "| names-the-leak | 2 | 1 | 0 | — |\n| polite | 3 | 0 | 0 | — |\n"
    assert HEADER + rows in render("r", REAL)


def test_several_checks_that_never_failed_are_joined_with_commas() -> None:
    text = render("r", [make_run(None, {"polite": True, "short": None})])
    assert "\nNever failed, so probably testing nothing: polite, short.\n" in text


def test_the_last_line_is_left_out_when_every_check_failed_somewhere() -> None:
    text = render("r", [make_run(None, {"polite": False})])
    assert HEADER + "| polite | 0 | 1 | 0 | — |\n\n## " in text
    assert "Never failed" not in text


def test_the_section_is_after_the_check_tables_and_before_the_warnings() -> None:
    warned = make_run(None, {"polite": False}, {"model": "q8"})
    warned.record.changed_outside = ["memory/notes.md"]
    headings = [
        line for line in render("r", [*REAL, warned]).splitlines() if line.startswith("## ")
    ]
    assert headings[1:6] == [
        "## Checks: default",
        "## Checks: model=q8",
        "## Coverage",
        "## Cost and speed",
        "## Warnings",
    ]
