"""Build the copy of agenteval that goes into an agent's eval folder (docs/reference.md, 4.3).

    python scripts/build.py ../my-agent/eval

agenteval is developed here; the agent's repository gets only what running it needs. Uses the
standard library and git alone, so that it works before anything is installed.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ("__main__.py", "requirements.txt", "LICENSE")
PACKAGE = Path("src") / "agenteval"
NOT_COPIED = shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store")


class BuildError(Exception):
    """The copy cannot be built; nothing was written or removed."""


def build(eval_folder: Path) -> Path:
    """Write `eval_folder`/agenteval, replacing an earlier copy, and return it."""
    if eval_folder.resolve().is_relative_to(ROOT):
        raise BuildError(f"{eval_folder} is in agenteval's own repository: name an agent's folder")
    target = eval_folder / "agenteval"
    if (target.exists() or target.is_symlink()) and not _is_copy(target):
        raise BuildError(f"{target} is not a built copy of agenteval, so it was left alone")
    version = _version()

    eval_folder.mkdir(parents=True, exist_ok=True)
    # Built beside the target and then moved, so a failure halfway leaves the old copy working.
    with tempfile.TemporaryDirectory(prefix=".agenteval-", dir=eval_folder) as temporary:
        new = Path(temporary) / "new"
        shutil.copytree(ROOT / PACKAGE, new / PACKAGE, ignore=NOT_COPIED)
        for name in FILES:
            shutil.copy2(ROOT / name, new / name)
        (new / "VERSION").write_text(version, encoding="utf-8")
        if target.exists():
            target.rename(Path(temporary) / "old")
        new.rename(target)
    return target


def _is_copy(folder: Path) -> bool:
    """Not a link or a git checkout: those can hold someone's work."""
    return (
        not folder.is_symlink() and (folder / PACKAGE).is_dir() and not (folder / ".git").exists()
    )


def _version() -> str:
    text = (ROOT / PACKAGE / "__init__.py").read_text(encoding="utf-8")
    found = re.search(r'^__version__ = "(.+)"', text, re.MULTILINE)
    if found is None:
        raise BuildError(f"{ROOT / PACKAGE / '__init__.py'} has no __version__")
    changed = ", with uncommitted changes" if _git("status", "--porcelain") else ""
    return f"{found[1]} (commit {_git('rev-parse', 'HEAD')}{changed})\n"


def _git(*args: str) -> str:
    try:
        done = subprocess.run(
            ["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=False
        )
    except OSError:
        raise BuildError("git is needed to name the commit, and it is not installed") from None
    if done.returncode != 0:
        raise BuildError(f"git {args[0]} failed in {ROOT}: {done.stderr.strip()}")
    return done.stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description="Build agenteval into an agent's eval folder.")
    parser.add_argument("eval_folder", type=Path, help="for example ../my-agent/eval")
    try:
        target = build(parser.parse_args().eval_folder)
    except (BuildError, OSError) as e:
        print(e, file=sys.stderr)
        return 1
    print(f"wrote {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
