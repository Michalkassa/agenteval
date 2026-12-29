"""Connects a chat assistant that has no memory: the adapter keeps the conversation."""

from stub_agent import reply

from agenteval.adapters.base import BaseAdapter
from agenteval.core.types import Step


class Adapter(BaseAdapter):
    def connect(self, env, config):
        self.fault = config.get("fault")
        self.history = []

    def respond(self, message):
        self.history.append({"role": "user", "content": message})
        answer = reply(self.history, self.fault)  # call your model or server here
        self.history.append({"role": "assistant", "content": answer})
        yield Step("message", "agent", text=answer)

    def disconnect(self):
        self.history = []
