"""A reviewer's verdict on a judge check belongs to the judge whose verdict it reviewed
(design 8, 6.16): its model and prompt hash are kept with it, and a changed judge is
reviewed again."""

from __future__ import annotations

import json
import re
import threading
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from agenteval.core.types import Judged, Run, RunRecord, Score, Test
from agenteval.review.server import make_server, to_review
from agenteval.review.store import Verdict, load, save
from agenteval.traces.store import ResultsStore

JUDGE = (Judged("judge-model", "prompt-hash"),)
AT = datetime(2026, 12, 15, tzinfo=UTC)


def results_with(tmp_path: Path) -> Path:
    """One run with a judge check and a code check, both picked for review."""
    checks = {
        "leak-handled": {"output": {"judge": "Names the leak."}},
        "wrote-report": {"files": {}},
    }
    test = Test("churn/spots-leak", "m", [], {}, checks, review={"sample": 1})
    scores = [
        Score("leak-handled", True, 1.0, "", judged=JUDGE),
        Score("wrote-report", True, 1.0, ""),
    ]
    store = ResultsStore.create(tmp_path, "careful")
    record = RunRecord(None, None, {}, None, 0, "0")
    store.save_run(Run("churn/spots-leak#0", test, {}, 0, False, record, scores=scores))
    return store.root


def test_the_judge_is_saved_and_read_back_with_the_verdict(tmp_path: Path) -> None:
    verdict = Verdict("churn/spots-leak#0", "leak-handled", "ana", True, "", AT, judged=JUDGE)
    save(tmp_path, verdict)

    assert load(tmp_path) == [verdict]


def test_verdicts_saved_before_judges_were_kept_read_back_with_none(tmp_path: Path) -> None:
    line = {
        "run_id": "churn/spots-leak#0",
        "check": "wrote-report",
        "reviewer": "ana",
        "passed": True,
        "note": "",
        "at": AT.isoformat(),
    }
    (tmp_path / "reviews.jsonl").write_text(json.dumps(line) + "\n", encoding="utf-8")

    assert load(tmp_path)[0].judged == ()


def test_the_review_page_saves_the_judge_of_the_verdict_reviewed(tmp_path: Path) -> None:
    results = results_with(tmp_path)
    running = make_server(results, "ana", port=0)
    threading.Thread(target=running.serve_forever, daemon=True).start()
    host, port = running.server_address[:2]
    address = f"http://{host}:{port}"
    try:
        with urllib.request.urlopen(address + "/") as response:
            page = response.read().decode()
        found = re.search(r'name="token" value="([^"]+)"', page)
        assert found
        fields = {
            "token": found[1],
            "run": "churn/spots-leak#0",
            "verdict:leak-handled": "pass",
            "verdict:wrote-report": "fail",
        }
        body = urllib.parse.urlencode(fields).encode()
        urllib.request.urlopen(urllib.request.Request(address + "/verdict", data=body)).close()
    finally:
        running.shutdown()
        running.server_close()

    saved = {v.check: v.judged for v in load(results)}

    assert saved == {"leak-handled": JUDGE, "wrote-report": ()}


def test_a_check_reviewed_against_another_judge_is_asked_again(tmp_path: Path) -> None:
    results = results_with(tmp_path)
    old = (Judged("judge-model", "an-older-prompt-hash"),)
    save(results, Verdict("churn/spots-leak#0", "leak-handled", "ana", True, "", AT, judged=old))
    save(results, Verdict("churn/spots-leak#0", "wrote-report", "ana", True, "", AT))

    assert [item.checks for item in to_review(results, "ana")] == [("leak-handled",)]
