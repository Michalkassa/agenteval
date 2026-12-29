"""Subjects: what a check looks at (design 6.7).

Each subject turns a recorded run into a plain value (text, a list or a map) for the
matchers to compare. A subject that is not in the run gives a `Missing` naming its
path, never an empty value, so the check is an error rather than a pass (design 9.3).

    output     the agent's final answer: its last message
    messages   every message in order, each {actor, text}
    files      → a path: that file's text; → a glob: {path: text} of every match
    state      the environment snapshot
    trace      every event, each with all the event fields (`from`, not `from_`)
    tools      tool calls, each {name, actor, args, result, text} with its result
    usage      {tokens, steps, seconds, turns}; `cost` is missing until runs record it
    agent      → a role: the same subjects for that sub-agent's share of the run
    input      {message, files, context}: what the run was given
    metrics    only in workflow `require` rules (design 6.15), not in a test
"""

from __future__ import annotations

import fnmatch
from collections import defaultdict, deque
from dataclasses import dataclass, fields, replace
from typing import Any

from agenteval.core.types import Missing, Run, Step
from agenteval.errors import did_you_mean
from agenteval.evaluation.matchers import (
    NO_START,
    READ_SUBJECT,
    MatchResult,
    combine,
    error,
    match_all,
    start_at,
)
from agenteval.language.grammar import ALL_MATCHERS, MATCHER_MODIFIERS, SUBJECTS, TRANSFORMS

AGENT = "agent"  # the actor of the agent under test, as opposed to "user" or a sub-agent role
GLOB = set("*?[")


@dataclass(frozen=True)
class Share:
    """The part of a run a check looks at: all of it, or one sub-agent's share.

    `role` None is the whole run, whose final answer is the main agent's.
    """

    run: Run
    role: str | None = None

    @property
    def trace(self) -> list[Step]:
        if self.role is None:
            return self.run.trace
        return [step for step in self.run.trace if step.actor == self.role]

    @property
    def speaker(self) -> str:
        """Whose messages are the answer: the role, or the main agent."""
        return self.role or AGENT

    def at_start(self) -> Share:
        """The same share as the run began: its starting files and state."""
        return Share(
            replace(self.run, files=self.run.initial_files, state=self.run.initial_state), self.role
        )

    def path(self, *parts: str) -> str:
        """A subject path for explanations, such as `agent → reviewer → output`."""
        head = [AGENT, self.role] if self.role is not None else []
        return " → ".join([*head, *parts])


def check(run: Run, spec: Any, role: str | None = None) -> MatchResult:
    """Every subject in `spec` against `run`, each with the matchers below it.

    Several subjects must all hold: any error makes an error, otherwise any fail a fail.
    """
    if not isinstance(spec, dict) or not spec:
        return error(f"expected a subject such as output or files, not {spec!r}")
    share = Share(run, role)
    token = READ_SUBJECT.set(lambda path: read_subject(share, path))
    try:
        results = [_check_one(share, name, inner) for name, inner in spec.items()]
    finally:
        READ_SUBJECT.reset(token)
    return combine(results)


def read_subject(share: Share, path: Any) -> Any:
    """A subject written as a path, one key per level, with the last part as the value:
    `files: report.md`, `state: model: auc`, `tools: text`. Over a list, a field is read
    from every item. Missing when any part is not there."""
    if not isinstance(path, dict) or len(path) != 1:
        return Missing(f"the subject {path!r}")
    [(name, rest)] = path.items()
    if name == "files" and isinstance(rest, str):
        return file(share, rest)
    if name not in VALUES:
        return Missing(f"the subject {name!r}")
    return follow(name, VALUES[name](share), rest)


def follow(name: str, value: Any, rest: Any) -> Any:
    """The part of the subject `name`, whose value is `value`, that the path `rest` leads to."""
    where = name
    while rest is not None and rest is not True:
        key, rest = next(iter(rest.items())) if isinstance(rest, dict) else (rest, None)
        where += f" → {key}"
        if isinstance(value, list):
            value = [item[key] for item in value if isinstance(item, dict) and key in item]
        elif isinstance(value, dict) and key in value:
            value = value[key]
        else:
            return Missing(where)
    return value


def _check_one(share: Share, name: str, spec: Any) -> MatchResult:
    if name == "files" and isinstance(spec, dict):
        results = []
        for key, inner in spec.items():
            if _is_matcher_word(key):  # `files: count: ...` looks at every file at once
                results.append(
                    _labelled(share.path("files"), match_all(files(share), {key: inner}))
                )
            else:
                with start_at(file(share.at_start(), key)):
                    result = match_all(file(share, key), inner)
                results.append(_labelled(share.path("files", key), result))
        return combine(results)
    if name == "agent" and isinstance(spec, dict):
        if share.role is not None:
            return error(f"{share.path('agent')}: a sub-agent's share has no sub-agents")
        return combine([check(share.run, inner, role) for role, inner in spec.items()])
    if name in VALUES:
        start = share.run.initial_state if name == "state" else NO_START
        with start_at(start):
            return _labelled(share.path(name), match_all(VALUES[name](share), spec))
    if name == "metrics":
        return error("'metrics' is only for workflow require rules (design 6.15), not in a test")
    hint = did_you_mean(name, SUBJECTS)
    message = f"{name!r} is not a subject; the subjects are {', '.join(SUBJECTS)}."
    return error(f"{message} {hint}" if hint else message)


def output(share: Share) -> str | Missing:
    """The final answer: the last message by the agent (or by the role, in its share)."""
    for step in reversed(share.trace):
        if step.type == "message" and step.actor == share.speaker and step.text is not None:
            return step.text
    return Missing(share.path("output"))


def messages(share: Share) -> list[dict[str, Any]]:
    return [{"actor": s.actor, "text": s.text} for s in share.trace if s.type == "message"]


def files(share: Share) -> dict[str, Any]:
    """Every file the agent left, path → text (bytes when it is not UTF-8 text)."""
    return {path: _decoded(data) for path, data in sorted(share.run.files.items())}


def file(share: Share, pattern: str) -> Any:
    """One file's text, or {path: text} for every file matching a glob (`*` crosses folders).

    A glob that matches nothing is an empty map, so `count` can say none were written;
    a plain path that was never written is missing.
    """
    left = files(share)
    if GLOB & set(pattern):
        return {path: text for path, text in left.items() if fnmatch.fnmatchcase(path, pattern)}
    if pattern in left:
        return left[pattern]
    return Missing(f"files → {pattern}")


def state(share: Share) -> dict[str, Any]:
    return share.run.state


def trace(share: Share) -> list[dict[str, Any]]:
    """Every event with every field, so `where:` can look at any field of any event."""
    return [_event(step) for step in share.trace]


def tools(share: Share) -> list[dict[str, Any]]:
    """Tool calls in order, each with the result the agent got back.

    A call is paired with the next `tool_result` for the same tool; a call that
    never got a result has `result` and `text` None.
    """
    calls: list[dict[str, Any]] = []
    waiting: dict[str | None, deque[dict[str, Any]]] = defaultdict(deque)
    for step in share.run.trace:  # results may come from the environment, not the role
        if step.type == "tool_call" and (share.role is None or step.actor == share.role):
            call = {
                "name": step.tool,
                "actor": step.actor,
                "args": step.args,
                "result": None,
                "text": None,
            }
            calls.append(call)
            waiting[step.tool].append(call)
        elif step.type == "tool_result" and waiting[step.tool]:
            call = waiting[step.tool].popleft()
            call["result"], call["text"] = step.result, step.text
    return calls


def usage(share: Share) -> dict[str, Any]:
    """What the run used. `steps` counts every event but the user's; `turns` counts the
    agent's messages. `cost` is missing: runs do not record prices yet."""
    steps = [s for s in share.trace if s.actor != "user"]
    return {
        "tokens": sum(s.tokens for s in share.trace),
        "steps": len(steps),
        "seconds": sum(s.seconds for s in share.trace),
        "turns": sum(1 for s in steps if s.type == "message" and s.actor == share.speaker),
        "cost": Missing(share.path("usage", "cost")),
    }


def input_(share: Share) -> dict[str, Any]:
    test = share.run.test
    message: Any = test.message if test.message is not None else Missing("input → message")
    return {
        "message": message,
        "files": [path.as_posix() for path in test.files],
        "context": test.context,
    }


VALUES = {
    "output": output,
    "messages": messages,
    "files": files,
    "state": state,
    "trace": trace,
    "tools": tools,
    "usage": usage,
    "input": input_,
}


def _event(step: Step) -> dict[str, Any]:
    return {("from" if f.name == "from_" else f.name): getattr(step, f.name) for f in fields(step)}


def _decoded(data: bytes) -> Any:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data


def _is_matcher_word(key: str) -> bool:
    return key in ALL_MATCHERS or key in TRANSFORMS or key in MATCHER_MODIFIERS or key == "not"


def _labelled(path: str, result: MatchResult) -> MatchResult:
    return MatchResult(result.passed, result.value, f"{path}: {result.explanation}")
