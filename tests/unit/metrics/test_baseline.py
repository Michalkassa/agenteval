"""Baselines, and the `no_drop_vs` rules that compare with them (design 6.15)."""

from __future__ import annotations

from itertools import count
from pathlib import Path
from typing import Any

import pytest

from agenteval.core.types import Run, RunRecord, Score, Test
from agenteval.metrics.baseline import BaselineError, load_baseline, save_baseline
from agenteval.metrics.engine import compute
from agenteval.metrics.require import RuleResult, check_require
from agenteval.traces.store import ResultsStore

NUMBERS = count()  # every run needs its own id


def runs(passes: int, total: int, model: str | None = None, check: str = "leak") -> list[Run]:
    test = Test("t", "m", [], {}, {check: {"output": {}}})
    setting = {"model": model} if model else {}
    return [
        Run(
            f"t#{next(NUMBERS)}",
            test,
            setting,
            n,
            False,
            RunRecord(None, None, {}, None, 0, "0"),
            scores=[Score(check, n < passes, 0.0, "")],
        )
        for n in range(total)
    ]


def write_baseline(project: Path, found: list[Run], name: str = "main") -> Path:
    store = ResultsStore.create(project / "results", "quick")
    for run in found:
        store.save_run(run)
    return save_baseline(store.root, project, name)


def no_drop(check: str = "leak", statistic: str = "pass_rate", **beside: Any) -> dict[str, Any]:
    return {"metrics": {check: {statistic: {"no_drop_vs": "baseline/main", **beside}}}}


def decide(rule: dict[str, Any], found: list[Run], project: Path) -> RuleResult:
    [result] = check_require({"rule": rule}, found, project)
    return result


def test_a_baseline_holds_the_metrics_of_every_setting(tmp_path: Path) -> None:
    found = [*runs(9, 10, "q8"), *runs(1, 2, "q4")]
    path = write_baseline(tmp_path, found)
    metrics = compute(found)
    assert path == tmp_path / "baseline" / "main.json"
    assert load_baseline(tmp_path, "baseline/main") == {
        name: metrics.subject(name) for name in ("model=q8", "model=q4")
    }


def test_saving_again_replaces_only_the_baseline_of_that_name(tmp_path: Path) -> None:
    for passes, name in [(1, "main"), (2, "other"), (3, "main")]:
        write_baseline(tmp_path, runs(passes, 4), name)
    rates = [
        load_baseline(tmp_path, f"baseline/{name}")["default"]["leak"]["pass_rate"]
        for name in ("main", "other")
    ]
    assert rates == [0.75, 0.5]


@pytest.mark.parametrize("name", ["../escaped", "in/side", ".."])
def test_a_name_that_is_a_path_is_refused(tmp_path: Path, name: str) -> None:
    with pytest.raises(BaselineError):
        write_baseline(tmp_path, runs(1, 1), name)
    assert list(tmp_path.rglob("*.json")) == list(tmp_path.glob("results/*/made.json"))


def test_a_missing_baseline_says_how_to_make_it(tmp_path: Path) -> None:
    with pytest.raises(BaselineError) as raised:
        load_baseline(tmp_path, "baseline/main")
    assert "baseline/main" in str(raised.value)
    assert "agenteval baseline <results> main" in str(raised.value)


@pytest.mark.parametrize("text", ["{not json", "[]"])
def test_a_baseline_that_cannot_be_read_is_an_error(tmp_path: Path, text: str) -> None:
    write_baseline(tmp_path, runs(1, 1)).write_text(text)
    with pytest.raises(BaselineError, match="main"):
        load_baseline(tmp_path, "baseline/main")


@pytest.mark.parametrize("start", ["..", "{tmp_path}"], ids=["relative", "absolute"])
def test_a_reference_outside_the_project_is_refused(tmp_path: Path, start: str) -> None:
    write_baseline(tmp_path / "other", runs(1, 1))
    (tmp_path / "project").mkdir()
    reference = f"{start.format(tmp_path=tmp_path)}/other/baseline/main"
    with pytest.raises(BaselineError):
        load_baseline(tmp_path / "project", reference)


@pytest.mark.parametrize(
    ("before", "now", "beside", "passed"),
    [
        (8, 8, {}, True),
        (8, 9, {}, True),
        (8, 7, {}, False),
        (8, 7, {"tolerance": 0.1}, True),
        (8, 6, {"tolerance": 0.1}, False),
    ],
    ids=["same", "rise", "drop", "drop of exactly the tolerance", "drop beyond the tolerance"],
)
def test_a_metric_may_drop_by_the_tolerance(
    tmp_path: Path, before: int, now: int, beside: dict[str, Any], passed: bool
) -> None:
    write_baseline(tmp_path, runs(before, 10))
    assert decide(no_drop(**beside), runs(now, 10), tmp_path).passed is passed


@pytest.mark.parametrize(
    ("before", "now", "passed"),
    [
        ((9, 10), (8, 10), True),
        ((5, 5), (3, 5), True),
        ((40, 100), (90, 100), True),
        ((90, 100), (40, 100), False),
        ((90, 100), (78, 100), False),  # though the two intervals overlap
    ],
)
def test_a_tolerance_of_noise_allows_a_drop_that_chance_explains(
    tmp_path: Path, before: tuple[int, int], now: tuple[int, int], passed: bool
) -> None:
    write_baseline(tmp_path, runs(*before))
    assert decide(no_drop(tolerance="noise"), runs(*now), tmp_path).passed is passed


def test_settings_are_compared_by_name(tmp_path: Path) -> None:
    write_baseline(tmp_path, [*runs(10, 10, "q8"), *runs(5, 10, "q4")])
    found = [*runs(5, 10, "q4"), *runs(9, 10, "q8"), *runs(10, 10, "q5")]
    results = check_require({"rule": no_drop()}, found, tmp_path)
    assert {r.setting: r.passed for r in results} == {
        "model=q4": True,
        "model=q8": False,
        "model=q5": None,
    }
    assert "model=q5" in results[-1].explanation


@pytest.mark.parametrize(("now", "passed"), [(9, True), (8, False)])
def test_with_one_setting_on_each_side_its_name_does_not_matter(
    tmp_path: Path, now: int, passed: bool
) -> None:
    write_baseline(tmp_path, runs(9, 10, "q8"))
    assert decide(no_drop(), runs(now, 10, "q4"), tmp_path).passed is passed


@pytest.mark.parametrize("negated", [False, True], ids=["plain", "under not"])
@pytest.mark.parametrize(
    ("rule", "named"),
    [
        (no_drop(no_drop_vs="baseline/gone"), "agenteval baseline <results> gone"),
        (no_drop("new-check"), "baseline/main"),
        (no_drop(statistic="human_agreement"), "number"),
        (no_drop(tolerance=-0.1), "tolerance"),
        (no_drop(tolerance="some"), "tolerance"),
        (no_drop(statistic="pass_at_1", tolerance="noise"), "noise"),
    ],
    ids=["no file", "not in it", "no number", "negative", "a word", "noise on another statistic"],
)
def test_a_comparison_that_cannot_be_made_is_an_error(
    tmp_path: Path, rule: dict[str, Any], named: str, negated: bool
) -> None:
    write_baseline(tmp_path, runs(1, 1))
    found = [*runs(1, 1), *runs(1, 1, check="new-check")]
    result = decide({"not": rule} if negated else rule, found, tmp_path)
    assert result.passed is None
    assert named in result.explanation


def test_the_explanation_shows_the_baseline_read_from_the_current_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_baseline(tmp_path, runs(9, 10))
    monkeypatch.chdir(tmp_path)
    [result] = check_require({"rule": no_drop()}, runs(5, 10))
    assert result.passed is False
    assert "baseline/main" in result.explanation and "0.9" in result.explanation


def test_it_works_beside_other_matchers_and_in_combinators(tmp_path: Path) -> None:
    write_baseline(tmp_path, runs(9, 10))
    dropped, kept = no_drop(), no_drop(tolerance=0.5)
    require = {
        "beside": no_drop(tolerance=0.5, at_least=0.9),
        "all": {"all": {"a": kept, "b": dropped}},
        "any": {"any": {"a": kept, "b": dropped}},
        "not": {"not": dropped},
    }
    results = check_require(require, runs(8, 10), tmp_path)
    assert {r.rule: r.passed for r in results} == {
        "beside": False,
        "all": False,
        "any": True,
        "not": True,
    }
