"""Matchers: how a check compares (design 6.8). Several under one subject must all hold.

Each matcher gives one of three outcomes: pass, fail, or error (`passed` is None),
with an explanation a person can read. An error means the check could not be
decided: the subject is missing (design 9.3), the value has the wrong type for
the matcher, or the matcher is written wrong. An error is never turned into a
pass or a fail.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any

from agenteval.core.types import Missing
from agenteval.evaluation.transforms import TRANSFORMS as TRANSFORM_FNS
from agenteval.evaluation.transforms import TransformError
from agenteval.evaluation.transforms import apply as apply_transform
from agenteval.language.grammar import ALL_MATCHERS, MATCHER_MODIFIERS, TRANSFORMS


@dataclass
class MatchResult:
    passed: bool | None  # None: an error, the check could not be decided
    value: float  # 1.0 for a pass, 0.0 otherwise
    explanation: str

    @property
    def error(self) -> bool:
        return self.passed is None


def passed(explanation: str) -> MatchResult:
    return MatchResult(True, 1.0, explanation)


def failed(explanation: str) -> MatchResult:
    return MatchResult(False, 0.0, explanation)


def error(explanation: str) -> MatchResult:
    return MatchResult(None, 0.0, explanation)


def verdict(ok: bool, yes: str, no: str) -> MatchResult:
    return passed(yes) if ok else failed(no)


MatcherFn = Callable[[Any, Any, dict[str, Any]], MatchResult]  # (actual, expected, modifiers)
MATCHERS: dict[str, MatcherFn] = {}


def matcher(name: str) -> Callable[[MatcherFn], MatcherFn]:
    def decorator(fn: MatcherFn) -> MatcherFn:
        MATCHERS[name] = fn
        return fn

    return decorator


def match_all(actual: Any, spec: Any) -> MatchResult:
    """Apply every matcher in `spec`; keys that are not matchers go into that field.

    Modifiers (`case_sensitive`, `tolerance`, ...) apply to every matcher beside
    them. `not` holds matchers and passes when they fail. Any error makes the whole
    result an error; otherwise any fail makes it a fail.
    """
    if not isinstance(spec, dict):
        return error(f"expected matchers indented below the subject, not {_shown(spec)}")
    if "where" in spec:
        return _match_where(actual, spec)
    compared = [key for key in COMPARED if key in spec]
    if compared:
        return _match_compared(actual, compared[0], spec)
    modifiers = {
        k: v for k, v in spec.items() if k in MATCHER_MODIFIERS and not _is_own_field(actual, k, v)
    }  # `state: model: …` is the model field, not judge's `model`
    results: list[MatchResult] = []
    for key, expected in spec.items():
        if key in modifiers:
            continue
        if key == "not":
            inner = match_all(actual, expected)
            if inner.error:
                results.append(inner)
            else:
                results.append(
                    verdict(not inner.passed, f"not ({inner.explanation})", inner.explanation)
                )
        elif _is_own_field(actual, key, expected):
            results.append(_match_field(actual, key, expected))
        elif key in MATCHERS:
            if isinstance(actual, Missing) and key != "exists":
                results.append(error(f"{actual}, so '{key}' cannot be checked"))
            else:
                results.append(MATCHERS[key](actual, expected, modifiers))
        elif key in TRANSFORM_FNS:
            results.append(_match_transformed(actual, key, expected))
        elif key in ALL_MATCHERS or key in TRANSFORMS:
            what = "matcher" if key in ALL_MATCHERS else "transform"
            results.append(error(f"the {what} '{key}' is not available yet"))
        else:
            results.append(_match_field(actual, key, expected))
    return combine(results)


def _is_own_field(actual: Any, key: str, expected: Any) -> bool:
    """Whether `key` means a field of the map, though a matcher or transform has its name.

    Events have a `type`, tool calls may have a `code` or `text` argument: when the map
    has the field and checks are written under it (`type: equals: handoff`), it is the
    field. `type: text` or `count: 2` are still the matcher and the transform.
    """
    return isinstance(actual, dict) and key in actual and isinstance(expected, dict)


def _match_field(actual: Any, key: str, expected: Any) -> MatchResult:
    before = START.get()
    with start_at(before if before is NO_START else _field(before, key)):
        inner = match_all(_field(actual, key), expected)
    return MatchResult(inner.passed, inner.value, f"{key}: {inner.explanation}")


def _match_transformed(actual: Any, name: str, expected: Any) -> MatchResult:
    """Reshape `actual`, then check the result with what is written under the transform.

    `count: 3` and `length: 3` are short for `equals: 3` under them.
    """
    try:
        value = apply_transform(name, actual)
    except TransformError as e:
        return error(f"{name}: {e}")
    if name in ("count", "length") and not isinstance(expected, dict):
        expected = {"equals": expected}
    with start_at(_transformed_start(name)):
        inner = match_all(value, expected)
    return MatchResult(inner.passed, inner.value, f"{name}: {inner.explanation}")


def _match_where(actual: Any, spec: dict[str, Any]) -> MatchResult:
    """Keep the items of a list that pass the `where` check, then check the rest of `spec`.

    An item the check cannot decide makes the whole check an error, so a misspelt
    field cannot quietly filter every item out.
    """
    rest = {k: v for k, v in spec.items() if k != "where"}
    if isinstance(actual, Missing):
        return match_all(actual, rest)
    if not isinstance(actual, list):
        return error(f"'where' needs a list, but the value is {_shown(actual)}")
    kept = []
    for number, item in enumerate(actual, start=1):
        with start_at(NO_START):
            result = match_all(item, spec["where"])
        if result.error:
            return error(f"where: item {number}: {result.explanation}")
        if result.passed:
            kept.append(item)
    inner = match_all(kept, rest)
    return MatchResult(
        inner.passed, inner.value, f"where ({len(kept)} of {len(actual)}): {inner.explanation}"
    )


def combine(results: list[MatchResult]) -> MatchResult:
    """One result for several: any error makes an error, otherwise any fail a fail.
    A single result stands as it is, so a judge's place on its scale is kept as the value."""
    if not results:
        return passed("nothing to check")
    if len(results) == 1:
        return results[0]
    explanation = "; ".join(r.explanation for r in results)
    if any(r.error for r in results):
        return error("; ".join(r.explanation for r in results if r.error))
    if not all(r.passed for r in results):
        return failed("; ".join(r.explanation for r in results if not r.passed))
    return passed(explanation)


def _field(actual: Any, key: str) -> Any:
    if isinstance(actual, Missing):
        return Missing(f"{actual.what} → {key}" if actual.what else key)
    if isinstance(actual, dict) and key in actual:
        return actual[key]
    return Missing(key)


# Helpers.

_PREVIEW = 60


def _shown(value: Any) -> str:
    """A short, readable form of a value for explanations."""
    if isinstance(value, str):
        text = value if len(value) <= _PREVIEW else value[: _PREVIEW - 1] + "…"
        return repr(text)
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (list, dict)):
        text = repr(value)
        return text if len(text) <= _PREVIEW else text[: _PREVIEW - 1] + "…"
    return str(value)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _number(value: Any) -> float | None:
    """A number, or text that is exactly a number; None otherwise."""
    if _is_number(value):
        return float(value)
    if isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            return None
        return number if math.isfinite(number) else None
    return None


def _text(value: Any) -> str | None:
    if isinstance(value, str):
        return value
    if _is_number(value):
        return str(value)
    return None


def _fold(modifiers: dict[str, Any]) -> Callable[[str], str]:
    return str if modifiers.get("case_sensitive", True) else str.casefold


def _same(a: Any, b: Any, fold: Callable[[str], str]) -> bool:
    if isinstance(a, str) and isinstance(b, str):
        return fold(a) == fold(b)
    na, nb = _number(a), _number(b)
    if _is_number(a) or _is_number(b):
        return na is not None and nb is not None and na == nb
    return bool(a == b)


def _kind(value: Any) -> str:
    if isinstance(value, bool):
        return "bool"
    if _is_number(value):
        return "number"
    if isinstance(value, str):
        return "text"
    if isinstance(value, list):
        return "list"
    if isinstance(value, dict):
        return "map"
    return "nothing" if value is None else type(value).__name__


# Text (and equals for anything).


@matcher("equals")
def _equals(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
    ok = _same(actual, expected, _fold(modifiers))
    return verdict(ok, f"equals {_shown(expected)}", f"is {_shown(actual)}, not {_shown(expected)}")


@matcher("contains")
def _contains(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
    fold = _fold(modifiers)
    if isinstance(actual, list):
        ok = any(_same(item, expected, fold) for item in actual)
        return verdict(
            ok,
            f"has {_shown(expected)}",
            f"{_shown(expected)} is not among {_count(len(actual), 'item')}",
        )
    text = _text(actual)
    if text is None:
        return error(f"'contains' needs text or a list, but the value is a {_kind(actual)}")
    needle = str(expected)
    ok = fold(needle) in fold(text)
    return verdict(
        ok, f"contains {_shown(needle)}", f"{_shown(needle)} not found in {_shown(text)}"
    )


def _all_or_any(name: str, need_all: bool) -> MatcherFn:
    def match(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
        if not isinstance(expected, list) or not expected:
            return error(f"'{name}' needs a list of values, one per line starting with '- '")
        found = [_contains(actual, item, modifiers) for item in expected]
        broken = [r for r in found if r.error]
        if broken:
            return broken[0]
        hits = [item for item, r in zip(expected, found, strict=True) if r.passed]
        misses = [item for item, r in zip(expected, found, strict=True) if not r.passed]
        listed = ", ".join(_shown(i) for i in (misses if need_all else expected))
        if need_all:
            return verdict(not misses, f"contains all of {len(expected)}", f"missing {listed}")
        return verdict(
            bool(hits), f"contains {_shown(hits[0]) if hits else ''}", f"none of {listed} found"
        )

    return match


matcher("contains_all")(_all_or_any("contains_all", need_all=True))
matcher("contains_any")(_all_or_any("contains_any", need_all=False))


def _edge(name: str, at_start: bool) -> MatcherFn:
    def match(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
        text = _text(actual)
        if text is None:
            return error(f"'{name}' needs text, but the value is a {_kind(actual)}")
        fold = _fold(modifiers)
        a, e = fold(text), fold(str(expected))
        ok = a.startswith(e) if at_start else a.endswith(e)
        where = "starts" if at_start else "ends"
        return verdict(
            ok,
            f"{where} with {_shown(str(expected))}",
            f"{_shown(text)} does not {where[:-1]} with {_shown(str(expected))}",
        )

    return match


matcher("starts_with")(_edge("starts_with", at_start=True))
matcher("ends_with")(_edge("ends_with", at_start=False))


@matcher("matches")
def _matches(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
    text = _text(actual)
    if text is None:
        return error(f"'matches' needs text, but the value is a {_kind(actual)}")
    flags = 0 if modifiers.get("case_sensitive", True) else re.IGNORECASE
    try:
        pattern = re.compile(str(expected), flags)
    except re.error as exc:
        return error(f"the pattern {_shown(str(expected))} is not valid: {exc}")
    found = pattern.search(text)
    return verdict(
        found is not None,
        f"matches {_shown(str(expected))} at {_shown(found[0]) if found else ''}",
        f"{_shown(text)} does not match {_shown(str(expected))}",
    )


# Numbers.


def _compare(name: str, test: Callable[[float, float], bool], words: str) -> MatcherFn:
    def match(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
        limit = _number(expected) if not isinstance(expected, str) else None
        if limit is None:
            return error(f"'{name}' needs a number, not {_shown(expected)}")
        value = _number(actual)
        if value is None:
            return error(f"'{name}' needs a number, but the value is {_shown(actual)}")
        return verdict(
            test(value, limit),
            f"{_plain(value)} is {words} {_plain(limit)}",
            f"{_plain(value)} is not {words} {_plain(limit)}",
        )

    return match


def _plain(number: float) -> str:
    return str(int(number)) if number.is_integer() else str(number)


matcher("less_than")(_compare("less_than", lambda a, b: a < b, "less than"))
matcher("at_most")(_compare("at_most", lambda a, b: a <= b, "at most"))
matcher("greater_than")(_compare("greater_than", lambda a, b: a > b, "greater than"))
matcher("at_least")(_compare("at_least", lambda a, b: a >= b, "at least"))

APPROX_DEFAULT = 0.01  # a share of the expected value, when no `tolerance` is given


@matcher("approx")
def _approx(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
    target = _number(expected) if not isinstance(expected, str) else None
    if target is None:
        return error(f"'approx' needs a number, not {_shown(expected)}")
    value = _number(actual)
    if value is None:
        return error(f"'approx' needs a number, but the value is {_shown(actual)}")
    tolerance = modifiers.get("tolerance")
    if tolerance is None:
        allowed = abs(target) * APPROX_DEFAULT
    elif _is_number(tolerance) and tolerance >= 0:
        allowed = float(tolerance)
    else:
        return error(f"'tolerance' needs a number of 0 or more, not {_shown(tolerance)}")
    off = abs(value - target)
    return verdict(
        off <= allowed + 1e-12,
        f"{_plain(value)} is within {_plain(allowed)} of {_plain(target)}",
        f"{_plain(value)} is {_plain(round(off, 12))} from {_plain(target)}; "
        f"at most {_plain(allowed)} allowed",
    )


@matcher("between")
def _between(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
    bounds = expected if isinstance(expected, dict) else modifiers
    low = _number(bounds.get("min")) if _is_number(bounds.get("min")) else None
    high = _number(bounds.get("max")) if _is_number(bounds.get("max")) else None
    if low is None or high is None:
        return error("'between' needs a number for each of min and max, indented below it")
    if low >= high:
        return error(f"'between' needs min below max, not min {_plain(low)} and max {_plain(high)}")
    value = _number(actual)
    if value is None:
        return error(f"'between' needs a number, but the value is {_shown(actual)}")
    return verdict(
        low <= value <= high,
        f"{_plain(value)} is between {_plain(low)} and {_plain(high)}",
        f"{_plain(value)} is not between {_plain(low)} and {_plain(high)}",
    )


# Presence and type.


def _yes_no(name: str, expected: Any) -> MatchResult | None:
    if isinstance(expected, bool):
        return None
    return error(f"'{name}' takes true or false, not {_shown(expected)}")


@matcher("exists")
def _exists(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
    wrong = _yes_no("exists", expected)
    if wrong is not None:
        return wrong
    there = not isinstance(actual, Missing)
    if expected:
        return verdict(there, "exists", str(actual))
    return verdict(not there, str(actual), "exists, but should not")


@matcher("empty")
def _empty(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
    wrong = _yes_no("empty", expected)
    if wrong is not None:
        return wrong
    if isinstance(actual, str):
        is_empty = not actual.strip()
    elif isinstance(actual, (list, dict)) or actual is None:
        is_empty = not actual
    else:
        return error(f"'empty' needs text, a list or a map, but the value is a {_kind(actual)}")
    if expected:
        return verdict(is_empty, "is empty", f"is not empty: {_shown(actual)}")
    return verdict(not is_empty, f"is not empty: {_shown(actual)}", "is empty")


TYPES = ("text", "number", "list", "map", "bool")


@matcher("type")
def _type(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
    if expected not in TYPES:
        return error(f"'type' is one of {', '.join(TYPES)}, not {_shown(expected)}")
    kind = _kind(actual)
    return verdict(kind == expected, f"is {_a(kind)}", f"is {_a(kind)}, not {_a(str(expected))}")


def _a(kind: str) -> str:
    return "text" if kind in ("text", "nothing") else f"a {kind}"


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" + ("" if n == 1 else "s")


# Membership.


@matcher("one_of")
def _one_of(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
    if not isinstance(expected, list) or not expected:
        return error("'one_of' needs a list of options, one per line starting with '- '")
    fold = _fold(modifiers)
    ok = any(_same(actual, option, fold) for option in expected)
    listed = ", ".join(_shown(o) for o in expected)
    return verdict(
        ok, f"{_shown(actual)} is one of {listed}", f"{_shown(actual)} is not one of {listed}"
    )


@matcher("in")
def _in(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
    """The value is an item of a list, or appears in a text."""
    if isinstance(expected, list):
        return _one_of(actual, expected, modifiers)
    haystack = _text(expected)
    needle = _text(actual)
    if haystack is None:
        return error(f"'in' needs a list or text, not {_shown(expected)}")
    if needle is None:
        return error(f"'in' on text needs text, but the value is {_a(_kind(actual))}")
    fold = _fold(modifiers)
    ok = fold(needle) in fold(haystack)
    return verdict(
        ok,
        f"{_shown(needle)} is in {_shown(haystack)}",
        f"{_shown(needle)} is not in {_shown(haystack)}",
    )


def _subset(name: str, actual_inside: bool) -> MatcherFn:
    def match(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
        if not isinstance(expected, list):
            return error(f"'{name}' needs a list of values, one per line starting with '- '")
        if not isinstance(actual, list):
            return error(f"'{name}' needs a list, but the value is {_a(_kind(actual))}")
        fold = _fold(modifiers)
        inner, outer = (actual, expected) if actual_inside else (expected, actual)
        left_out = [item for item in inner if not any(_same(item, o, fold) for o in outer)]
        listed = ", ".join(_shown(i) for i in left_out)
        if actual_inside:
            return verdict(
                not left_out, f"every item is among {len(expected)}", f"{listed} not allowed"
            )
        return verdict(not left_out, f"has all {len(expected)}", f"missing {listed}")

    return match


matcher("subset_of")(_subset("subset_of", actual_inside=True))
matcher("superset_of")(_subset("superset_of", actual_inside=False))


# Lists. `count` and `length` are transforms (`count: 3` is `count: equals: 3`).


@matcher("has")
def _has(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
    """Some item of the list has these fields, with these values (or passing these checks)."""
    if not isinstance(expected, dict) or not expected:
        return error("'has' needs the fields an item must have, indented below it")
    if not isinstance(actual, list):
        return error(f"'has' needs a list, but the value is {_a(_kind(actual))}")
    spec = {k: v if isinstance(v, dict) else {"equals": v} for k, v in expected.items()}
    if modifiers.get("case_sensitive") is False:
        spec = {k: {**v, "case_sensitive": False} for k, v in spec.items()}
    for item in actual:
        if not isinstance(item, dict) or any(k not in item for k in spec):
            continue  # an item without these fields is not the one
        with start_at(NO_START):
            result = match_all(item, spec)
        if result.error:
            return result
        if result.passed:
            return passed(f"has an item with {_fields(expected)}")
    return failed(f"no item has {_fields(expected)}")


ORDERS = {True: "ascending", "ascending": "ascending", "descending": "descending", False: None}


@matcher("sorted")
def _sorted(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
    """`true` or `ascending`, `descending`, or `false` for a list that is not sorted."""
    if expected not in ORDERS:
        return error(f"'sorted' takes true, false, ascending or descending, not {_shown(expected)}")
    if not isinstance(actual, list):
        return error(f"'sorted' needs a list, but the value is {_a(_kind(actual))}")
    keys = [_number(item) if _number(item) is not None else item for item in actual]
    if not (all(isinstance(k, float) for k in keys) or all(isinstance(k, str) for k in keys)):
        return error("'sorted' needs a list of all numbers or all text")
    order = ORDERS[expected] or "ascending"
    pairs = list(pairwise(keys))
    if order == "ascending":
        bad = next((i for i, (a, b) in enumerate(pairs) if a > b), None)  # type: ignore[operator]
    else:
        bad = next((i for i, (a, b) in enumerate(pairs) if a < b), None)  # type: ignore[operator]
    is_sorted = bad is None
    where = "" if bad is None else f": {_shown(actual[bad])} comes before {_shown(actual[bad + 1])}"
    if expected is False:
        return verdict(not is_sorted, "is not sorted", "is sorted")
    return verdict(is_sorted, f"is sorted {order}", f"is not sorted {order}{where}")


@matcher("unique")
def _unique(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
    wrong = _yes_no("unique", expected)
    if wrong is not None:
        return wrong
    if not isinstance(actual, list):
        return error(f"'unique' needs a list, but the value is {_a(_kind(actual))}")
    fold = _fold(modifiers)
    seen: list[Any] = []
    repeated = None
    for item in actual:
        if any(_same(item, s, fold) for s in seen):
            repeated = item
            break
        seen.append(item)
    if expected:
        return verdict(
            repeated is None, "has no repeats", f"{_shown(repeated)} appears more than once"
        )
    return verdict(repeated is not None, f"{_shown(repeated)} repeats", "has no repeats")


# Each item.


def _each_item(name: str) -> MatcherFn:
    def match(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
        if isinstance(actual, dict):  # a map's values, such as the files a glob matched
            items = [(str(k), v) for k, v in actual.items()]
        elif isinstance(actual, list):
            items = [(f"item {n}", v) for n, v in enumerate(actual, start=1)]
        else:
            return error(f"'{name}' needs a list or a map, but the value is {_a(_kind(actual))}")
        spec = expected if isinstance(expected, dict) else {"equals": expected}
        with start_at(NO_START):  # items are not matched to their start yet
            results = [(label, match_all(item, spec)) for label, item in items]
        broken = [(label, r) for label, r in results if r.error]
        if broken:
            label, r = broken[0]
            return error(f"{label}: {r.explanation}")
        passing = [label for label, r in results if r.passed]
        failing = [(label, r) for label, r in results if not r.passed]
        if name == "each":
            if failing:
                label, r = failing[0]
                return failed(f"{label}: {r.explanation}")
            return passed(f"all {_count(len(items), 'item')} pass")
        if name == "some":
            return verdict(
                bool(passing),
                f"{passing[0] if passing else ''} passes",
                f"none of {_count(len(items), 'item')} pass",
            )
        return verdict(
            not passing,
            f"none of {_count(len(items), 'item')} pass",
            f"{passing[0] if passing else ''} passes, but should not",
        )

    return match


matcher("each")(_each_item("each"))
matcher("some")(_each_item("some"))
matcher("no")(_each_item("no"))


# Structure.


@matcher("keys")
def _keys(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
    """A list: the map has at least these keys. Matchers: they check the list of keys."""
    if not isinstance(actual, dict):
        return error(f"'keys' needs a map, but the value is {_a(_kind(actual))}")
    if isinstance(expected, dict):
        inner = match_all(list(actual), expected)
        return MatchResult(inner.passed, inner.value, f"keys: {inner.explanation}")
    if not isinstance(expected, list) or not expected:
        return error("'keys' needs a list of keys, or matchers indented below it")
    missing = [k for k in expected if k not in actual]
    listed = ", ".join(_shown(k) for k in missing)
    return verdict(
        not missing, f"has keys {', '.join(_shown(k) for k in expected)}", f"has no key {listed}"
    )


@matcher("schema")
def _schema(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
    """The value follows a JSON Schema: a file (from the project folder), or one written in place."""
    import jsonschema

    if isinstance(expected, str):
        path = Path(expected)
        try:
            schema = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return error(f"the schema file {expected!r} does not exist")
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            return error(f"the schema file {expected!r} could not be read: {e}")
    elif isinstance(expected, dict):
        schema = expected
    else:
        return error(f"'schema' needs a JSON Schema file or a schema, not {_shown(expected)}")
    validator_class = jsonschema.validators.validator_for(schema)
    try:
        validator_class.check_schema(schema)
    except jsonschema.SchemaError as e:
        return error(f"the schema is not valid JSON Schema: {e.message}")
    problems = sorted(validator_class(schema).iter_errors(actual), key=lambda e: list(e.path))
    if not problems:
        return passed("follows the schema")
    first = problems[0]
    where = "/".join(str(p) for p in first.path) or "the value"
    more = f" (and {_count(len(problems) - 1, 'more problem')})" if len(problems) > 1 else ""
    return failed(f"does not follow the schema: {where}: {first.message}{more}")


def _fields(spec: dict[str, Any]) -> str:
    return ", ".join(f"{k}: {_shown(v)}" for k, v in spec.items())


# Matchers whose value is another subject (design 6.8): `found_in`, `gap_to`, `ratio_to`.
# The subject is written nested, with its last part as the value; `subjects.check`
# sets READ_SUBJECT so these can read it from the same run.

READ_SUBJECT: ContextVar[Callable[[Any], Any] | None] = ContextVar("read_subject", default=None)
COMPARED = ("gap_to", "ratio_to")


def _other(spec: Any, word: str) -> Any:
    """Another subject's value; an error MatchResult when it cannot be read."""
    read = READ_SUBJECT.get()
    if read is None:
        return error(f"'{word}' needs a run to read another subject from")
    value = read(spec)
    if isinstance(value, Missing):
        return error(f"{value}, so '{word}' cannot be checked")
    return value


def _text_of(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(_text_of(item) for item in value if item is not None)
    return json.dumps(value, ensure_ascii=False, default=str)


def _found_in(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
    other = _other(expected, "found_in")
    if isinstance(other, MatchResult):
        return other
    number = _number(actual)
    wanted = (
        _shown_number(number) if number is not None and not isinstance(actual, str) else str(actual)
    )
    return verdict(
        wanted in _text_of(other),
        f"{_shown(actual)} is found in it",
        f"{_shown(actual)} is not found in it",
    )


def _shown_number(number: float) -> str:
    return str(int(number)) if number.is_integer() else repr(number)


def _match_compared(actual: Any, word: str, spec: dict[str, Any]) -> MatchResult:
    """`gap_to` (the other minus this) or `ratio_to` (this divided by the other); the
    number matchers beside it check that result."""
    rest = {k: v for k, v in spec.items() if k != word}
    if not rest:
        return error(f"'{word}' needs a number matcher beside it, such as at_most: 0.1")
    if isinstance(actual, Missing):
        return error(f"{actual}, so '{word}' cannot be checked")
    other = _other(spec[word], word)
    if isinstance(other, MatchResult):
        return other
    this, that = _number(actual), _number(other)
    if this is None or that is None:
        return error(f"'{word}' compares numbers, not {_shown(actual)} and {_shown(other)}")
    if word == "ratio_to" and that == 0:
        return error("'ratio_to' cannot divide by 0")
    value = round(that - this if word == "gap_to" else this / that, 10)  # 0.84 - 0.81 is 0.03
    with start_at(NO_START):
        result = match_all(value, rest)
    label = "gap" if word == "gap_to" else "ratio"
    return MatchResult(
        result.passed, result.value, f"{label} {_shown_number(value)}: {result.explanation}"
    )


MATCHERS["found_in"] = _found_in

# `judge` asks the judge model through the service the evaluator sets in JUDGE (design
# 6.16): it is given the judge as written and the subject. `similar_to` asks the same
# server for embeddings, through SIMILAR (6.8).

JudgeFn = Callable[[Any, Any], MatchResult]  # (the judge as written, the subject)
JUDGE: ContextVar[JudgeFn | None] = ContextVar("judge", default=None)
SimilarFn = Callable[[str, Any, float], MatchResult]  # (expected, the subject, threshold)
SIMILAR: ContextVar[SimilarFn | None] = ContextVar("similar", default=None)


@matcher("judge")
def _judge(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
    judge = JUDGE.get()
    if judge is None:
        return error("no judge service was given to the evaluator, so 'judge' cannot be checked")
    return judge(expected, actual)


@matcher("similar_to")
def _similar_to(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
    if "threshold" not in modifiers:
        return error("'similar_to' needs a threshold beside it, such as threshold: 0.8")
    threshold = modifiers["threshold"]
    if (
        isinstance(threshold, bool)
        or not isinstance(threshold, int | float)
        or not 0 <= threshold <= 1
    ):
        return error(f"'threshold' is a number from 0 to 1, not {threshold!r}")
    if not isinstance(expected, str):
        return error(f"'similar_to' compares with a text, not {_shown(expected)}")
    similar = SIMILAR.get()
    if similar is None:
        return error(
            "no judge service was given to the evaluator, so 'similar_to' cannot be checked"
        )
    return similar(expected, actual, threshold)


# Change (design 6.8): `changed` and `unchanged` compare a value with what it was at
# the start of the run. `subjects.check` sets START for files and state, and it follows
# fields and transforms down; other subjects have no start, so these are errors there.

NO_START: Any = object()
START: ContextVar[Any] = ContextVar("start", default=NO_START)


@contextmanager
def start_at(value: Any) -> Iterator[None]:
    token = START.set(value)
    try:
        yield
    finally:
        START.reset(token)


def _transformed_start(name: str) -> Any:
    before = START.get()
    if before is NO_START or isinstance(before, Missing):
        return before
    try:
        return apply_transform(name, before)
    except TransformError:
        return Missing(f"{name} of the start value")


def _change(name: str) -> MatcherFn:
    def match(actual: Any, expected: Any, modifiers: dict[str, Any]) -> MatchResult:
        if not isinstance(expected, bool):
            return error(f"'{name}' takes true or false, not {_shown(expected)}")
        before = START.get()
        if before is NO_START:
            return error(
                f"'{name}' compares with the start of the run, which only files and state have"
            )
        if isinstance(before, Missing):
            return error(f"{before} at the start of the run, so '{name}' cannot be checked")
        same = actual == before
        wanted = (name == "unchanged") == expected
        return verdict(
            same == wanted,
            "is the same as at the start" if same else "is not the same as at the start",
            f"is {'the same as' if same else 'not the same as'} at the start",
        )

    return match


matcher("changed")(_change("changed"))
matcher("unchanged")(_change("unchanged"))
