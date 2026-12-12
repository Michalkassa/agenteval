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


def read_verdict(judge: Judge, reply: str) -> MatchResult:
    """Pass, fail or error from the judge model's `reply`, explained by its verdict and reason."""
    if not reply.strip():
        return error("the judge gave no reply.")
    data = _json(reply)
    if not isinstance(data, dict) or "verdict" not in data:
        return error(f"the judge's reply is not JSON with a verdict: {reply[:QUOTED]!r}")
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
