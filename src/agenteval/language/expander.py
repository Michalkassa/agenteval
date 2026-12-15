"""Expander (design 4.1, 6.11, 14).

Resolves `use:` libraries, flows group settings down (`effective_settings`), and
expands every defined word until only built-in grammar remains (`expand_checks`);
`flatten_group` does all three for a suite. Tests cannot copy each other
(no `extends`); each test is complete as written.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from agenteval.core.types import Test
from agenteval.errors import Location, Problem, did_you_mean, unknown_word
from agenteval.judges.spec import read_judge
from agenteval.language.grammar import (
    CODE_JUDGE,
    COMBINATOR_PARTS,
    COMBINATORS,
    EVENT_CHECKS,
    EVENT_FIELDS,
    MAX_EXPANSION_DEPTH,
    SCORING_FIELDS,
    SUBJECTS,
)
from agenteval.language.libraries import Vocabulary, Word, resolve_use
from agenteval.language.loader import LoadedFile
from agenteval.language.plain_words import plain_words
from agenteval.language.positions import NodePath
from agenteval.language.schema.group import GroupBody, GroupSpec, InnerGroup, TestSpec

# Settings a group passes to everything inside it (6.6), in the order they are shown.
FLOWING = ("use", "agent", "user", "input", "expect", "review", "replace_tools")
# Settings only a test has; they never flow.
_TEST_ONLY = ("description", "tags", "held_out")
# Maps whose entries are replaced whole rather than merged: a check with the same
# name replaces the outer check, it is not merged into it.
_REPLACE_ENTRIES = ("expect",)


def merge_down(outer: dict[str, Any], inner: dict[str, Any]) -> dict[str, Any]:
    """Flow a group's settings into an inner group or test (6.6).

    Maps merge key by key (so `expect` checks add up, and a same-named check
    replaces the outer one whole); lists and plain values are replaced.
    """
    merged = dict(outer)
    for key, value in inner.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            if key in _REPLACE_ENTRIES:
                merged[key] = {**merged[key], **value}
            else:
                merged[key] = merge_down(merged[key], value)
        else:
            merged[key] = value
    return merged


def effective_settings(group: GroupSpec) -> dict[str, dict[str, Any]]:
    """Every test in a suite with the settings that apply to it, after flowing down.

    Keys are test ids, the names from the top group down joined by `/`, such as
    `statistics-review/leakage/leaky-feature`. Values are plain data in the order of
    FLOWING, with the test's own description, tags and held_out first. Group
    `description`s describe the group and do not flow. Words are not expanded yet.
    """
    found: dict[str, dict[str, Any]] = {}

    def walk(body: GroupBody, prefix: str, outer: dict[str, Any]) -> None:
        here = merge_down(outer, _settings(body, FLOWING))
        for name, child in body.tests.items():
            path = f"{prefix}/{name}"
            if isinstance(child, TestSpec):
                own = _settings(child, _TEST_ONLY)
                merged = merge_down(here, _settings(child, FLOWING))
                found[path] = {**own, **{k: merged[k] for k in FLOWING if k in merged}}
            else:
                walk(child, path, here)

    walk(group, group.group, {})
    return found


def format_settings(settings: dict[str, dict[str, Any]]) -> str:
    """Effective settings as block-style YAML, one test after another, for people to read."""
    from io import StringIO

    from ruamel.yaml import YAML

    yaml = YAML(typ="rt")  # round-trip mode keeps keys in the order written
    yaml.default_flow_style = False
    yaml.indent(mapping=2, sequence=4, offset=2)
    yaml.width = 4096  # never fold a long line of text
    out = StringIO()
    yaml.dump(settings, out)
    return out.getvalue()


def _settings(model: BaseModel, keys: tuple[str, ...]) -> dict[str, Any]:
    """The fields of `model` named in `keys` that were written, as plain data."""
    return {key: _data(getattr(model, key)) for key in keys if key in model.model_fields_set}


def _data(value: Any) -> Any:
    """Plain dicts, lists and scalars, for models and ruamel containers alike."""
    if isinstance(value, BaseModel):
        return _data(value.model_dump(exclude_none=True, by_alias=True))
    if isinstance(value, dict):
        return {key: _data(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_data(item) for item in value]
    return value


# A named check: expanded, where it is written, and in plain words.
_Named = tuple[Any, Location, str]


def flatten_group(
    file: LoadedFile, project: Path, loaded: dict[Path, LoadedFile] | None = None
) -> tuple[list[Test], list[Problem]]:
    """Every test in a suite file, with settings flowed down (6.6) and words expanded.

    Each check is expanded with the libraries in use where it is written, so a
    group's check means the same in every test inside it. Libraries already in
    `loaded` (from `load_reachable`) are not read again.
    """
    group = file.model
    assert isinstance(group, GroupSpec)
    tests: list[Test] = []
    problems: list[Problem] = []
    others = tuple(key for key in FLOWING if key not in ("use", "expect"))

    def walk(
        body: GroupBody,
        at: NodePath,
        prefix: str,
        outer: dict[str, Any],
        outer_checks: dict[str, _Named],
        outer_vocab: Vocabulary,
    ) -> None:
        vocab = outer_vocab
        if "use" in body.model_fields_set:
            vocab, found = resolve_use(
                body.use or [], lambda p: file.locate((*at, "use", *p)), project, loaded
            )
            problems.extend(found)
        here = merge_down(outer, _settings(body, others))
        checks = {**outer_checks, **_expand(body.expect, vocab, (*at, "expect"))}
        for name, child in body.tests.items():
            path = (*at, "tests", name)
            if isinstance(child, InnerGroup):
                walk(child, path, f"{prefix}/{name}", here, checks, vocab)
                continue
            settings = merge_down(here, _settings(child, others))
            mine = _expand(child.expect, vocab, (*path, "expect"))
            tests.append(_test(f"{prefix}/{name}", child, settings, {**checks, **mine}))

    def _expand(named: dict[str, Any] | None, vocab: Vocabulary, at: NodePath) -> dict[str, _Named]:
        """Each named check, expanded, with where it is written."""
        if not named:
            return {}
        expanded, found = expand_checks(named, vocab, lambda p: file.locate((*at, *p)))
        problems.extend(found)
        return {
            name: (check, file.locate((*at, name)), plain_words(named[name], vocab))
            for name, check in expanded.items()
        }

    walk(group, (), group.group, {}, {}, Vocabulary())
    return tests, problems


def _test(
    test_id: str, spec: TestSpec, settings: dict[str, Any], checks: dict[str, _Named]
) -> Test:
    given = settings.get("input", {})
    return Test(
        id=test_id,
        message=given.get("message"),
        files=[Path(f) for f in given.get("files", [])],
        context=given.get("context", {}),
        checks={name: check for name, (check, _, _) in checks.items()},
        held_out=spec.held_out,
        tags=list(spec.tags or []),
        replace_tools=settings.get("replace_tools", {}),
        agent=settings.get("agent"),
        user=settings.get("user"),
        review=settings.get("review", {}),
        sources={name: where for name, (_, where, _) in checks.items()},
        descriptions={name: words for name, (_, _, words) in checks.items()},
    )


# Expanding words (6.11, 14).

_PARAM = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)")
_NAMED = ("all", "any", "none")  # hold named checks
_ONE = ("not", "if", "then", "else")  # hold one check
_COUNTED = ("at_least", "at_most", "exactly")  # n of the named checks under `of`
_BUILT_IN = frozenset(
    (*SCORING_FIELDS, *SUBJECTS, *COMBINATORS, *COMBINATOR_PARTS, *EVENT_CHECKS, CODE_JUDGE)
)
_DEFAULTS = ("dimension", "severity")  # scoring fields a definition gives its uses


def expand_checks(
    named: dict[str, Any], vocab: Vocabulary, where: Callable[[NodePath], Location]
) -> tuple[dict[str, Any], list[Problem]]:
    """Expand every word in named checks until only built-in grammar is left.

    `where` gives the location of a node under the named checks, such as
    `("leak-handled", "flags_leak")`. Problems in what was written point there;
    problems found inside a word's body point at the outermost use and name the
    words they were found in. A problem with a definition itself (a `$name` that
    is not one of its params) points at the definition. Each problem is reported
    once. A check that cannot be expanded is left as written.
    """
    expansion = _Expansion(vocab, where)
    for name, check in named.items():
        expansion.dollars(check, (name,))
    result = expansion.named(_data(named), (), _Trail())
    return result, list(dict.fromkeys(expansion.problems))


def substitute(body: Any, args: dict[str, Any]) -> Any:
    """Replace `$name` with arguments. Only ever called on definition bodies.

    A value that is `$name` alone becomes the argument itself, whatever its type;
    `$name` inside longer text becomes the argument written as text. Names with no
    argument are left as they are (`definition_problems` reports them).
    """
    if isinstance(body, str):
        whole = _PARAM.fullmatch(body)
        if whole and whole[1] in args:
            return copy.deepcopy(args[whole[1]])
        return _PARAM.sub(lambda m: _text(args[m[1]]) if m[1] in args else m[0], body)
    if isinstance(body, dict):
        return {substitute(k, args): substitute(v, args) for k, v in body.items()}
    if isinstance(body, list):
        return [substitute(item, args) for item in body]
    return body


def definition_problems(word: Word) -> list[Problem]:
    """Problems with a definition alone: `$name`s that are not params, and params
    that cannot be written inside text."""
    params = word.definition.params
    problems: list[Problem] = []
    for text, whole in _strings(word.definition.body):
        for match in _PARAM.finditer(text):
            name = match[1]
            if name not in params:
                known = ", ".join(params) or "none"
                problems.append(
                    Problem(
                        location=word.location,
                        message=f"'${name}' in the body of {word.defined_as!r} is not one of "
                        f"its params ({known}).",
                        hint=did_you_mean(name, params),
                    )
                )
            elif not whole and params[name] not in ("text", "number"):
                problems.append(
                    Problem(
                        location=word.location,
                        message=f"'${name}' is {_a(params[name])}, so it cannot go inside "
                        f"text in the body of {word.defined_as!r}.",
                        hint=f"Write '${name}' alone as the value.",
                    )
                )
    return problems


@dataclass(frozen=True)
class _Trail:
    """The words being expanded, outermost first, and where the outermost is used."""

    words: tuple[Word, ...] = ()
    site: Location | None = None

    def into(self, word: Word, site: Location) -> _Trail:
        return _Trail((*self.words, word), self.site or site)


# Event checks whose parts hold event patterns, and which parts (`` = the value itself).
_PATTERN_PARTS = {
    "happened": ("",),
    "never": ("",),
    "order": ("",),  # a list of patterns
    "before": ("first", "then"),
    "count": ("of",),
    "first": ("of",),
    "last": ("of",),
    "until": ("event",),
    "between": ("start", "end"),
}
# Matchers whose value is another subject (6.8).
_SUBJECT_VALUED = ("found_in", "gap_to", "ratio_to")
# More word uses than this in one check means bodies multiply out of hand.
MAX_USES = 10_000
_DROP = object()  # a matcher word recursing past the depth limit: leave it out


class _Expansion:
    def __init__(
        self,
        vocab: Vocabulary,
        where: Callable[[NodePath], Location],
        placeholders: bool = False,
    ):
        self.vocab = vocab
        self.where = where
        # For `explain`: arguments written `$name` stand for any value of their type.
        self.placeholders = placeholders
        self.problems: list[Problem] = []
        self.by_library = {(w.library, w.defined_as): w for w in vocab.words.values()}
        self.uses = 0

    def report(self, at: NodePath, trail: _Trail, message: str, hint: str | None = None) -> None:
        location = trail.site if trail.site is not None else self.where(at)
        if trail.words:
            message += " (inside " + " → ".join(repr(w.name) for w in trail.words) + ")"
        self.problems.append(Problem(location=location, message=message, hint=hint))

    def dollars(self, node: Any, at: NodePath) -> None:
        """Report `$name` in checks as written: it belongs only in definition bodies."""
        if isinstance(node, str):
            for match in _PARAM.finditer(node):
                self.report(
                    at,
                    _Trail(),
                    f"{match[0]!r} is only allowed inside a definition's body.",
                    "Write the value itself here.",
                )
        elif isinstance(node, dict):
            for key, value in node.items():
                self.dollars(key, (*at, key))
                self.dollars(value, (*at, key))
        elif isinstance(node, list):
            for index, value in enumerate(node):
                self.dollars(value, (*at, index))

    def lookup(self, name: Any, trail: _Trail, kind: str | None = None) -> Word | None:
        """The word `name` stands for here, if any (of `kind`, when given)."""
        if not isinstance(name, str):
            return None
        word = None
        # Inside a body, the body's own library comes first, so a library used with
        # `as:` can name its own words without the prefix.
        if trail.words:
            word = self.by_library.get((trail.words[-1].library, name))
        word = word or self.vocab.words.get(name)
        if word is None or (kind is not None and word.definition.is_ != kind):
            return None
        return word

    # Checks.

    def named(self, checks: Any, at: NodePath, trail: _Trail) -> Any:
        if not isinstance(checks, dict):
            return checks
        return {name: self.check(c, (*at, name), trail) for name, c in checks.items()}

    def check(self, node: Any, at: NodePath, trail: _Trail) -> Any:
        if not isinstance(node, dict):
            return node
        words: list[tuple[str, Word]] = []
        heads: list[str] = []
        for key in node:
            if key in SCORING_FIELDS or key in COMBINATOR_PARTS:
                continue
            heads.append(key)
            word = self.lookup(key, trail)
            if word is not None and word.definition.is_ in ("check", "subject"):
                words.append((key, word))
            elif word is not None:
                kind = word.definition.is_
                where = "under a subject" if kind == "matcher" else "in an event pattern"
                self.report(
                    (*at, key),
                    trail,
                    f"{word.name!r} is {_a(kind)} word, so it goes {where}, not as a check.",
                )
            elif key not in _BUILT_IN:
                problem = unknown_word(key, self.where(()), self.vocab.known())
                self.report((*at, key), trail, problem.message, problem.hint)
        if words and len(heads) > 1:
            self.report(
                at,
                trail,
                "a check holds one thing to look at, but this one holds "
                + ", ".join(repr(h) for h in heads)
                + ".",
                "Give each its own named check.",
            )
            return node
        if words:
            key, word = words[0]
            if word.definition.is_ == "subject":
                return self.subject_use(node, key, word, at, trail)
            return self.check_use(node, key, word, at, trail)
        return {key: self.part(node, key, value, at, trail) for key, value in node.items()}

    def part(self, node: dict[str, Any], key: str, value: Any, at: NodePath, trail: _Trail) -> Any:
        """One entry of a check that is not a word: expand what is inside it."""
        here = (*at, key)
        if key in _NAMED:
            return self.named(value, here, trail)
        if key in _ONE:
            return self.check(value, here, trail)
        if key == "of" and any(k in node for k in _COUNTED):
            return self.named(value, here, trail)
        if key in SUBJECTS:
            return self.matchers(value, here, trail)
        if key in EVENT_CHECKS:
            return self.event_check(key, value, here, trail)
        return value

    def event_check(self, key: str, value: Any, at: NodePath, trail: _Trail) -> Any:
        parts = _PATTERN_PARTS.get(key, ())
        if "" in parts:
            if isinstance(value, list):
                return [self.pattern(v, (*at, i), trail) for i, v in enumerate(value)]
            return self.pattern(value, at, trail)
        if not isinstance(value, dict):
            return value
        out: dict[str, Any] = {}
        for part, inner in value.items():
            if part in parts:
                out[part] = self.pattern(inner, (*at, part), trail)
            elif part == "check":
                out[part] = self.check(inner, (*at, part), trail)
            elif key == "count":
                out[part] = self.matchers({part: inner}, at, trail).get(part, inner)
            else:
                out[part] = inner
        return out

    def check_use(
        self, node: dict[str, Any], key: str, word: Word, at: NodePath, trail: _Trail
    ) -> Any:
        entered = self.enter(word, node[key], (*at, key), trail)
        if entered is None or entered is _DROP:
            return node
        body, inner = entered
        expanded = self.check(body, (), inner)
        if not isinstance(expanded, dict):
            self.report(at, inner, f"the body of {word.name!r} is not a check.")
            return node
        scoring = {k: getattr(word.definition, k) for k in _DEFAULTS}
        scoring = {k: v for k, v in scoring.items() if v is not None}
        scoring |= {k: v for k, v in expanded.items() if k in SCORING_FIELDS}
        scoring |= {k: v for k, v in node.items() if k in SCORING_FIELDS}
        return scoring | {k: v for k, v in expanded.items() if k not in SCORING_FIELDS}

    # Subjects.

    def subject_use(
        self, node: dict[str, Any], key: str, word: Word, at: NodePath, trail: _Trail
    ) -> Any:
        """A subject word: its body is a path, and what is written under it goes at the end."""
        given = node[key]
        params = word.definition.params
        args: Any = True
        rest: Any = given
        if params and isinstance(given, dict):
            args = {k: v for k, v in given.items() if k in params}
            rest = {k: v for k, v in given.items() if k not in params}
        elif params:
            args = given
        entered = self.enter(word, args, (*at, key), trail)
        if entered is None or entered is _DROP:
            return node
        body, inner = entered
        path = _subject_path(body)
        if path is None:
            self.report(
                at,
                inner,
                f"the body of {word.name!r} is not a subject path: one key per level, "
                "the last part as its value.",
            )
            return node
        expanded = self.check(_nest(path, rest), (), inner)
        scoring = {k: v for k, v in node.items() if k in SCORING_FIELDS}
        return scoring | expanded

    # Matchers.

    def matchers(self, node: Any, at: NodePath, trail: _Trail) -> Any:
        """What sits under a subject: fields, transforms, matchers and matcher words."""
        if not isinstance(node, dict):
            return node
        out: dict[Any, Any] = {}
        for key, value in node.items():
            here = (*at, key)
            word = self.lookup(key, trail, "matcher")
            if word is None:
                if key == "judge":
                    out[key] = self.judge(value, here, trail)
                elif key in _SUBJECT_VALUED:
                    out[key] = self.subject_value(value, here, trail)
                else:
                    out[key] = self.matchers(value, here, trail)
                continue
            entered = self.enter(word, value, here, trail)
            if entered is _DROP:
                continue
            if entered is None:
                out[key] = value
                continue
            body, inner = entered
            expanded = self.matchers(body, (), inner)
            if not isinstance(expanded, dict):
                self.report(here, inner, f"the body of {word.name!r} is not a matcher.")
                out[key] = value
                continue
            for k, v in expanded.items():
                if k in out or k in node:
                    self.report(
                        here,
                        trail,
                        f"{word.name!r} sets {k!r}, which is already set beside it.",
                    )
                    continue
                out[k] = v
        return out

    def judge(self, node: Any, at: NodePath, trail: _Trail) -> Any:
        """A judge, kept as written; its mistakes are reported where they are written."""
        if not self.placeholders:  # `explain` leaves `$name`s, which no scale holds
            for problem in read_judge(node)[1]:
                self.report((*at, *problem.at), trail, problem.message, problem.hint)
        return node

    def subject_value(self, node: Any, at: NodePath, trail: _Trail) -> Any:
        """The value of `found_in`, `gap_to` or `ratio_to`: a subject, last part as value."""
        if isinstance(node, dict) and len(node) == 1:
            ((key, value),) = node.items()
            word = self.lookup(key, trail, "subject")
            if word is not None and value is True and not word.definition.params:
                entered = self.enter(word, True, (*at, key), trail)
                if entered is not None and entered is not _DROP:
                    return entered[0]
        return node

    # Events.

    def pattern(self, node: Any, at: NodePath, trail: _Trail) -> Any:
        """An event pattern: event fields, each of which may hold matchers, and event words."""
        if not isinstance(node, dict):
            return node
        out: dict[Any, Any] = {}
        for key, value in node.items():
            here = (*at, key)
            if key in EVENT_FIELDS:
                if key in out:
                    self.report(here, trail, f"{key!r} is set twice in this event pattern.")
                out[key] = self.matchers(value, here, trail)
                continue
            word = self.lookup(key, trail, "event")
            if word is None:
                events = [n for n, w in self.vocab.words.items() if w.definition.is_ == "event"]
                self.report(
                    here,
                    trail,
                    f"{key!r} is not an event field or a known event word.",
                    did_you_mean(str(key), [*EVENT_FIELDS, *events])
                    or "Event fields are " + ", ".join(EVENT_FIELDS) + ".",
                )
                out[key] = value
                continue
            entered = self.enter(word, value, here, trail)
            if entered is None or entered is _DROP:
                out[key] = value
                continue
            body, inner = entered
            expanded = self.pattern(body, (), inner)
            if not isinstance(expanded, dict):
                self.report(here, inner, f"the body of {word.name!r} is not an event pattern.")
                out[key] = value
                continue
            for k, v in expanded.items():
                if k in out or k in node:
                    self.report(
                        here, trail, f"{word.name!r} sets {k!r}, which is already set beside it."
                    )
                    continue
                out[k] = v
        return out

    # Any word.

    def enter(self, word: Word, given: Any, at: NodePath, trail: _Trail) -> Any:
        """Start expanding one use: (body with arguments substituted, trail inside it).

        Returns None after reporting why the use cannot be expanded, or _DROP for a
        matcher word that recurses past the depth limit.
        """
        recursive = any(
            w.library == word.library and w.defined_as == word.defined_as for w in trail.words
        )
        chain = " → ".join(repr(w.name) for w in (*trail.words, word))
        if recursive and word.definition.is_ != "matcher":
            self.report(at, _Trail(site=trail.site), f"{word.name!r} uses itself: {chain}.")
            return None
        if len(trail.words) >= MAX_EXPANSION_DEPTH:
            if recursive:
                return _DROP  # matchers apply themselves at most 32 levels deep (6.11)
            self.report(
                at,
                _Trail(site=trail.site),
                f"words nest more than {MAX_EXPANSION_DEPTH} deep: {chain}.",
            )
            return None
        self.uses += 1
        if self.uses > MAX_USES:
            if self.uses == MAX_USES + 1:
                self.report(
                    at,
                    _Trail(site=trail.site),
                    f"this check expands to more than {MAX_USES} uses of words.",
                    "A word whose body uses a recursive matcher more than once multiplies out; "
                    "split it.",
                )
            return None
        own = definition_problems(word)
        self.problems.extend(own)
        args = self.arguments(word, given, at, trail)
        if args is None or own:
            return None
        body = substitute(_data(word.definition.body), args)
        return body, trail.into(word, self.where(at))

    def arguments(
        self, word: Word, given: Any, at: NodePath, trail: _Trail
    ) -> dict[str, Any] | None:
        """The arguments of one use, or None after reporting why they are wrong."""
        params = word.definition.params
        name = word.name
        if not params:
            if given is True:
                return {}
            self.report(at, trail, f"{name!r} takes no arguments.", f"Write `{name}: true`.")
            return None
        listed = ", ".join(params)
        if not isinstance(given, dict):
            self.report(
                at,
                trail,
                f"{name!r} needs its arguments indented below it: {listed}.",
            )
            return None
        ok = True
        for arg, value in given.items():
            if arg not in params:
                self.report(
                    (*at, arg),
                    trail,
                    f"{name!r} has no argument {arg!r}; it takes {listed}.",
                    did_you_mean(str(arg), params),
                )
                ok = False
            elif not _fits(value, params[arg]) and not (
                self.placeholders and isinstance(value, str) and _PARAM.fullmatch(value)
            ):
                self.report(
                    (*at, arg),
                    trail,
                    f"{arg!r} of {name!r} must be {_a(params[arg])}, not {_kind_of(value)}.",
                )
                ok = False
        missing = [p for p in params if p not in given]
        if missing:
            self.report(
                at,
                trail,
                f"{name!r} needs " + ", ".join(repr(m) for m in missing) + ".",
            )
            ok = False
        return dict(given) if ok else None


def _subject_path(body: Any) -> list[Any] | None:
    """`files: report.md` as ["files", "report.md"]; None if it branches."""
    path: list[Any] = []
    while isinstance(body, dict):
        if len(body) != 1:
            return None
        ((key, body),) = body.items()
        path.append(key)
    if body is None or isinstance(body, list):
        return None
    path.append(body)
    return path


def _nest(path: list[Any], leaf: Any) -> dict[Any, Any]:
    node: Any = leaf
    for key in reversed(path):
        node = {key: node}
    return node


def _fits(value: Any, param_type: str) -> bool:
    number = isinstance(value, (int, float)) and not isinstance(value, bool)
    if param_type == "text":
        return isinstance(value, str) or number
    if param_type == "number":
        return number
    if param_type == "list":
        return isinstance(value, list)
    if param_type == "subject":
        return isinstance(value, (str, dict))
    return isinstance(value, dict)  # check, matcher, event


_TYPE_NAMES = {
    "text": "text",
    "number": "a number",
    "list": "a list",
    "check": "a check",
    "matcher": "a matcher",
    "event": "an event pattern",
    "subject": "a subject",
}


def _a(param_type: str) -> str:
    return _TYPE_NAMES.get(param_type, param_type)


def _kind_of(value: Any) -> str:
    if isinstance(value, bool):
        return f"{str(value).lower()}"
    if isinstance(value, (int, float)):
        return "a number"
    if isinstance(value, str):
        return "text"
    if isinstance(value, list):
        return "a list"
    if isinstance(value, dict):
        return "named entries"
    return "empty" if value is None else type(value).__name__


def _text(value: Any) -> str:
    return str(value).lower() if isinstance(value, bool) else str(value)


def _strings(node: Any) -> list[tuple[str, bool]]:
    """Every string in a tree, keys included, with whether it is a whole value."""
    if isinstance(node, str):
        return [(node, _PARAM.fullmatch(node) is not None)]
    if isinstance(node, dict):
        return [s for k, v in node.items() for s in (*_strings(k), *_strings(v))]
    if isinstance(node, list):
        return [s for item in node for s in _strings(item)]
    return []


def explain(word: str, vocab: Vocabulary) -> tuple[Any, list[Problem]]:
    """Full expansion of one word down to built-in grammar (`agenteval explain`).

    Each param stays as `$name`, standing for whatever is given. A check word
    expands to a check, a matcher word to matchers, an event word to an event
    pattern, and a subject word to its path with `...` where the matchers go.
    Raises KeyError if `word` is not in `vocab`.
    """
    found = vocab.words[word]
    params = found.definition.params
    given: Any = {p: f"${p}" for p in params} if params else True
    expansion = _Expansion(vocab, lambda _: found.location, placeholders=True)
    trail = _Trail()
    kind = found.definition.is_
    result: Any
    if kind == "check":
        result = expansion.check({word: given}, (), trail)
    elif kind == "matcher":
        result = expansion.matchers({word: given}, (), trail)
    elif kind == "event":
        result = expansion.pattern({word: given}, (), trail)
    else:
        under = {**given, "...": None} if params else {"...": None}
        result = expansion.check({word: under}, (), trail)
        result = _dots(result)
    return result, list(dict.fromkeys(expansion.problems))


def _dots(node: Any) -> Any:
    """Turn the `...: None` placeholder left by a subject word into a plain `...`."""
    if isinstance(node, dict):
        if node == {"...": None}:
            return "..."
        return {k: _dots(v) for k, v in node.items()}
    return node


def built_in(word: str) -> str | None:
    """What a built-in keyword is, in one line, or None if it is not one."""
    from agenteval.language import grammar

    kinds = [
        (grammar.SUBJECTS, "a subject: what a check looks at (design 6.7)"),
        (grammar.TRANSFORMS, "a transform: reshapes a subject (design 6.7)"),
        (grammar.COMBINATORS, "a combinator: combines named checks (design 6.9)"),
        (grammar.EVENT_CHECKS, "an event check (design 6.10)"),
        ((grammar.CODE_JUDGE,), "a code judge: a check a Python class decides (design 5)"),
        (grammar.EVENT_FIELDS, "an event field, in an event pattern (design 6.10)"),
        (grammar.SCORING_FIELDS, "a scoring field, beside a check (design 6.12)"),
        (grammar.MATCHER_MODIFIERS, "a matcher setting, beside a matcher (design 6.8)"),
        (grammar.JUDGE_SETTINGS, "a judge setting, under judge (design 6.16)"),
    ]
    found = [what for words, what in kinds if word in words]
    found += [
        f"a {family.replace('_', ' ')} matcher (design 6.8)"
        for family, words in grammar.MATCHERS.items()
        if word in words
    ]
    if not found:
        return None
    return f"{word!r} is built into the language: " + "; also ".join(found) + "."
