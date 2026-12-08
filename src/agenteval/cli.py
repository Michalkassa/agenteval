"""Command line (design 12)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated, Any

import typer

from agenteval import __version__
from agenteval.language.grammar import FILE_KINDS
from agenteval.language.schema.project import PROJECT_FILE

app = typer.Typer(help="agenteval: evaluate any AI agent.", no_args_is_help=True)

TEMPLATES = Path(__file__).parent / "templates"


def _todo(command: str) -> None:
    typer.echo(f"agenteval {command}: not implemented yet", err=True)
    raise typer.Exit(2)


def _parse_vary(values: list[str] | None) -> dict[str, Any]:
    """`--vary agent.config.model=q8` -> {"agent.config.model": "q8"}; values read as YAML."""
    from ruamel.yaml import YAML
    from ruamel.yaml.error import YAMLError

    yaml = YAML(typ="safe", pure=True)
    out: dict[str, Any] = {}
    for item in values or []:
        key, sep, value = item.partition("=")
        if not sep:
            raise typer.BadParameter(f"expected key=value, got {item!r}")
        try:
            parsed = yaml.load(value)  # 0.7 is a number, true a yes/no, q8 text
        except YAMLError:
            parsed = value
        out[key] = parsed if isinstance(parsed, (str, int, float, bool)) else value
    return out


CALLER = Path.cwd()  # the folder the command was run in, before moving to the project


@app.callback(invoke_without_command=True)
def main(
    version: Annotated[bool, typer.Option("--version")] = False,
    project: Annotated[
        Path | None,
        typer.Option(help="The project folder; default: the nearest one with agenteval.yaml."),
    ] = None,
) -> None:
    """Every command runs in the project folder, so file references read from it (4.3)."""
    global CALLER
    from agenteval.errors import LoadError
    from agenteval.language.project import add_to_python_path, find_project

    if version:
        typer.echo(__version__)
        raise typer.Exit()
    CALLER = Path.cwd()
    if project is not None and not project.is_dir():
        typer.echo(f"--project {project}: there is no such folder", err=True)
        raise typer.Exit(2)
    folder = find_project(CALLER, project)
    os.chdir(folder)
    try:
        add_to_python_path(folder)
    except LoadError:
        pass  # a broken agenteval.yaml is reported by the command, as any other file


def _typed(path: Path) -> Path:
    from agenteval.language.project import from_caller

    return from_caller(path, CALLER)


@app.command()
def init(folder: Annotated[Path, typer.Argument()] = Path("eval")) -> None:
    """Set up an eval folder in an agent's repository (default: ./eval)."""
    from agenteval.scaffold import ScaffoldError, init_project

    target = folder if folder.is_absolute() else CALLER / folder
    name = target.resolve().parent.name  # the agent's repository
    try:
        written = init_project(target, name)
    except ScaffoldError as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from None
    shown = os.path.relpath(target, CALLER)
    typer.echo(f"wrote {len(written)} files in {shown}/")
    typer.echo("next:")
    typer.echo(f"  git submodule add https://github.com/Michalkassa/agenteval {shown}/agenteval")
    typer.echo(f"  fill in {shown}/adapter.py")
    typer.echo(f"  python {shown}/agenteval validate")


@app.command()
def new(kind: str, name: str) -> None:
    """Write a commented starter file."""
    if kind not in FILE_KINDS:
        raise typer.BadParameter(f"kind must be one of {', '.join(FILE_KINDS)}")
    target = Path(PROJECT_FILE) if kind == "project" else Path(f"{name}.yaml")
    if target.exists():
        typer.echo(f"{target} already exists", err=True)
        raise typer.Exit(1)
    text = (TEMPLATES / f"{kind}.yaml").read_text().replace("NAME", Path(name).name)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    typer.echo(f"wrote {target}")


@app.command()
def validate(paths: Annotated[list[Path] | None, typer.Argument()] = None) -> None:
    """Check every file, tool names and each definition's examples.

    With no paths, every agenteval file in the working folder is checked, with every
    file it reaches. Exits 1 if there are problems.
    """
    from agenteval.language.validate import format_problems
    from agenteval.language.validate import validate as check

    problems, files = check([_typed(p) for p in paths or []])
    if problems:
        typer.echo(format_problems(problems))
        raise typer.Exit(1)
    typer.echo(f"No problems in {files} {'file' if files == 1 else 'files'}.")


@app.command()
def explain(word: str) -> None:
    """Show what a word, or a whole test, expands to, down to built-in grammar.

    Words are those of `std` and of every library in the working folder. A test is
    named by its id, such as `statistics-review/leakage/leaky-feature`.
    """
    from agenteval.errors import Location, _short_path, did_you_mean, format_problems, unknown_word
    from agenteval.language.expander import built_in, format_settings
    from agenteval.language.expander import explain as expand_word
    from agenteval.language.validate import project_words

    vocab, tests = project_words()
    found = vocab.words.get(word)
    if found is not None:
        expansion, problems = expand_word(word, vocab)
        definition = found.definition
        typer.echo(f"{word}  ({_short_path(found.source)}, {definition.is_})")
        if definition.description:
            typer.echo(f"  {definition.description}")
        if definition.params:
            listed = ", ".join(f"{p} ({t})" for p, t in definition.params.items())
            typer.echo(f"  params: {listed}")
        typer.echo("")
        typer.echo(format_settings({word: expansion}).rstrip("\n"))
        if problems:
            typer.echo("\n" + format_problems(problems))
            raise typer.Exit(1)
        return
    by_id = {test.id: test for test in tests}
    if word in by_id:
        typer.echo(format_settings({word: by_id[word].checks}).rstrip("\n"))
        return
    known = built_in(word)
    if known is not None:
        typer.echo(known)
        return
    nowhere = Location(file=Path("."), line=1, column=1, field="")
    problem = unknown_word(word, nowhere, vocab.known())
    hint = problem.hint
    if hint is None and "/" in word:
        hint = did_you_mean(word, by_id)
    typer.echo(problem.message + (f" {hint}" if hint else ""), err=True)
    raise typer.Exit(1)


@app.command()
def docs(out: Annotated[Path, typer.Option()] = Path("docs/reference")) -> None:
    """Build reference pages from every library."""
    _todo("docs")


@app.command()
def plan(
    workflow: Path,
    tests: Annotated[list[str] | None, typer.Option("--tests")] = None,
    tags: Annotated[list[str] | None, typer.Option("--tags")] = None,
    vary: Annotated[list[str] | None, typer.Option("--vary")] = None,
    repeats: Annotated[int | None, typer.Option("--repeats", min=1)] = None,
    held_out: Annotated[bool, typer.Option("--held-out")] = False,
) -> None:
    """Show runs and review load without running.

    Takes the same options as `run`. Every file the workflow reaches is checked
    first; if any has problems they are shown instead, and the exit code is 1.
    """
    from agenteval.core.types import Test
    from agenteval.errors import Problem, format_problems
    from agenteval.language.expander import flatten_group

    workflow = _typed(workflow)
    from agenteval.language.loader import Reference, _shown, load_reachable, resolve
    from agenteval.language.schema import WorkflowFile
    from agenteval.planning.planner import PlanError, build_plan, format_plan

    project = Path.cwd().resolve()
    loaded, problems = load_reachable(workflow, project)
    root = loaded.get(workflow.resolve())
    if root is not None and not isinstance(root.model, WorkflowFile):
        typer.echo(f"{workflow} is a {root.kind} file; plan needs a workflow file.", err=True)
        raise typer.Exit(1)
    found: list[Problem] = []
    suite_tests: list[Test] = []
    if root is not None and isinstance(root.model, WorkflowFile):
        reference = Reference(root.locate(("run",)), "run", root.model.run, "group")
        suite_path, _ = resolve(reference, project)
        suite = loaded.get(suite_path.resolve()) if suite_path else None
        if suite is not None and suite.kind == "group":
            suite_tests, found = flatten_group(suite, project, loaded)
    problems = list(dict.fromkeys([*problems, *found]))
    if problems or root is None:
        typer.echo(format_problems(problems))
        raise typer.Exit(1)
    model = root.model
    assert isinstance(model, WorkflowFile)
    if repeats is not None:
        model = model.model_copy(update={"repeats": repeats})
    try:
        planned = build_plan(
            model,
            suite_tests,
            held_out=held_out,
            only_tests=tests,
            tags=tags,
            vary_overrides=_parse_vary(vary),
        )
    except PlanError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from None
    typer.echo(format_plan(planned, model, _shown(root.path, project)))


@app.command()
def run(
    workflow: Path,
    tests: Annotated[list[str] | None, typer.Option("--tests")] = None,
    tags: Annotated[list[str] | None, typer.Option("--tags")] = None,
    vary: Annotated[list[str] | None, typer.Option("--vary")] = None,
    repeats: Annotated[int | None, typer.Option("--repeats")] = None,
    held_out: Annotated[bool, typer.Option("--held-out")] = False,
) -> None:
    """Run a workflow (or a group file). Exit code 0 if every `require` rule passes, else 1."""
    _parse_vary(vary)
    _todo("run")


@app.command()
def review(results: Path) -> None:
    """Review page: one run, each check in plain words."""
    _todo("review")


@app.command()
def report(results: Path) -> None:
    """Build the report."""
    _todo("report")


@app.command()
def compare(a: Path, b: Path) -> None:
    """Paired comparison of two result sets, with significance."""
    _todo("compare")


@app.command()
def replay(run_path: Path) -> None:
    """Step through one run's trace, message by message."""
    _todo("replay")


@app.command("schema")
def schema_cmd(
    out: Annotated[Path, typer.Option(help="Folder to write the schema files into.")] = Path(
        "schema"
    ),
    check: Annotated[
        bool, typer.Option("--check", help="Write nothing; fail if the files are out of date.")
    ] = False,
) -> None:
    """Write JSON Schema files for editor autocompletion."""
    from agenteval.language import jsonschema

    if check:
        stale = jsonschema.check(out)
        for path in stale:
            typer.echo(f"out of date: {path}", err=True)
        if stale:
            typer.echo(f"run: agenteval schema --out {out}", err=True)
            raise typer.Exit(1)
        typer.echo(f"{out} is up to date")
        return
    for path in jsonschema.generate(out):
        typer.echo(f"wrote {path}")
