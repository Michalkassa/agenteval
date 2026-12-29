"""The one question that matters most here has an exact answer: do the tests pass?"""

import subprocess
import sys
import tempfile
from pathlib import Path

from agenteval.core.types import Score

CHECK = "tests_pass"
FOLDER = "tasks/discount"
TESTS = f"{FOLDER}/test_cart.py"


class TestsPass:
    """Runs the project's original tests on the code the agent left behind."""

    __test__ = False  # not a pytest class

    def judge(self, run):
        files = {**run.files, TESTS: run.initial_files[TESTS]}
        with tempfile.TemporaryDirectory() as folder:
            for name, data in files.items():
                path = Path(folder, name)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            done = subprocess.run(
                [sys.executable, "-B", "-m", "unittest", "discover", "-q", "-s", FOLDER],
                cwd=folder,
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
        passed = done.returncode == 0
        last = done.stderr.strip().split("\n")[-1]
        return Score(CHECK, passed, float(passed), f"the original tests: {last}")
