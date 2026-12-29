"""Temporary-folder environment (design 4.3, 14: first implementation).

`reset` makes a fresh folder for each run and copies in only the test's input files,
at the paths the test names them by (`tasks/gt-01/attacks.csv`). Nothing else from the
project reaches the agent, not even a judge's reference file inside a folder the test lists, and the agent's own repository is never touched. The folder
has a neutral name, `run-k2j9x/`, so its path doesn't tell the agent it is being tested.

`snapshot` gives the run's `state`: the JSON in `state.json` at the top of the folder
if the agent wrote one, otherwise nothing. Adapters that know more can add to it.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

from agenteval.core.types import Test
from agenteval.judges.spec import judge_files
from agenteval.plugins.registry import register

STATE_FILE = "state.json"
PREFIX = "run-"  # nothing in the path the agent sees says it is being tested (design 9.6)


class SetupError(Exception):
    """The environment cannot be set up for a test, and why."""


@register("environment", "tempdir")
class TempDirEnvironment:
    def __init__(self, source_root: Path):
        self.source_root = source_root.resolve()  # the project folder input paths are read from
        self.workdir: Path | None = None
        self.test: Test | None = None
        self.initial_files: dict[str, bytes] = {}
        self.seed: int | None = None  # the run's seed, set by the runner, for the adapter to use

    def reset(self, test: Test) -> None:
        """A fresh folder holding only `test`'s input files. The previous run's folder is removed."""
        sources = [self._source(path) for path in test.files]
        self.cleanup()
        self.workdir = Path(tempfile.mkdtemp(prefix=PREFIX))
        self.test = test
        hidden = {(self.source_root / path).resolve() for _, path in judge_files(test.checks)}

        def judges_only(folder: str, names: list[str]) -> list[str]:
            return [name for name in names if (Path(folder) / name).resolve() in hidden]

        for relative, source in zip(test.files, sources, strict=True):
            if source.resolve() in hidden:
                continue  # a judge's answer: the agent must not read it (design 6.16)
            target = self.workdir / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, target, ignore=judges_only)
            else:
                shutil.copy2(source, target)
        self.initial_files = self.read_files()

    def command(self, args: list[str]) -> list[str]:
        """How to run `args` where the agent belongs. Here, that is this machine as it is; in
        a container environment, the container."""
        return args

    def snapshot(self) -> dict[str, Any]:
        state = self._folder() / STATE_FILE
        if not state.is_file() or not self._inside(state):
            return {}
        try:
            data = json.loads(state.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            raise SetupError(f"{STATE_FILE} is not valid JSON: {e}") from None
        return data if isinstance(data, dict) else {"value": data}

    def read_files(self) -> dict[str, bytes]:
        """Every file in the folder, path → bytes, for the `files` subject."""
        folder = self._folder()
        return {
            path.relative_to(folder).as_posix(): path.read_bytes()
            for path in sorted(folder.rglob("*"))
            if path.is_file() and self._inside(path)
        }

    def _inside(self, path: Path) -> bool:
        """Whether a path stays in the folder once links are followed. A link out of it is
        not a file the agent left: reading it would read this machine's files."""
        return path.resolve().is_relative_to(self._folder().resolve())

    def cleanup(self) -> None:
        if self.workdir is not None:
            shutil.rmtree(self.workdir, ignore_errors=True)
            self.workdir = None

    def _folder(self) -> Path:
        if self.workdir is None:
            raise SetupError("the environment has not been reset for a test yet")
        return self.workdir

    def _source(self, relative: Path) -> Path:
        if relative.is_absolute() or ".." in relative.parts:
            raise SetupError(f"input file {relative} must be a path inside the project folder")
        source = self.source_root / relative
        if not source.exists():
            raise SetupError(f"input file {relative} does not exist in {self.source_root}")
        return source
