"""Plug-in interfaces and the name registry (design section 5)."""

from agenteval.plugins.protocols import AgentAdapter, Environment, Judge, UserSimulator
from agenteval.plugins.registry import get, register, registered

__all__ = [
    "AgentAdapter",
    "Environment",
    "Judge",
    "UserSimulator",
    "get",
    "register",
    "registered",
]
