"""Each named check in plain words, for reviewers (design 8).

Worked out from the check as written, before its words are expanded:

- a word with a description: that description, with `$params` filled in, and any
  value it does not name added in brackets: `... model. (column: churn_date)`;
- a subject holding a judge: what the judge asks (a long form's task, then criteria);
- a subject holding a matcher word with a description: that description, likewise;
- anything else: the check as written, in block YAML.

Scoring fields (`severity`, `dimension`, `review` ...) are left out.
"""

from __future__ import annotations

import re
from io import StringIO
from typing import Any

from ruamel.yaml import YAML

from agenteval.language.libraries import Vocabulary
from agenteval.language.schema.common import SCORING_FIELDS
from agenteval.language.schema.define import Definition

_PARAM = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)")


def plain_words(check: Any, vocab: Vocabulary) -> str:
    """The check, as a reviewer should read it."""
    written = check
    if isinstance(check, dict):
        written = {key: value for key, value in check.items() if key not in SCORING_FIELDS}
    if not (isinstance(written, dict) and len(written) == 1):
        return _as_written(written)
    [(key, value)] = written.items()
    word = vocab.lookup(key)
    if word is not None and word.description:
        return _described(word, value)
    if isinstance(value, dict) and len(value) == 1:
        [(inner, given)] = value.items()
        if inner == "judge":
            return _judge(given)
        matcher = vocab.lookup(inner)
        if matcher is not None and matcher.is_ == "matcher" and matcher.description:
            return _described(matcher, given)
    return _as_written(written)


def _described(word: Definition, given: Any) -> str:
    """The word's description with the values it names filled in, the rest in brackets."""
    values = given if isinstance(given, dict) else {}
    description = word.description or ""
    named = set(_PARAM.findall(description))
    text = _PARAM.sub(lambda m: _text(values[m[1]]) if m[1] in values else m[0], description)
    rest = [f"{key}: {_text(value)}" for key, value in values.items() if key not in named]
    return f"{text} ({', '.join(rest)})" if rest else text


def _judge(given: Any) -> str:
    if isinstance(given, dict):
        return "\n".join(str(given[part]) for part in ("task", "criteria") if part in given)
    return str(given)


def _as_written(check: Any) -> str:
    yaml = YAML(typ="rt")  # keeps keys in the order written
    yaml.default_flow_style = False
    yaml.indent(mapping=2, sequence=4, offset=2)
    yaml.width = 4096  # never fold a long line of text
    out = StringIO()
    yaml.dump(check, out)
    return out.getvalue().rstrip("\n")


def _text(value: Any) -> str:
    return str(value).lower() if isinstance(value, bool) else str(value)
