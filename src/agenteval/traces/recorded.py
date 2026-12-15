"""Recorded runs: one run in one JSON file, for a word's `examples` (design 6.11).

    {"message": "...", "trace": [step, ...], "files": {path: text}, "state": {...}}

Every field may be left out. Steps are written as the results store writes them.
"""

from __future__ import annotations

import json

from agenteval import __version__
from agenteval.core.types import Run, RunRecord, Step, Test
from agenteval.errors import did_you_mean

FIELDS = {"message": str, "trace": list, "files": dict, "state": dict}


class RecordedRunError(ValueError):
    """A recorded run that cannot be read: the message names the file, and why."""

    def __init__(self, message: str, hint: str | None = None):
        super().__init__(message)
        self.hint = hint


def read_recorded_run(text: str, name: str) -> Run:
    """The run recorded in `text`, read from the file shown as `name`."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise RecordedRunError(f"{name} is not JSON: {e}") from None
    if not isinstance(data, dict):
        raise RecordedRunError(f"{name} is not a JSON object.")
    for key, value in data.items():
        if key not in FIELDS:
            known = ", ".join(FIELDS)
            message = f"{name} has no field {key!r}; its fields are {known}."
            raise RecordedRunError(message, did_you_mean(key, FIELDS))
        if not isinstance(value, FIELDS[key]):
            raise RecordedRunError(f"{name}: {key} must be a {FIELDS[key].__name__}.")
    try:
        trace = [Step.from_dict(step) for step in data.get("trace", [])]
        files = {path: content.encode() for path, content in data.get("files", {}).items()}
    except (ValueError, TypeError, AttributeError) as e:
        raise RecordedRunError(f"{name}: {e}") from None
    test = Test(id=name, message=data.get("message"), files=[], context={}, checks={})
    record = RunRecord(None, None, {}, None, 0, __version__)
    return Run(name, test, {}, 0, False, record, trace, files, state=data.get("state", {}))
