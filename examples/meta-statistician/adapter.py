"""Connects the Meta-Statistician to agenteval by reading its log (design 5.1).

Only `connect` would change for the real system: it would start the agent team, or reach
its server, in place of the stand-in.
"""

from stub_agent import StubStatistician

from agenteval.adapters.base import BaseAdapter
from agenteval.core.types import Step


class Adapter(BaseAdapter):
    tools_from = "log"

    def connect(self, env, config):
        self.agent = StubStatistician(env.workdir, config.get("fault"))

    def respond(self, message):
        for entry in self.agent.ask(message):
            yield as_step(entry)

    def snapshot(self):
        """The `state` that checks look at: the features the current model uses."""
        return {"model": {"features": list(self.agent.features)}}

    def disconnect(self):
        self.agent = None


def as_step(entry: dict) -> Step:
    """One log entry as an event, with the agent's own tool names."""
    if "call" in entry:
        return Step("tool_call", "agent", tool=entry["call"], args=entry["args"])
    if "output" in entry:
        return Step("tool_result", "agent", tool=entry["from"], result=entry["output"])
    if "approval" in entry:
        return Step("approval_request", "agent", text=entry["approval"])
    return Step("message", "agent", text=entry["say"], tokens=entry["tokens"])
