"""Event patterns and event checks (design 6.10).

Checks: happened, never, count, order, before, within, first, last, until, between.
"""

from __future__ import annotations

import json
from typing import Any

from agenteval.core.types import Step
from agenteval.errors import did_you_mean
from agenteval.evaluation.matchers import MatchResult, combine, error, failed, match_all
from agenteval.language.grammar import ALL_MATCHERS, EVENT_FIELDS, MATCHER_MODIFIERS, TRANSFORMS


def matches_pattern(step: Step, pattern: Any) -> MatchResult:
    """Whether one event matches a pattern: every field written must hold (design 6.10).

    A plain value means `equals`; a map holds matchers. An event without the field
    (a message has no `tool`) does not match, rather than being an error, so a pattern
    can be tried on every event of a trace. Under `args`, matchers alone check the
    arguments as text (`args: contains: test`); other keys go into an argument
    (`args: path: contains: test`).
    """
    if not isinstance(pattern, dict) or not pattern:
        return error(f"an event pattern needs fields such as type or tool, not {pattern!r}")
    results = []
    for field, expected in pattern.items():
        if field not in EVENT_FIELDS:
            message = f"{field!r} is not an event field; the fields are {', '.join(EVENT_FIELDS)}."
            hint = did_you_mean(field, EVENT_FIELDS)
            return error(f"{message} {hint}" if hint else message)
        value = getattr(step, "from_" if field == "from" else field)
        if value is None or value == {}:
            results.append(failed(f"{field}: the event has none"))
            continue
        spec = expected if isinstance(expected, dict) else {"equals": expected}
        if field == "args" and _only_matchers(spec):
            value = json.dumps(value, ensure_ascii=False)
        result = match_all(value, spec)
        results.append(MatchResult(result.passed, result.value, f"{field}: {result.explanation}"))
    return combine(results)


def _only_matchers(spec: dict[str, Any]) -> bool:
    words = ALL_MATCHERS | set(TRANSFORMS) | set(MATCHER_MODIFIERS) | {"not"}
    return all(key in words for key in spec)


def window(
    trace: list[Step], start: dict[str, Any] | None, end: dict[str, Any] | None
) -> list[Step]:
    """The slice of the trace used by `until` and `between`."""
    raise NotImplementedError


def evaluate_event_check(kind: str, spec: dict[str, Any], trace: list[Step]) -> bool:
    raise NotImplementedError
