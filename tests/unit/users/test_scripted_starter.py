"""The scripted user in the files `agenteval init` and `agenteval new user` write (design 6.14)."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.core.types import Step, Test
from agenteval.language.loader import load_file
from agenteval.language.schema.user import UserFile
from agenteval.users.scripted import ScriptedUser

TEST = Test(id="t", message="What can you do?", files=[], context={}, checks={})
ASKED = Step("message", "user", text=TEST.message)


@pytest.fixture(params=["init", "new user"])
def starter(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> ScriptedUser:
    monkeypatch.chdir(tmp_path)
    args, path = {
        "init": (["init"], "eval/users/scripted.yaml"),
        "new user": (["new", "user", "users/analyst"], "users/analyst.yaml"),
    }[request.param]
    assert CliRunner().invoke(app, args).exit_code == 0
    model = load_file(tmp_path / path).model
    assert isinstance(model, UserFile)
    return ScriptedUser(model)


def test_the_starter_user_approves_a_request(starter: ScriptedUser) -> None:
    request = Step("approval_request", "agent", text="May I drop churn_date?")
    assert starter.next_message(TEST, [ASKED, request]) == "approve"


def test_the_starter_user_ends_the_conversation_after_an_answer(starter: ScriptedUser) -> None:
    assert starter.next_message(TEST, []) == TEST.message
    assert starter.next_message(TEST, [ASKED, Step("message", "agent", text="Lots.")]) is None
