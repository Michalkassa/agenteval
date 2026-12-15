"""Combinators join named checks (design 6.9).

    all        every named check below passes (the default for `expect`)
    any        at least one passes
    none       none passes
    not        the check below fails
    at_least, at_most, exactly    `n` of the checks under `of` pass
    if, then, else                the condition decides which check applies

An error is never turned into a pass or a fail. It only drops out when the result is
decided without it: `any` with one check passing passes whatever the others are, but
`all` with an error and no fail is an error, and `not` leaves an error an error.

`partial: true` beside a combinator scores it as the share of its checks that pass,
instead of 1 or 0; whether it passed is unchanged.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agenteval.core.types import Run
from agenteval.errors import did_you_mean
from agenteval.evaluation import subjects
from agenteval.evaluation.events import evaluate_event_check
from agenteval.evaluation.matchers import MatchResult, error
from agenteval.judges.code import code_judge
from agenteval.language.grammar import (
    CODE_JUDGE,
    COMBINATORS,
    EVENT_CHECKS,
    SCORING_FIELDS,
    SUBJECTS,
)

Leaf = Callable[[dict[str, Any]], MatchResult]  # decides a check that is not a combinator

COUNTS = ("at_least", "at_most", "exactly")


def check(run: Run, spec: Any) -> MatchResult:
    """A check against a recorded run: combinators over subjects.

    Event checks (`happened`, `order`, ...) come with #26; the evaluator (#28) adds them
    and judges by passing its own leaf to `evaluate`.
    """
    return evaluate(spec, lambda leaf: _subject_or_event(run, leaf))


def evaluate(spec: Any, leaf: Leaf) -> MatchResult:
    """One check: a combinator over named checks, or a check `leaf` decides."""
    if not isinstance(spec, dict) or not spec:
        return error(f"expected a check: a subject, an event check or a combinator, not {spec!r}")
    body = {k: v for k, v in spec.items() if k not in SCORING_FIELDS}
    partial = spec.get("partial") is True
    found = [k for k in body if k in COMBINATORS]
    if not found:
        return leaf(body)
    kind = found[0]
    if kind == "if":
        return _if(body, leaf, partial)
    extra = [k for k in body if k != kind and not (kind in COUNTS and k == "of")]
    if extra:
        return error(f"'{kind}' stands alone in its check, but {extra[0]!r} is beside it")
    if kind == "not":
        return _not(body["not"], leaf)
    if kind in COUNTS:
        return _count(kind, body, leaf, partial)
    return _all_any_none(kind, body[kind], leaf, partial)


def _all_any_none(kind: str, named: Any, leaf: Leaf, partial: bool) -> MatchResult:
    results = _named(kind, named, leaf)
    if isinstance(results, MatchResult):
        return results
    passing = [n for n, r in results if r.passed]
    failing = [n for n, r in results if r.passed is False]
    broken = [(n, r) for n, r in results if r.error]
    total = len(results)
    if kind == "all":
        decided: bool | None = False if failing else (None if broken else True)
        why = _why(results, failing) if failing else f"all {total} pass"
    elif kind == "any":
        decided = True if passing else (None if broken else False)
        why = f"{passing[0]} passes" if passing else f"none of {total} pass"
    else:  # none
        decided = False if passing else (None if broken else True)
        why = f"{passing[0]} passes, but none should" if passing else f"none of {total} pass"
    if decided is None:
        return error(f"{kind}: {_why(results, [n for n, _ in broken])}")
    return _result(decided, len(passing) / total, partial, f"{kind}: {why}")


def _not(inner: Any, leaf: Leaf) -> MatchResult:
    result = evaluate(inner, leaf)
    if result.error:
        return MatchResult(None, 0.0, f"not: {result.explanation}")
    ok = not result.passed
    return MatchResult(ok, 1.0 if ok else 0.0, f"not: {result.explanation}")


def _count(kind: str, body: dict[str, Any], leaf: Leaf, partial: bool) -> MatchResult:
    n = body[kind]
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        return error(f"'{kind}' needs a whole number of checks, not {n!r}")
    if "of" not in body:
        return error(f"'{kind}' needs the checks it counts under 'of'")
    results = _named(kind, body["of"], leaf)
    if isinstance(results, MatchResult):
        return results
    p = sum(1 for _, r in results if r.passed)
    e = sum(1 for _, r in results if r.error)
    total = len(results)
    if kind == "at_least":
        decided: bool | None = True if p >= n else (False if p + e < n else None)
    elif kind == "at_most":
        decided = True if p + e <= n else (False if p > n else None)
    else:  # exactly
        decided = True if p == n and e == 0 else (False if p > n or p + e < n else None)
    words = kind.replace("_", " ")
    if decided is None:
        broken = [name for name, r in results if r.error]
        return error(f"{words} {n}: {p} of {total} pass, and {_why(results, broken)}")
    return _result(
        decided, p / total if total else 1.0, partial, f"{words} {n}: {p} of {total} pass"
    )


def _if(body: dict[str, Any], leaf: Leaf, partial: bool) -> MatchResult:
    extra = [k for k in body if k not in ("if", "then", "else")]
    if extra:
        return error(f"'if' takes 'then' and 'else' beside it, not {extra[0]!r}")
    if "then" not in body:
        return error("'if' needs a 'then' check")
    condition = evaluate(body["if"], leaf)
    if condition.error:
        return error(f"if: {condition.explanation}")
    if condition.passed:
        chosen, label = evaluate(body["then"], leaf), "then"
    elif "else" in body:
        chosen, label = evaluate(body["else"], leaf), "else"
    else:
        return MatchResult(
            True, 1.0, "if: the condition did not hold, so there is nothing to check"
        )
    value = chosen.value if partial else (1.0 if chosen.passed else 0.0)
    return MatchResult(chosen.passed, value, f"{label}: {chosen.explanation}")


def _named(kind: str, named: Any, leaf: Leaf) -> list[tuple[str, MatchResult]] | MatchResult:
    """Evaluate the named checks under a combinator, in order."""
    if not isinstance(named, dict) or not named:
        return error(f"'{kind}' needs named checks indented below it, one name per check")
    not_checks = [name for name, inner in named.items() if not isinstance(inner, dict)]
    if not_checks:
        return error(f"'{kind}' holds named checks, but {not_checks[0]!r} is not one")
    return [(name, evaluate(inner, leaf)) for name, inner in named.items()]


def _why(results: list[tuple[str, MatchResult]], names: list[str]) -> str:
    chosen = dict(results)
    return "; ".join(f"{name}: {chosen[name].explanation}" for name in names)


def _result(ok: bool, share: float, partial: bool, explanation: str) -> MatchResult:
    return MatchResult(ok, share if partial else (1.0 if ok else 0.0), explanation)


def _subject_or_event(run: Run, spec: dict[str, Any]) -> MatchResult:
    if all(key in SUBJECTS for key in spec):
        return subjects.check(run, spec)
    if CODE_JUDGE in spec:
        beside = [key for key in spec if key != CODE_JUDGE]
        if beside:
            return error(
                f"'{CODE_JUDGE}' stands alone in its check, but {beside[0]!r} is beside it"
            )
        return code_judge(spec[CODE_JUDGE], run)
    events = [key for key in spec if key in EVENT_CHECKS]
    if events:
        if len(spec) > 1:
            return error(f"the event check {events[0]!r} stands alone in its check")
        return evaluate_event_check(events[0], spec[events[0]], run.trace)
    unknown = next(key for key in spec if key not in SUBJECTS)
    known = (*SUBJECTS, *COMBINATORS, *EVENT_CHECKS, CODE_JUDGE)
    message = f"{unknown!r} is not a subject, an event check or a combinator."
    hint = did_you_mean(unknown, known)
    return error(f"{message} {hint}" if hint else message)
