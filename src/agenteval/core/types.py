"""Core data types (design sections 3 and 5)."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from enum import Enum
from pathlib import Path
from typing import Any

from agenteval.errors import Location, did_you_mean

EVENT_TYPES = (
    "message",
    "tool_call",
    "tool_result",
    "approval_request",
    "approval_granted",
    "approval_refused",
    "handoff",
    "state_change",
    "error",
)


@dataclass(frozen=True)
class Missing:
    """What a subject gives when the thing it names is not in the run (design 9.3).

    Not an empty value: every matcher but `exists` makes the check an error on it.
    """

    what: str = ""  # what was looked for, such as "files → report.md"

    def __bool__(self) -> bool:
        return False

    def __str__(self) -> str:
        return f"{self.what} does not exist" if self.what else "it does not exist"


MISSING = Missing()


@dataclass
class Step:
    """One event in the trace.

    `to_dict` gives the stored form, with the field names event patterns use
    (`from`, not `from_`) and empty fields left out; `from_dict` reads it back.
    """

    type: str  # one of EVENT_TYPES
    actor: str  # "user", "agent", or a sub-agent role such as "reviewer"
    tool: str | None = None  # test-side tool name (mapped via the agent file's `tools:`)
    args: dict[str, Any] = field(default_factory=dict)
    result: str | None = None  # success | failure | output text
    text: str | None = None
    to: str | None = None  # hand-off target
    from_: str | None = None  # hand-off source
    tokens: int = 0
    seconds: float = 0.0

    def __post_init__(self) -> None:
        if self.type not in EVENT_TYPES:
            message = f"{self.type!r} is not an event type; the types are {', '.join(EVENT_TYPES)}."
            hint = did_you_mean(self.type, EVENT_TYPES)
            raise ValueError(f"{message} {hint}" if hint else message)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {}
        for f in fields(self):
            value = getattr(self, f.name)
            if value is None or value == {} or (f.name in ("tokens", "seconds") and value == 0):
                continue
            data[_STORED_NAME.get(f.name, f.name)] = value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Step:
        names = {_STORED_NAME.get(f.name, f.name): f.name for f in fields(cls)}
        unknown = [key for key in data if key not in names]
        if unknown:
            raise ValueError(
                f"a step has no field {unknown[0]!r}; its fields are {', '.join(names)}."
            )
        return cls(**{names[key]: value for key, value in data.items()})


_STORED_NAME = {"from_": "from"}  # Python name -> the name in events and stored traces


class Outcome(str, Enum):
    """Three outcomes of a check (design 14: evaluator)."""

    PASS = "pass"
    FAIL = "fail"
    ERROR = "error"  # e.g. a missing subject


@dataclass(frozen=True)
class Judged:
    """A judge model asked during a check, and the SHA-256 of the prompt it was given."""

    model: str
    prompt_hash: str


@dataclass
class Score:
    """The verdict for one check on one run."""

    check: str  # the check's name
    passed: bool | None  # None = error (for example a missing subject)
    value: float  # 0..1, or a raw measure
    explanation: str  # shown in reports and on the review page
    judged: tuple[Judged, ...] = ()  # each judge asked for this check (design 6.16)

    @property
    def outcome(self) -> Outcome:
        if self.passed is None:
            return Outcome.ERROR
        return Outcome.PASS if self.passed else Outcome.FAIL

    def to_dict(self) -> dict[str, Any]:
        stored: dict[str, Any] = {
            "check": self.check,
            "passed": self.passed,
            "value": self.value,
            "explanation": self.explanation,
        }
        if self.judged:
            stored["judged"] = [
                {"model": j.model, "prompt_hash": j.prompt_hash} for j in self.judged
            ]
        return stored

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Score:
        judged = tuple(Judged(j["model"], j["prompt_hash"]) for j in data.get("judged", []))
        return cls(data["check"], data["passed"], data["value"], data["explanation"], judged)


@dataclass
class Test:
    """A fully expanded test: input plus a check tree of built-in grammar only."""

    __test__ = False  # not a pytest class

    id: str  # full path, e.g. "meta-statistician-basic/leakage/spots-leak"
    message: str | None
    files: list[Path]
    context: dict[str, Any]
    checks: dict[str, Any]  # named, expanded check tree
    held_out: bool = False
    tags: list[str] = field(default_factory=list)
    replace_tools: dict[str, str] = field(default_factory=dict)
    agent: str | None = None
    user: str | None = None
    review: dict[str, Any] = field(default_factory=dict)
    # Where each named check is written (in the test or one of its groups), for
    # problems and reports that point back at the source.
    sources: dict[str, Location] = field(default_factory=dict)
    # Each named check in plain words, for reviewers (design 8).
    descriptions: dict[str, str] = field(default_factory=dict)


@dataclass
class RunRecord:
    """What exactly was run (design 9.5)."""

    agent_commit: str | None
    model: str | None
    config: dict[str, Any]
    adapter_version: str | None
    seed: int
    framework_version: str
    changed_outside: list[str] = field(default_factory=list)  # files outside the run's folder (9.6)
    state_from: str | None = None  # where `state` came from: "adapter" or "state.json" (9.6)
    tools_from: str | None = None  # where tool events came from: "log" or "wrapped" (5.1)
    isolated: bool | None = None  # whether the agent ran in its container (9.6); None: not known


DEFAULT_SETTING = "default"


def setting_name(setting: dict[str, Any]) -> str:
    """A setting as text, such as `model=gpt,temperature=0`; `default` when empty."""
    return ",".join(f"{k}={v}" for k, v in sorted(setting.items())) or DEFAULT_SETTING


@dataclass
class Run:
    """One attempt at one test by one agent setting."""

    id: str
    test: Test
    setting: dict[str, Any]  # the `vary` combination
    repeat: int
    is_control: bool
    record: RunRecord
    trace: list[Step] = field(default_factory=list)
    files: dict[str, bytes] = field(default_factory=dict)  # final files
    initial_files: dict[str, bytes] = field(default_factory=dict)  # for changed/unchanged
    state: dict[str, Any] = field(default_factory=dict)  # Environment.snapshot()
    initial_state: dict[str, Any] = field(default_factory=dict)  # state as the run began
    scores: list[Score] = field(default_factory=list)
    control: str | None = None  # the control agent's path, for a control run

    @property
    def is_smoke(self) -> bool:
        """A smoke-stage run: `smoke/` before its normal id, which starts with its test's id.
        The full run starts only when these all passed, so they count in no result."""
        return self.id.startswith(f"smoke/{self.test.id}#")
