"""Every run gets a new adapter, so nothing an agent holds carries over (design 9.6)."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import app

COUNTING = """
from agenteval.adapters.base import BaseAdapter
from agenteval.core.types import Step

SEEN = []

class Adapter(BaseAdapter):
    def connect(self, env, config):
        SEEN.append(self)  # the objects, not id(): a freed id can be reused
        self.remembered = getattr(self, "remembered", 0) + 1
    def respond(self, message):
        yield Step("message", "agent", text=f"run {self.remembered} for this object")
    def disconnect(self):
        pass
"""


@pytest.fixture
def eval_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    repo = tmp_path / "my-agent"
    repo.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "path", list(sys.path))
    assert CliRunner().invoke(app, ["init"]).exit_code == 0
    (repo / "eval" / "adapter.py").write_text(COUNTING)
    yield repo / "eval"
    sys.modules.pop("adapter", None)


def test_two_runs_never_share_an_adapter(eval_folder: Path) -> None:
    result = CliRunner().invoke(app, ["run", "workflows/quick.yaml", "--repeats", "3"])
    assert result.exit_code == 0, result.output
    seen = sys.modules["adapter"].SEEN
    assert len(seen) == 3 and len({id(a) for a in seen}) == 3
