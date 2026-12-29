"""Runs a command-line coding agent in the run's folder and reads the JSON lines it prints."""

import json
import subprocess
import sys
from pathlib import Path

from agenteval.adapters.base import BaseAdapter
from agenteval.core.types import Step

AGENT = Path(__file__).with_name("stub_agent.py")


class Adapter(BaseAdapter):
    tools_from = "log"

    def connect(self, env, config):
        self.workdir = env.workdir
        fault = config.get("fault")
        self.command = [sys.executable, str(AGENT), *(["--fault", fault] if fault else [])]

    def respond(self, message):
        done = subprocess.run(
            [*self.command, message],
            cwd=self.workdir,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        for line in done.stdout.split("\n"):
            if line:
                yield as_step(json.loads(line))
        if done.returncode != 0:
            yield Step("error", "agent", text=done.stderr)

    def disconnect(self):
        """Nothing to stop: each message ran its own process."""


def as_step(entry: dict) -> Step:
    if "call" in entry:
        return Step("tool_call", "agent", tool=entry["call"], args=entry["args"])
    if "result" in entry:
        text = entry["text"]
        return Step("tool_result", "agent", tool=entry["tool"], result=entry["result"], text=text)
    return Step("message", "agent", text=entry["say"])
