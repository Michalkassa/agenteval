"""`agenteval validate` (design 4.2 step 1, 13).

Checks every file, every tool name used in tests against the agent's `tools`,
and runs each definition's `examples` as self-tests (a `fail` example that
passes means the check may be too loose).
"""

from __future__ import annotations

from pathlib import Path

from agenteval.errors import Problem, format_problems

__all__ = ["check_tool_names", "format_problems", "run_examples", "validate"]


def validate(paths: list[Path]) -> list[Problem]:
    raise NotImplementedError


def check_tool_names(tests_root: Path, agent_file: Path) -> list[Problem]:
    raise NotImplementedError


def run_examples(define_file: Path) -> list[Problem]:
    raise NotImplementedError
