"""Docker-container environment, for agents that run code (design 9.6, 14).

The run's folder is made as in the temporary-folder environment. The container then sees
three things: that folder, the only place whose writes outlive the run; the agent's code,
read-only; and nothing at all where the eval folder, the results and `.git` are, since the
tests can be read from any of them. With `show:`, the listed files are all there is of the
agent's code: a README can describe the tests too. Folders keep their host paths inside, so an adapter
works the same with or without a container.

agenteval and the adapter stay outside. The adapter starts the agent with
`env.command([...])`; an adapter that imports the agent instead runs it in agenteval's own
process, where nothing is hidden from it.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from agenteval.core.types import Test
from agenteval.environments.tempdir import SetupError, TempDirEnvironment
from agenteval.language.schema.agent import ContainerSettings
from agenteval.plugins.registry import register

LABEL = "agenteval"
LIFETIME = "86400"  # seconds; a container left by a killed run ends, and is removed, by itself
QUOTED = 300  # characters of docker's own message quoted in an error
LOCKED_DOWN = (
    "--read-only",
    "--cap-drop=ALL",
    "--security-opt=no-new-privileges",
    "--pids-limit=512",
    "--tmpfs=/tmp",
    "--env=HOME=/tmp",
)


@register("environment", "docker")
class ContainerEnvironment(TempDirEnvironment):
    def __init__(
        self, source_root: Path, settings: ContainerSettings, agent_root: Path, results: Path
    ):
        super().__init__(source_root)
        self.settings = settings
        self.agent_root = agent_root.resolve()
        self.results = results.resolve()
        if self.agent_root == self.source_root:
            raise SetupError(
                "agent_root is the eval folder itself, so the tests cannot be hidden from the "
                "agent: keep its code outside the eval folder, or in a folder of its own there"
            )
        self.container: str | None = None
        self.bypassed = False  # started, but the adapter never ran anything in it

    @staticmethod
    def check() -> None:
        """Raise SetupError unless Docker is installed and running."""
        _docker("version", "--format", "{{.Server.Version}}")

    def reset(self, test: Test) -> None:
        code = self._code()
        super().reset(test)
        self.bypassed = False
        self.workdir = self._folder().resolve()
        try:
            self.container = _docker("run", *self._options(code), LIFETIME)
        except SetupError:
            self.cleanup()
            raise
        self.bypassed = True  # until `command` is used

    def command(self, args: list[str]) -> list[str]:
        folder = self._folder()
        if self.container is None:
            raise SetupError("the container has not been started for a test yet")
        self.bypassed = False
        return ["docker", "exec", "-i", "-w", str(folder), self.container, *args]

    def cleanup(self) -> None:
        container, self.container = self.container, None
        try:
            if container is not None:
                _docker("rm", "--force", container)
        finally:
            super().cleanup()

    def _secret(self) -> list[Path]:
        """Where the tests can be read from."""
        return [self.source_root, self.results, self.agent_root / ".git"]

    def _code(self) -> list[str]:
        """The mounts that show the agent's code: what `show` lists, or all but the secrets."""
        if self.settings.show is not None:
            shown = {self.agent_root / entry: self._shown(entry) for entry in self.settings.show}
            return [_mount(source, "readonly", at=path) for path, source in sorted(shown.items())]
        mounts = [_mount(self.agent_root, "readonly")]
        inside = [
            path
            for path in self._secret()
            if path.is_relative_to(self.agent_root) and path.exists()
        ]
        for path in inside:
            if any(other in path.parents for other in inside):
                continue
            if path.is_dir():
                mounts.append(f"--mount=type=tmpfs,dst={path},tmpfs-size=4096,readonly")
            else:
                mounts.append(f"--mount=type=bind,src={os.devnull},dst={path},readonly")
        return mounts

    def _shown(self, entry: str) -> Path:
        """The file or folder an entry of `show` leads to, once links are followed."""

        def refuse(why: str) -> SetupError:
            return SetupError(f"container → show: {entry} {why}")

        if Path(entry).is_absolute() or ".." in Path(entry).parts:
            raise refuse("must be a path inside agent_root")
        path = (self.agent_root / entry).resolve()
        if not path.exists():
            raise refuse(f"does not exist in {self.agent_root}")
        for secret in map(Path.resolve, self._secret()):
            if path.is_relative_to(secret) or secret.is_relative_to(path):
                raise refuse(f"would show the agent {secret.name}, where its tests can be read")
        if not path.is_relative_to(self.agent_root):
            raise refuse("is a link that leads out of agent_root")
        return path

    def _options(self, code: list[str]) -> list[str]:
        missing = [name for name in self.settings.env if name not in os.environ]
        if missing:
            raise SetupError(f"container → env: {missing[0]} is not set on this machine")
        options = ["--detach", "--rm", "--init", f"--label={LABEL}", *LOCKED_DOWN]
        if hasattr(os, "getuid"):  # so that what the agent writes is ours to delete
            options.append(f"--user={os.getuid()}:{os.getgid()}")
        # Docker Desktop has this name already; on Linux it must be added.
        options.append(
            "--add-host=host.docker.internal:host-gateway"
            if self.settings.network
            else "--network=none"
        )
        options += [f"--env={name}" for name in self.settings.env]  # the value stays off the line
        folder = self._folder()
        options += [*code, _mount(folder), f"--workdir={folder}", "--entrypoint=sleep"]
        return [*options, self.settings.image]


def _mount(path: Path, *more: str, at: Path | None = None) -> str:
    """Show `path` in the container, where it is on this machine unless `at` says otherwise."""
    if "," in f"{path}{at}":
        raise SetupError(f"docker cannot mount {path}: its path has a comma")
    return ",".join([f"--mount=type=bind,src={path},dst={at or path}", *more])


def _docker(*args: str) -> str:
    try:
        done = subprocess.run(["docker", *args], capture_output=True, text=True, check=False)
    except OSError:
        raise SetupError(
            "a container needs Docker, and there is no `docker` command here"
        ) from None
    if done.returncode != 0:
        said = done.stderr.strip()[:QUOTED] or f"exit code {done.returncode}"
        raise SetupError(f"docker {args[0]} failed (is Docker running?): {said}")
    return done.stdout.strip()
