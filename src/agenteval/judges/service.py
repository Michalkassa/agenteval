"""Judge service: scores `judge` checks by asking the judge model (design 4.1, 6.16, 14).

For each judge check it reads the judge as written, builds its prompt from the run's
input message and the subject as text, asks the model and reads the verdict. Every
failure is an error, never a pass or a fail. Each call is recorded as the model and a
hash of the prompt, which the score keeps.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agenteval.core.types import Judged
from agenteval.evaluation.matchers import MatchResult, error, verdict
from agenteval.evaluation.transforms import apply as apply_transform
from agenteval.judges import client
from agenteval.judges.cache import ReplyCache
from agenteval.judges.prompt import build_prompt
from agenteval.judges.spec import FromFile, judge_name, load_files, model_for, read_judge
from agenteval.judges.verdict import read_comparison, read_verdict
from agenteval.language.schema.project import JudgeSettings

Ask = Callable[[str, str, JudgeSettings], str]  # (prompt, model, settings) → the reply
Embed = Callable[[list[str], str, JudgeSettings], list[list[float]]]  # one per text
NO_MODEL = (
    "no judge model is set: set one under judge → model in agenteval.yaml, "
    "or as model on the judge."
)
NO_EMBEDDING_MODEL = (
    "no embedding model is set: set one under judge → embedding_model in agenteval.yaml."
)


class JudgeService:
    def __init__(
        self,
        settings: JudgeSettings | None,
        ask: Ask = client.ask,
        project: Path | None = None,
        cache: Path | None = None,
        embed: Embed = client.embed,
    ):
        self.settings = settings  # the project's `judge` settings, if it has any
        self.ask = ask  # a fake model in tests, never the network
        self.project = project or Path.cwd()  # where a judge's `file:` answers are read from
        self.cache = ReplyCache(cache) if cache is not None else None  # None: always ask
        self.embed = embed  # fixed embeddings in tests, never the network

    def judge(self, value: Any, subject: Any, input: str) -> tuple[MatchResult, tuple[Judged, ...]]:
        """The verdict of the judge written as `value` on `subject`, and the calls made.

        A compare judge is asked twice, with the answers swapped, so a model that prefers
        whichever answer it reads first cannot decide the verdict."""
        judge, problems = read_judge(value)
        if judge is None:
            return error(f"the judge is written wrong: {problems[0].message}"), ()
        model = model_for(judge, self.settings)
        if model is None:
            return error(NO_MODEL), ()
        for answer, what in ((judge.reference, "reference"), (judge.compare, "compare")):
            if isinstance(answer, FromFile) and not (self.project / answer.path).is_file():
                return error(f"the {what} file {answer.path!r} does not exist."), ()
        judge = load_files(judge, self.project)
        text = apply_transform("text", subject)
        replies: list[str] = []
        calls: list[Judged] = []
        for swapped in (False, True) if judge.compare is not None else (False,):
            prompt = build_prompt(judge, input, text, swapped)
            calls.append(
                Judged(
                    judge_name(model, self.settings), hashlib.sha256(prompt.encode()).hexdigest()
                )
            )
            try:
                replies.append(self._reply(prompt, model))
            except client.JudgeError as failed:
                return error(str(failed)), tuple(calls)
        if judge.compare is not None:
            return read_comparison(judge, replies), tuple(calls)
        return read_verdict(judge, replies[0]), tuple(calls)

    def similar(self, expected: str, subject: Any, threshold: float) -> MatchResult:
        """Whether `subject`, as text, is at least `threshold` similar to `expected`: the
        cosine similarity of their embeddings (design 6.8)."""
        settings = self.settings
        if settings is None or settings.embedding_model is None:
            return error(NO_EMBEDDING_MODEL)
        text = apply_transform("text", subject)
        try:
            first, second = self.embed([expected, text], settings.embedding_model, settings)
        except client.JudgeError as failed:
            return error(str(failed))
        similarity = _cosine(first, second)
        if similarity is None:
            return error("an embedding is all zeros, so similarity cannot be measured")
        shown = f"similarity {round(similarity, 2):g}"
        return verdict(
            similarity >= threshold,
            f"{shown}, at least {threshold:g}",
            f"{shown}, below {threshold:g}",
        )

    def _reply(self, prompt: str, model: str) -> str:
        """The model's reply to `prompt`, from the cache when it has been asked before.
        A call that failed raises `JudgeError` and is not cached."""
        name = judge_name(model, self.settings)
        cached = self.cache.get(prompt, name) if self.cache is not None else None
        if cached is not None:
            return cached
        reply = self.ask(prompt, model, self.settings or JudgeSettings())
        if self.cache is not None:
            self.cache.put(prompt, name, reply)
        return reply


def _cosine(first: list[float], second: list[float]) -> float | None:
    """The cosine similarity of two embeddings; None when either is all zeros."""
    norms = math.hypot(*first) * math.hypot(*second)
    if norms == 0:
        return None
    return sum(a * b for a, b in zip(first, second, strict=False)) / norms
