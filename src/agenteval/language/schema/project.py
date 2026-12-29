"""`project:` files: `agenteval.yaml`, which marks an agent's eval folder (design 4.3)."""

from __future__ import annotations

from pydantic import field_validator
from pydantic_core import PydanticCustomError

from agenteval.language.schema.common import AS_WRITTEN, VARIABLE_NAME, Strict

PROJECT_FILE = "agenteval.yaml"
OLLAMA_URL = "http://localhost:11434/v1"


class JudgeSettings(Strict):
    """The model that decides judge checks (design 6.16)."""

    model: str | None = None
    """The judge model. Never the agent's own, which would mark its own work."""
    embedding_model: str | None = None
    """The model that turns texts into embeddings for `similar_to`, on the same server."""
    url: str = OLLAMA_URL
    """Any OpenAI-compatible server. Default: Ollama's, on this machine."""
    reasoning_effort: str | None = None
    """How long a reasoning model thinks first, sent to the server as it is; `none` turns it
    off in Ollama. Default: not sent."""
    api_key_env: str | None = None
    """The environment variable holding the server's key, if it needs one; never the key."""

    @field_validator("api_key_env")
    @classmethod
    def _a_variable_name(cls, value: str | None) -> str | None:
        if value is not None and not VARIABLE_NAME.match(value):
            # Never echo the value: it may be a key pasted by mistake.
            raise PydanticCustomError(
                AS_WRITTEN,
                "api_key_env names the environment variable that holds the key, "
                "such as JUDGE_API_KEY, not the key itself.",
            )
        return value


class ProjectFile(Strict):
    """Marks the project folder, usually the `eval/` folder in an agent's repository (design 4.3)."""

    project: str
    """Name."""
    agent_root: str = ".."
    """The agent's repository, from this folder; put on the Python path for the adapter."""
    results: str = "results"
    """Where results go, from this folder."""
    canary: str | None = None
    """A random marker planted in the tests and results. A run whose trace or files hold
    it read them, and is marked contaminated (design 9.6). `agenteval init` writes one."""
    require_container: bool = False
    """Refuse every run whose agent does not run in a container, where it could read its
    tests (design 9.6)."""
    judge: JudgeSettings | None = None
    """The judge model and where to reach it (design 6.16)."""
