"""Transforms reshape a subject before matching (design 6.7).

A transform is one more level of indentation, like a field: what is written under
it checks the reshaped value (`output` → `json` → `auc` → `between`). Each one
here takes a value and gives the new value, or raises `TransformError` when the
value cannot be reshaped: text that is not valid JSON, `first` of an empty list,
`lines` of a number. That makes the check an error, never a fail.

`where:` filters a list by a check before the keys beside it compare, and needs the
matchers, so it lives in `matchers.match_all`.
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Callable
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from agenteval.core.types import Missing

TransformFn = Callable[[Any], Any]
TRANSFORMS: dict[str, TransformFn] = {}


class TransformError(Exception):
    """A value the transform cannot reshape; the message says why."""


def transform(name: str) -> Callable[[TransformFn], TransformFn]:
    def decorator(fn: TransformFn) -> TransformFn:
        TRANSFORMS[name] = fn
        return fn

    return decorator


def apply(name: str, value: Any) -> Any:
    """The transform `name` of `value`. A missing value stays missing, one level deeper."""
    if isinstance(value, Missing):
        return Missing(f"{value.what} → {name}" if value.what else name)
    return TRANSFORMS[name](value)


# Parsing text into structure.

_FENCE = re.compile(r"^\s*```[\w-]*[ \t]*\n(?P<body>.*?)\n?```\s*$", re.DOTALL)


@transform("json")
def _json(value: Any) -> Any:
    text = _unfenced(_needs_text("json", value))
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise TransformError(
            f"it is not valid JSON: {e.msg} at line {e.lineno} column {e.colno}"
        ) from None


@transform("yaml")
def _yaml(value: Any) -> Any:
    text = _unfenced(_needs_text("yaml", value))
    try:
        return _plain(YAML(typ="safe", pure=True).load(text))
    except YAMLError as e:
        problem = getattr(e, "problem", None) or str(e).splitlines()[0]
        raise TransformError(f"it is not valid YAML: {problem}") from None


@transform("csv")
def _csv(value: Any) -> list[dict[str, str]]:
    """One map per row, keyed by the header row. Cells stay text; number matchers read
    text that is exactly a number."""
    text = _unfenced(_needs_text("csv", value))
    rows = list(csv.reader(io.StringIO(text.strip())))
    if not rows:
        raise TransformError("it has no header row")
    header, body = rows[0], rows[1:]
    for number, row in enumerate(body, start=2):
        if len(row) != len(header):
            raise TransformError(
                f"it is not a table: row {number} has {len(row)} cells, "
                f"the header has {len(header)}"
            )
    return [dict(zip(header, row, strict=True)) for row in body]


# Splitting text into lists.


@transform("lines")
def _lines(value: Any) -> list[str]:
    """Every line that is not blank, without its line ending."""
    return [line for line in _needs_text("lines", value).splitlines() if line.strip()]


_WORD = re.compile(r"\w+(?:['’-]\w+)*")


@transform("words")
def _words(value: Any) -> list[str]:
    """Words without the punctuation around them; `don't` and `train-test` are one word each."""
    return _WORD.findall(_needs_text("words", value))


# A number on its own, not part of a word (`q8`, `v2`). Thousands may be grouped with
# commas (`1,200`).
_NUMBER = re.compile(
    r"(?<![\w.])[-+]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?(?!\w)"
)


@transform("numbers")
def _numbers(value: Any) -> list[int | float]:
    """Every number in the text, in order: `AUC 0.81 on 1,200 rows` gives 0.81 and 1200."""
    found: list[int | float] = []
    for match in _NUMBER.finditer(_needs_text("numbers", value)):
        text = match.group().replace(",", "")
        found.append(int(text) if re.fullmatch(r"[-+]?\d+", text) else float(text))
    return found


_CODE = re.compile(r"```[\w+#.-]*[ \t]*\n(?P<body>.*?)```", re.DOTALL)


@transform("code")
def _code(value: Any) -> list[str]:
    """The contents of every fenced code block (```), in order."""
    return [m["body"].rstrip("\n") for m in _CODE.finditer(_needs_text("code", value))]


# Sizes and single items.


@transform("count")
def _count(value: Any) -> int:
    """How many items a list or map has."""
    if isinstance(value, (list, dict)):
        return len(value)
    raise TransformError(f"'count' needs a list or a map, but the value is {_kind(value)}")


@transform("length")
def _length(value: Any) -> int:
    """How many characters text has, or how many items a list or map has."""
    if isinstance(value, (str, list, dict)):
        return len(value)
    raise TransformError(f"'length' needs text, a list or a map, but the value is {_kind(value)}")


@transform("first")
def _first(value: Any) -> Any:
    return _one("first", value, 0)


@transform("last")
def _last(value: Any) -> Any:
    return _one("last", value, -1)


@transform("text")
def _text(value: Any) -> str:
    """Plain text of anything: text stays, a list of text is one item per line, and
    other lists and maps are written as JSON."""
    if isinstance(value, str):
        return value
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return "\n".join(value)
    return json.dumps(value, ensure_ascii=False, default=str)


# Helpers.


def _one(name: str, value: Any, index: int) -> Any:
    if not isinstance(value, list):
        raise TransformError(f"'{name}' needs a list, but the value is {_kind(value)}")
    if not value:
        raise TransformError(f"the list is empty, so it has no {name} item")
    return value[index]


def _needs_text(name: str, value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8")
        except UnicodeDecodeError:
            raise TransformError(f"'{name}' needs text, but the value is binary") from None
    raise TransformError(f"'{name}' needs text, but the value is {_kind(value)}")


def _unfenced(text: str) -> str:
    """Text inside a single code fence, which agents often wrap structured answers in."""
    fenced = _FENCE.match(text)
    return fenced["body"] if fenced else text


def _plain(value: Any) -> Any:
    """ruamel's types as plain dicts and lists."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


def _kind(value: Any) -> str:
    if isinstance(value, bool):
        return "true or false"
    if isinstance(value, (int, float)):
        return "a number"
    if isinstance(value, str):
        return "text"
    if isinstance(value, list):
        return "a list"
    if isinstance(value, dict):
        return "a map"
    return "nothing" if value is None else f"a {type(value).__name__}"
