"""`state` from the adapter, not only from a file the agent writes (design 9.6)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from agenteval.adapters.base import BaseAdapter
from agenteval.core.types import Step, Test
from agenteval.environments.tempdir import TempDirEnvironment
from agenteval.language.schema.user import UserFile
from agenteval.planning.planner import PlannedRun
from agenteval.running.runner import run_one
from agenteval.users.scripted import ScriptedUser

PLANNED = PlannedRun(
    Test(id="t", message="Update the model", files=[], context={}, checks={}), {}, 0, 7
)
USER = ScriptedUser(UserFile.model_validate({"user": "u", "replies": {}}))


class Writes(BaseAdapter):
    """An agent that writes a flattering state.json."""

    def connect(self, env: Any, config: dict[str, Any]) -> None:
        self.folder = env.workdir
        self.registry: dict[str, Any] = {"model": {"auc": 0.71}}  # the agent's real store

    def respond(self, message: str) -> Iterator[Step]:
        (self.folder / "state.json").write_text('{"model": {"auc": 0.99}}')
        yield Step("message", "agent", text="AUC is 0.99")

    def disconnect(self) -> None:
        self.registry = {}  # gone once stopped: snapshot must come first


class Reads(Writes):
    def snapshot(self) -> dict[str, Any]:
        return self.registry


def run(adapter: BaseAdapter, tmp_path: Path) -> Any:
    return run_one(PLANNED, TempDirEnvironment(tmp_path), adapter, USER, {}, tmp_path)


def test_the_adapter_reads_the_real_store_and_wins_over_state_json(tmp_path: Path) -> None:
    result = run(Reads(), tmp_path)
    assert result.state == {"model": {"auc": 0.71}}
    assert result.record.state_from == "adapter"


def test_without_snapshot_state_json_is_the_fallback(tmp_path: Path) -> None:
    result = run(Writes(), tmp_path)
    assert result.state == {"model": {"auc": 0.99}}
    assert result.record.state_from == "state.json"


def test_no_state_at_all(tmp_path: Path) -> None:
    class Silent(Writes):
        def respond(self, message: str) -> Iterator[Step]:
            yield Step("message", "agent", text="hi")

    result = run(Silent(), tmp_path)
    assert (result.state, result.record.state_from) == ({}, None)


@pytest.mark.parametrize("value", [[1, 2], "ready"])
def test_a_snapshot_that_is_not_a_map_is_kept_under_value(tmp_path: Path, value: Any) -> None:
    class Odd(Writes):
        def snapshot(self) -> Any:
            return value

    assert run(Odd(), tmp_path).state == {"value": value}


def test_a_failing_snapshot_still_stops_the_agent_and_is_recorded(tmp_path: Path) -> None:
    class Broken(Writes):
        stopped = False

        def snapshot(self) -> dict[str, Any]:
            raise ConnectionError("registry unreachable")

        def disconnect(self) -> None:
            Broken.stopped = True

    result = run(Broken(), tmp_path)
    assert Broken.stopped
    assert result.trace[-1].text == "the run crashed: ConnectionError: registry unreachable"
    assert (result.state, result.record.state_from) == ({}, None)  # not the agent's state.json


def test_the_state_at_the_start_is_kept_for_changed_and_unchanged(tmp_path: Path) -> None:
    class Updates(Reads):
        def respond(self, message: str) -> Iterator[Step]:
            self.registry = {"model": {"auc": 0.74}}
            yield Step("message", "agent", text="retrained")

    result = run(Updates(), tmp_path)
    assert result.initial_state == {"model": {"auc": 0.71}}
    assert result.state == {"model": {"auc": 0.74}}
