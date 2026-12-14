"""`agenteval run` scores judge checks with the judge set in `agenteval.yaml` (design 6.16, #53).

The judge server is a stub the test starts on this machine, never the network.
"""

from __future__ import annotations

import json
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.traces.store import ResultsStore

VERDICT = json.dumps({"reason": "It offers to help.", "verdict": "pass"})


@pytest.fixture
def eval_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    repo = tmp_path / "my-agent"
    repo.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "path", list(sys.path))
    assert CliRunner().invoke(app, ["init"]).exit_code == 0
    suite = repo / "eval" / "suites" / "smoke.yaml"
    suite.write_text(
        suite.read_text() + "      helpful:\n        output:\n          judge: Offers to help\n"
    )
    yield repo / "eval"
    sys.modules.pop("adapter", None)


@pytest.fixture
def judge_server() -> Iterator[tuple[str, list[dict[str, Any]]]]:
    """The url of a judge server that always answers `pass`, and the requests it got."""
    requests: list[dict[str, Any]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", 0))
            requests.append(json.loads(self.rfile.read(length)))
            body = {"choices": [{"message": {"role": "assistant", "content": VERDICT}}]}
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def log_message(self, *args: Any) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1", requests
    server.shutdown()
    server.server_close()


def run_quick(eval_folder: Path) -> tuple[int, list[str], list[Any]]:
    result = CliRunner().invoke(app, ["run", "workflows/quick.yaml"])
    [results] = [p for p in (eval_folder / "results").iterdir() if p.is_dir()]
    [saved] = ResultsStore(results).load_runs()
    return result.exit_code, result.output.splitlines(), saved.scores


def test_a_judge_check_is_scored_by_the_judge_in_agenteval_yaml(
    eval_folder: Path, judge_server: tuple[str, list[dict[str, Any]]]
) -> None:
    url, requests = judge_server
    project = eval_folder / "agenteval.yaml"
    project.write_text(project.read_text() + f"judge:\n  model: llama3.1:8b\n  url: {url}\n")
    code, lines, scores = run_quick(eval_folder)
    assert code == 0, lines
    assert lines[0] == "pass   smoke/answers#0  2/2 checks"
    helpful = scores[1]
    assert (helpful.check, helpful.passed) == ("helpful", True)
    assert helpful.explanation == "output: pass (2 of 2): It offers to help."
    assert [judged.model for judged in helpful.judged] == ["llama3.1:8b"]
    assert [request["model"] for request in requests] == ["llama3.1:8b"]


def test_without_a_judge_model_the_judge_check_is_an_error_saying_how_to_set_one(
    eval_folder: Path,
) -> None:
    code, lines, scores = run_quick(eval_folder)
    assert code == 1
    assert lines[0].startswith("error  smoke/answers#0")
    helpful = scores[1]
    assert helpful.passed is None
    assert helpful.explanation == (
        "output: no judge model is set: set one under judge → model in agenteval.yaml, "
        "or as model on the judge."
    )


def test_a_reference_file_reaches_the_judge_during_a_run(
    eval_folder: Path, judge_server: tuple[str, list[dict[str, Any]]]
) -> None:
    url, requests = judge_server
    project = eval_folder / "agenteval.yaml"
    project.write_text(project.read_text() + f"judge:\n  model: llama3.1:8b\n  url: {url}\n")
    (eval_folder / "answers").mkdir()
    (eval_folder / "answers" / "expected.md").write_text("I can answer questions.\n")
    suite = eval_folder / "suites" / "smoke.yaml"
    suite.write_text(
        suite.read_text()
        + "      agrees:\n        output:\n          judge:\n"
        + "            criteria: Agrees with the reference answer\n"
        + "            reference:\n              file: answers/expected.md\n"
    )
    code, lines, _ = run_quick(eval_folder)
    assert code == 0, lines
    prompts = [request["messages"][0]["content"] for request in requests]
    assert any("Reference answer:\n<<<\nI can answer questions.\n>>>" in p for p in prompts)


def test_a_second_run_takes_the_same_verdict_from_the_cache_in_the_results_folder(
    eval_folder: Path, judge_server: tuple[str, list[dict[str, Any]]]
) -> None:
    url, requests = judge_server
    project = eval_folder / "agenteval.yaml"
    project.write_text(project.read_text() + f"judge:\n  model: llama3.1:8b\n  url: {url}\n")
    first = CliRunner().invoke(app, ["run", "workflows/quick.yaml"])
    second = CliRunner().invoke(app, ["run", "workflows/quick.yaml"])
    assert (first.exit_code, second.exit_code) == (0, 0), second.output
    assert len(requests) == 1
    assert (eval_folder / "results" / "judge-cache.jsonl").is_file()
    folders = sorted(p for p in (eval_folder / "results").iterdir() if p.is_dir())
    helpful = [ResultsStore(folder).load_runs()[0].scores[1] for folder in folders]
    assert helpful[0] == helpful[1]
