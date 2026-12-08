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
from agenteval.language.grammar import (
    COMBINATOR_PARTS,
    COMBINATORS,
    EVENT_CHECKS,
    MAX_EXPANSION_DEPTH,
    SCORING_FIELDS,
    SUBJECTS,
)
from agenteval.language.libraries import Vocabulary, Word, resolve_use
from agenteval.language.loader import LoadedFile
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
        outer_checks: dict[str, Any],
        outer_vocab: Vocabulary,
    ) -> None:
        vocab = outer_vocab
        if "use" in body.model_fields_set:
            vocab, found = resolve_use(
                body.use or [], lambda p: file.locate((*at, "use", *p)), project, loaded
            )
            problems.extend(found)
        here = merge_down(outer, _settings(body, others))
        checks = {**outer_checks, **_expand(body.expect, vocab, file, (*at, "expect"))}
        for name, child in body.tests.items():
            path = (*at, "tests", name)
            if isinstance(child, InnerGroup):
                walk(child, path, f"{prefix}/{name}", here, checks, vocab)
                continue
            settings = merge_down(here, _settings(child, others))
            mine = _expand(child.expect, vocab, file, (*path, "expect"))
            tests.append(_test(f"{prefix}/{name}", child, settings, {**checks, **mine}))

    def _expand(
        named: dict[str, Any] | None, vocab: Vocabulary, owner: LoadedFile, at: NodePath
    ) -> dict[str, Any]:
        if not named:
            return {}
        expanded, found = expand_checks(named, vocab, lambda p: owner.locate((*at, *p)))
        problems.extend(found)
        return expanded

    walk(group, (), group.group, {}, {}, Vocabulary())
    return tests, problems


def _test(test_id: str, spec: TestSpec, settings: dict[str, Any], checks: dict[str, Any]) -> Test:
    given = settings.get("input", {})
    return Test(
        id=test_id,
        message=given.get("message"),
        files=[Path(f) for f in given.get("files", [])],
        context=given.get("context", {}),
        checks=checks,
        held_out=spec.held_out,
        tags=list(spec.tags or []),
        replace_tools=settings.get("replace_tools", {}),
        agent=settings.get("agent"),
        user=settings.get("user"),
        review=settings.get("review", {}),
    )


# Expanding words (6.11, 14).

_PARAM = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)")
_NAMED = ("all", "any", "none")  # hold named checks
_ONE = ("not", "if", "then", "else")  # hold one check
_COUNTED = ("at_least", "at_most", "exactly")  # n of the named checks under `of`
_BUILT_IN = frozenset((*SCORING_FIELDS, *SUBJECTS, *COMBINATORS, *COMBINATOR_PARTS, *EVENT_CHECKS))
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


class _Expansion:
    def __init__(self, vocab: Vocabulary, where: Callable[[NodePath], Location]):
        self.vocab = vocab
        self.where = where
        self.problems: list[Problem] = []
        self.by_library = {(w.library, w.defined_as): w for w in vocab.words.values()}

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

    def lookup(self, name: str, trail: _Trail) -> Word | None:
        # Inside a body, the body's own library comes first, so a library used with
        # `as:` can name its own words without the prefix.
        if trail.words:
            own = self.by_library.get((trail.words[-1].library, name))
            if own is not None:
                return own
        return self.vocab.words.get(name)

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
            if word is not None and word.definition.is_ == "check":
                words.append((key, word))
            elif word is None and key not in _BUILT_IN:
                problem = unknown_word(key, self.where(()), self.vocab.known())
                self.report((*at, key), trail, problem.message, problem.hint)
        if words:
            if len(heads) > 1:
                self.report(
                    at,
                    trail,
                    "a check holds one thing to look at, but this one holds "
                    + ", ".join(repr(h) for h in heads)
                    + ".",
                    "Give each its own named check.",
                )
                return node
            key, word = words[0]
            return self.use(node, key, word, at, trail)
        return {key: self.part(node, key, value, at, trail) for key, value in node.items()}

    def part(self, node: dict[str, Any], key: str, value: Any, at: NodePath, trail: _Trail) -> Any:
        """One entry of a check that is not a word: expand the checks inside it."""
        if key in _NAMED:
            return self.named(value, (*at, key), trail)
        if key in _ONE:
            return self.check(value, (*at, key), trail)
        if key == "of" and any(k in node for k in _COUNTED):
            return self.named(value, (*at, key), trail)
        if key in EVENT_CHECKS and isinstance(value, dict) and "check" in value:
            inner = self.check(value["check"], (*at, key, "check"), trail)
            return {**value, "check": inner}
        return value

    def use(self, node: dict[str, Any], key: str, word: Word, at: NodePath, trail: _Trail) -> Any:
        """Replace one use of a word with its body, arguments substituted, expanded."""
        if any(w.library == word.library and w.defined_as == word.defined_as for w in trail.words):
            chain = " → ".join(repr(w.name) for w in (*trail.words, word))
            self.report(at, _Trail(site=trail.site), f"{word.name!r} uses itself: {chain}.")
            return node
        if len(trail.words) >= MAX_EXPANSION_DEPTH:
            chain = " → ".join(repr(w.name) for w in (*trail.words, word))
            self.report(
                at,
                _Trail(site=trail.site),
                f"words nest more than {MAX_EXPANSION_DEPTH} deep: {chain}.",
            )
            return node
        own = definition_problems(word)
        self.problems.extend(own)
        args = self.arguments(word, node[key], (*at, key), trail)
        if args is None or own:
            return node
        inner = trail.into(word, self.where((*at, key)))
        expanded = self.check(substitute(_data(word.definition.body), args), (), inner)
        if not isinstance(expanded, dict):
            self.report(at, inner, f"the body of {word.name!r} is not a check.")
            return node
        scoring = {k: getattr(word.definition, k) for k in _DEFAULTS}
        scoring = {k: v for k, v in scoring.items() if v is not None}
        scoring |= {k: v for k, v in expanded.items() if k in SCORING_FIELDS}
        scoring |= {k: v for k, v in node.items() if k in SCORING_FIELDS}
        return scoring | {k: v for k, v in expanded.items() if k not in SCORING_FIELDS}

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
            elif not _fits(value, params[arg]):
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


def explain(word: str, vocab: Vocabulary) -> Any:
    """Full expansion of one word down to built-in grammar (`agenteval explain`)."""
    raise NotImplementedError
