"""Asking the judge model through an OpenAI-compatible server (design 6.16, 14; #166).

Every test talks to a stub server it starts itself on this machine, never the network.
"""

from __future__ import annotations

import importlib
import json
import socket
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest

from agenteval.language.schema.project import JudgeSettings

KEY = "sk-test-0123456789abcdef"
REPLY = '{"reason": "Names the column.", "verdict": "pass"}'


def client() -> Any:
    """`agenteval.judges.client`, imported per test so each test fails on its own."""
    return importlib.import_module("agenteval.judges.client")


@dataclass
class Stub:
    """What the stub server answers, and every request it was sent."""

    url: str = ""
    status: int = 200
    body: str = json.dumps({"choices": [{"message": {"role": "assistant", "content": REPLY}}]})
    delay: float = 0.0
    requests: list[dict[str, Any]] = field(default_factory=list)


@pytest.fixture
def stub() -> Iterator[Stub]:
    answers = Stub()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", 0))
            answers.requests.append(
                {
                    "path": self.path,
                    "headers": dict(self.headers),
                    "json": json.loads(self.rfile.read(length)),
                }
            )
            time.sleep(answers.delay)
            self.send_response(answers.status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(answers.body.encode())

        def log_message(self, *args: Any) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    answers.url = f"http://127.0.0.1:{server.server_port}/v1"
    thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    yield answers
    server.shutdown()
    server.server_close()


def ask(stub: Stub, api_key_env: str | None = None, timeout: float = 5.0) -> str:
    settings = JudgeSettings(model="llama3.1:8b", url=stub.url, api_key_env=api_key_env)
    return str(client().ask("Judge this.", "llama3.1:8b", settings, timeout=timeout))


def judge_error(stub: Stub, **kwargs: Any) -> str:
    with pytest.raises(client().JudgeError) as raised:
        ask(stub, **kwargs)
    return str(raised.value)


def test_the_prompt_goes_to_chat_completions_and_the_reply_text_comes_back(stub: Stub) -> None:
    assert ask(stub) == REPLY
    [request] = stub.requests
    assert request["path"] == "/v1/chat/completions"
    assert request["json"] == {
        "model": "llama3.1:8b",
        "messages": [{"role": "user", "content": "Judge this."}],
        "temperature": 0,
    }


def test_no_authorization_header_without_api_key_env(stub: Stub) -> None:
    ask(stub)
    assert "Authorization" not in stub.requests[0]["headers"]


def test_the_key_goes_as_a_bearer_token(stub: Stub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JUDGE_API_KEY", KEY)
    ask(stub, api_key_env="JUDGE_API_KEY")
    assert stub.requests[0]["headers"]["Authorization"] == f"Bearer {KEY}"


def test_a_key_variable_that_is_not_set_is_an_error_and_nothing_is_sent(
    stub: Stub, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("JUDGE_API_KEY", raising=False)
    message = judge_error(stub, api_key_env="JUDGE_API_KEY")
    assert message == "api_key_env names JUDGE_API_KEY, but that environment variable is not set."
    assert stub.requests == []


def test_a_server_error_gives_the_status_and_the_start_of_the_body(stub: Stub) -> None:
    body = "model not loaded" + "x" * 500
    stub.status, stub.body = 500, body
    message = judge_error(stub)
    assert message == f"the judge server at {stub.url} answered 500: {body[:200]}"


def test_a_server_that_is_not_there_is_an_error_naming_the_url() -> None:
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    nobody = Stub(url=f"http://127.0.0.1:{port}/v1")
    assert judge_error(nobody).startswith(f"could not reach the judge server at {nobody.url}")


def test_no_answer_within_the_timeout_is_an_error(stub: Stub) -> None:
    stub.delay = 1.0
    message = judge_error(stub, timeout=0.2)
    assert message == f"the judge server at {stub.url} gave no answer within 0.2 seconds."


@pytest.mark.parametrize(
    "body",
    ["not json", json.dumps({"choices": []}), json.dumps({"choices": [{"message": {}}]})],
)
def test_a_body_without_the_reply_text_is_an_error(stub: Stub, body: str) -> None:
    stub.body = body
    message = judge_error(stub)
    assert message.startswith(
        f"the judge server at {stub.url} sent no reply text (choices → message → content):"
    )


def test_the_key_never_appears_in_an_error(stub: Stub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JUDGE_API_KEY", KEY)
    stub.status, stub.body = 401, f"invalid key {KEY}"
    message = judge_error(stub, api_key_env="JUDGE_API_KEY")
    assert KEY not in message
    assert "401" in message


# Embeddings for `similar_to` (design 6.8, #55): `POST <url>/embeddings`, same server and key.

EMBEDDED = {"data": [{"index": 1, "embedding": [0.0, 1.0]}, {"index": 0, "embedding": [1.0, 0]}]}


def embed(stub: Stub, api_key_env: str | None = None) -> Any:
    settings = JudgeSettings(url=stub.url, api_key_env=api_key_env)
    return client().embed(["first", "second"], "nomic-embed-text", settings, timeout=5.0)


def test_the_texts_go_to_embeddings_and_come_back_in_order(stub: Stub) -> None:
    stub.body = json.dumps(EMBEDDED)
    assert embed(stub) == [[1.0, 0.0], [0.0, 1.0]]
    [request] = stub.requests
    assert request["path"] == "/v1/embeddings"
    assert request["json"] == {"model": "nomic-embed-text", "input": ["first", "second"]}


def test_embeddings_send_the_key_as_a_bearer_token(
    stub: Stub, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("JUDGE_API_KEY", KEY)
    stub.body = json.dumps(EMBEDDED)
    embed(stub, api_key_env="JUDGE_API_KEY")
    assert stub.requests[0]["headers"]["Authorization"] == f"Bearer {KEY}"


@pytest.mark.parametrize(
    "body",
    [
        "not json",
        json.dumps({"data": []}),
        json.dumps({"data": [{"index": 0, "embedding": [1.0]}]}),  # one for two texts
        json.dumps({"data": [{"index": 0, "embedding": "x"}, {"index": 1, "embedding": [1]}]}),
    ],
)
def test_a_body_without_an_embedding_per_text_is_an_error(stub: Stub, body: str) -> None:
    stub.body = body
    with pytest.raises(client().JudgeError) as raised:
        embed(stub)
    assert str(raised.value).startswith(
        f"the judge server at {stub.url} sent no embedding for each text (data → embedding):"
    )


def test_an_embeddings_server_error_gives_the_status(stub: Stub) -> None:
    stub.status, stub.body = 404, "model nomic-embed-text not found"
    with pytest.raises(client().JudgeError) as raised:
        embed(stub)
    assert str(raised.value) == (
        f"the judge server at {stub.url} answered 404: model nomic-embed-text not found"
    )
