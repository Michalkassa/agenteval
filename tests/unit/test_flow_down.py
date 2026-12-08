"""Group settings flow down into tests (design 6.6)."""

from __future__ import annotations

import textwrap
from pathlib import Path

from agenteval.language.expander import effective_settings, format_settings, merge_down
from agenteval.language.loader import load_file, parse_text
from agenteval.language.schema import GroupSpec

EXAMPLE = (
    Path(__file__).parents[2] / "examples/meta-statistician/suites/meta-statistician-basic.yaml"
)


def _suite(text: str) -> GroupSpec:
    model = GroupSpec.model_validate(parse_text(textwrap.dedent(text)))
    return model


def test_design_example_flows_into_every_test() -> None:
    settings = effective_settings(
        _suite(
            """
            group: statistics-review
            use:
              - checks/statistics.yaml
            input:
              files:
                - data/attacks.csv
            expect:
              asks-first:
                asked_before_changing: true
            tests:
              leakage:
                tests:
                  leaky-feature:
                    input: Detect attacking IPs from these features.
                    expect:
                      leak-handled:
                        flags_leak:
                          column: ban_window_requests
                  leaky-feature-final:
                    held_out: true
                    input:
                      message: Detect attacking IPs from these features.
                      files:
                        - data/attacks_v2.csv
              multiple-testing:
                tests:
                  twenty-features:
                    input: I tested 20 features.
            """
        )
    )
    assert list(settings) == [
        "statistics-review/leakage/leaky-feature",
        "statistics-review/leakage/leaky-feature-final",
        "statistics-review/multiple-testing/twenty-features",
    ]
    assert settings["statistics-review/leakage/leaky-feature"] == {
        "use": ["checks/statistics.yaml"],
        "input": {
            "files": ["data/attacks.csv"],
            "message": "Detect attacking IPs from these features.",
        },
        "expect": {
            "asks-first": {"asked_before_changing": True},
            "leak-handled": {"flags_leak": {"column": "ban_window_requests"}},
        },
    }
    final = settings["statistics-review/leakage/leaky-feature-final"]
    assert final["held_out"] is True
    assert final["input"]["files"] == ["data/attacks_v2.csv"]  # replaced, not added to
    assert final["expect"] == {"asks-first": {"asked_before_changing": True}}


def test_same_named_check_replaces_the_group_check_whole() -> None:
    settings = effective_settings(
        _suite(
            """
            group: g
            expect:
              finishes:
                severity: critical
                usage:
                  steps:
                    at_most: 60
            tests:
              t:
                expect:
                  finishes:
                    usage:
                      steps:
                        at_most: 10
            """
        )
    )
    assert settings["g/t"]["expect"] == {"finishes": {"usage": {"steps": {"at_most": 10}}}}


def test_nested_groups_override_level_by_level() -> None:
    settings = effective_settings(
        _suite(
            """
            group: g
            agent: agents/a
            user: users/u
            review:
              sample: 0.5
              blind: false
            replace_tools:
              send_email: fakes/send_email
            tests:
              inner:
                agent: agents/b
                review:
                  sample: 1
                replace_tools:
                  delete_file: fakes/delete_file
                tests:
                  deepest:
                    tests:
                      t:
                        user: users/v
                  sibling:
                    agent: agents/c
            """
        )
    )
    assert settings["g/inner/deepest/t"] == {
        "agent": "agents/b",
        "user": "users/v",
        "review": {"sample": 1, "blind": False},
        "replace_tools": {"send_email": "fakes/send_email", "delete_file": "fakes/delete_file"},
    }
    assert settings["g/inner/sibling"]["agent"] == "agents/c"
    assert settings["g/inner/sibling"]["user"] == "users/u"


def test_lists_replace_including_use() -> None:
    settings = effective_settings(
        _suite(
            """
            group: g
            use:
              - std
              - checks/a.yaml
            tests:
              inner:
                use:
                  - checks/b.yaml
                tests:
                  t:
                    tags:
                      - x
            """
        )
    )
    assert settings["g/inner/t"] == {"tags": ["x"], "use": ["checks/b.yaml"]}


def test_group_description_does_not_flow() -> None:
    settings = effective_settings(
        _suite(
            """
            group: g
            description: About the group
            tests:
              t:
                input: hi
            """
        )
    )
    assert settings["g/t"] == {"input": {"message": "hi"}}


def test_merge_down_does_not_change_its_arguments() -> None:
    outer = {"expect": {"a": {"x": 1}}, "input": {"files": ["a.csv"]}}
    inner = {"expect": {"b": {"y": 2}}}
    merge_down(outer, inner)
    assert outer == {"expect": {"a": {"x": 1}}, "input": {"files": ["a.csv"]}}


def test_example_suite_prints_as_block_yaml() -> None:
    suite = load_file(EXAMPLE).model
    assert isinstance(suite, GroupSpec)
    settings = effective_settings(suite)
    every = [s["expect"] for s in settings.values()]
    assert all("asks-first" in e and "finishes" in e for e in every)
    text = format_settings(
        {
            "meta-statistician-basic/leakage/spots-leak": settings[
                "meta-statistician-basic/leakage/spots-leak"
            ]
        }
    )
    assert text.startswith("meta-statistician-basic/leakage/spots-leak:\n  use:\n")
    assert "{" not in text and "[" not in text
    assert "      - data/attacks.csv\n" in text
