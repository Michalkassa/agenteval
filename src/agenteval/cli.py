"""Command line (design 12)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any

import typer

from agenteval import __version__
from agenteval.language.grammar import FILE_KINDS

NEW_KINDS = (*FILE_KINDS, "judge")  # a judge word is written in a `define:` file
from agenteval.language.schema.project import PROJECT_FILE

if TYPE_CHECKING:
    from agenteval.judges.service import JudgeService

app = typer.Typer(help="agenteval: evaluate any AI agent.", no_args_is_help=True)

TEMPLATES = Path(__file__).parent / "templates"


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
    # A built copy, not a submodule: git can't hold a SHA-256 one in a SHA-1 repository.
    typer.echo("  git clone --depth 1 https://github.com/Michalkassa/agenteval ../agenteval")
    typer.echo(f"  python ../agenteval/scripts/build.py {shown}")
    typer.echo(f"  fill in {shown}/adapter.py")
    typer.echo(f"  python {shown}/agenteval validate")


@app.command()
def new(kind: str, name: str) -> None:
    """Write a commented starter file."""
    if kind not in NEW_KINDS:
        raise typer.BadParameter(f"kind must be one of {', '.join(NEW_KINDS)}")
    target = Path(PROJECT_FILE) if kind == "project" else Path(f"{name}.yaml")
    if target.exists():
        typer.echo(f"{target} already exists", err=True)
        raise typer.Exit(1)
    text = (TEMPLATES / f"{kind}.yaml").read_text().replace("NAME", Path(name).name)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    typer.echo(f"wrote {target}")


def _print_prompts(name: str, node: Any) -> bool:
    """Print the prompt each judge in `node` builds, under `name`, with `<input>` and
    `<answer>` in place of a run's text. False if one of them can't be built."""
    from agenteval.judges.prompt import build_prompt
    from agenteval.judges.spec import judges_in, load_files, missing_file, read_judge

    built = True
    for value in judges_in(node):
        judge, problems = read_judge(value)
        if judge is None:
            text, built = f"the judge is written wrong: {problems[0].message}", False
        elif (missing := missing_file(judge, Path.cwd())) is not None:
            text, built = missing, False
        else:
            text = build_prompt(load_files(judge, Path.cwd()), "<input>", "<answer>")
        typer.echo(f"\nPrompt for {name}:\n{text}")
    return built


@app.command()
def validate(paths: Annotated[list[Path] | None, typer.Argument()] = None) -> None:
    """Check every file, tool names and each definition's examples.

    With no paths, every agenteval file in the working folder is checked, with every
    file it reaches. Exits 1 if there are problems. Examples that need a judge model
    when none is set are listed as skipped, which is not a problem.
    """
    from agenteval.errors import format_problem
    from agenteval.language.validate import format_problems, validate_project

    result = validate_project([_typed(p) for p in paths or []])
    skipped = sorted(result.skipped, key=lambda p: (str(p.location.file), p.location.line))
    count = len(skipped)
    note = f" {count} {'example was' if count == 1 else 'examples were'} skipped." if count else ""
    if result.problems:
        typer.echo(format_problems(result.problems))
    for example in skipped:
        typer.echo(format_problem(example))
    if result.problems:
        if note:
            typer.echo(note.strip())
        raise typer.Exit(1)
    files = result.files
    typer.echo(f"No problems in {files} {'file' if files == 1 else 'files'}.{note}")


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
        if not _print_prompts(word, expansion):
            raise typer.Exit(1)
        return
    by_id = {test.id: test for test in tests}
    if word in by_id:
        checks = by_id[word].checks
        typer.echo(format_settings({word: checks}).rstrip("\n"))
        built = [_print_prompts(name, check) for name, check in checks.items()]  # print all
        if not all(built):
            raise typer.Exit(1)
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
def check_judge(
    words: Annotated[list[str] | None, typer.Argument()] = None,
    model: Annotated[
        str | None, typer.Option(help="Try this model instead of the judges' own.")
    ] = None,
    at_least: Annotated[
        float, typer.Option(min=0, max=1, help="The share that must be right.")
    ] = 0.9,
) -> None:
    """Ask the judge model for verdicts that are already known, and count the right ones.

    They are the examples of the judge words named, or of every judge word. Exits 1 when too
    few are right.
    """
    from agenteval.judges.known import JudgeWord
    from agenteval.judges.service import NO_MODEL, JudgeService
    from agenteval.judges.spec import judges_in
    from agenteval.language.project import project_file
    from agenteval.language.validate import project_words

    project = Path.cwd()
    vocab, _ = project_words()
    judge_words = {n: w for n, w in vocab.words.items() if any(judges_in(w.definition.body))}
    for name in words or []:
        if name not in judge_words:
            typer.echo(f"{name} is not a judge word.", err=True)
            raise typer.Exit(1)
    service = JudgeService(project_file(project).judge, project=project)  # no cache: ask again
    asked = [JudgeWord(judge_words[n], vocab, project, model) for n in words or judge_words]
    models = set().union(*(word.models(service) for word in asked))
    if None in models:
        typer.echo(NO_MODEL, err=True)
        raise typer.Exit(1)
    right = total = 0
    width = max((len(word.name) for word in asked), default=0)
    for word in asked:
        if word.problem is not None:
            typer.echo(f"{word.name:{width}}  left out: {word.problem}")
            continue
        known = list(word.ask(service))
        right += sum(k.right for k in known)
        total += len(known)
        typer.echo(f"{word.name:{width}}  {sum(k.right for k in known)} of {len(known)}")
        for wrong in (k for k in known if not k.right):
            typer.echo(f"  {wrong}")
    if total == 0:
        typer.echo("There are no examples to ask about: give a judge some (6.16).", err=True)
        raise typer.Exit(1)
    typer.echo(
        f"{', '.join(sorted(map(str, models)))}: {right} of {total} right ({100 * right // total}%)"
    )
    if right / total < at_least:
        raise typer.Exit(1)


@app.command()
def docs(out: Annotated[Path, typer.Option()] = Path("docs/reference")) -> None:
    """Build reference pages from every library: `std` and each `define:` file.

    Writes one Markdown page per library and an index into `--out`, from the project
    folder.
    """
    from agenteval.reporting.docs import build_docs

    pages = build_docs(Path.cwd(), Path.cwd() / out)
    typer.echo(f"Wrote {len(pages)} {'page' if len(pages) == 1 else 'pages'} to {out}.")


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
    from agenteval.language.loader import _shown
    from agenteval.planning.planner import format_plan
    from agenteval.running.pipeline import PipelineError, RunOptions, load_plan

    options = RunOptions(held_out, tests, tags, _parse_vary(vary), repeats)
    project = Path.cwd().resolve()
    try:
        loaded = load_plan(_typed(workflow), project, options, "plan")
    except PipelineError as e:
        typer.echo(str(e), err=e.err)
        raise typer.Exit(1) from None
    typer.echo(format_plan(loaded.plan, loaded.workflow, _shown(loaded.root.path, project)))


@app.command()
def run(
    workflow: Path,
    tests: Annotated[list[str] | None, typer.Option("--tests")] = None,
    tags: Annotated[list[str] | None, typer.Option("--tags")] = None,
    vary: Annotated[list[str] | None, typer.Option("--vary")] = None,
    repeats: Annotated[int | None, typer.Option("--repeats")] = None,
    held_out: Annotated[bool, typer.Option("--held-out")] = False,
    concurrency: Annotated[
        int, typer.Option("--concurrency", min=1, help="Runs at the same time.")
    ] = 1,
) -> None:
    """Run a workflow: every planned run, evaluated and saved. Exit code 0 if every run passed, else 1."""
    from agenteval.running.pipeline import RunOptions, run_workflow

    options = RunOptions(held_out, tests, tags, _parse_vary(vary), repeats, concurrency=concurrency)
    raise typer.Exit(run_workflow(_typed(workflow), options, typer.echo))


@app.command()
def ci() -> None:
    """Write a GitHub Actions file for each workflow with a `when`."""
    from agenteval.ci import CIError, write_ci
    from agenteval.language.loader import LoadError

    try:
        done = write_ci(Path.cwd())
    except (CIError, LoadError, OSError) as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from None
    for path in done.written:
        typer.echo(f"wrote {path}")
    for path, why in done.left_out:
        typer.echo(f"left out {path}: {why}")


@app.command()
def review(
    results: Path,
    reviewer: Annotated[
        str | None, typer.Option(help="Your name on the verdicts; default: your login name.")
    ] = None,
    port: Annotated[int, typer.Option(help="The port to serve the page on.")] = 8765,
) -> None:
    """Review page: one run, each check in plain words."""
    import getpass

    from agenteval.review import server
    from agenteval.review.store import ReviewFileError
    from agenteval.traces.store import StoreError

    folder = _typed(results)
    if not folder.is_dir():
        typer.echo(f"{results}: there is no results folder here.", err=True)
        raise typer.Exit(1)
    name = reviewer or getpass.getuser()
    try:
        items = server.to_review(folder, name)
    except (StoreError, ReviewFileError, OSError) as e:
        typer.echo(f"{results}: {e}", err=True)
        raise typer.Exit(1) from None
    if not items:
        typer.echo(f"Nothing to review in {results}.")
        return
    checks = sum(len(item.checks) for item in items)
    typer.echo(
        f"Reviewing {_plural(checks, 'check')} on {_plural(len(items), 'run')} as {name} "
        f"at http://{server.HOST}:{port}. Press Ctrl+C to stop."
    )
    server.serve(folder, name, port=port)


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" + ("" if count == 1 else "s")


@app.command()
def report(
    results: Path,
    baseline: Annotated[
        Path | None, typer.Option(help="Another results folder to compare with.")
    ] = None,
    judge: Annotated[
        str | None,
        typer.Option(help="A compare judge word, to say whose answers are better."),
    ] = None,
) -> None:
    """Write `report.md` and `report.html` for a results folder and say where they are."""
    from agenteval.metrics.stats import StatsError
    from agenteval.reporting.html import build as build_html
    from agenteval.reporting.markdown import build
    from agenteval.traces.store import StoreError

    if judge is not None and baseline is None:
        typer.echo("--judge compares with an earlier run: add --baseline <results>.", err=True)
        raise typer.Exit(1)
    if baseline is not None and not (_typed(baseline) / "runs.jsonl").is_file():
        typer.echo(f"{baseline}: there is no results folder here.", err=True)
        raise typer.Exit(1)
    against = _typed(baseline) if baseline is not None else None
    try:
        preferred = None
        if judge is not None and against is not None:
            preferred = _preferred(judge, against, _typed(results))
        written = build(_typed(results), baseline=against, preferred=preferred)
        typer.echo(f"Report: {written}")
        typer.echo(f"HTML: {build_html(_typed(results), written)}")
    except (StatsError, StoreError, OSError) as e:
        typer.echo(f"{results}: {e}", err=True)
        raise typer.Exit(1) from None


@app.command()
def baseline(results: Path, name: Annotated[str, typer.Argument()] = "main") -> None:
    """Keep a run's metrics as a baseline, for `no_drop_vs: baseline/<name>` rules."""
    from agenteval.metrics.baseline import BaselineError, save_baseline
    from agenteval.traces.store import StoreError

    if not (_typed(results) / "runs.jsonl").is_file():
        typer.echo(f"{results}: there is no results folder here.", err=True)
        raise typer.Exit(1)
    try:
        path = save_baseline(_typed(results), Path.cwd(), name)
    except (BaselineError, StoreError, OSError) as e:
        typer.echo(f"{results}: {e}", err=True)
        raise typer.Exit(1) from None
    typer.echo(f"wrote {path.relative_to(Path.cwd())} from {results}")


@app.command()
def compare(
    a: Path,
    b: Path,
    judge: Annotated[
        str | None, typer.Option(help="A compare judge word, to say whose answers are better.")
    ] = None,
) -> None:
    """Paired comparison of two result sets, with significance."""
    from agenteval.metrics.stats import StatsError
    from agenteval.reporting.compare import compare as build
    from agenteval.traces.store import StoreError

    for path in (a, b):
        if not (_typed(path) / "runs.jsonl").is_file():
            typer.echo(f"{path}: there is no results folder here.", err=True)
            raise typer.Exit(1)
    try:
        preferred = _preferred(judge, _typed(a), _typed(b)) if judge is not None else None
        text = build(_typed(a), _typed(b)) + (f"\n{preferred}" if preferred else "")
        typer.echo(text, nl=False)
    except (StatsError, StoreError, OSError) as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from None


def _preferred(word: str, a: Path, b: Path) -> str:
    """The section saying whose answers the compare judge `word` prefers."""
    from agenteval.metrics.win_rate import win_rate
    from agenteval.reporting.compare import preference
    from agenteval.traces.store import ResultsStore

    judge, service = _compare_judge(word)
    runs = [ResultsStore(path).load_runs() for path in (a, b)]
    return preference(word, win_rate(runs[0], runs[1], judge, service))


def _compare_judge(word: str) -> tuple[dict[str, Any], JudgeService]:
    """The compare judge `word` expands to, without the answer it compares with, and the
    project's judge service. Exits 1, saying why, when there is none."""
    from agenteval.errors import Location, unknown_word
    from agenteval.judges.cache import CACHE_FILE
    from agenteval.judges.service import NO_MODEL
    from agenteval.judges.service import JudgeService as Service
    from agenteval.judges.spec import judges_in
    from agenteval.language.expander import explain as expand_word
    from agenteval.language.project import project_file
    from agenteval.language.validate import project_words

    def refuse(message: str) -> typer.Exit:
        typer.echo(message, err=True)
        return typer.Exit(1)

    vocab, _ = project_words()
    found = vocab.words.get(word)
    if found is None:
        problem = unknown_word(word, Location(Path("."), 1, 1, ""), vocab.known())
        raise refuse(problem.message + (f" {problem.hint}" if problem.hint else ""))
    expansion, problems = expand_word(word, vocab)
    if problems:
        raise refuse(f"{word}: {problems[0].message}")
    judges = [j for j in judges_in(expansion) if isinstance(j, dict) and "compare" in j]
    if len(judges) != 1:
        raise refuse(f"{word} is not a compare judge: it needs one judge with `compare` (6.16).")
    asked = {key: value for key, value in judges[0].items() if key != "compare"}
    unfilled = [p for p in found.definition.params if f"${p}" in str(asked)]
    if unfilled:
        raise refuse(f"{word} needs a value for {unfilled[0]}, which compare cannot give it.")
    project = Path.cwd()
    settings = project_file(project)
    if not asked.get("model") and not (settings.judge and settings.judge.model):
        raise refuse(NO_MODEL)
    cache = project / settings.results / CACHE_FILE
    return asked, Service(settings.judge, project=project, cache=cache)


@app.command()
def replay(
    path: Annotated[Path, typer.Argument(help="A results folder, or a trace file in one.")],
    run_id: Annotated[
        str | None, typer.Argument(help="The run to show; leave it out to list the runs.")
    ] = None,
    everything: Annotated[
        bool, typer.Option("--all", help="Show it all without stopping.")
    ] = False,
) -> None:
    """Step through one run's trace, event by event."""
    import sys
    from urllib.parse import unquote

    from agenteval.reporting.replay import replay as show
    from agenteval.traces.store import ResultsStore, StoreError

    results = _typed(path)
    if results.is_file() and results.parent.name == "traces":
        results, run_id = results.parent.parent, unquote(results.stem)
    if not (results / "runs.jsonl").is_file():
        typer.echo(f"{path}: there is no results folder or trace here.", err=True)
        raise typer.Exit(1)
    stops = not everything and sys.stdin.isatty() and sys.stdout.isatty()
    try:
        if run_id is None:
            for run in ResultsStore(results).load_runs():
                typer.echo(run.id)
        else:
            show(results, run_id, typer.echo, _more if stops else None)
    except (StoreError, OSError) as e:
        typer.echo(f"{path}: {e}", err=True)
        raise typer.Exit(1) from None


def _more() -> bool:
    """Wait for Enter before the next event; `q` stops."""
    try:
        return input("Enter for the next event, q to stop: ").strip().lower() != "q"
    except EOFError:
        return False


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
