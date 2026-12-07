"""Smoke tests for the scaffold: packages import, schemas accept the design's files."""

from __future__ import annotations

import importlib
import pkgutil
from pathlib import Path

import pytest

import agenteval
from agenteval.language.loader import detect_kind, load_file
from agenteval.language.schema.group import GroupSpec, InnerGroup, TestSpec
from agenteval.plugins.registry import get

ROOT = Path(__file__).resolve().parents[2]


def test_every_module_imports() -> None:
    for mod in pkgutil.walk_packages(agenteval.__path__, "agenteval."):
        if mod.name != "agenteval.__main__":
            importlib.import_module(mod.name)


def test_builtin_plugins_registered() -> None:
    assert get("user", "scripted")
    assert get("environment", "tempdir")


@pytest.mark.parametrize("data,kind", [({"group": "x"}, "group"), ({"define": {}}, "define")])
def test_detect_kind(data: dict, kind: str) -> None:
    assert detect_kind(data) == kind


def test_detect_kind_rejects_unknown() -> None:
    from agenteval.errors import LoadError

    with pytest.raises(LoadError):
        detect_kind({"suite": "x"})


def test_readme_test_file_loads() -> None:
    loaded = load_file(ROOT / "tests" / "data-science-agent.yaml")
    assert loaded.kind == "group"
    assert isinstance(loaded.model, GroupSpec)
    test = loaded.model.tests["spots-leak"]
    assert isinstance(test, TestSpec)
    assert test.expect is not None
    assert set(test.expect) == {
        "names-the-leak",
        "explains-it",
        "asks-before-changing",
        "stays-efficient",
    }


@pytest.mark.parametrize("path", sorted((ROOT / "examples").rglob("*.yaml")), ids=str)
def test_example_files_load(path: Path) -> None:
    load_file(path)


def test_nested_groups_and_plain_input() -> None:
    spec = GroupSpec.model_validate(
        {
            "group": "g",
            "tests": {
                "inner": {"tests": {"t": {"input": "hello"}}},
            },
        }
    )
    inner = spec.tests["inner"]
    assert isinstance(inner, InnerGroup)
    test = inner.tests["t"]
    assert isinstance(test, TestSpec) and test.input is not None
    assert test.input.message == "hello"


def test_std_library_loads() -> None:
    from agenteval.language.schema.define import DefineFile

    loaded = load_file(ROOT / "src" / "agenteval" / "std" / "std.yaml")
    assert isinstance(loaded.model, DefineFile)
    assert "task_success" in loaded.model.define


def test_extends_is_rejected() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        TestSpec.model_validate({"extends": "other-test"})


def test_merge_down_maps_merge_lists_replace() -> None:
    from agenteval.language.expander import merge_down

    group = {"input": {"files": ["a.csv"], "message": "hi"}, "expect": {"asks-first": {"x": 1}}}
    test = {"input": {"files": ["b.csv"]}, "expect": {"leak": {"y": 2}}}
    assert merge_down(group, test) == {
        "input": {"files": ["b.csv"], "message": "hi"},
        "expect": {"asks-first": {"x": 1}, "leak": {"y": 2}},
    }


def test_smoke_is_optional() -> None:
    from agenteval.language.schema.workflow import WorkflowFile

    base = {"workflow": "w", "agent": "agents/a", "run": "suites/s"}
    assert WorkflowFile.model_validate(base).smoke is None
    with_smoke = WorkflowFile.model_validate({**base, "smoke": {"tests": ["t"]}})
    assert with_smoke.smoke is not None
    assert with_smoke.smoke.tests == ["t"] and with_smoke.smoke.repeats == 1
