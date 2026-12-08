"""Loader (design 4.1, 13, 14).

Parses every YAML file with ruamel.yaml (to keep line numbers), rejects tabs and
flow style ({}, []) per the style rules (6.1), identifies its kind by its first
key (6.2) and validates it against the pydantic schema for that kind.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from agenteval.errors import LoadError, Location, Problem, suggest
from agenteval.language.grammar import FILE_KINDS
from agenteval.language.positions import NodePath, _field, _start, locate
from agenteval.language.schema import SCHEMAS

_UNKNOWN = Path("<input>")


@dataclass
class LoadedFile:
    path: Path
    kind: str  # one of FILE_KINDS
    raw: Any  # ruamel CommentedMap, keeps .lc line/column info
    model: BaseModel

    def locate(self, node_path: NodePath) -> Location:
        """Return file:line:col of the node at `node_path` in this file."""
        return locate(self.raw, node_path, self.path)


def _yaml_type(data: Any) -> str:
    if isinstance(data, list):
        return "list"
    if isinstance(data, str):
        return "text"
    return type(data).__name__


def detect_kind(data: Any, path: Path = _UNKNOWN) -> str:
    """Return the file kind from the first key of a mapping (design 6.2).

    Raises LoadError naming the allowed first keys if the file is empty, is not a
    mapping, or starts with any other key.
    """
    allowed = ", ".join(f"'{kind}'" for kind in FILE_KINDS)
    if not isinstance(data, dict) or not data:
        what = "empty" if data is None or data == {} else f"a {_yaml_type(data)}"
        raise LoadError(
            [
                Problem(
                    location=locate(data, (), path),
                    message=f"the file is {what}; it must be a mapping whose first key "
                    f"says what it is",
                    hint=f"start the file with one of {allowed}",
                )
            ]
        )
    first = next(iter(data))
    if first not in FILE_KINDS:
        raise LoadError(
            [
                Problem(
                    location=locate(data, (first,), path),
                    message=f"unknown first key {first!r}; the first key says what the file is",
                    hint=f"use one of {allowed}",
                )
            ]
        )
    return str(first)


def parse_yaml(path: Path) -> Any:
    """Parse YAML in round-trip mode so every node keeps its line and column.

    A syntax error (or duplicate key) becomes a LoadError pointing at the place
    ruamel reports.
    """
    return parse_text(path.read_text(encoding="utf-8"), path)


def parse_text(text: str, path: Path = _UNKNOWN) -> Any:
    """Parse YAML text as `parse_yaml` does; `path` is used only in problems."""
    from ruamel.yaml import YAML
    from ruamel.yaml.error import MarkedYAMLError, YAMLError

    yaml = YAML(typ="rt")
    try:
        return yaml.load(text)
    except MarkedYAMLError as exc:
        mark = exc.problem_mark or exc.context_mark
        line, column = (mark.line, mark.column) if mark is not None else (0, 0)
        message = " ".join(part for part in (exc.context, exc.problem) if part) or str(exc)
        location = Location(file=path, line=line + 1, column=column + 1, field="")
        raise LoadError([Problem(location=location, message=message)]) from exc
    except YAMLError as exc:
        location = Location(file=path, line=1, column=1, field="")
        raise LoadError([Problem(location=location, message=str(exc))]) from exc


def find_tabs(text: str, path: Path = _UNKNOWN) -> list[Problem]:
    """Report every line containing a tab character (6.1 rule 1), once per line.

    YAML forbids tabs for indentation and its own error for them is cryptic, so
    this runs on the raw text before parsing. Tabs anywhere else are reported too:
    the house style is spaces only; write `\\t` in a double-quoted string for a
    literal tab.
    """
    problems = []
    for number, line in enumerate(text.splitlines(), start=1):
        column = line.find("\t")
        if column < 0:
            continue
        indent = len(line) - len(line.lstrip(" \t"))
        where = "in the indentation" if column < indent else "in the line"
        problems.append(
            Problem(
                location=Location(file=path, line=number, column=column + 1, field=""),
                message=f"tab character {where}; files are indented with two spaces per level",
                hint="set your editor's Tab key to insert two spaces, and replace the tabs",
            )
        )
    return problems


def find_flow_style(raw: Any, path: Path = _UNKNOWN) -> list[Problem]:
    """Report every `{ }` / `[ ]` node; the language forbids brackets (6.1 rule 3).

    Each problem points at the opening bracket and, unless the node is empty,
    suggests the same value written in block style. Nodes inside a reported node
    are not reported again.
    """
    problems: list[Problem] = []

    def visit(node: Any, node_path: tuple[str | int, ...], line: int, column: int) -> None:
        if not isinstance(node, (dict, list)):
            return
        fa = getattr(node, "fa", None)
        # Block style has no way to write an empty container, so an empty one in a
        # parsed file was written as {} or [] (ruamel does not mark those as flow).
        if fa is not None and (fa.flow_style() or not node):
            location = Location(
                file=path, line=line + 1, column=column + 1, field=_field(node_path)
            )
            problems.append(_flow_problem(node, node_path, location))
            return
        lc = getattr(node, "lc", None)
        if isinstance(node, dict):
            for key, value in node.items():
                pos = lc.value(key) if lc is not None else (line, column)
                visit(value, (*node_path, key), pos[0], pos[1])
        else:
            for index, value in enumerate(node):
                pos = lc.item(index) if lc is not None else (line, column)
                visit(value, (*node_path, index), pos[0], pos[1])

    visit(raw, (), *_start(raw))
    return problems


def _flow_problem(node: Any, node_path: tuple[str | int, ...], location: Location) -> Problem:
    brackets = "{ }" if isinstance(node, dict) else "[ ]"
    message = f"brackets {brackets} are not allowed; write nesting with indentation"
    if not node:
        what = "mapping" if isinstance(node, dict) else "list"
        return Problem(
            location=location,
            message=f"empty {what} {brackets}: {message}",
            hint="leave the entry out, or write its contents indented on the next lines",
        )
    return Problem(location=location, message=message, hint=_block_rewrite(node, node_path))


def _block_rewrite(node: Any, node_path: tuple[str | int, ...]) -> str:
    """The node written in block style, under its own key, as a suggestion."""
    import textwrap
    from io import StringIO

    from ruamel.yaml import YAML

    wrapped: Any = _plain(node)
    if node_path and isinstance(node_path[-1], str):
        wrapped = {node_path[-1]: wrapped}
    elif node_path:
        wrapped = [wrapped]
    yaml = YAML(typ="safe", pure=True)
    yaml.default_flow_style = False
    yaml.indent(mapping=2, sequence=4, offset=2)
    out = StringIO()
    yaml.dump(wrapped, out)
    block = textwrap.dedent(out.getvalue().rstrip("\n"))
    body = textwrap.indent(block, "  ")
    return "write it in block style:\n" + body


def _plain(node: Any) -> Any:
    """Copy ruamel containers to plain dicts and lists, keeping key order."""
    if isinstance(node, dict):
        return {key: _plain(value) for key, value in node.items()}
    if isinstance(node, list):
        return [_plain(value) for value in node]
    return node


def load_file(path: Path) -> LoadedFile:
    """Parse, check style, detect kind and validate one file.

    Tabs are reported before parsing (the file cannot be read without them fixed).
    Flow-style, first-key and schema problems are then reported together in one
    LoadError, so one run shows them all.
    """
    from agenteval.language.schema_problems import problems_from_validation

    text = path.read_text(encoding="utf-8")
    tabs = find_tabs(text, path)
    if tabs:
        raise LoadError(tabs)
    raw = parse_text(text, path)
    problems = find_flow_style(raw, path)
    try:
        kind = detect_kind(raw, path)
    except LoadError as exc:
        raise LoadError(exc.problems + problems) from None
    schema = SCHEMAS[kind]
    try:
        model = schema.model_validate(raw)
    except ValidationError as exc:
        problems += problems_from_validation(exc, raw, path, schema)
    if problems:
        raise LoadError(problems)
    return LoadedFile(path=path, kind=kind, raw=raw, model=model)


def load_files(paths: Iterable[Path]) -> tuple[dict[Path, LoadedFile], list[Problem]]:
    """Load every file, collecting the problems of all of them instead of stopping."""
    loaded: dict[Path, LoadedFile] = {}
    problems: list[Problem] = []
    for path in paths:
        try:
            loaded[path] = load_file(path)
        except LoadError as exc:
            problems += exc.problems
        except OSError as exc:
            location = Location(file=path, line=1, column=1, field="")
            problems.append(
                Problem(location=location, message=f"cannot read the file: {exc.strerror}")
            )
    return loaded, problems


# References between files (design 4.2 step 1).
#
# A reference is a path from the project folder (where agenteval runs), with or
# without the .yaml extension: `agent: agents/meta-statistician`. Libraries in `use:`
# are `std` or a file inside the project.

STD = "std"
STD_PATH = Path(__file__).resolve().parent.parent / "std" / "std.yaml"
_EXTENSIONS = (".yaml", ".yml")
_KEYWORDS = ("use", "agent", "user", "run", "controls")


@dataclass(frozen=True)
class Reference:
    """A path written in one file that names another file."""

    location: Location  # where it is written
    keyword: str  # use, agent, user, run or controls
    target: str  # the path as written
    kind: str  # the kind of file it must name, one of FILE_KINDS


def references(loaded: LoadedFile) -> list[Reference]:
    """Every file reference in a loaded file, in the order written."""
    from agenteval.language.schema import GroupSpec, WorkflowFile
    from agenteval.language.schema.common import UseFile
    from agenteval.language.schema.group import GroupBody, TestSpec

    found: list[Reference] = []

    def add(node_path: tuple[str | int, ...], target: str | None, kind: str) -> None:
        if target is not None:
            keyword = next(str(p) for p in reversed(node_path) if p in _KEYWORDS)
            found.append(Reference(loaded.locate(node_path), keyword, target, kind))

    def group(body: GroupBody, at: tuple[str | int, ...]) -> None:
        for index, entry in enumerate(body.use or []):
            if isinstance(entry, UseFile):
                add((*at, "use", index, "file"), entry.file, "define")
            else:
                add((*at, "use", index), entry, "define")
        add((*at, "agent"), body.agent, "agent")
        add((*at, "user"), body.user, "user")
        for name, child in body.tests.items():
            if isinstance(child, TestSpec):
                add((*at, "tests", name, "agent"), child.agent, "agent")
                add((*at, "tests", name, "user"), child.user, "user")
            else:
                group(child, (*at, "tests", name))

    model = loaded.model
    if isinstance(model, WorkflowFile):
        add(("agent",), model.agent, "agent")
        add(("user",), model.user, "user")
        add(("run",), model.run, "group")
        for index, control in enumerate(model.controls):
            add(("controls", index), control, "agent")
    elif isinstance(model, GroupSpec):
        group(model, ())
    return found


def resolve(reference: Reference, project: Path) -> tuple[Path | None, Problem | None]:
    """The file a reference names, or a Problem saying why it names none."""
    location = reference.location
    target = reference.target.strip()
    library = reference.kind == "define"

    if library and target == STD:
        return STD_PATH, None
    if "://" in target or (library and ":" in target and not Path(target).drive):
        return None, Problem(
            location=location,
            message=f"{target!r} is not a local file; libraries are `std` or files in the project.",
            hint="To share words between projects, copy the file in.",
        )
    base = project / target
    candidates = (
        [base]
        if base.suffix in _EXTENSIONS
        else [base.with_name(base.name + e) for e in _EXTENSIONS]
    )
    if library and not _inside(base, project):
        return None, Problem(
            location=location,
            message=f"{target!r} is outside the project; libraries must be files in the project.",
        )
    for candidate in candidates:
        if candidate.is_file():
            return candidate, None
    looked = " or ".join(_shown(c, project) for c in candidates)
    return None, Problem(
        location=location,
        message=f"{target!r} does not exist (looked for {looked}).",
        hint=_similar_file(base, project),
    )


def load_reachable(
    root: Path | Iterable[Path], project: Path | None = None
) -> tuple[dict[Path, LoadedFile], list[Problem]]:
    """Load `root` (one file or several) and every file it reaches through use, agent,
    user, run and controls.

    Paths in references are read from `project` (default: the working folder).
    Each file is loaded once, however often it is reached, so cycles end. Problems
    from every file are collected: files that fail to load, references to missing
    files (at the place they are written) and references to the wrong kind of file.
    """
    project = (project or Path.cwd()).resolve()
    loaded: dict[Path, LoadedFile] = {}
    problems: list[Problem] = []
    seen: set[Path] = set()
    roots = [root] if isinstance(root, Path) else list(root)
    queue: list[tuple[Path, Reference | None]] = [(r.resolve(), None) for r in roots]
    while queue:
        path, reference = queue.pop(0)
        if path in seen:
            if reference is not None and path in loaded:
                problems += _wrong_kind(reference, loaded[path], project)
            continue
        seen.add(path)
        found, file_problems = load_files([path])
        problems += file_problems
        if path not in found:
            continue
        loaded[path] = found[path]
        if reference is not None:
            problems += _wrong_kind(reference, found[path], project)
        for ref in references(found[path]):
            target, problem = resolve(ref, project)
            if problem is not None:
                problems.append(problem)
            elif target is not None:
                queue.append((target.resolve(), ref))
    return loaded, problems


def _wrong_kind(reference: Reference, target: LoadedFile, project: Path) -> list[Problem]:
    if target.kind == reference.kind:
        return []
    return [
        Problem(
            location=reference.location,
            message=f"{_shown(target.path, project)} is {_a(target.kind)} file, "
            f"but {reference.keyword!r} needs {_a(reference.kind)} file.",
        )
    ]


def _a(kind: str) -> str:
    return f"an {kind}" if kind[0] in "aeiou" else f"a {kind}"


def _inside(path: Path, project: Path) -> bool:
    try:
        path.resolve().relative_to(project)
    except ValueError:
        return False
    return True


def _shown(path: Path, project: Path) -> str:
    try:
        return str(path.resolve().relative_to(project))
    except ValueError:
        return str(path)


def _similar_file(base: Path, project: Path) -> str | None:
    """`Did you mean ...?` naming a YAML file next to where the missing one would be."""
    folder = base.parent
    if not folder.is_dir():
        return None
    stems = {p.stem: p for p in folder.iterdir() if p.suffix in _EXTENSIONS}
    match = suggest(base.stem if base.suffix in _EXTENSIONS else base.name, stems)
    if match is None:
        return None
    written = _shown(stems[match], project).removesuffix(stems[match].suffix)
    return f"Did you mean {written!r}?"
