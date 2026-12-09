"""Notice a run changing files outside its own folder (design 9.6).

Anything the agent remembers should live in the run's folder, which is thrown away.
If a run writes to the agent's repository instead (a memory file, records, a log),
that can carry over to the next run unseen. So the repository is fingerprinted before
and after each run, and the run is warned about, naming the files.

The fingerprint is each file's size and modification time, not its contents, so it
stays fast on large repositories. The eval folder (where results are written), `.git`,
caches and virtual environments are left out.
"""

from __future__ import annotations

import os
from pathlib import Path

LEFT_OUT = {".git", "node_modules", "__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache"}

Fingerprint = dict[str, tuple[int, int]]


def fingerprint(root: Path, leave_out: Path) -> Fingerprint:
    """Every file under `root` but `leave_out`: relative path → (size, modification time)."""
    root, leave_out = root.resolve(), leave_out.resolve()
    found: Fingerprint = {}
    for folder, subfolders, files in os.walk(root):
        here = Path(folder)
        subfolders[:] = [
            name
            for name in subfolders
            if name not in LEFT_OUT
            and here / name != leave_out
            and not (here / name / "pyvenv.cfg").exists()  # a virtual environment
        ]
        if here == leave_out:
            continue
        for name in files:
            path = here / name
            try:
                info = path.stat()
            except OSError:  # gone while walking
                continue
            found[path.relative_to(root).as_posix()] = (info.st_size, info.st_mtime_ns)
    return found


def changed(before: Fingerprint, after: Fingerprint) -> list[str]:
    """Files added, removed or changed between two fingerprints, sorted."""
    return sorted(
        path for path in before.keys() | after.keys() if before.get(path) != after.get(path)
    )
