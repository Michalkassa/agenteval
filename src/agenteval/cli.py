"""Command line (design 12)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from agenteval import __version__

app = typer.Typer(help="agenteval: evaluate any AI agent.", no_args_is_help=True)

FILE_KINDS = ("group", "define", "agent", "user", "workflow")
TEMPLATES = Path(__file__).parent / "templates"


def _todo(command: str) -> None:
    typer.echo(f"agenteval {command}: not implemented yet", err=True)
    raise typer.Exit(2)


def _parse_vary(values: list[str] | None) -> dict[str, str]:
    """`--vary agent.config.model=q8` -> {"agent.config.model": "q8"}."""
    out: dict[str, str] = {}
    for item in values or []:
        key, sep, value = item.partition("=")
        if not sep:
            raise typer.BadParameter(f"expected key=value, got {item!r}")
        out[key] = value
    return out


@app.callback(invoke_without_command=True)
def main(version: Annotated[bool, typer.Option("--version")] = False) -> None:
    if version:
        typer.echo(__version__)
        raise typer.Exit()


@app.command()
def new(kind: str, name: str) -> None:
    """Write a commented starter file."""
    if kind not in FILE_KINDS:
        raise typer.BadParameter(f"kind must be one of {', '.join(FILE_KINDS)}")
    target = Path(f"{name}.yaml")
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

    problems, files = check(paths or [])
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
def plan(workflow: Path) -> None:
    """Show runs and review load without running."""
    _todo("plan")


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
