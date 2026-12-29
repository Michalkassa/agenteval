"""End-to-end pipeline behind `agenteval run` (design 4.2).

load and validate → expand → plan → for each run: set up, run, evaluate, save.
Smoke runs go first; if any of them does not pass, nothing else runs. The workflow's
`require` rules decide the exit code (design 6.15). Without any it is 0 when every run
of the real agent passed and every control agent was caught (design 9.2), else 1.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agenteval.core.types import Test
from agenteval.environments.container import ContainerEnvironment
from agenteval.errors import Problem, format_problems
from agenteval.evaluation.evaluator import Evaluator
from agenteval.judges.cache import CACHE_FILE
from agenteval.judges.service import JudgeService
from agenteval.language.loader import LoadedFile, Reference, load_file, load_reachable, resolve
from agenteval.language.project import project_file
from agenteval.language.schema import WorkflowFile
from agenteval.language.schema.agent import AgentFile
from agenteval.language.schema.project import PROJECT_FILE, JudgeSettings
from agenteval.language.schema.user import UserFile
from agenteval.metrics.coverage import controls
from agenteval.metrics.require import check_require, names_metric
from agenteval.planning.planner import Plan, PlanError, PlannedRun, build_plan
from agenteval.plugins.registry import PluginError
from agenteval.reporting.html import build as build_html
from agenteval.reporting.markdown import build as build_report
from agenteval.running.canary import contaminate, find_canary, void_scores
from agenteval.running.fingerprint import changed, fingerprint
from agenteval.running.runner import run_id, run_one
from agenteval.running.setup import RunSetupError, agent_for, build_parts, user_for
from agenteval.traces.store import ResultsStore

Echo = Callable[[str], None]
SHOWN = {True: "pass ", False: "fail ", None: "error"}
NOT_ISOLATED = f"not isolated: the adapter never used the container that {PROJECT_FILE} requires"


@dataclass
class RunOptions:
    held_out: bool = False
    tests: list[str] | None = None
    tags: list[str] | None = None
    vary: dict[str, Any] | None = None
    repeats: int | None = None
    results_dir: Path | None = None  # default: the project's results folder
    concurrency: int = 1  # runs at the same time; each still has its own folder and adapter


class PipelineError(Exception):
    """The workflow cannot be planned; the message says why. `err`: print to stderr."""

    def __init__(self, message: str, err: bool = False):
        super().__init__(message)
        self.err = err


@dataclass
class Loaded:
    root: LoadedFile
    workflow: WorkflowFile
    files: dict[Path, LoadedFile]
    plan: Plan


def load_plan(path: Path, project: Path, options: RunOptions, command: str = "run") -> Loaded:
    """Every file the workflow reaches, checked, and its plan."""
    from agenteval.language.expander import flatten_group

    files, problems = load_reachable(path, project)
    root = files.get(path.resolve())
    if root is not None and not isinstance(root.model, WorkflowFile):
        raise PipelineError(
            f"{path} is a {root.kind} file; {command} needs a workflow file.", err=True
        )
    found: list[Problem] = []
    tests: list[Test] = []
    if root is not None and isinstance(root.model, WorkflowFile):
        reference = Reference(root.locate(("run",)), "run", root.model.run, "group")
        suite_path, _ = resolve(reference, project)
        suite = files.get(suite_path.resolve()) if suite_path else None
        if suite is not None and suite.kind == "group":
            tests, found = flatten_group(suite, project, files)
    problems = list(dict.fromkeys([*problems, *found]))
    if problems or root is None or not isinstance(root.model, WorkflowFile):
        raise PipelineError(format_problems(problems))
    workflow = root.model
    if options.repeats is not None:
        workflow = workflow.model_copy(update={"repeats": options.repeats})
    try:
        plan = build_plan(
            workflow,
            tests,
            held_out=options.held_out,
            only_tests=options.tests,
            tags=options.tags,
            vary_overrides=options.vary or {},
        )
    except PlanError as e:
        raise PipelineError(str(e), err=True) from None
    return Loaded(root, workflow, files, plan)


def run_workflow(path: Path, options: RunOptions, echo: Echo = print) -> int:
    project = Path.cwd().resolve()
    try:
        loaded = load_plan(path, project, options)
    except PipelineError as e:
        echo(str(e))
        return 1
    settings = project_file(project)
    store = ResultsStore.create(
        options.results_dir, loaded.workflow.workflow, canary=settings.canary
    )
    agent_root = (project / settings.agent_root).resolve()
    judges = JudgeService(settings.judge, project=project, cache=store.root.parent / CACHE_FILE)
    evaluator = Evaluator(judges=judges)  # for every run
    lock = threading.RLock()  # one line, one saved run at a time

    def say(text: str) -> None:
        with lock:
            echo(text)

    held_out = [test.id for test in loaded.plan.tests if test.held_out]
    outcomes: list[bool | None] = []
    for prefix, runs in (("smoke/", loaded.plan.smoke), ("", loaded.plan.runs)):
        if held_out and not prefix:  # before they start, so a run cut short is logged too
            store.log_held_out_run(held_out)

        def one(planned: PlannedRun, prefix: str = prefix) -> bool | None:
            return _one(
                planned,
                prefix,
                loaded,
                project,
                agent_root,
                store,
                evaluator,
                say,
                lock,
                options.concurrency > 1,
                settings.judge,
                settings.require_container,
            )

        if options.concurrency > 1 and len(runs) > 1:
            with ThreadPoolExecutor(max_workers=options.concurrency) as pool:
                done = list(pool.map(one, runs))
        else:
            done = [one(planned) for planned in runs]
        outcomes += [o for planned, o in zip(runs, done, strict=True) if planned.control is None]
        if prefix and not all(o is True for o in outcomes):
            echo("A smoke run did not pass, so the other runs were not started.")
            return 1
        if prefix:
            outcomes = []  # the totals are of the full run
    _say_isolation(store, echo)
    counts = [outcomes.count(o) for o in (True, False, None)]
    echo(
        f"{len(outcomes)} run{'' if len(outcomes) == 1 else 's'}: {counts[0]} passed, {counts[1]} failed, {counts[2]} errors."
    )
    passed = _say_controls(loaded.plan, store, echo) and counts[0] == len(outcomes)
    if loaded.workflow.require:
        decided = _say_require(loaded.workflow.require, options.held_out, store, echo)
        if decided is not None:
            passed = decided and _all_saved(loaded.plan, store)
    echo(f"Results in {store.root}")
    report = build_report(store.root)
    echo(f"Report: {report}")
    echo(f"HTML: {build_html(store.root, report)}")
    return 0 if passed else 1


def _say_isolation(store: ResultsStore, echo: Echo) -> None:
    """One line when any agent could have read its tests, so that no score hides it."""
    runs = store.load_runs()
    exposed = sum(run.record.isolated is False for run in runs)
    if exposed:
        echo(
            f"note  {exposed} of {len(runs)} run{'' if len(runs) == 1 else 's'} "
            f"{'was' if exposed == 1 else 'were'} not isolated: "
            "without a container, the agent could have read its tests"
        )


def _say_require(
    require: dict[str, Any], held_out: bool, store: ResultsStore, echo: Echo
) -> bool | None:
    """One line per rule and setting; whether all passed, or None if every rule was skipped."""
    skipped = {} if held_out else {n: r for n, r in require.items() if names_metric(r, "held_out")}
    results = check_require(
        {name: rule for name, rule in require.items() if name not in skipped}, store.load_runs()
    )
    several = len({result.setting for result in results}) > 1
    for name in require:
        if name in skipped:
            echo(f"skip   require {name}  needs held-out tests: add --held-out")
        for result in results:
            if result.rule == name:
                setting = f" ({result.setting})" if several else ""
                echo(f"{SHOWN[result.passed]}  require {name}{setting}  {result.explanation}")
    if len(skipped) == len(require):
        return None
    return bool(results) and all(result.passed is True for result in results)


def _all_saved(plan: Plan, store: ResultsStore) -> bool:
    """Whether every real run, and some run of each control, was saved. One that could not
    be set up is in no metric, so no rule would notice it."""
    runs = store.load_runs()
    saved = {run.id for run in runs}
    controls_run = {run.control for run in runs if run.is_control}
    return all(run_id(planned) in saved for planned in plan.main) and all(
        planned.control in controls_run for planned in plan.controls
    )


def _say_controls(plan: Plan, store: ResultsStore, echo: Echo) -> bool:
    """One line per control agent, in the workflow's order; whether all were caught."""
    planned = list(dict.fromkeys(run.control for run in plan.controls))
    if not planned:
        return True
    results = {result.control: result for result in controls(store.load_runs())}
    for control in planned:
        result = results.get(str(control))
        if result is None:
            echo(f"missed  {control}  no run finished")
            continue
        parts = (("failed", result.failed), ("did not fail", result.not_failed))
        detail = "; ".join(f"{label}: {', '.join(names)}" for label, names in parts if names)
        echo(f"{'caught' if result.caught else 'missed'}  {control}  {detail}")
    return all(name in results and results[name].caught for name in map(str, planned))


def _one(
    planned: PlannedRun,
    prefix: str,
    loaded: Loaded,
    project: Path,
    agent_root: Path,
    store: ResultsStore,
    evaluator: Evaluator,
    echo: Echo,
    lock: threading.RLock,
    overlapping: bool = False,
    judge: JudgeSettings | None = None,
    require_container: bool = False,
) -> bool | None:
    name = prefix + run_id(planned)
    try:
        agent = _file(loaded, "agent", agent_for(planned, loaded.workflow), project, AgentFile)
        if require_container and agent.container is None:
            raise RunSetupError(
                f"agent {agent.agent} has no container, "
                f"and {PROJECT_FILE} has require_container: true"
            )
        user_ref = user_for(planned, loaded.workflow)
        user = _file(loaded, "user", user_ref, project, UserFile) if user_ref else None
        parts = build_parts(planned, agent, user, project, judge, agent_root, store.root.parent)
    except (RunSetupError, PluginError) as e:
        echo(f"error  {name}  {e}")
        return None
    before = fingerprint(agent_root, leave_out=project)
    run = run_one(planned, parts.env, parts.adapter, parts.user, parts.config, agent_root)
    run.id = name
    run.record.changed_outside = changed(before, fingerprint(agent_root, leave_out=project))
    if run.record.changed_outside:
        shown = ", ".join(run.record.changed_outside[:5])
        more = len(run.record.changed_outside) - 5
        echo(
            f"warning  {name}  the run changed files outside its folder: {shown}"
            + (f" and {more} more" if more > 0 else "")
            + (
                " (other runs were going at the same time, so it may not be this one)"
                if overlapping
                else ""
            )
        )
    run.record.isolated = isinstance(parts.env, ContainerEnvironment) and not parts.env.bypassed
    if isinstance(parts.env, ContainerEnvironment) and parts.env.bypassed:
        echo(
            f"warning  {name}  the agent ran outside its container: "
            "its adapter never used env.command"
        )
    run.scores = evaluator.evaluate_run(run)
    where = find_canary(run, store.canary) if store.canary else None
    if where is not None:
        reason = contaminate(run, where)
        with lock:
            store.save_run(run)
        echo(f"{SHOWN[None]}  {name}  {reason}")
        return None
    if require_container and not run.record.isolated:
        void_scores(run, NOT_ISOLATED)
    with lock:
        store.save_run(run)
    passed = evaluator.run_passed(run.scores, run.test.checks)
    good = sum(1 for s in run.scores if s.passed)
    not_passed = [s.check for s in run.scores if s.passed is not True]
    detail = f"{good}/{len(run.scores)} checks" + (
        f": {', '.join(not_passed)}" if not_passed else ""
    )
    echo(f"{SHOWN[passed]}  {name}  {detail}")
    return passed


def _file(loaded: Loaded, keyword: str, target: str, project: Path, kind: type) -> Any:
    reference = Reference(loaded.root.locate((keyword,)), keyword, target, keyword)
    path, problem = resolve(reference, project)
    if path is None:
        raise RunSetupError(
            problem.message if problem else f"cannot find the {keyword} file {target!r}"
        )
    found = loaded.files.get(path.resolve()) or load_file(path)
    if not isinstance(found.model, kind):
        raise RunSetupError(f"{target} is not {keyword} file")
    return found.model
