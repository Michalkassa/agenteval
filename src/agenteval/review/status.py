"""Where human review stands (design 8): picks, reviewers needed, agreement, the deadline.

The review page and the report both start from the same picks: the sampler with the
default review settings, each test's and each check's own `review:`, and a fixed seed.
A run counts as reviewed for a check once it has as many reviewers as the check needs;
each reviewer's latest verdict is the one that counts, and only while it reviewed the
judge (model and prompt) that gave the run's current verdict (6.16).
"""

from __future__ import annotations

import itertools
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

from agenteval.core.types import Run
from agenteval.language.schema.common import Review
from agenteval.metrics.stats import cohen_kappa
from agenteval.review.sampler import ReviewItem, review_for, sample_runs
from agenteval.review.store import Verdict, latest

SEED = 0  # the same picks every time
UNITS = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}

# Each run and check's verdicts, by reviewer.
Reviewed = dict[tuple[str, str], dict[str, bool]]


@dataclass(frozen=True)
class Agreement:
    check: str
    runs: int  # judged by two or more reviewers
    agreed: float  # share of those runs where every reviewer gave the same verdict
    kappa: float  # Cohen's kappa, the mean over pairs of reviewers


@dataclass(frozen=True)
class Status:
    check: str
    reviewed: int  # picked runs with every reviewer the check needs
    picked: int
    deadline: datetime | None  # None when the results never recorded when they were made


def picked(runs: list[Run]) -> list[ReviewItem]:
    return sample_runs(runs, Review(), seed=SEED)


def needed(run: Run, check: str) -> int:
    """How many reviewers the check needs on this run."""
    return review_for(run, check, Review()).reviewers or 1


def judged(verdicts: list[Verdict], runs: list[Run]) -> Reviewed:
    """Each reviewer's latest verdict per run and check, kept only if it reviewed the
    judge behind the run's verdict for that check (a check with no judge has none)."""
    judges = {(run.id, score.check): score.judged for run in runs for score in run.scores}
    found: Reviewed = defaultdict(dict)
    for verdict in latest(verdicts):
        if judges.get((verdict.run_id, verdict.check)) == verdict.judged:
            found[verdict.run_id, verdict.check][verdict.reviewer] = verdict.passed
    return found


def agreement(runs: list[Run], verdicts: list[Verdict]) -> list[Agreement]:
    """Agreement between reviewers, for each check that two or more judged on some run."""
    by_check: dict[str, dict[str, dict[str, bool]]] = defaultdict(dict)
    for (run_id, check), who in judged(verdicts, runs).items():
        if len(who) >= 2:
            by_check[check][run_id] = who
    return [_agreement(check, by_check[check]) for check in _checks(runs) if check in by_check]


def statuses(runs: list[Run], verdicts: list[Verdict], made: datetime | None) -> list[Status]:
    """How far review has got on each check picked on any run."""
    found = judged(verdicts, runs)
    reviewed: Counter[str] = Counter()
    picks: Counter[str] = Counter()
    deadlines: dict[str, datetime | None] = {}
    for item in picked(runs):
        for check in item.checks:
            picks[check] += 1
            reviewed[check] += len(found.get((item.run.id, check), {})) >= needed(item.run, check)
            deadlines.setdefault(check, _deadline(item.run, check, made))
    return [
        Status(check, reviewed[check], picks[check], deadlines[check])
        for check in _checks(runs)
        if check in picks
    ]


def duration(text: str) -> timedelta:
    """`30m`, `48h` or `7d` as a timedelta (the schema has already checked the form)."""
    return timedelta(**{UNITS[text[-1]]: int(text[:-1])})


def _agreement(check: str, runs: dict[str, dict[str, bool]]) -> Agreement:
    agreed = sum(len(set(who.values())) == 1 for who in runs.values()) / len(runs)
    reviewers = sorted({name for who in runs.values() for name in who})
    kappas = []
    for a, b in itertools.combinations(reviewers, 2):
        both = [who for who in runs.values() if a in who and b in who]
        if both:
            kappas.append(cohen_kappa([w[a] for w in both], [w[b] for w in both]))
    return Agreement(check, len(runs), agreed, sum(kappas) / len(kappas))


def _deadline(run: Run, check: str, made: datetime | None) -> datetime | None:
    if made is None:
        return None
    return made + duration(review_for(run, check, Review()).deadline or "48h")


def _checks(runs: list[Run]) -> list[str]:
    """Every check name, in the order first written."""
    return list(dict.fromkeys(name for run in runs for name in run.test.checks))
