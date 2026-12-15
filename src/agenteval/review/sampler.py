"""Pick checks on runs for blind human review (design 8).

Each check gets its own sample: `sample` of the runs it was scored on (rounded up),
spread evenly across settings and picked at random from a seed. On top of that,
every check whose outcome or severity is listed in `always` (default `failed`) is
reviewed. Settings come from the workflow, then the test, then the check itself.
Control runs are never reviewed.
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from dataclasses import dataclass
from itertools import zip_longest
from typing import Any

from agenteval.core.types import Run, Score
from agenteval.language.schema.common import Review
from agenteval.metrics.engine import setting_name

OUTCOME_WORDS = {True: "passed", False: "failed", None: "error"}


@dataclass(frozen=True)
class ReviewItem:
    """A run sent to review, and the checks on it the reviewer judges, in written order."""

    run: Run
    checks: tuple[str, ...]


def sample_runs(runs: list[Run], settings: Review, seed: int = 0) -> list[ReviewItem]:
    """The checks to review on each run, one item per run with any, in the order given."""
    picked: set[tuple[str, str]] = set()
    sampled_from: dict[tuple[str, float], list[Run]] = defaultdict(list)
    for run in runs:
        if run.is_control:
            continue
        for score in run.scores:
            review = _review_for(run, score.check, settings)
            if _always(review, score, run.test.checks.get(score.check)):
                picked.add((run.id, score.check))
            sampled_from[score.check, review.sample or 0].append(run)
    for (check, share), group in sampled_from.items():
        rng = random.Random(f"{seed}:{check}:{share}")
        picked.update((run.id, check) for run in _spread(group, share, rng))
    items = [
        ReviewItem(run, tuple(s.check for s in run.scores if (run.id, s.check) in picked))
        for run in runs
    ]
    return [item for item in items if item.checks]


def _review_for(run: Run, check: str, workflow: Review) -> Review:
    """The review settings for one check: the workflow's, then the test's, then the check's."""
    spec = run.test.checks.get(check)
    own = spec.get("review") if isinstance(spec, dict) else None
    merged = workflow.model_dump(exclude_none=True)
    for layer in (run.test.review, own or {}):
        merged |= {key: value for key, value in layer.items() if value is not None}
    return Review.model_validate(merged).resolved()


def _always(review: Review, score: Score, spec: Any) -> bool:
    """Whether the check's outcome on this run, or its severity, is listed in `always`."""
    severity = spec.get("severity", "major") if isinstance(spec, dict) else "major"
    words = set(review.always or [])
    return OUTCOME_WORDS[score.passed] in words or severity in words


def _spread(runs: list[Run], share: float, rng: random.Random) -> list[Run]:
    """`share` of `runs`, rounded up, taken in turn from each setting at random."""
    count = math.ceil(round(share * len(runs), 6))  # 0.3 * 10 is 3.0000000000000004
    by_setting: dict[str, list[Run]] = defaultdict(list)
    for run in sorted(runs, key=lambda r: r.id):
        by_setting[setting_name(run.setting)].append(run)
    settings = sorted(by_setting)
    rng.shuffle(settings)
    for name in settings:
        rng.shuffle(by_setting[name])
    in_turn = zip_longest(*(by_setting[name] for name in settings))
    return [run for row in in_turn for run in row if run is not None][:count]
