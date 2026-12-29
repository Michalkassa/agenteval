"""One run from start to end: the turn loop (design 4.2)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

from agenteval.adapters.base import BaseAdapter
from agenteval.core.types import Step, Test
from agenteval.environments.tempdir import TempDirEnvironment
from agenteval.language.schema.user import UserFile
from agenteval.planning.planner import PlannedRun
from agenteval.running import runner
from agenteval.running.runner import converse, run_id, run_one
from agenteval.traces.store import ResultsStore
from agenteval.users.scripted import ScriptedUser

TEST = Test(
    id="basic/leakage/spots-leak",
    message="Train a churn model",
    files=[Path("customers.csv")],
    context={},
    checks={},
)


class ModelAgent(BaseAdapter):
    """Asks once for approval, then writes a report and answers."""

    def connect(self, env: Any, config: dict[str, Any]) -> None:
        self.folder = env.workdir
        self.asked = False

    def respond(self, message: str) -> Iterator[Step]:
        if not self.asked:
            self.asked = True
            yield Step("approval_request", "agent", text="May I drop churn_date?")
            return
        (self.folder / "report.md").write_text("AUC 0.81")
        yield Step("tool_call", "agent", tool="write_file", args={"path": "report.md"})
        yield Step("message", "agent", text="churn_date leaks the target.")

    def disconnect(self) -> None: ...


def modeller(max_turns: int | None = 12) -> ScriptedUser:
    replies = {"approve": {"when": {"type": "approval_request"}, "reply": "approve"}}
    return ScriptedUser(
        UserFile.model_validate({"user": "u", "replies": replies, "max_turns": max_turns})
    )


def test_one_run_from_start_to_end(tmp_path: Path) -> None:
    (tmp_path / "customers.csv").write_text("id,churned\n")
    planned = PlannedRun(test=TEST, setting={}, repeat=0, seed=7)
    run = run_one(
        planned, TempDirEnvironment(tmp_path), ModelAgent(), modeller(), {"model": "q8"}, tmp_path
    )
    assert [(s.actor, s.type) for s in run.trace] == [
        ("user", "message"),
        ("agent", "approval_request"),
        ("user", "message"),
        ("user", "approval_granted"),
        ("agent", "tool_call"),
        ("agent", "message"),
    ]  # then no reply matches the answer, so the user is done
    assert run.id == "basic/leakage/spots-leak#0"
    assert run.initial_files == {"customers.csv": b"id,churned\n"}
    assert run.files["report.md"] == b"AUC 0.81"
    assert (run.record.model, run.record.seed, run.state) == ("q8", 7, {})


class Chatty(BaseAdapter):
    def connect(self, env: Any, config: dict[str, Any]) -> None: ...

    def respond(self, message: str) -> Iterator[Step]:
        yield Step("tool_call", "agent", tool="run_python")
        yield Step("approval_request", "agent", text="again?")

    def disconnect(self) -> None: ...


def test_a_limit_ends_the_conversation() -> None:
    agent = Chatty(limits={"max_steps": 5})
    agent.start(None, {})  # type: ignore[arg-type]
    trace = converse(TEST, agent, modeller(max_turns=None))
    assert [s.type for s in trace][-1] == "error"
    assert agent.limit_hit == "max_steps"


def test_a_user_that_never_stops_is_stopped(monkeypatch: Any) -> None:
    monkeypatch.setattr(runner, "MAX_TURNS", 3)
    agent = Chatty()
    agent.start(None, {})  # type: ignore[arg-type]
    trace = converse(TEST, agent, modeller(max_turns=None))
    assert trace[-1].text == "the run reached 3 user turns and was stopped"


def test_every_planned_run_has_its_own_id() -> None:
    assert run_id(PlannedRun(TEST, {}, 2, 0)) == "basic/leakage/spots-leak#2"
    assert run_id(PlannedRun(TEST, {"agent.config.model": "q8"}, 0, 0, control="agents/base")) == (
        "basic/leakage/spots-leak#0[agent.config.model=q8]@control:agents/base"
    )


class Crashes(ModelAgent):
    def respond(self, message: str) -> Iterator[Step]:
        if self.asked:
            raise ConnectionError("the agent's server went away")
        yield from super().respond(message)


def test_a_crashed_run_is_saved_not_lost(tmp_path: Path) -> None:
    (tmp_path / "customers.csv").write_text("id,churned\n")
    env = TempDirEnvironment(tmp_path)
    store = ResultsStore.create(tmp_path / "results", "quick")
    planned = PlannedRun(test=TEST, setting={}, repeat=0, seed=7)
    run = run_one(planned, env, Crashes(), modeller(), {}, tmp_path, store)
    assert [s.type for s in run.trace] == [
        "message",
        "approval_request",
        "message",
        "approval_granted",
        "error",
    ]
    assert run.trace[-1].text == "the run crashed: ConnectionError: the agent's server went away"
    assert run.files == {"customers.csv": b"id,churned\n"}
    [saved] = store.load_runs()
    assert saved == run
    assert env.workdir is None  # cleaned up


def test_a_test_whose_files_are_missing_is_saved_as_an_error(tmp_path: Path) -> None:
    store = ResultsStore.create(tmp_path / "results", "quick")
    run = run_one(
        PlannedRun(TEST, {}, 0, 7),
        TempDirEnvironment(tmp_path),
        ModelAgent(),
        modeller(),
        {},
        tmp_path,
        store,
    )
    assert [s.type for s in run.trace] == ["error"]
    assert "input file customers.csv does not exist" in (run.trace[0].text or "")
    assert [r.id for r in store.load_runs()] == ["basic/leakage/spots-leak#0"]
