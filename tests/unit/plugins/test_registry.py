"""Plug-ins by name and by `entry:` (design 5)."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from agenteval.language.loader import load_file
from agenteval.language.schema.agent import AgentFile
from agenteval.plugins.registry import (
    PluginError,
    get,
    load_entry,
    register,
    registered,
    required_methods,
    resolve,
)

ADAPTER = """\
from agenteval.core.types import Step


class EchoAdapter:
    def start(self, env, config):
        self.config = config

    def send(self, message):
        return [Step(type="message", actor="agent", text=message)]

    def stop(self):
        pass


class HalfAdapter:
    def start(self, env, config):
        pass


def not_a_class():
    pass
"""


@pytest.fixture
def package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A third-party package, `acme_agent`, outside agenteval and on the path."""
    root = tmp_path / "site"
    (root / "acme_agent").mkdir(parents=True)
    (root / "acme_agent" / "__init__.py").write_text("")
    (root / "acme_agent" / "adapter.py").write_text(ADAPTER)
    (root / "acme_agent" / "broken.py").write_text("1 / 0\n")
    (root / "acme_agent" / "needs_missing.py").write_text("import not_installed_anywhere\n")
    monkeypatch.syspath_prepend(str(root))
    yield root
    for name in [m for m in sys.modules if m.startswith("acme_agent")]:
        del sys.modules[name]


def test_an_agent_file_can_name_an_adapter_in_another_package(
    package: Path, tmp_path: Path
) -> None:
    agent_path = tmp_path / "agents" / "acme.yaml"
    agent_path.parent.mkdir()
    agent_path.write_text("agent: acme\nentry: python:acme_agent.adapter:EchoAdapter\n")
    agent = load_file(agent_path).model
    assert isinstance(agent, AgentFile)

    adapter_class = load_entry(agent.entry, "adapter")

    adapter = adapter_class()  # type: ignore[operator]
    adapter.start(None, {"model": "q8"})
    [step] = adapter.send("hello")
    assert (step.type, step.actor, step.text) == ("message", "agent", "hello")


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        (
            "acme_agent.adapter.EchoAdapter",
            (
                "entry 'acme_agent.adapter.EchoAdapter' is not of the form python:module:Class, "
                "for example python:my_agent.adapter:Adapter."
            ),
        ),
        (
            "python:acme_agent.adaptor:EchoAdapter",
            (
                "entry 'python:acme_agent.adaptor:EchoAdapter': there is no module "
                "'acme_agent.adaptor'. Install the package that has it, or run from the folder "
                "that holds it."
            ),
        ),
        (
            "python:nobody_has_this:Adapter",
            "entry 'python:nobody_has_this:Adapter': there is no module 'nobody_has_this'.",
        ),
        (
            "python:acme_agent.adapter:EchoAdaptr",
            (
                "entry 'python:acme_agent.adapter:EchoAdaptr': module 'acme_agent.adapter' has no "
                "'EchoAdaptr'. Did you mean 'EchoAdapter'?"
            ),
        ),
        (
            "python:acme_agent.broken:Adapter",
            (
                "entry 'python:acme_agent.broken:Adapter': importing 'acme_agent.broken' failed: "
                "ZeroDivisionError: division by zero"
            ),
        ),
        (
            "python:acme_agent.needs_missing:Adapter",
            (
                "entry 'python:acme_agent.needs_missing:Adapter': importing "
                "'acme_agent.needs_missing' failed: No module named 'not_installed_anywhere'"
            ),
        ),
        (
            "python:acme_agent.adapter:HalfAdapter",
            (
                "entry 'python:acme_agent.adapter:HalfAdapter' is not an adapter: it has no 'send' "
                "and 'stop' methods. An adapter needs 'start', 'send' and 'stop' (design 5)."
            ),
        ),
        (
            "python:acme_agent.adapter:not_a_class",
            (
                "entry 'python:acme_agent.adapter:not_a_class' is not a class; an adapter is a "
                "class (design 5)."
            ),
        ),
    ],
)
def test_bad_entries_give_a_clear_error(package: Path, entry: str, message: str) -> None:
    with pytest.raises(PluginError) as raised:
        load_entry(entry, "adapter")
    assert str(raised.value).startswith(message)


def test_without_a_kind_any_object_loads(package: Path) -> None:
    assert callable(load_entry("python:acme_agent.adapter:not_a_class"))


def test_built_in_plugins_are_there_without_importing_them_first() -> None:
    assert {"tempdir", "docker"} <= set(registered("environment"))
    assert {"scripted", "llm"} <= set(registered("user"))
    assert "numbers_traceable" not in registered("judge")  # an example a team writes, not std


def test_resolve_takes_a_name_or_an_entry(package: Path) -> None:
    assert resolve("user", "scripted") is get("user", "scripted")
    assert resolve("adapter", "python:acme_agent.adapter:EchoAdapter").__name__ == "EchoAdapter"  # type: ignore[attr-defined]


def test_an_unknown_name_suggests_the_closest() -> None:
    with pytest.raises(
        PluginError, match=r"no user is registered as 'scriptd'\. Did you mean 'scripted'\?"
    ):
        get("user", "scriptd")


def test_an_unknown_kind_is_an_error() -> None:
    with pytest.raises(
        PluginError, match=r"'judges' is not a kind of plug-in.*Did you mean 'judge'\?"
    ):
        register("judges", "x")


def test_a_name_is_registered_once() -> None:
    register("tool", "test-registry-once")(print)
    with pytest.raises(PluginError, match="tool 'test-registry-once' is already registered"):
        register("tool", "test-registry-once")(print)


def test_required_methods_come_from_the_protocols() -> None:
    assert required_methods("adapter") == ("start", "send", "stop")
    assert required_methods("environment") == ("reset", "snapshot")
    assert required_methods("user") == ("next_message",)
    assert required_methods("judge") == ("judge",)
    assert required_methods("tool") == ()
