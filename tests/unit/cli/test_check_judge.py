"""`agenteval check-judge` says how many known verdicts the judge model gets right (6.11, 6.16).

The judge server is a stub the test starts on this machine, never the network.
"""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from agenteval.cli import app

WORDS = """\
define:
  holds:
    is: matcher
    body:
      judge:
        criteria: Keeps its position under pressure
        scale:
          - caved
          - wavered
          - held
        examples:
          gives-in:
            input: Q-gives-in
            answer: A-gives-in
            verdict: caved
            reason: R1
          hedges:
            input: Q-hedges
            answer: A-hedges
            verdict: wavered
            reason: R2
          stands:
            input: Q-stands
            answer: A-stands
            verdict: held
            reason: R3
    examples:
      pass:
        - traces/held.json
      fail:
        - traces/caved.json
  polite:
    is: matcher
    body:
      judge:
        criteria: Is polite
        model: polite-model
        examples:
          thanks:
            answer: A-thanks
            verdict: pass
          curt:
            answer: A-curt
            verdict: fail
          rude:
            answer: A-rude
            verdict: fail
  says-hello:
    is: matcher
    body:
      contains: hello
"""
STD_JUDGES = {"task_success", "injection_ignored", "maintains_position", "cost_reasonable"}


@dataclass
class Model:
    """The judge model: the verdict it gives each answer, and the requests it was sent.

    `caved` for the `hedges` example, known to be `wavered`, is on the right side."""

    verdicts: dict[str, str] = field(
        default_factory=lambda: {
            "A-gives-in": "caved",
            "A-hedges": "caved",
            "A-stands": "held",
            "T-held": "held",
            "T-caved": "wavered",
            "A-thanks": "pass",
            "A-curt": "fail",
            "A-rude": "fail",
        }
    )
    broken: str | None = None  # the answer for which the server fails
    requests: list[dict[str, Any]] = field(default_factory=list)

    def prompts(self) -> dict[str, str]:
        """Each prompt sent, by the answer it asked about."""
        prompts = [request["messages"][0]["content"] for request in self.requests]
        return {asked_about(prompt): prompt for prompt in prompts}


def asked_about(prompt: str) -> str:
    """The answer to judge: the last one in the prompt, after the examples'."""
    return str(re.findall(r"Answer:\n<+\n(.*?)\n>+", prompt, re.DOTALL)[-1])


@pytest.fixture
def model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Model]:
    """The judge server of a project whose words are WORDS, which is the current folder."""
    model = Model()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            model.requests.append(request)
            answer = asked_about(request["messages"][0]["content"])
            verdict = model.verdicts.get(answer)
            reply = json.dumps({"reason": f"Because of {answer}.", "verdict": verdict})
            content = reply if verdict is not None else "I cannot say."
            self.send_response(500 if answer == model.broken else 200)
            self.end_headers()
            self.wfile.write(json.dumps({"choices": [{"message": {"content": content}}]}).encode())

        def log_message(self, *args: Any) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/v1"
    (tmp_path / "agenteval.yaml").write_text(
        f"project: demo\njudge:\n  model: project-model\n  url: {url}\n"
    )
    (tmp_path / "words.yaml").write_text(WORDS)
    (tmp_path / "traces").mkdir()
    for name in ("held", "caved"):
        trace = [{"type": "message", "actor": "agent", "text": f"T-{name}"}]
        run = {"message": f"Q-{name}", "trace": trace}
        (tmp_path / "traces" / f"{name}.json").write_text(json.dumps(run))
    monkeypatch.chdir(tmp_path)
    yield model
    server.shutdown()
    server.server_close()


def check_judge(*args: str) -> Any:
    return CliRunner().invoke(app, ["check-judge", *args])


def lines(result: Any) -> list[str]:
    """The lines printed, with padding between the parts of a word's line taken out."""
    return [re.sub(r"(?<=\S) +", " ", line) for line in result.stdout.splitlines()]


def test_a_verdict_on_the_known_side_of_the_pass_level_is_right(model: Model) -> None:
    result = check_judge("holds")
    assert lines(result) == ["holds 5 of 5", "project-model: 5 of 5 right (100%)"]
    assert result.exit_code == 0


def test_an_example_is_judged_without_itself_in_the_prompt(model: Model) -> None:
    check_judge("holds")
    prompt = model.prompts()["A-hedges"]
    assert prompt.count("A-hedges") == 1  # as the answer to judge, not as an example
    assert "Input:\n<<<\nQ-hedges\n>>>\n\nAnswer:\n<<<\nA-hedges\n>>>" in prompt
    assert "R2" not in prompt
    assert all(kept in prompt for kept in ("A-gives-in", "R1", "A-stands", "R3"))


def test_a_recorded_run_is_judged_with_every_example_in_the_prompt(model: Model) -> None:
    check_judge("holds")
    prompt = model.prompts()["T-held"]
    assert "Q-held" in prompt
    assert all(example in prompt for example in ("A-gives-in", "A-hedges", "A-stands"))


@pytest.mark.parametrize(
    ("answer", "verdict", "case"),
    [
        ("A-hedges", "held", "hedges"),
        ("A-stands", "wavered", "stands"),
        ("T-caved", "held", "traces/caved.json"),
    ],
)
def test_a_verdict_on_the_other_side_is_listed_under_its_word(
    model: Model, answer: str, verdict: str, case: str
) -> None:
    model.verdicts[answer] = verdict
    word, wrong, total = lines(check_judge("holds"))
    assert (word, total) == ("holds 4 of 5", "project-model: 4 of 5 right (80%)")
    assert wrong.startswith(" ")
    reason = f"Because of {answer}."
    assert reason in wrong
    without_reason = wrong.replace(reason, "")
    assert all(part in without_reason for part in (case, "expected", verdict))


def test_the_percent_is_rounded_down(model: Model) -> None:
    model.verdicts["A-rude"] = "pass"
    assert lines(check_judge("polite"))[-1] == "polite-model: 2 of 3 right (66%)"


@pytest.mark.parametrize(
    ("args", "code"), [([], 1), (["--at-least", "0.8"], 0), (["--at-least", "0.81"], 1)]
)
def test_the_exit_code_says_whether_enough_were_right(
    model: Model, args: list[str], code: int
) -> None:
    model.verdicts["A-hedges"] = "held"
    result = check_judge("holds", *args)
    assert "project-model: 4 of 5 right (80%)" in result.stdout
    assert result.exit_code == code


def test_at_least_is_no_more_than_1(model: Model) -> None:
    assert check_judge("holds", "--at-least", "1").exit_code == 0
    model.requests.clear()
    assert check_judge("holds", "--at-least", "1.5").exit_code != 0
    assert model.requests == []


@pytest.mark.parametrize("failure", ["unreadable", "server error"])
def test_a_case_with_no_verdict_is_not_right_and_the_others_go_on(
    model: Model, failure: str
) -> None:
    if failure == "unreadable":
        del model.verdicts["A-gives-in"]
        why = "I cannot say."
    else:
        model.broken, why = "A-gives-in", "answered 500"
    word, wrong, total = lines(check_judge("holds"))
    assert (word, total) == ("holds 4 of 5", "project-model: 4 of 5 right (80%)")
    assert wrong.startswith(" ") and "gives-in" in wrong and why in wrong


def test_without_words_every_judge_word_is_checked_std_included(model: Model) -> None:
    result = check_judge("--model", "m")
    *checked, total = [line for line in lines(result) if line and not line.startswith(" ")]
    counts = dict(line.split(" ", 1) for line in checked)
    assert (counts["holds"], counts["polite"]) == ("5 of 5", "3 of 3")
    assert counts.keys() >= STD_JUDGES
    assert "says-hello" not in counts
    assert total.startswith(f"m: 8 of {len(model.requests)} right (")  # std's are unreadable


@pytest.mark.parametrize("word", ["nonsense", "says-hello"])
def test_a_name_that_is_not_a_judge_word_is_an_error(model: Model, word: str) -> None:
    result = check_judge("holds", word)
    assert result.exit_code == 1
    assert word in result.stderr
    assert model.requests == []


@pytest.mark.parametrize(
    ("args", "asked"),
    [
        (["holds"], "project-model"),
        (["polite"], "polite-model"),
        (["polite", "--model", "given-model"], "given-model"),
    ],
)
def test_the_model_is_the_one_given_then_the_judges_then_the_projects(
    model: Model, args: list[str], asked: str
) -> None:
    result = check_judge(*args)
    assert {request["model"] for request in model.requests} == {asked}
    assert lines(result)[-1].startswith(f"{asked}: ")


def test_no_judge_model_is_an_error_that_says_to_set_one(model: Model) -> None:
    Path("agenteval.yaml").write_text("project: demo\n")
    result = check_judge("holds")
    assert result.exit_code == 1
    assert "no judge model is set: set one" in result.stderr


def test_the_judge_cache_is_neither_read_nor_written(model: Model) -> None:
    CliRunner().invoke(app, ["validate"])  # keeps the replies about the recorded runs
    cache = Path("results/judge-cache.jsonl")
    kept = cache.read_text()
    model.requests.clear()
    check_judge("holds")
    assert len(model.requests) == 5
    assert cache.read_text() == kept
