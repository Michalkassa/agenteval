"""Scripted user: replies matched in order by event pattern, fully repeatable (design 6.14)."""

from __future__ import annotations

from agenteval.core.types import Step, Test
from agenteval.evaluation.events import matches_pattern
from agenteval.language.schema.user import UserFile
from agenteval.plugins.registry import register

APPROVALS = {"approve": "approval_granted", "refuse": "approval_refused"}


class ScriptError(Exception):
    """A reply's `when` pattern cannot be decided, so the conversation cannot go on."""


@register("user", "scripted")
class ScriptedUser:
    def __init__(self, spec: UserFile):
        self.spec = spec

    def next_message(self, test: Test, trace: list[Step]) -> str | None:
        """First turn: the test's input message. After that, the first reply whose `when`
        matches the agent's latest event. None ends the run: no reply matches, or the
        user has spoken `max_turns` times."""
        spoken = sum(1 for step in trace if step.type == "message" and step.actor == "user")
        if self.spec.max_turns is not None and spoken >= self.spec.max_turns:
            return None
        if spoken == 0:
            return test.message
        latest = next((step for step in reversed(trace) if step.actor != "user"), None)
        if latest is None:
            return None
        for name, reply in self.spec.replies.items():
            result = matches_pattern(latest, reply.when)
            if result.error:
                raise ScriptError(f"user {self.spec.user}, reply {name}: {result.explanation}")
            if result.passed:
                return reply.reply
        return None


def user_steps(message: str, trace: list[Step]) -> list[Step]:
    """The trace events for what the user says: the message, and an approval event when
    it answers an `approval_request` with `approve` or `refuse`."""
    steps = [Step("message", "user", text=message)]
    latest = next((step for step in reversed(trace) if step.actor != "user"), None)
    decision = APPROVALS.get(message.strip().lower())
    if latest is not None and latest.type == "approval_request" and decision is not None:
        steps.append(Step(decision, "user"))
    return steps
