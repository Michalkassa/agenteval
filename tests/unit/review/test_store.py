"""Human verdicts, kept in reviews.jsonl in a results folder (design 8, 14)."""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from agenteval.review.store import REVIEWS_FILE, ReviewFileError, Verdict, latest, load, save

AT = datetime(2026, 12, 15, 21, 30, tzinfo=UTC)


def verdict(
    run_id: str = "churn/spots-leak#0",
    check: str = "leak-handled",
    reviewer: str = "ana",
    passed: bool = True,
    note: str = "",
    minutes: int = 0,
) -> Verdict:
    return Verdict(run_id, check, reviewer, passed, note, AT + timedelta(minutes=minutes))


# Saving and loading


def test_nothing_reviewed_yet_loads_as_no_verdicts(tmp_path: Path) -> None:
    assert load(tmp_path) == []


def test_a_saved_verdict_is_read_back_whole(tmp_path: Path) -> None:
    given = Verdict(
        "churn/spots-leak#3",
        "explains-leak",
        "ana",
        False,
        'Says "churn_date" leaks,\nbut not why. ✗',
        datetime(2026, 12, 15, 9, 5, 30, tzinfo=timezone(timedelta(hours=2))),
    )

    save(tmp_path, given)

    assert load(tmp_path) == [given]


def test_verdicts_are_kept_in_reviews_jsonl_in_the_results_folder(tmp_path: Path) -> None:
    save(tmp_path, verdict())

    assert REVIEWS_FILE == "reviews.jsonl"
    lines = (tmp_path / REVIEWS_FILE).read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1


def test_verdicts_come_back_in_the_order_they_were_saved(tmp_path: Path) -> None:
    saved = [verdict(reviewer=name) for name in ("ana", "ben", "cy")]

    for each in saved:
        save(tmp_path, each)

    assert load(tmp_path) == saved


def test_a_second_verdict_on_the_same_check_never_replaces_the_first(tmp_path: Path) -> None:
    first, second = verdict(passed=True), verdict(passed=False, minutes=5)

    save(tmp_path, first)
    save(tmp_path, second)

    assert load(tmp_path) == [first, second]


def test_verdicts_saved_at_the_same_time_are_all_kept(tmp_path: Path) -> None:
    given = [verdict(reviewer=f"reviewer-{n}") for n in range(40)]
    threads = [threading.Thread(target=save, args=(tmp_path, each)) for each in given]

    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(v.reviewer for v in load(tmp_path)) == sorted(v.reviewer for v in given)


# Lines that cannot be read


GOOD_LINE = {
    "run_id": "churn/spots-leak#0",
    "check": "leak-handled",
    "reviewer": "ana",
    "passed": True,
    "note": "",
    "at": "2026-12-15T21:30:00+00:00",
}


@pytest.mark.parametrize(
    "bad",
    [
        "not json",
        "[1, 2]",
        json.dumps({"run_id": "churn/spots-leak#0"}),  # fields missing
        json.dumps({**GOOD_LINE, "passed": "yes"}),
        json.dumps({**GOOD_LINE, "at": "yesterday"}),
    ],
    ids=["not-json", "not-an-object", "fields-missing", "passed-not-true-or-false", "bad-time"],
)
def test_a_line_that_cannot_be_read_is_an_error_naming_it(tmp_path: Path, bad: str) -> None:
    save(tmp_path, verdict())
    with (tmp_path / REVIEWS_FILE).open("a", encoding="utf-8") as file:
        file.write(bad + "\n")
    save(tmp_path, verdict(reviewer="ben"))

    with pytest.raises(ReviewFileError) as error:
        load(tmp_path)

    assert f"{REVIEWS_FILE}:2" in str(error.value)


def test_a_last_line_cut_off_mid_write_is_skipped(tmp_path: Path) -> None:
    kept = verdict()
    save(tmp_path, kept)
    with (tmp_path / REVIEWS_FILE).open("a", encoding="utf-8") as file:
        file.write('{"run_id": "churn/spots-le')  # no newline: the write never finished

    assert load(tmp_path) == [kept]


def test_the_next_save_after_a_cut_off_line_is_read_back(tmp_path: Path) -> None:
    first, second = verdict(), verdict(reviewer="ben")
    save(tmp_path, first)
    with (tmp_path / REVIEWS_FILE).open("a", encoding="utf-8") as file:
        file.write('{"run_id": "churn/spots-le')

    save(tmp_path, second)

    assert load(tmp_path) == [first, second]


# The verdict that counts


def test_latest_keeps_each_reviewers_newest_verdict_per_check(tmp_path: Path) -> None:
    changed_mind = [verdict(passed=True), verdict(passed=False, minutes=5)]
    other_check = verdict(check="wrote-report")
    other_run = verdict(run_id="churn/spots-leak#1")
    other_reviewer = verdict(reviewer="ben")
    for each in [*changed_mind, other_check, other_run, other_reviewer]:
        save(tmp_path, each)

    current = latest(load(tmp_path))

    assert current == [changed_mind[1], other_check, other_run, other_reviewer]


def test_latest_goes_by_the_order_saved_not_the_clock() -> None:
    saved_first, saved_last = verdict(passed=True, minutes=10), verdict(passed=False)

    assert latest([saved_first, saved_last]) == [saved_last]
