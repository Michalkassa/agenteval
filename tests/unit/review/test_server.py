"""The blind review page behind `agenteval review <results>` (design 8, 12)."""

from __future__ import annotations

import http.client
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from agenteval.core.types import Run, RunRecord, Score, Step, Test
from agenteval.review.server import make_server, render_page, to_review
from agenteval.review.store import Verdict, load, save
from agenteval.traces.store import ResultsStore

CHECKS = {
    "leak-handled": {"output": {"contains": "churn_date"}, "severity": "critical"},
    "wrote-report": {"files": {"report.md": {"exists": True}}},
}
WORDS = {
    "leak-handled": "Names the leaky column and drops it from the model. (column: churn_date)",
    "wrote-report": "Writes report.md.",
}


def make_run(number: int, answer: str = "churn_date leaks the label; I dropped it.") -> Run:
    test = Test(
        id="churn/spots-leak",
        message="Build a model that predicts which customers churn.",
        files=[],
        context={},
        checks=CHECKS,
        review={"sample": 1},  # every check on every run
        descriptions=WORDS,
    )
    return Run(
        id=f"churn/spots-leak#{number}",
        test=test,
        setting={"agent.config.model": "SECRET-SETTING"},
        repeat=number,
        is_control=False,
        record=RunRecord("abc123", "SECRET-MODEL", {"careful": True}, "1", 7, "0"),
        trace=[
            Step("message", "user", text="Build a model that predicts which customers churn."),
            Step("tool_call", "agent", tool="read_file", args={"path": "tasks/customers.csv"}),
            Step("tool_result", "agent", tool="read_file", result="6 rows; columns: churn_date"),
            Step("message", "agent", text=answer),
        ],
        files={"report.md": b"# Churn\nchurn_date was dropped.\n"},
        scores=[
            Score("leak-handled", False, 0.0, "SECRET-EXPLANATION: churn_date still in model"),
            Score("wrote-report", True, 1.0, "SECRET-EXPLANATION: report.md exists"),
        ],
    )


@pytest.fixture
def results(tmp_path: Path) -> Path:
    store = ResultsStore.create(tmp_path, "careful")
    for number in range(2):
        store.save_run(make_run(number))
    return store.root


def verdict(run_id: str, check: str, reviewer: str = "ana") -> Verdict:
    return Verdict(run_id, check, reviewer, True, "", datetime(2026, 12, 15, tzinfo=UTC))


# What is left to review


def test_every_sampled_check_is_left_to_review_at_first(results: Path) -> None:
    items = to_review(results, "ana")

    assert [(item.run.id, item.checks) for item in items] == [
        ("churn/spots-leak#0", ("leak-handled", "wrote-report")),
        ("churn/spots-leak#1", ("leak-handled", "wrote-report")),
    ]


def test_a_check_this_reviewer_judged_is_not_asked_again(results: Path) -> None:
    save(results, verdict("churn/spots-leak#0", "leak-handled"))

    items = to_review(results, "ana")

    assert [(item.run.id, item.checks) for item in items] == [
        ("churn/spots-leak#0", ("wrote-report",)),
        ("churn/spots-leak#1", ("leak-handled", "wrote-report")),
    ]


def test_with_two_reviewers_another_reviewers_verdict_leaves_the_check(tmp_path: Path) -> None:
    store = ResultsStore.create(tmp_path, "careful")
    run = make_run(0)
    run.test.review = {"sample": 1, "reviewers": 2}
    store.save_run(run)
    save(store.root, verdict("churn/spots-leak#0", "leak-handled", reviewer="ben"))

    assert len(to_review(store.root, "ana")[0].checks) == 2


def test_a_run_with_every_check_judged_drops_out(results: Path) -> None:
    for check in CHECKS:
        save(results, verdict("churn/spots-leak#0", check))

    assert [item.run.id for item in to_review(results, "ana")] == ["churn/spots-leak#1"]


# The page


def test_the_page_shows_the_run_and_each_check_in_plain_words(results: Path) -> None:
    page = render_page(to_review(results, "ana")[0], token="t")

    for shown in (
        "Build a model that predicts which customers churn.",
        "read_file",
        "6 rows; columns: churn_date",
        "churn_date leaks the label; I dropped it.",
        "report.md",
        "churn_date was dropped.",
        "Names the leaky column and drops it from the model. (column: churn_date)",
        "Writes report.md.",
    ):
        assert shown in page


def test_the_page_never_shows_the_automatic_verdict_or_the_settings(results: Path) -> None:
    page = render_page(to_review(results, "ana")[0], token="t")

    assert "SECRET" not in page
    assert "abc123" not in page  # the agent's commit, from the run record


def test_text_from_the_run_cannot_add_to_the_page(tmp_path: Path) -> None:
    store = ResultsStore.create(tmp_path, "careful")
    store.save_run(make_run(0, answer="<script>alert('x')</script>"))

    page = render_page(to_review(store.root, "ana")[0], token="t")

    assert "<script>alert" not in page
    assert "&lt;script&gt;alert" in page


def test_a_check_saved_without_plain_words_shows_its_name(tmp_path: Path) -> None:
    store = ResultsStore.create(tmp_path, "careful")
    run = make_run(0)
    run.test.descriptions = {}
    store.save_run(run)

    page = render_page(to_review(store.root, "ana")[0], token="t")

    assert "leak-handled" in page and "wrote-report" in page


# The server


@pytest.fixture
def server(results: Path) -> Iterator[str]:
    """The review page for `ana`, served on a free port; yields its address."""
    running = make_server(results, "ana", port=0)
    thread = threading.Thread(target=running.serve_forever, daemon=True)
    thread.start()
    host, port = running.server_address[:2]
    yield f"http://{host}:{port}"
    running.shutdown()
    running.server_close()


def get(address: str) -> str:
    with urllib.request.urlopen(address + "/") as response:
        return str(response.read().decode())


def post(address: str, fields: dict[str, str]) -> int:
    body = urllib.parse.urlencode(fields).encode()
    request = urllib.request.Request(address + "/verdict", data=body, method="POST")
    try:
        with urllib.request.urlopen(request) as response:
            return int(response.status)
    except urllib.error.HTTPError as error:
        return error.code


def token_of(page: str) -> str:
    found = re.search(r'name="token" value="([^"]+)"', page)
    assert found
    return found[1]


def test_the_server_only_listens_on_this_machine(results: Path) -> None:
    running = make_server(results, "ana", port=0)
    try:
        assert running.server_address[0] == "127.0.0.1"
    finally:
        running.server_close()


def test_saving_a_verdict_stores_it_and_moves_on(server: str, results: Path) -> None:
    page = get(server)

    status = post(
        server,
        {
            "token": token_of(page),
            "run": "churn/spots-leak#0",
            "verdict:leak-handled": "fail",
            "note:leak-handled": "kept churn_date",
            "verdict:wrote-report": "pass",
            "note:wrote-report": "",
        },
    )

    assert status == 200  # after the redirect back to the page
    saved = [(v.run_id, v.check, v.reviewer, v.passed, v.note) for v in load(results)]
    assert saved == [
        ("churn/spots-leak#0", "leak-handled", "ana", False, "kept churn_date"),
        ("churn/spots-leak#0", "wrote-report", "ana", True, ""),
    ]
    assert [item.run.id for item in to_review(results, "ana")] == ["churn/spots-leak#1"]


def test_a_check_left_unanswered_stays_to_review(server: str, results: Path) -> None:
    fields = {"token": token_of(get(server)), "run": "churn/spots-leak#0"}

    post(server, {**fields, "verdict:wrote-report": "pass"})

    assert to_review(results, "ana")[0].checks == ("leak-handled",)


def test_the_page_says_when_nothing_is_left(server: str, results: Path) -> None:
    for number in range(2):
        for check in CHECKS:
            save(results, verdict(f"churn/spots-leak#{number}", check))

    assert "Nothing left to review" in get(server)


@pytest.mark.parametrize(
    "fields",
    [
        {"token": "wrong", "run": "churn/spots-leak#0", "verdict:leak-handled": "pass"},
        {"run": "churn/spots-leak#0", "verdict:leak-handled": "pass"},
    ],
    ids=["wrong-token", "no-token"],
)
def test_a_verdict_without_the_pages_token_is_refused(
    server: str, results: Path, fields: dict[str, str]
) -> None:
    assert post(server, fields) == 403
    assert load(results) == []


@pytest.mark.parametrize(
    "fields",
    [
        {"run": "churn/spots-leak#9", "verdict:leak-handled": "pass"},
        {"run": "churn/spots-leak#0", "verdict:not-a-check": "pass"},
        {"run": "churn/spots-leak#0", "verdict:leak-handled": "maybe"},
    ],
    ids=["unknown-run", "unknown-check", "not-pass-or-fail"],
)
def test_a_verdict_on_anything_not_left_to_review_is_refused(
    server: str, results: Path, fields: dict[str, str]
) -> None:
    status = post(server, {"token": token_of(get(server)), **fields})

    assert status == 400
    assert load(results) == []


def test_a_request_naming_another_host_is_refused(server: str) -> None:
    host, port = urllib.parse.urlsplit(server).netloc.split(":")
    connection = http.client.HTTPConnection(host, int(port))
    connection.request("GET", "/", headers={"Host": "evil.example:80"})

    assert connection.getresponse().status == 403
    connection.close()
