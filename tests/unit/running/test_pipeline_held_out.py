"""`agenteval run --held-out` writes the held-out tests it runs to the held-out log (design 9.1)."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.traces.store import FORMAT, ResultsStore

ADAPTER = """
from agenteval.adapters.base import BaseAdapter
from agenteval.core.types import Step

class Adapter(BaseAdapter):
    def connect(self, env, config):
        pass
    def respond(self, message):
        if message == "interrupt":
            raise KeyboardInterrupt
        yield Step("message", "agent", text="done")
    def disconnect(self):
        pass
"""
DEV = """  dev:
    input:
      message: Hi
    expect:
      answers:
        output:
          empty: false
"""
FINALS = "".join(DEV.replace("dev:", f"{name}:\n    held_out: true") for name in ("zebra", "apple"))


@pytest.fixture
def eval_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    repo = tmp_path / "my-agent"
    repo.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setenv("LOGNAME", "sam")  # the login name
    assert CliRunner().invoke(app, ["init"]).exit_code == 0
    (repo / "eval" / "adapter.py").write_text(ADAPTER)
    yield repo / "eval"
    sys.modules.pop("adapter", None)


def run(folder: Path, tests: str, *args: str) -> tuple[int, ResultsStore]:
    (folder / "suites" / "smoke.yaml").write_text(f"group: smoke\ntests:\n{tests}")
    result = CliRunner().invoke(app, ["run", "workflows/quick.yaml", *args])
    [results] = [p for p in (folder / "results").iterdir() if p.is_dir()]
    assert "error  " not in result.output  # the fake agent itself works
    return result.exit_code, ResultsStore(results)


def logged(store: ResultsStore) -> list[dict[str, Any]]:
    """The log without its times, which come from the real clock."""
    return [{k: v for k, v in entry.items() if k != "at"} for entry in store.held_out_log()]


def test_a_held_out_run_logs_each_held_out_test_once_in_plan_order(eval_folder: Path) -> None:
    code, store = run(eval_folder, DEV + FINALS, "--held-out", "--repeats", "2")
    assert (code, len(store.load_runs())) == (0, 6)
    assert logged(store) == [
        {"format": FORMAT, "ran": ["smoke/zebra", "smoke/apple"], "who": "sam"}
    ]


def test_a_held_out_run_that_is_cut_short_is_still_logged(eval_folder: Path) -> None:
    code, store = run(eval_folder, FINALS.replace("Hi", "interrupt"), "--held-out")
    assert code != 0
    assert store.load_runs() == []  # stopped in its first run
    assert logged(store) == [
        {"format": FORMAT, "ran": ["smoke/zebra", "smoke/apple"], "who": "sam"}
    ]


@pytest.mark.parametrize(
    ("tests", "args"),
    [(DEV + FINALS, []), (DEV, ["--held-out"])],
    ids=["without --held-out", "no held-out tests"],
)
def test_a_run_of_no_held_out_tests_makes_no_log(
    eval_folder: Path, tests: str, args: list[str]
) -> None:
    code, store = run(eval_folder, tests, *args)
    assert (code, len(store.load_runs())) == (0, 1)
    assert not (store.root / "held_out_log.jsonl").exists()
