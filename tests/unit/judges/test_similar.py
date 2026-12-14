"""`similar_to`: how close in meaning the subject is to a text (design 6.8, #55).

The judge server turns both texts into embeddings, and the check passes when their
cosine similarity reaches `threshold`. A fake stands in for the server with fixed
embeddings, so no test reaches the network.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest

from agenteval.core.types import Run, RunRecord, Score, Step, Test
from agenteval.evaluation.evaluator import Evaluator
from agenteval.judges.client import JudgeError
from agenteval.judges.service import JudgeService
from agenteval.language.schema.project import JudgeSettings

MESSAGE = "Why is the AUC so high?"
EXPECTED = "churn_date leaks the target."
CLOSE = "The churn_date column gives the label away."
FAR = "The model is well tuned."
BLANK = "..."
EMBEDDINGS = {  # unit vectors, so the similarity to EXPECTED is the first number
    EXPECTED: [1.0, 0.0],
    CLOSE: [0.96, 0.28],
    FAR: [0.6, 0.8],
    BLANK: [0.0, 0.0],
}
SETTINGS = {"model": "llama3.1:8b", "embedding_model": "nomic-embed-text"}  # judge →
NO_EMBEDDING_MODEL = (
    "output: no embedding model is set: set one under judge → embedding_model in agenteval.yaml."
)
NO_SERVICE = (
    "output: no judge service was given to the evaluator, so 'similar_to' cannot be checked"
)


@dataclass
class FakeEmbeddings:
    """Gives each text its fixed embedding, or raises `failure`; keeps each call."""

    failure: Exception | None = None
    calls: list[tuple[list[str], str]] = field(default_factory=list)  # (texts, model)

    def __call__(self, texts: list[str], model: str, settings: JudgeSettings) -> list[list[float]]:
        self.calls.append((texts, model))
        if self.failure is not None:
            raise self.failure
        return [EMBEDDINGS[text] for text in texts]


def score(
    spec: dict[str, Any],
    output: str = CLOSE,
    embed: FakeEmbeddings | None = None,
    settings: dict[str, Any] | None = SETTINGS,
    judges: bool = True,
) -> Score:
    test = Test(id="t", message=MESSAGE, files=[], context={}, checks={"c": {"output": spec}})
    run = Run(
        id="t#0",
        test=test,
        setting={},
        repeat=0,
        is_control=False,
        record=RunRecord(None, None, {}, None, 0, "0"),
        trace=[Step("message", "user", text=MESSAGE), Step("message", "agent", text=output)],
    )
    judge = JudgeSettings(**settings) if settings is not None else None
    service = JudgeService(judge, embed=embed or FakeEmbeddings()) if judges else None
    [result] = Evaluator(judges=service).evaluate_run(run)
    return result


def outcome(spec: dict[str, Any], **kwargs: Any) -> tuple[bool | None, str]:
    result = score(spec, **kwargs)
    return result.passed, result.explanation


def similar(threshold: Any = 0.9, to: Any = EXPECTED) -> dict[str, Any]:
    return {"similar_to": to, "threshold": threshold}


@pytest.mark.parametrize(
    ("output", "threshold", "expected"),
    [
        (CLOSE, 0.9, (True, "output: similarity 0.96, at least 0.9")),
        (FAR, 0.9, (False, "output: similarity 0.6, below 0.9")),
        (CLOSE, 0.96, (True, "output: similarity 0.96, at least 0.96")),  # on the threshold
        (FAR, 0, (True, "output: similarity 0.6, at least 0")),
    ],
)
def test_the_check_passes_when_the_similarity_reaches_the_threshold(
    output: str, threshold: float, expected: tuple[bool, str]
) -> None:
    assert outcome(similar(threshold), output=output) == expected


def test_both_texts_go_to_the_embedding_model() -> None:
    embed = FakeEmbeddings()
    score(similar(), embed=embed)
    assert embed.calls == [([EXPECTED, CLOSE], "nomic-embed-text")]


def test_not_similar_to_passes_when_the_texts_differ() -> None:
    assert outcome({"not": similar()}, output=FAR) == (
        True,
        "output: not (similarity 0.6, below 0.9)",
    )


@pytest.mark.parametrize(
    ("spec", "kwargs", "message"),
    [
        (
            {"similar_to": EXPECTED},
            {},
            "output: 'similar_to' needs a threshold beside it, such as threshold: 0.8",
        ),
        (similar(1.5), {}, "output: 'threshold' is a number from 0 to 1, not 1.5"),
        (similar("high"), {}, "output: 'threshold' is a number from 0 to 1, not 'high'"),
        (similar(True), {}, "output: 'threshold' is a number from 0 to 1, not True"),
        (similar(to=5), {}, "output: 'similar_to' compares with a text, not 5"),
        (
            similar(),
            {"settings": {"model": "llama3.1:8b"}},
            NO_EMBEDDING_MODEL,
        ),
        (
            similar(),
            {"settings": None},
            NO_EMBEDDING_MODEL,
        ),
        (
            similar(),
            {"embed": FakeEmbeddings(failure=JudgeError("could not reach the judge server"))},
            "output: could not reach the judge server",
        ),
        (
            similar(),
            {"output": BLANK},
            "output: an embedding is all zeros, so similarity cannot be measured",
        ),
        (
            similar(),
            {"judges": False},
            NO_SERVICE,
        ),
    ],
)
def test_mistakes_and_failures_are_errors(
    spec: dict[str, Any], kwargs: dict[str, Any], message: str
) -> None:
    assert outcome(spec, **kwargs) == (None, message)
