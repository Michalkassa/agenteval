"""`agenteval validate` (design 4.2 step 1, 13).

Checks every file, every tool name used in tests against the agent's `tools`,
and runs each definition's `examples` as self-tests (a `fail` example that
passes means the check may be too loose).
"""

from __future__ import annotations

from pathlib import Path

from agenteval.errors import Problem


def validate(paths: list[Path]) -> list[Problem]:
    raise NotImplementedError


def check_tool_names(tests_root: Path, agent_file: Path) -> list[Problem]:
    raise NotImplementedError


def run_examples(define_file: Path) -> list[Problem]:
    raise NotImplementedError


def format_problems(problems: list[Problem]) -> str:
    lines = []
    for p in problems:
        lines.append(str(p.location))
        lines.append(f"  {p.message}" + (f" {p.hint}" if p.hint else ""))
    files = len({p.location.file for p in problems})
    lines.append(f"{len(problems)} problems in {files} files.")
    return "\n".join(lines)
