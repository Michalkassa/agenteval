"""`agenteval compare <a> <b> --judge <word>`: whose answers a compare judge prefers (#171).

The judge server is a stub the test starts on this machine, never the network.
"""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.core.types import Run, RunRecord, Score, Step, Test
from agenteval.reporting.compare import compare
from agenteval.traces.store import ResultsStore

WORDS = """\
define:
  clearer-than:
    is: matcher
    params:
      other: text
    body:
      judge:
        criteria: Names the leak more clearly
        compare: $other
  clearer-than-last-release:
    is: matcher
    body:
      judge:
        criteria: Names the leak more clearly
        compare: The last release's answer.
  polite:
    is: matcher
    body:
      judge: Is polite
  says-hello:
    is: matcher
    body:
      contains: hello
"""


@pytest.fixture
def requests() -> list[dict[str, Any]]:
    """What the judge server was sent."""
    return []


@pytest.fixture
def project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, requests: list[dict[str, Any]]
) -> Iterator[Path]:
    """A project with results `a` and `b`, and a judge server that prefers `a`'s answer."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            prompt = requests[-1]["messages"][0]["content"]
            verdict = "A" if re.search(r"Answer A:\n<<<\nIt leaks", prompt) else "B"
            reply = json.dumps({"reason": "It names it.", "verdict": verdict})
            self.send_response(200)
            self.end_headers()
            body = {"choices": [{"message": {"role": "assistant", "content": reply}}]}
            self.wfile.write(json.dumps(body).encode())

        def log_message(self, *args: Any) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/v1"
    (tmp_path / "agenteval.yaml").write_text(
        f"project: demo\njudge:\n  model: llama3.1:8b\n  url: {url}\n"
    )
    (tmp_path / "words.yaml").write_text(WORDS)
    save(tmp_path / "a", "It leaks: churn_date is filled in later.")
    save(tmp_path / "b", "Looks fine.")
    monkeypatch.chdir(tmp_path)
    yield tmp_path
    server.shutdown()
    server.server_close()


def save(folder: Path, answer: str) -> None:
    """Results at `folder` with one run, which gave `answer`."""
    now = datetime(2026, 12, 10, 9, tzinfo=UTC)
    store = ResultsStore.create(folder.parent / "saved", folder.name, clock=lambda: now)
    test = Test("basic/leak", "Is there a leak?", [], {}, {"leak": {"output": {}}})
    trace = [Step("message", "agent", text=answer)]
    record = RunRecord(None, None, {}, None, 0, "0")
    scores = [Score("leak", True, 1.0, "")]
    store.save_run(Run("basic/leak#0", test, {}, 0, False, record, trace=trace, scores=scores))
    store.root.rename(folder)


def compare_with(word: str) -> Any:
    return CliRunner().invoke(app, ["compare", "a", "b", "--judge", word])


@pytest.mark.parametrize("word", ["clearer-than", "clearer-than-last-release"])
def test_the_win_rate_follows_the_usual_comparison(
    project: Path, requests: list[dict[str, Any]], word: str
) -> None:
    result = compare_with(word)
    assert result.exit_code == 0, result.output
    assert result.stdout == compare(Path("a"), Path("b")) + (
        f"\n## Which answers does {word} prefer?\n\n"
        "| Test | First wins | Ties | Second wins | Errors | Win rate of the first (95% CI) |\n"
        "| --- | --- | --- | --- | --- | --- |\n"
        "| **every test** | 1 | 0 | 0 | 0 | 100% (21%–100%) |\n"
        "| basic/leak | 1 | 0 | 0 | 0 | 100% (21%–100%) |\n"
    )
    assert [request["model"] for request in requests] == ["llama3.1:8b"] * 2


@pytest.mark.parametrize(
    ("word", "messages"),
    [
        ("clearer-then", ["'clearer-then' is not a known word.", "Did you mean 'clearer-than'"]),
        ("polite", ["polite", "is not a compare judge"]),
        ("says-hello", ["says-hello", "is not a compare judge"]),
    ],
)
def test_a_word_that_is_unknown_or_not_a_compare_judge_is_an_error(
    project: Path, requests: list[dict[str, Any]], word: str, messages: list[str]
) -> None:
    result = compare_with(word)
    assert (result.exit_code, result.stdout, requests) == (1, "", [])
    for message in messages:
        assert message in result.stderr


def test_without_a_judge_model_it_says_how_to_set_one(
    project: Path, requests: list[dict[str, Any]]
) -> None:
    settings = project / "agenteval.yaml"
    settings.write_text(settings.read_text().replace("  model: llama3.1:8b\n", ""))
    result = compare_with("clearer-than")
    assert (result.exit_code, result.stdout, requests) == (1, "", [])
    assert "no judge model is set" in result.stderr
