"""The report's groups, controls, cost, baseline and held-out sections (design 10)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from agenteval.core.types import Run, RunRecord, Score, Step, Test
from agenteval.reporting.markdown import build, render
from agenteval.traces.store import ResultsStore
from unit.reporting.test_compare import SHOWN, save

LEAK, TONE = "basic/leakage/spots-leak", "basic/tone/polite"


def make_run(
    name: str = f"{LEAK}#0",
    control: str | None = None,
    setting: dict[str, Any] | None = None,
    trace: list[Step] | None = None,
    model: str = "q8",
    held_out: bool = False,
    **outcomes: bool | None,
) -> Run:
    """A run called `name`; a smoke run when that starts with `smoke/`."""
    outcomes = outcomes or {"leak": True}
    checks: dict[str, Any] = {check: {"output": {}} for check in outcomes}
    test_id = name.removeprefix("smoke/").split("#")[0]
    return Run(
        id=f"{name}@control:{control}" if control else name,
        test=Test(test_id, "m", [], {}, checks, held_out=held_out),
        setting=setting or {},
        repeat=0,
        is_control=control is not None,
        control=control,
        record=RunRecord(None, model, {}, None, 0, "0"),
        trace=trace or [],
        scores=[Score(check, passed, 0.0, "") for check, passed in outcomes.items()],
    )


def used(events: int, tokens: int, seconds: float) -> list[Step]:
    """A trace of `events` agent events with these totals, after the user's message."""
    last = Step("message", "agent", tokens=tokens, seconds=seconds)
    return [Step("message", "user"), *[Step("message", "agent")] * (events - 1), last]


def section(text: str, heading: str) -> str:
    """What is under `## heading`, up to the next one."""
    return text.split(f"\n## {heading}\n\n", 1)[1].split("\n## ", 1)[0].rstrip("\n") + "\n"


SMOKE = make_run(f"smoke/{LEAK}#0", trace=used(90, 90_000, 90), model="smoke-model", leak=False)
CONTROL = make_run(
    control="agents/broken", trace=used(90, 90_000, 90), model="control-model", leak=False
)


@pytest.mark.parametrize(
    ("others", "line"),
    [
        ([SMOKE], "2 runs, 1 setting."),
        ([SMOKE, CONTROL], "2 runs, 1 setting, 1 control run."),
        ([CONTROL, make_run(control="agents/rude")], "2 runs, 1 setting, 2 control runs."),
    ],
)
def test_the_opening_line_counts_real_runs_and_control_runs(others: list[Run], line: str) -> None:
    text = render("r", [make_run(), make_run(f"{LEAK}#1"), *others])
    assert text.startswith(f"# r\n\n{line}\n\n## Summary\n")


def test_groups_have_a_row_per_setting_and_group_where_an_error_is_not_a_pass() -> None:
    q8 = {"model": "q8"}
    runs = [
        make_run(f"{TONE}#0"),
        make_run(f"{LEAK}#0"),
        make_run(f"{TONE}#0", setting=q8, leak=False),
        make_run("basic/leakage/other#0", leak=None),
    ]
    assert section(render("r", runs), "Groups") == (
        "| Setting | Group | Runs | Passed | Pass rate (95% CI) |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| default | basic/tone | 1 | 1 | 100% (21%–100%) |\n"
        "| default | basic/leakage | 2 | 1 | 50% (9%–91%) |\n"
        "| model=q8 | basic/tone | 1 | 0 | 0% (0%–79%) |\n"
    )


def test_there_is_no_groups_section_when_the_real_runs_have_one_group() -> None:
    others = [make_run(f"smoke/{TONE}#0"), make_run(f"{TONE}#0", control="agents/broken")]
    assert "## Groups" not in render("r", [make_run(), *others])


def test_controls_show_which_checks_caught_each_one() -> None:
    broken = make_run(control="agents/broken", names=False, polite=True)
    fine = make_run(control="agents/fine", names=True, polite=None)
    rude = make_run(control="agents/rude", names=False, polite=False)
    assert section(render("r", [make_run(), broken, fine, rude]), "Controls") == (
        "| Control | Caught | Checks that failed | Checks that did not |\n"
        "| --- | --- | --- | --- |\n"
        "| agents/broken | yes | names | polite |\n"
        "| agents/fine | **no** | — | names, polite |\n"
        "| agents/rude | yes | names, polite | — |\n"
    )


def test_cost_and_speed_are_means_per_real_run_in_each_setting() -> None:
    runs = [
        make_run(f"{LEAK}#0", trace=used(4, 1000, 1)),
        make_run(f"{LEAK}#1", trace=used(4, 1000, 2)),
        make_run(f"{LEAK}#2", trace=used(5, 1751, 4)),
        make_run(setting={"model": "q8"}),
    ]
    assert section(render("r", [SMOKE, *runs, CONTROL]), "Cost and speed") == (
        "| Setting | Tokens per run | Steps per run | Seconds per run |\n"
        "| --- | --- | --- | --- |\n"
        "| default | 1250 | 4.3 | 2.3 |\n"
        "| model=q8 | 0 | 0.0 | 0.0 |\n"
    )


def test_failure_examples_are_real_runs_only() -> None:
    text = render("r", [SMOKE, CONTROL, make_run(f"{LEAK}#1", leak=False)])
    found = [line for line in text.splitlines() if line.startswith("### ")]
    assert found == [f"### `{LEAK}#1` (default)"]


def test_the_run_record_is_of_real_runs_only() -> None:
    assert "| model | q8 |\n" in section(render("r", [SMOKE, make_run(), CONTROL]), "Run record")


def test_a_baseline_is_compared_right_after_the_opening_line(tmp_path: Path) -> None:
    before = save(tmp_path, 10, names_the_leak=[False] * 9, polite=[True] * 9)
    after = save(tmp_path, 11, names_the_leak=[True] * 8, polite=[True] * 8)
    text = build(after, baseline=before).read_text(encoding="utf-8")
    table = SHOWN.split("\n\n", 1)[1]
    assert text.startswith(
        f"# {after.name}\n\n8 runs, 1 setting.\n\n## Compared with {before.name}\n\n"
        f"{table}\n## Summary\n"
    )


def test_a_baseline_with_no_runs_in_common_says_so_instead_of_a_table(tmp_path: Path) -> None:
    before, after = save(tmp_path, 10, leak=[True]), save(tmp_path, 11, first=5, leak=[True])
    text = build(after, baseline=before).read_text(encoding="utf-8")
    assert section(text, f"Compared with {before.name}") == (
        "there is no test and repeat in both result sets, so nothing to compare\n"
    )


def held_out_results(tmp_path: Path) -> ResultsStore:
    """One saved held-out run and an empty log; the clock is at 18:00, an hour ahead of UTC."""
    now = datetime(2026, 12, 29, 18, tzinfo=timezone(timedelta(hours=1)))
    store = ResultsStore.create(tmp_path, "quick", clock=lambda: now)
    store.save_run(make_run("basic/leak-final#0", held_out=True))
    return store


def test_the_report_ends_with_the_held_out_log_in_utc(tmp_path: Path) -> None:
    store = held_out_results(tmp_path)
    store.log_held_out_run(["basic/leak-final", "basic/tone-final"], who="ana")
    store.load_trace("basic/leak-final#0", who="ben")
    assert (
        build(store.root)
        .read_text(encoding="utf-8")
        .endswith(
            "\n\n## Held-out log\n\n| When | Who | What |\n| --- | --- | --- |\n"
            "| 2026-12-29 17:00 UTC | ana | ran basic/leak-final, basic/tone-final |\n"
            "| 2026-12-29 17:00 UTC | ben | opened basic/leak-final#0 |\n"
        )
    )


def test_building_adds_nothing_to_an_empty_held_out_log(tmp_path: Path) -> None:
    store, baseline = held_out_results(tmp_path), held_out_results(tmp_path)
    text = build(store.root, baseline=baseline.root).read_text(encoding="utf-8")
    assert "## Held-out log" not in text
    assert store.held_out_log() == baseline.held_out_log() == []


def test_the_sections_are_in_order() -> None:
    warned = make_run(f"{TONE}#0", leak=False)
    warned.record.changed_outside = ["notes.md"]
    text = render("r", [make_run(), warned, CONTROL])
    assert [line[3:] for line in text.splitlines() if line.startswith("## ")] == [
        "Summary",
        "Groups",
        "Checks: default",
        "Coverage",
        "Controls",
        "Cost and speed",
        "Warnings",
        "Failure examples",
        "Run record",
    ]
