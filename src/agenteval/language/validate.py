"""`agenteval validate` (design 4.2 step 1, 13).

Checks every file, every tool name used in tests against the agent's `tools`,
and runs each check word's `examples` as self-tests (a `fail` example that
passes means the check may be too loose).
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agenteval.core.types import Test
from agenteval.errors import LoadError, Location, Problem, did_you_mean, format_problems, suggest
from agenteval.judges import client
from agenteval.judges.cache import CACHE_FILE
from agenteval.judges.service import Ask, JudgeService
from agenteval.judges.spec import judge_files, judges_in, model_for, read_judge
from agenteval.language.examples import closest_file, run_examples
from agenteval.language.expander import definition_problems, flatten_group
from agenteval.language.grammar import CODE_JUDGE, FILE_KINDS
from agenteval.language.libraries import Vocabulary, Word, resolve_use
from agenteval.language.loader import (
    STD_PATH,
    LoadedFile,
    Reference,
    _shown,
    load_reachable,
    parse_text,
    resolve,
)
from agenteval.language.project import add_to_python_path, project_file
from agenteval.language.schema import DefineFile, GroupSpec, ProjectFile, WorkflowFile
from agenteval.language.schema.project import PROJECT_FILE, JudgeSettings
from agenteval.language.schema.user import UserFile
from agenteval.plugins import registry

__all__ = [
    "check_tool_names",
    "discover",
    "format_problems",
    "project_words",
    "validate",
    "validate_project",
]

_EXTENSIONS = (".yaml", ".yml")
# Folders never searched for files: tools' own folders, not the project's.
_SKIPPED = frozenset({"node_modules", "venv", "env", "__pycache__", "site-packages"})


@dataclass(frozen=True)
class Validation:
    """What `agenteval validate` found."""

    problems: list[Problem]  # each once
    files: int  # how many files were checked
    skipped: list[Problem]  # examples not run, such as a judge's with no judge model


def validate(paths: Iterable[Path] = (), project: Path | None = None) -> tuple[list[Problem], int]:
    """The problems in every file named, found in the folders named, or reached from
    them, and the number of files checked (see `validate_project`)."""
    result = validate_project(paths, project)
    return result.problems, result.files


def validate_project(
    paths: Iterable[Path] = (), project: Path | None = None, ask: Ask = client.ask
) -> Validation:
    """Check every file named, found in the folders named, or reached from them.

    With no paths, the whole project folder (default: the working folder) is
    searched. Each word's examples are run; a judge in one asks the judge model
    through `ask`, and its replies are kept in the results folder's judge cache.
    """
    project = (project or Path.cwd()).resolve()
    skipped: list[Problem] = []
    problems: list[Problem] = []
    try:
        add_to_python_path(project)  # code judges import from it, as in `agenteval run`
    except LoadError:
        pass  # a broken agenteval.yaml is reported below, as any other file
    roots: list[Path] = []
    for path in list(paths) or [project]:
        if not path.exists():
            location = Location(file=path, line=1, column=1, field="")
            problems.append(Problem(location=location, message=f"{path} does not exist."))
        elif path.is_dir():
            roots += discover(path)
        else:
            roots.append(path)

    loaded, found = load_reachable(roots, project)
    problems += found
    settings = _project_settings(loaded, project)
    judges = JudgeService(
        settings.judge if settings else None,
        ask=ask,
        project=project,
        cache=(project / settings.results / CACHE_FILE) if settings else None,
    )

    for file in loaded.values():
        if isinstance(file.model, DefineFile):
            for name, definition in file.model.define.items():
                word = Word(name, definition, file.path, file.locate(("define", name)))
                problems += definition_problems(word)
            if file.path.resolve() == STD_PATH.resolve():
                continue  # its runs test std itself, not this project
            examples = run_examples(file, project, judges, loaded)
            problems += examples.problems
            skipped += examples.skipped

    agents = _agents_by_suite(loaded, project)
    varied = _varied_models(loaded, project)
    for file in loaded.values():
        if not isinstance(file.model, GroupSpec):
            continue
        tests, found = flatten_group(file, project, loaded)
        problems += found
        for test in tests:
            runs_with = _agents_for(test, file, agents, loaded, project)
            for agent in runs_with:
                problems += check_tool_names(test, agent, project)
            own = _agent_models(runs_with, project) + varied.get(file.path.resolve(), [])
            problems += check_judge_models(test, own, judges.settings)
            problems += check_judge_files(test, project)
            problems += check_code_judges(test)

    problems += check_user_models(loaded, project, judges.settings)
    return Validation(list(dict.fromkeys(problems)), len(loaded), skipped)


def discover(folder: Path) -> list[Path]:
    """Every agenteval file in a folder and the folders below it, in path order.

    Hidden folders and tools' folders (`node_modules`, virtual environments) are
    skipped. A YAML file whose first key is not a kind of file, nor close to one
    (`grup:` is close to `group:`), belongs to another tool and is left out.
    """
    return sorted(p for p in _yaml_files(folder) if _ours(p))


def _yaml_files(folder: Path) -> Iterator[Path]:
    for path in folder.iterdir():
        if path.name.startswith("."):
            continue
        if path.is_dir():
            if path.name not in _SKIPPED and not _tools_folder(path):
                yield from _yaml_files(path)
        elif path.suffix in _EXTENSIONS:
            yield path


def _tools_folder(folder: Path) -> bool:
    """A virtual environment, or a copy of agenteval itself (`eval/agenteval`, design 4.3)."""
    return (folder / "pyvenv.cfg").exists() or (folder / "src" / "agenteval").is_dir()


def _ours(path: Path) -> bool:
    try:
        raw = parse_text(path.read_text(encoding="utf-8"), path)
    except (LoadError, OSError, UnicodeDecodeError):
        return True  # broken: report it rather than guess
    if not isinstance(raw, dict) or not raw:
        return True
    first = str(next(iter(raw)))
    return first in FILE_KINDS or suggest(first, FILE_KINDS) is not None


def check_tool_names(test: Test, agent: LoadedFile, project: Path) -> list[Problem]:
    """A problem for every tool a test's checks name that the agent file does not map.

    Tools are named by `tool:` in event patterns (as plain text, or under `equals`,
    `one_of` or `in`) and by `name:` under `tools` → `where`. Each problem points at
    the named check that uses the tool.
    """
    known = agent.model.tools if hasattr(agent.model, "tools") else {}
    problems: list[Problem] = []
    for check_name, check in test.checks.items():
        location = test.sources.get(check_name)
        if location is None:
            continue
        for tool in dict.fromkeys(_tool_names(check)):
            if tool in known:
                continue
            problems.append(
                Problem(
                    location=location,
                    message=f"tool {tool!r} is not in {_shown(agent.path, project)} tools. "
                    "A missing tool would make this check an error.",
                    hint=did_you_mean(tool, known),
                )
            )
    return problems


def check_code_judges(test: Test) -> list[Problem]:
    """A problem for every `code_judge` that cannot be loaded, at the check naming it, so
    a misspelt or wrong judge is found before any run (design 5)."""
    problems: list[Problem] = []
    for check_name, check in test.checks.items():
        location = test.sources.get(check_name)
        if location is None:
            continue
        for ref in dict.fromkeys(r for r in judges_in(check, CODE_JUDGE) if isinstance(r, str)):
            try:
                registry.resolve("judge", ref)
            except registry.PluginError as failed:
                problems.append(Problem(location=location, message=str(failed)))
    return problems


def check_judge_models(
    test: Test, agent_models: list[tuple[str, str]], settings: JudgeSettings | None
) -> list[Problem]:
    """A problem for every judge check whose model is one the agent runs with (design 7).

    `agent_models` pairs each model the agent may run with and where it comes from, such
    as `agents/a.yaml config → model`. Each problem points at the named check.
    """
    own = dict(reversed(agent_models))  # the first place a model comes from names it
    problems: list[Problem] = []
    for check_name, check in test.checks.items():
        location = test.sources.get(check_name)
        if location is None:
            continue
        models = (model_for(read_judge(value)[0], settings) for value in judges_in(check))
        for model in dict.fromkeys(m for m in models if m in own):
            problems.append(
                Problem(
                    location=location,
                    message=f"the judge model {model!r} is the agent's own ({own[model]}), "
                    "so the agent would mark its own work.",
                    hint="Use a different model under judge → model in agenteval.yaml, "
                    "or on the check.",
                )
            )
    return problems


def check_user_models(
    loaded: dict[Path, LoadedFile], project: Path, settings: JudgeSettings | None
) -> list[Problem]:
    """A problem for every workflow whose llm user is played by the agent's own model: it
    would be talking to itself (design 6.14)."""
    problems: list[Problem] = []
    for file in loaded.values():
        model = file.model
        if not isinstance(model, WorkflowFile):
            continue
        agent, user = (
            loaded.get(path) if path is not None else None
            for path in (
                _target(model.agent, "agent", file, project),
                _target(model.user, "user", file, project),
            )
        )
        if agent is None or user is None or not isinstance(user.model, UserFile):
            continue
        if user.model.type != "llm":
            continue
        plays = user.model.model or (settings.model if settings else None)
        varied = _varied_models({file.path: file}, project).values()
        runs_with = [pair for pairs in varied for pair in pairs] or _agent_models([agent], project)
        own = dict(reversed(runs_with))
        if plays in own:
            problems.append(
                Problem(
                    location=file.locate(("user",)),
                    message=f"the user model {plays!r} is the agent's own ({own[plays]}), "
                    "so the agent would be talking to itself.",
                    hint="Set a different `model` in the user file.",
                )
            )
    return problems


def check_judge_files(test: Test, project: Path) -> list[Problem]:
    """A problem for every judge's `file:` answer that is missing or outside the project."""
    problems: list[Problem] = []
    for check_name, check in test.checks.items():
        location = test.sources.get(check_name)
        if location is None:
            continue
        for kind, path in judge_files(check):
            target = (project / path).resolve()
            if not target.is_relative_to(project):
                message = (
                    f"the {kind} file {path!r} is outside the project; "
                    "a judge reads only files in the project folder."
                )
                problems.append(Problem(location=location, message=message))
            elif not target.is_file():
                message = f"the {kind} file {path!r} does not exist."
                hint = closest_file(path, project)
                problems.append(Problem(location=location, message=message, hint=hint))
    return problems


def _agent_models(agents: list[LoadedFile], project: Path) -> list[tuple[str, str]]:
    """The model in each agent file's `config`, with where it is written."""
    found = []
    for agent in agents:
        model = getattr(agent.model, "config", {}).get("model")
        if model is not None:
            found.append((str(model), f"{_shown(agent.path, project)} config → model"))
    return found


def _varied_models(
    loaded: dict[Path, LoadedFile], project: Path
) -> dict[Path, list[tuple[str, str]]]:
    """For each suite a workflow runs, the models its `vary` gives the agent."""
    found: dict[Path, list[tuple[str, str]]] = {}
    for file in loaded.values():
        model = file.model
        if not isinstance(model, WorkflowFile) or not model.vary:
            continue
        suite = _target(model.run, "group", file, project)
        values = model.vary.get("agent", {}).get("config", {}).get("model", [])
        if suite is None or not isinstance(values, list):
            continue
        where = f"{_shown(file.path, project)} vary → agent → config → model"
        found.setdefault(suite, []).extend((str(value), where) for value in values)
    return found


def _project_settings(loaded: dict[Path, LoadedFile], project: Path) -> ProjectFile | None:
    """The project's settings, from `agenteval.yaml` if it can be read."""
    file = loaded.get((project / PROJECT_FILE).resolve())
    if file is not None:
        return file.model if isinstance(file.model, ProjectFile) else None
    try:
        return project_file(project)
    except LoadError:  # reported when that file is validated
        return None


def _tool_names(node: Any, under_tools: bool = False) -> Iterator[str]:
    if isinstance(node, list):
        for item in node:
            yield from _tool_names(item, under_tools)
        return
    if not isinstance(node, dict):
        return
    for key, value in node.items():
        if key == "tool" or (under_tools and key == "name"):
            yield from _named(value)
        elif key == "tools":
            yield from _tool_names(value, True)
        else:
            yield from _tool_names(value, under_tools and key == "where")


def _named(value: Any) -> Iterator[str]:
    """Tool names in a field's value: plain text, or under equals, one_of or in."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key in ("equals", "one_of", "in"):
            inner = value.get(key)
            if isinstance(inner, str):
                yield inner
            elif isinstance(inner, list):
                yield from (item for item in inner if isinstance(item, str))


def _agents_by_suite(loaded: dict[Path, LoadedFile], project: Path) -> dict[Path, list[Path]]:
    """For each suite a workflow runs, the agent and control agent files it runs with."""
    found: dict[Path, list[Path]] = {}
    for file in loaded.values():
        model = file.model
        if not isinstance(model, WorkflowFile):
            continue
        suite = _target(model.run, "group", file, project)
        if suite is None:
            continue
        for name in (model.agent, *model.controls):
            agent = _target(name, "agent", file, project)
            if agent is not None and agent not in found.setdefault(suite, []):
                found[suite].append(agent)
    return found


def _agents_for(
    test: Test,
    suite: LoadedFile,
    agents: dict[Path, list[Path]],
    loaded: dict[Path, LoadedFile],
    project: Path,
) -> list[LoadedFile]:
    if test.agent:
        paths = [p for p in [_target(test.agent, "agent", suite, project)] if p is not None]
    else:
        paths = agents.get(suite.path.resolve(), [])
    files = [loaded.get(p) for p in paths]
    return [f for f in files if f is not None and f.kind == "agent"]


def _target(name: str | None, kind: str, owner: LoadedFile, project: Path) -> Path | None:
    if not name:
        return None
    where = Location(file=owner.path, line=1, column=1, field="")
    path, _ = resolve(Reference(where, kind, name, kind), project)
    return path.resolve() if path is not None else None


def project_words(project: Path | None = None) -> tuple[Vocabulary, list[Test]]:
    """Every word in the project (`std` and every library found) and every test.

    For `agenteval explain`. A word two libraries both define keeps the first, in
    path order, after `std`.
    """
    project = (project or Path.cwd()).resolve()
    loaded, _ = load_reachable(discover(project), project)
    libraries = sorted(f.path for f in loaded.values() if isinstance(f.model, DefineFile))
    entries = ["std", *(_shown(path, project) for path in libraries)]
    nowhere = Location(file=project, line=1, column=1, field="")
    vocab, _ = resolve_use(entries, lambda _: nowhere, project, loaded)
    tests: list[Test] = []
    for file in loaded.values():
        if isinstance(file.model, GroupSpec):
            tests += flatten_group(file, project, loaded)[0]
    return vocab, tests
