"""Event patterns and event checks (design 6.10).

Checks: happened, never, count, order, before, within, first, last, until, between.
"""

from __future__ import annotations

import json
from collections.abc import Collection
from typing import Any

from agenteval.core.types import Step
from agenteval.errors import did_you_mean
from agenteval.evaluation.matchers import (
    MatchResult,
    combine,
    error,
    failed,
    match_all,
    passed,
    verdict,
)
from agenteval.language.grammar import (
    ALL_MATCHERS,
    EVENT_CHECKS,
    EVENT_FIELDS,
    MATCHER_MODIFIERS,
    TRANSFORMS,
)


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
        absent = _absent_args(value, expected) if field == "args" else []
        if absent:  # `args: code: fit()` on a call with no `code` argument
            results.append(failed(f"args: the call has no {absent[0]!r} argument"))
            continue
        spec = _plain_means_equals(expected)
        if field == "args" and isinstance(expected, dict) and _only_matchers(expected):
            value = json.dumps(value, ensure_ascii=False)
        result = match_all(value, spec)
        results.append(MatchResult(result.passed, result.value, f"{field}: {result.explanation}"))
    return combine(results)


def _absent_args(args: dict[str, Any], expected: Any) -> list[str]:
    """The arguments a pattern names, with a plain value, that the call doesn't have."""
    if not isinstance(expected, dict):
        return []
    return [key for key, value in expected.items() if not _is_word(key, value) and key not in args]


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


Numbered = list[tuple[int, Step]]  # events with their numbers in the whole run, from 1


def evaluate_event_check(
    kind: str, spec: Any, trace: list[Step], tools: Collection[str] | None = None
) -> MatchResult:
    """An event check over a whole trace (design 6.10).

    With the agent's test-side tool names in `tools`, a pattern naming a tool the
    agent does not have is an error, so `never: tool: delete_file` cannot pass because
    the tool is misspelt or missing (design 9.3).
    """
    return _check(kind, spec, list(enumerate(trace, start=1)), tools)


def _check(kind: str, spec: Any, events: Numbered, tools: Collection[str] | None) -> MatchResult:
    """An event check over `events`, which may be only part of a run."""
    if kind not in EVENT_CHECKS:
        return error(f"{kind!r} is not an event check; they are {', '.join(EVENT_CHECKS)}")
    if kind in ("first", "last"):
        return _first_or_last(kind, spec, events, tools)
    if kind in BY_KIND:
        return BY_KIND[kind](spec, events, tools)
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
    for number, step in events:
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
    kind: str, spec: Any, events: Numbered, tools: Collection[str] | None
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
    for number, step in events if kind == "first" else reversed(events):
        chosen = matches_pattern(step, spec["of"])
        if chosen.error:
            return error(f"{kind}: of: {chosen.explanation}")
        if chosen.passed:
            result = matches_pattern(step, spec["check"])
            return MatchResult(
                result.passed, result.value, f"{kind} (event {number}): {result.explanation}"
            )
    return failed(f"{kind}: no event matches 'of'")


def _next_match(pattern: Any, events: Numbered, after: int = 0) -> int | MatchResult | None:
    """The number of the first event after event `after` that matches `pattern`;
    None if none does, or the error if the pattern is written wrong."""
    for number, step in events:
        if number <= after:
            continue
        result = matches_pattern(step, pattern)
        if result.error:
            return result
        if result.passed:
            return number
    return None


def _events(numbers: list[int]) -> str:
    return f"event{'s' if len(numbers) > 1 else ''} {', '.join(map(str, numbers))}"


def _order(spec: Any, events: Numbered, tools: Collection[str] | None) -> MatchResult:
    """The patterns match events in the order listed, other events allowed in between.
    Each event counts for one pattern only."""
    if not isinstance(spec, list) or not spec:
        return error("'order' needs a list of event patterns, in the order they happen")
    for pattern in spec:
        unknown = _unknown_tool(pattern, tools)
        if unknown is not None:
            return error(f"order: {unknown}, so it cannot be checked")
    found: list[int] = []
    for place, pattern in enumerate(spec, start=1):
        number = _next_match(pattern, events, after=found[-1] if found else 0)
        if isinstance(number, MatchResult):
            return error(f"order: pattern {place}: {number.explanation}")
        if number is None:
            missing = f"no event matches pattern {place}"
            if not found:
                return failed(f"order: {missing}")
            matched = "pattern 1" if len(found) == 1 else f"patterns 1 to {len(found)}"
            return failed(
                f"order: {_events(found)} match{'es' if len(found) == 1 else ''} "
                f"{matched}, then {missing}"
            )
        found.append(number)
    return passed(f"order: {_events(found)} match in order")


def _before(spec: Any, events: Numbered, tools: Collection[str] | None) -> MatchResult:
    """No event matching `then` comes before the first event matching `first`, and at
    least one event matches `then`."""
    if not isinstance(spec, dict) or set(spec) != {"first", "then"}:
        return error("'before' needs 'first' and 'then', each an event pattern")
    at: dict[str, int | None] = {}
    for key in ("first", "then"):
        unknown = _unknown_tool(spec[key], tools)
        if unknown is not None:
            return error(f"before: {unknown}, so it cannot be checked")
        number = _next_match(spec[key], events)
        if isinstance(number, MatchResult):
            return error(f"before: {key}: {number.explanation}")
        at[key] = number
    first, then = at["first"], at["then"]
    if then is None:
        return failed("before: no event matches 'then'")
    if first is None or first >= then:
        return failed(f"before: event {then} matches 'then' before any event matches 'first'")
    return passed(f"before: event {first} comes before event {then}")


def _inner(owner: str, check: Any) -> tuple[str, Any] | MatchResult:
    """The one event check written under `check`, or the error saying what it must be."""
    if isinstance(check, dict) and len(check) == 1:
        [(kind, spec)] = check.items()
        if kind in EVENT_CHECKS:
            return kind, spec
        return error(
            f"{owner}: 'check' is one event check, such as never or happened, not {kind!r}"
        )
    return error(f"{owner}: 'check' is one event check, such as never or happened")


def _in_window(
    where: str, inner: tuple[str, Any], part: Numbered, tools: Collection[str] | None
) -> MatchResult:
    result = _check(*inner, part, tools)
    return MatchResult(result.passed, result.value, f"{where}: {result.explanation}")


def _until(spec: Any, events: Numbered, tools: Collection[str] | None) -> MatchResult:
    """`check` holds on the events before the first one matching `event`, or on the
    whole run if none does."""
    if not isinstance(spec, dict) or set(spec) != {"event", "check"}:
        return error("'until' needs 'event' (when to stop) and 'check' (what holds until then)")
    inner = _inner("until", spec["check"])
    if isinstance(inner, MatchResult):
        return inner
    unknown = _unknown_tool(spec["event"], tools)
    if unknown is not None:
        return error(f"until: {unknown}, so it cannot be checked")
    stop = _next_match(spec["event"], events)
    if isinstance(stop, MatchResult):
        return error(f"until: event: {stop.explanation}")
    if stop is None:
        return _in_window("until the end, as no event matches 'event'", inner, events, tools)
    return _in_window(f"until event {stop}", inner, [e for e in events if e[0] < stop], tools)


def _between(spec: Any, events: Numbered, tools: Collection[str] | None) -> MatchResult:
    """`check` holds in every window: the events after one matching `start` and before
    the next one matching `end`, or to the end of the run. A `start` inside a window
    opens no other. With no `start` event there is no window, and nothing to break."""
    keys = ("start", "end", "check")
    if not isinstance(spec, dict) or set(spec) != set(keys) or None in spec.values():
        return error(
            "'between' needs 'start', 'end' and 'check': where each window opens, "
            "where it closes, and what holds in it"
        )
    inner = _inner("between", spec["check"])
    if isinstance(inner, MatchResult):
        return inner
    marks: dict[str, list[int]] = {"start": [], "end": []}
    for key, found in marks.items():
        unknown = _unknown_tool(spec[key], tools)
        if unknown is not None:
            return error(f"between: {unknown}, so it cannot be checked")
        for number, step in events:
            result = matches_pattern(step, spec[key])
            if result.error:
                return error(f"between: {key}: {result.explanation}")
            if result.passed:
                found.append(number)
    windows = _windows(marks["start"], marks["end"])
    if not windows:
        return passed("between: no event matches 'start', so there is no window")
    results = []
    for opened, closed in windows:
        part = [e for e in events if e[0] > opened and (closed is None or e[0] < closed)]
        results.append((opened, closed, _check(*inner, part, tools)))
    broken = [r for r in results if r[2].error] or [r for r in results if not r[2].passed]
    if broken:
        opened, closed, result = broken[0]
        shut = "the end" if closed is None else f"event {closed}"
        explanation = f"between event {opened} and {shut}: {result.explanation}"
        return MatchResult(result.passed, result.value, explanation)
    count = f"{len(windows)} window{'s' if len(windows) > 1 else ''}"
    return passed(f"between ({count}): {results[-1][2].explanation}")


def _windows(starts: list[int], ends: list[int]) -> list[tuple[int, int | None]]:
    """Each window's opening event and closing event (None: it runs to the end)."""
    windows: list[tuple[int, int | None]] = []
    after = 0
    for opened in starts:
        if opened <= after:
            continue
        closed = next((number for number in ends if number > opened), None)
        windows.append((opened, closed))
        if closed is None:
            break
        after = closed
    return windows


LIMITS = ("steps", "turns", "seconds")


def _within(spec: Any, events: Numbered, tools: Collection[str] | None) -> MatchResult:
    """`check` holds on the start of the run, until so many steps (events that aren't
    the user's), turns (a user message and what follows it) or seconds are used up."""
    units = [unit for unit in LIMITS if isinstance(spec, dict) and unit in spec]
    if len(units) != 1 or set(spec) != {units[0], "check"}:
        return error("'within' needs one of 'steps', 'turns' or 'seconds', and 'check'")
    unit, limit = units[0], spec[units[0]]
    whole = unit != "seconds"
    if not _is_limit(limit, whole):
        number = "a whole number" if whole else "a number"
        return error(f"within: {unit!r} is {number} above 0, not {limit!r}")
    inner = _inner("within", spec["check"])
    if isinstance(inner, MatchResult):
        return inner
    part = _start_of_run(unit, limit, events)
    name = unit[:-1] if limit == 1 else unit
    return _in_window(f"within {limit:g} {name} ({_span(part)})", inner, part, tools)


def _is_limit(limit: Any, whole: bool) -> bool:
    kinds = int if whole else (int, float)
    return isinstance(limit, kinds) and not isinstance(limit, bool) and limit > 0


def _start_of_run(unit: str, limit: float, events: Numbered) -> Numbered:
    """The events from the start of the run until `limit` steps, turns or seconds are
    used up. A step is an event that isn't the user's, and ends the window when it is
    the last one allowed; a turn starts at a user message; seconds add up."""
    part: Numbered = []
    used: float = 0
    for number, step in events:
        if unit == "steps" and used == limit:
            break
        used += _uses(unit, step)
        if used > limit:
            break
        part.append((number, step))
    return part


def _uses(unit: str, step: Step) -> float:
    """How much of a `within` limit one event uses."""
    if unit == "seconds":
        return step.seconds
    if unit == "turns":
        return step.type == "message" and step.actor == "user"
    return step.actor != "user"


def _span(part: Numbered) -> str:
    if not part:
        return "no events"
    if len(part) == 1:
        return f"event {part[0][0]}"
    return f"events {part[0][0]} to {part[-1][0]}"


BY_KIND = {
    "order": _order,
    "before": _before,
    "within": _within,
    "until": _until,
    "between": _between,
}
