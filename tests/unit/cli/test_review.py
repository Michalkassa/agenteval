"""`agenteval review <results>`: starts the review page, or says why not (design 12)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.core.types import Run, RunRecord, Score, Test
from agenteval.review import server
from agenteval.traces.store import ResultsStore


def save_runs(base: Path, failed: bool) -> Path:
    store = ResultsStore.create(base, "careful")
    for number in range(2):
        test = Test("churn/spots-leak", "m", [], {}, {"leak-handled": {"output": {}}})
        record = RunRecord(None, None, {}, None, number, "0")
        score = Score("leak-handled", not failed, 0.0, "")
        store.save_run(
            Run(f"churn/spots-leak#{number}", test, {}, number, False, record, scores=[score])
        )
    return store.root


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Calls to `serve`, which would otherwise block."""
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(
        server, "serve", lambda *args, **kwargs: calls.append({"args": args, **kwargs})
    )
    return calls


def test_review_serves_the_page_and_says_where(
    tmp_path: Path, served: list[dict[str, Any]]
) -> None:
    results = save_runs(tmp_path, failed=True)  # failed checks are always reviewed

    result = CliRunner().invoke(app, ["review", str(results), "--reviewer", "ana"])

    assert result.exit_code == 0, result.output
    assert "Reviewing 2 checks on 2 runs as ana at http://127.0.0.1:8765" in result.output
    assert served == [{"args": (results, "ana"), "port": 8765}]


def test_review_takes_another_port(tmp_path: Path, served: list[dict[str, Any]]) -> None:
    results = save_runs(tmp_path, failed=True)

    result = CliRunner().invoke(
        app, ["review", str(results), "--reviewer", "ana", "--port", "9000"]
    )

    assert result.exit_code == 0, result.output
    assert "http://127.0.0.1:9000" in result.output
    assert served[0]["port"] == 9000


def test_with_nothing_to_review_no_page_is_served(
    tmp_path: Path, served: list[dict[str, Any]]
) -> None:
    results = ResultsStore.create(tmp_path, "careful").root  # no runs in it

    result = CliRunner().invoke(app, ["review", str(results), "--reviewer", "ana"])

    assert result.exit_code == 0, result.output
    assert f"Nothing to review in {results}." in result.output
    assert served == []


def test_a_folder_with_no_results_is_an_error(tmp_path: Path, served: list[dict[str, Any]]) -> None:
    result = CliRunner().invoke(app, ["review", str(tmp_path / "missing"), "--reviewer", "ana"])

    assert result.exit_code == 1
    assert "missing" in result.output
    assert served == []
