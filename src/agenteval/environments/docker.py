"""Docker-container environment (design 14: after temp folders). Needs the `docker` extra."""

from __future__ import annotations

from typing import Any

from agenteval.core.types import Test
from agenteval.plugins.registry import register


@register("environment", "docker")
class DockerEnvironment:
    def __init__(self, image: str):
        self.image = image

    def reset(self, test: Test) -> None:
        raise NotImplementedError

    def snapshot(self) -> dict[str, Any]:
        raise NotImplementedError
