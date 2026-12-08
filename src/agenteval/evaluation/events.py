"""Event patterns and event checks (design 6.10).

Checks: happened, never, count, order, before, within, first, last, until, between.
"""

from __future__ import annotations

import json
from collections.abc import Collection
from typing import Any

from agenteval.core.types import Step
from agenteval.errors import did_you_mean
from agenteval.evaluation.matchers import MatchResult, combine, error, failed, match_all, verdict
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
        spec = _plain_means_equals(expected)
        if field == "args" and isinstance(expected, dict) and _only_matchers(expected):
            value = json.dumps(value, ensure_ascii=False)
        result = match_all(value, spec)
        results.append(MatchResult(result.passed, result.value, f"{field}: {result.explanation}"))
    return combine(results)


def _plain_means_equals(expected: Any) -> dict[str, Any]:
    """A plain value means `equals`, at any depth: `args: path: data.csv`."""
    if not isinstance(expected, dict):
        return {"equals": expected}
    if _only_matchers(expected):
        return expected
    return {k: v if _is_word(k, v) else _plain_means_equals(v) for k, v in expected.items()}


def _is_word(key: str, value: Any) -> bool:
    """A matcher, modifier or `not`; or a transform with checks under it. `code: fit()`
    under `args` is the `code` argument, not the `code` transform."""
    if key in ALL_MATCHERS or key in MATCHER_MODIFIERS or key == "not":
        return True
    return key in TRANSFORMS and (isinstance(value, dict) or key in ("count", "length"))


def _only_matchers(spec: dict[str, Any]) -> bool:
    return all(_is_word(key, value) for key, value in spec.items())


def window(
    trace: list[Step], start: dict[str, Any] | None, end: dict[str, Any] | None
) -> list[Step]:
    """The slice of the trace used by `until` and `between`."""
    raise NotImplementedError


EVENT_CHECKS_READY = ("happened", "never", "count", "first", "last")


def evaluate_event_check(
    kind: str, spec: Any, trace: list[Step], tools: Collection[str] | None = None
) -> MatchResult:
    """`happened`, `never` or `count` over a whole trace (design 6.10).

    With the agent's test-side tool names in `tools`, a pattern naming a tool the
    agent does not have is an error, so `never: tool: delete_file` cannot pass because
    the tool is misspelt or missing (design 9.3).
    """
    if kind not in EVENT_CHECKS_READY:
        return error(f"the event check {kind!r} is not available yet")
    if kind in ("first", "last"):
        return _first_or_last(kind, spec, trace, tools)
    if kind == "count":
        if not isinstance(spec, dict) or "of" not in spec:
            return error("'count' needs the events it counts under 'of', and a number matcher")
        pattern, rest = spec["of"], {k: v for k, v in spec.items() if k != "of"}
        if not rest:
            return error("'count' needs a number matcher beside 'of', such as at_most: 3")
    else:
        pattern, rest = spec, {}
    unknown = _unknown_tool(pattern, tools)
    if unknown is not None:
        return error(f"{kind}: {unknown}, so it cannot be checked")
    matched = []
    for number, step in enumerate(trace, start=1):
        result = matches_pattern(step, pattern)
        if result.error:
            return error(f"{kind}: {result.explanation}")
        if result.passed:
            matched.append(number)
    n = len(matched)
    if kind == "happened":
        return verdict(
            bool(matched),
            f"happened: event {matched[0] if matched else 0} matches",
            "happened: no event matches",
        )
    if kind == "never":
        return verdict(
            not matched,
            "never: no event matches",
            f"never: event {matched[0] if matched else 0} matches",
        )
    counted = match_all(n, rest)
    return MatchResult(counted.passed, counted.value, f"count: {n} matching: {counted.explanation}")


def _unknown_tool(pattern: Any, tools: Collection[str] | None) -> str | None:
    if tools is None or not isinstance(pattern, dict):
        return None
    tool = pattern.get("tool")
    if isinstance(tool, str) and tool not in tools:
        return f"the agent has no tool {tool!r}"
    return None


def _first_or_last(
    kind: str, spec: Any, trace: list[Step], tools: Collection[str] | None
) -> MatchResult:
    """The first or last event matching `of` must also match `check`."""
    if not isinstance(spec, dict) or set(spec) != {"of", "check"}:
        return error(
            f"'{kind}' needs 'of' (which events) and 'check' (what the chosen one must match)"
        )
    for pattern in (spec["of"], spec["check"]):
        unknown = _unknown_tool(pattern, tools)
        if unknown is not None:
            return error(f"{kind}: {unknown}, so it cannot be checked")
    numbered = list(enumerate(trace, start=1))
    for number, step in numbered if kind == "first" else reversed(numbered):
        chosen = matches_pattern(step, spec["of"])
        if chosen.error:
            return error(f"{kind}: of: {chosen.explanation}")
        if chosen.passed:
            result = matches_pattern(step, spec["check"])
            return MatchResult(
                result.passed, result.value, f"{kind} (event {number}): {result.explanation}"
            )
    return failed(f"{kind}: no event matches 'of'")
