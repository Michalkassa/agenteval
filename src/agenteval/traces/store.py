"""Results store: every run on disk, never overwritten (design 9.5, 14).

    results/<YYYYMMDD-HHMMSS>-<workflow>/
        runs.jsonl                one line per saved run: test, setting, repeat,
                                  record, state and scores
        traces/<run>.jsonl        the trace: a header line, then one line per event
        files/<run>/<path>        the files the agent left
        start/<run>/<path>        the files it started with, for changed/unchanged
        held_out_log.jsonl        who ran held-out tests or opened their traces, and when

Every line carries `format`, so a later agenteval can read old results and an
older one refuses results it does not understand. A run's line goes into
runs.jsonl last, after its trace and files are written, so a run is either
saved whole or not listed. Run ids are percent-encoded in file names.

Lines are split on \\n alone: `str.splitlines()` also splits on characters such as U+2028,
which an agent's text may hold.
"""

from __future__ import annotations

import getpass
import json
import os
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote

from agenteval.core.types import Run, RunRecord, Score, Step, Test
from agenteval.errors import Location

FORMAT = 1
MADE_FILE = "made.json"  # when the results folder was made, for the review deadline (8)

Clock = Callable[[], datetime]


class StoreError(Exception):
    """Results that cannot be saved or read, and why."""


def _now() -> datetime:
    return datetime.now(UTC)


class ResultsStore:
    def __init__(self, root: Path, *, clock: Clock = _now, canary: str | None = None):
        self.root = root
        self.clock = clock
        self.canary = canary  # written into every results file, so reading one shows (9.6)

    @classmethod
    def create(
        cls, base: Path | None, workflow: str, *, clock: Clock = _now, canary: str | None = None
    ) -> ResultsStore:
        """A new, empty results folder under `base`; never one that already exists.

        With no `base`, the project's results folder (from `agenteval.yaml`).
        """
        if base is None:
            from agenteval.language.project import results_folder

            base = results_folder(Path.cwd())
        stamp = clock().strftime("%Y%m%d-%H%M%S")
        name = f"{stamp}-{re.sub(r'[^A-Za-z0-9._-]+', '-', workflow).strip('-') or 'run'}"
        base.mkdir(parents=True, exist_ok=True)
        for n in range(1, 1000):
            root = base / (name if n == 1 else f"{name}-{n}")
            try:
                root.mkdir()
            except FileExistsError:
                continue
            made = {"format": FORMAT, "made": clock().isoformat(timespec="seconds")}
            (root / MADE_FILE).write_text(json.dumps(made) + "\n", encoding="utf-8")
            return cls(root, clock=clock, canary=canary)
        raise StoreError(f"could not find a free results folder for {name!r} in {base}")

    # Saving.

    def save_run(self, run: Run) -> None:
        """Write one run. A run id that was already saved is refused, never overwritten."""
        if run.id in self._saved_ids():
            raise StoreError(
                f"run {run.id!r} is already saved in {self.root}; results are never overwritten"
            )
        name = _file_name(run.id)
        line = {
            "format": FORMAT,
            "id": run.id,
            "test": _test_to_dict(run.test),
            "setting": run.setting,
            "repeat": run.repeat,
            "is_control": run.is_control,
            "control": run.control,
            "record": vars(run.record),
            "state": run.state,
            "initial_state": run.initial_state,
            "scores": [score.to_dict() for score in run.scores],
        }
        header = {"format": FORMAT, "run": run.id}
        if self.canary:
            line["canary"] = header["canary"] = self.canary
        # Check everything before writing anything, so a refused run leaves nothing behind.
        text = _dumps(line, run.id)
        trace = [_dumps(header, run.id)]
        trace += [_dumps(step.to_dict(), run.id) for step in run.trace]
        for relative in [*run.files, *run.initial_files]:
            _safe_relative(relative, run.id)
        self._write(self.root / "traces" / f"{name}.jsonl", "\n".join(trace) + "\n")
        self._write_files(self.root / "files" / name, run.files, run.id)
        self._write_files(self.root / "start" / name, run.initial_files, run.id)
        with (self.root / "runs.jsonl").open("a", encoding="utf-8") as runs:
            runs.write(text + "\n")

    # Reading.

    def load_runs(self) -> list[Run]:
        """Every saved run, in the order saved. Reading them is not opening a trace, so
        nothing is written to the held-out log."""
        return [self._run(line) for line in self._lines()]

    def load_trace(self, run_id: str, *, who: str | None = None) -> Run:
        """One run, to look at. Opening a held-out run is written to the held-out log."""
        for line in self._lines():
            if line["id"] == run_id:
                run = self._run(line)
                if run.test.held_out:
                    self._log_held_out(run, who)
                return run
        raise StoreError(f"there is no run {run_id!r} in {self.root}")

    def made(self) -> datetime | None:
        """When this results folder was made; None for folders from before it was kept."""
        path = self.root / MADE_FILE
        if not path.is_file():
            return None
        try:
            return datetime.fromisoformat(json.loads(path.read_text(encoding="utf-8"))["made"])
        except (ValueError, KeyError, TypeError) as e:
            raise StoreError(f"{path}: cannot read when the results were made: {e}") from None

    def log_held_out_run(self, tests: list[str], *, who: str | None = None) -> None:
        """Write to the held-out log that these held-out tests are being run (9.1)."""
        self._log({"ran": tests}, who)

    def held_out_log(self) -> list[dict[str, Any]]:
        path = self.root / "held_out_log.jsonl"
        if not path.exists():
            return []
        return [json.loads(text) for text in path.read_text(encoding="utf-8").split("\n") if text]

    # Helpers.

    def _lines(self) -> list[dict[str, Any]]:
        path = self.root / "runs.jsonl"
        if not path.exists():
            return []
        lines = []
        for number, text in enumerate(path.read_text(encoding="utf-8").split("\n"), start=1):
            if not text.strip():
                continue
            try:
                line = json.loads(text)
            except json.JSONDecodeError as e:
                raise StoreError(f"{path}:{number}: not a valid line: {e.msg}") from None
            _check_format(line, f"{path}:{number}")
            lines.append(line)
        return lines

    def _saved_ids(self) -> set[str]:
        return {line["id"] for line in self._lines()}

    def _run(self, line: dict[str, Any]) -> Run:
        name = _file_name(line["id"])
        trace_path = self.root / "traces" / f"{name}.jsonl"
        try:
            header, *events = trace_path.read_text(encoding="utf-8").split("\n")
        except FileNotFoundError:
            raise StoreError(f"the trace of run {line['id']!r} is missing: {trace_path}") from None
        _check_format(json.loads(header), str(trace_path))
        return Run(
            id=line["id"],
            test=_test_from_dict(line["test"]),
            setting=line["setting"],
            repeat=line["repeat"],
            is_control=line["is_control"],
            control=line.get("control"),
            record=RunRecord(**line["record"]),
            trace=[Step.from_dict(json.loads(text)) for text in events if text],
            files=_read_files(self.root / "files" / name),
            initial_files=_read_files(self.root / "start" / name),
            state=line["state"],
            initial_state=line.get("initial_state", {}),
            scores=[Score.from_dict(score) for score in line["scores"]],
        )

    def _log_held_out(self, run: Run, who: str | None) -> None:
        self._log({"run": run.id, "test": run.test.id}, who)

    def _log(self, what: dict[str, Any], who: str | None) -> None:
        entry = {
            "format": FORMAT,
            **what,
            "who": who or _user(),
            "at": self.clock().isoformat(timespec="seconds"),
        }
        with (self.root / "held_out_log.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(entry) + "\n")

    def _write(self, path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as out:  # "x": never write over a file
            out.write(text)

    def _write_files(self, folder: Path, files: dict[str, bytes], run_id: str) -> None:
        for relative, data in files.items():
            path = folder / _safe_relative(relative, run_id)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as out:
                out.write(data)


def _file_name(run_id: str) -> str:
    name = quote(run_id, safe="")
    if name in ("", ".", ".."):
        raise StoreError(f"{run_id!r} cannot be a run id")
    return name


def _safe_relative(relative: str, run_id: str) -> PurePosixPath:
    path = PurePosixPath(relative)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise StoreError(f"run {run_id!r} has a file outside its folder: {relative!r}")
    return path


def _read_files(folder: Path) -> dict[str, bytes]:
    if not folder.exists():
        return {}
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def _dumps(value: Any, run_id: str) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as e:
        raise StoreError(f"run {run_id!r} cannot be saved as JSON: {e}") from None


def _check_format(data: dict[str, Any], where: str) -> None:
    version = data.get("format")
    if not isinstance(version, int):
        raise StoreError(f"{where}: no format number, so these are not agenteval results")
    if version > FORMAT:
        raise StoreError(
            f"{where}: written in results format {version}, but this agenteval reads up to "
            f"{FORMAT}. Upgrade agenteval to read it."
        )


def _test_to_dict(test: Test) -> dict[str, Any]:
    return {
        "id": test.id,
        "message": test.message,
        "files": [path.as_posix() for path in test.files],
        "context": test.context,
        "checks": test.checks,
        "held_out": test.held_out,
        "tags": test.tags,
        "replace_tools": test.replace_tools,
        "agent": test.agent,
        "user": test.user,
        "review": test.review,
        "sources": {
            name: {
                "file": loc.file.as_posix(),
                "line": loc.line,
                "column": loc.column,
                "field": loc.field,
            }
            for name, loc in test.sources.items()
        },
        "descriptions": test.descriptions,
    }


def _test_from_dict(data: dict[str, Any]) -> Test:
    return Test(
        id=data["id"],
        message=data["message"],
        files=[Path(path) for path in data["files"]],
        context=data["context"],
        checks=data["checks"],
        held_out=data["held_out"],
        tags=data["tags"],
        replace_tools=data["replace_tools"],
        agent=data["agent"],
        user=data["user"],
        review=data["review"],
        sources={
            name: Location(Path(loc["file"]), loc["line"], loc["column"], loc["field"])
            for name, loc in data["sources"].items()
        },
        descriptions=data.get("descriptions", {}),  # missing in runs saved before it
    )


def _user() -> str:
    try:
        return getpass.getuser()
    except (OSError, KeyError):
        return os.environ.get("USER", "unknown")
