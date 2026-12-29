"""`agenteval run` with a user played by a model from a persona (design 6.14, #51).

The model server is a stub the test starts on this machine, never the network.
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
from agenteval.core.types import Step
from agenteval.traces.store import ResultsStore

PERSONA = "A busy analyst who wants a churn model by noon."


class ModelServer:
    """Answers each request with the next of `replies`, or 500 when there are none left."""

    def __init__(self) -> None:
        self.replies: list[str] = []
        self.requests: list[dict[str, Any]] = []
        self.url = ""


@pytest.fixture
def model_server() -> Iterator[ModelServer]:
    stub = ModelServer()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", 0))
            stub.requests.append(json.loads(self.rfile.read(length)))
            content = stub.replies.pop(0) if stub.replies else None
            body = {"choices": [{"message": {"role": "assistant", "content": content}}]}
            self.send_response(500 if content is None else 200)
            self.end_headers()
            self.wfile.write(b"out of memory" if content is None else json.dumps(body).encode())

        def log_message(self, *args: Any) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    stub.url = f"http://127.0.0.1:{server.server_port}/v1"
    yield stub
    server.shutdown()
    server.server_close()


@pytest.fixture
def eval_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, model_server: ModelServer
) -> Iterator[Path]:
    """A new project whose user is played by the stub server's model."""
    repo = tmp_path / "my-agent"
    repo.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "path", list(sys.path))
    assert CliRunner().invoke(app, ["init"]).exit_code == 0
    folder = repo / "eval"
    (folder / "users" / "analyst.yaml").write_text(
        f"user: analyst\ntype: llm\npersona: {PERSONA}\nmodel: gemma3\n"
    )
    workflow = folder / "workflows" / "quick.yaml"
    workflow.write_text(workflow.read_text().replace("users/scripted", "users/analyst"))
    project = folder / "agenteval.yaml"
    project.write_text(project.read_text() + f"judge:\n  url: {model_server.url}\n")
    yield folder
    sys.modules.pop("adapter", None)


def run_quick(eval_folder: Path) -> tuple[str, list[Step]]:
    """What the command printed, and the trace of its one saved run."""
    result = CliRunner().invoke(app, ["run", "workflows/quick.yaml"])
    folders = [p for p in (eval_folder / "results").iterdir() if p.is_dir()]
    assert len(folders) == 1, result.output
    runs = ResultsStore(folders[0]).load_runs()
    assert len(runs) == 1, result.output
    return result.output, runs[0].trace


def test_the_persona_talks_with_the_agent_until_it_is_done(
    eval_folder: Path, model_server: ModelServer
) -> None:
    model_server.replies = [
        json.dumps({"message": "Can you train a churn model?", "done": False}),
        json.dumps({"message": "", "done": True}),
    ]
    output, trace = run_quick(eval_folder)
    assert "pass   smoke/answers#0" in output
    assert [(step.type, step.actor) for step in trace] == [
        ("message", "user"),
        ("message", "agent"),
        ("message", "user"),
        ("message", "agent"),
    ]
    assert [step.text for step in trace if step.actor == "user"] == [
        "Hello, what can you do?",
        "Can you train a churn model?",
    ]
    assert [request["model"] for request in model_server.requests] == ["gemma3", "gemma3"]


def test_a_failing_server_ends_the_run_with_a_saved_error_event(eval_folder: Path) -> None:
    output, trace = run_quick(eval_folder)
    assert "smoke/answers#0" in output
    assert "Results in" in output  # the command went on to its end
    assert [step.type for step in trace] == ["message", "message", "error"]
    assert "analyst" in str(trace[-1].text)
    assert "answered 500: out of memory" in str(trace[-1].text)
