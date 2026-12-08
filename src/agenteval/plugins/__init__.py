"""Plug-in interfaces and the name registry (design section 5)."""

from agenteval.plugins.protocols import AgentAdapter, Environment, Judge, UserSimulator
from agenteval.plugins.registry import (
    PluginError,
    get,
    load_entry,
    register,
    registered,
    resolve,
)

__all__ = [
    "AgentAdapter",
    "Environment",
    "Judge",
    "PluginError",
    "UserSimulator",
    "get",
    "load_entry",
    "register",
    "registered",
    "resolve",
]
