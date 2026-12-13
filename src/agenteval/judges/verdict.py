"""Reading a judge's reply: a level of its scale, or an error (design 6.16).

The reply must be JSON whose `verdict` is a level of the judge's scale. A verdict at or
above the pass level passes, one below fails, and anything else is an error, never a
pass or a fail. The value is the verdict's place on the scale, 0 for the worst level to
1 for the best, so `partial` and `mean` work on judge checks.
"""

from __future__ import annotations

import json
import re
from typing import Any

from agenteval.evaluation.matchers import MatchResult, error
from agenteval.judges.spec import Judge

QUOTED = 200  # characters of an unreadable reply quoted in the error
FENCE = re.compile(r"```(?:json)?[ \t]*\n(.*?)```", re.DOTALL)
# What a compare verdict says about the run's answer: as answer A, then as answer B.
FOR_RUN = (
    {"A": "better", "B": "worse", "TIE": "tie"},
    {"A": "worse", "B": "better", "TIE": "tie"},
)


def read_verdict(judge: Judge, reply: str) -> MatchResult:
    """Pass, fail or error from the judge model's `reply`, explained by its verdict and reason."""
    data = _reply(reply)
    if isinstance(data, MatchResult):
        return data
    labels = [level.label for level in judge.scale]
    place = _place(data["verdict"], labels)
    if place is None:
        return error(
            f"the judge's verdict {str(data['verdict'])!r} is not on the scale "
            f"({', '.join(labels)})."
        )
    explanation = f"{labels[place]} ({place + 1} of {len(labels)})"
    if data.get("reason"):
        explanation += f": {data['reason']}"
    passes = place >= labels.index(judge.pass_level)
    return MatchResult(passes, place / (len(labels) - 1), explanation)


def read_comparison(judge: Judge, replies: list[str]) -> MatchResult:
    """Pass, fail or error from a compare judge's two replies: the first with the run's
    answer as A, the second with it as B. The same verdict both ways stands; one that
    changes with the order is a tie, since the model only preferred a place."""
    verdicts = []
    for swapped, reply in enumerate(replies):
        data = _reply(reply)
        if isinstance(data, MatchResult):
            return data
        label = FOR_RUN[swapped].get(str(data["verdict"]).strip().upper())
        if label is None:
            return error(f"the judge's verdict {str(data['verdict'])!r} is not A, B or tie.")
        verdicts.append((label, data.get("reason")))
    (first, reason), (second, _) = verdicts
    if first == second:
        label, note = first, " both ways" + (f": {reason}" if reason else "")
    else:
        label = "tie"
        note = (
            f": the verdict changed with the order: {first} with the run's answer as A, "
            f"{second} with it as B"
        )
    labels = [level.label for level in judge.scale]
    place = labels.index(label)
    passes = place >= labels.index(judge.pass_level)
    return MatchResult(
        passes, place / (len(labels) - 1), f"{label} ({place + 1} of {len(labels)}){note}"
    )


def _reply(reply: str) -> dict[str, Any] | MatchResult:
    """The JSON object in `reply`, or the error saying why it has no verdict."""
    if not reply.strip():
        return error("the judge gave no reply.")
    data = _json(reply)
    if not isinstance(data, dict) or "verdict" not in data:
        return error(f"the judge's reply is not JSON with a verdict: {reply[:QUOTED]!r}")
    return data


def _json(reply: str) -> Any:
    """The JSON in `reply`, read from inside a ```json fence if it has one; None if none."""
    fenced = FENCE.search(reply)
    try:
        return json.loads(fenced[1] if fenced else reply)
    except ValueError:
        return None


def _place(verdict: Any, labels: list[str]) -> int | None:
    """Where `verdict` is on the scale, ignoring case and surrounding spaces."""
    wanted = str(verdict).strip().casefold()
    found = [index for index, label in enumerate(labels) if label.strip().casefold() == wanted]
    return found[0] if found else None
