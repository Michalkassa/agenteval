"""Judge service (design 4.1, 14).

One call per judge check, with its criteria and allowed context; cached by
(criteria, inputs) hash; explanations stored. Judges use a different model
from the agent's, so the agent never marks its own work (design 7).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agenteval.evaluation.matchers import MatchResult


@dataclass
class JudgeRequest:
    criteria: str
    subject: Any
    context: dict[str, Any]
    scale: str | None = None
    examples: list[Any] | None = None
    model: str | None = None


class JudgeService:
    def __init__(self, model: str, base_url: str | None = None, cache_dir: Path | None = None):
        self.model = model
        self.base_url = base_url
        self.cache_dir = cache_dir

    def judge(self, request: JudgeRequest) -> MatchResult:
        raise NotImplementedError

    def similar(self, a: str, b: str, threshold: float) -> MatchResult:
        """`similar_to` matcher."""
        raise NotImplementedError

    def cache_key(self, request: JudgeRequest) -> str:
        raise NotImplementedError
