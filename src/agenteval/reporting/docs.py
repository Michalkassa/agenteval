"""`agenteval docs`: reference pages from every library's descriptions and examples.

One Markdown page per library (`std`, and every `define:` file in the project, at its
own path), and `index.md` linking them with each word's one-line description. Each
word's entry gives its kind, description, params, scoring defaults, a snippet of it
in use and its examples (design 2, 6.11).
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

from agenteval.errors import LoadError
from agenteval.language.libraries import STD_PATH
from agenteval.language.loader import LoadedFile, _shown, load_file
from agenteval.language.schema import DefineFile
from agenteval.language.schema.define import Definition
from agenteval.language.validate import discover

STD = "std"
USE = "my-check"  # the name a snippet gives its check


def build_docs(root: Path, out: Path) -> list[Path]:
    """Write the index and one page per library of the project at `root` into `out`.

    Returns the pages written: the index, `std`, then each library in path order. A
    library that can't be loaded is left out; `agenteval validate` reports it.
    """
    root = root.resolve()
    libraries = [(STD, out / "std.md", _define(STD_PATH))]
    for path in discover(root):
        shown = _shown(path, root)
        libraries.append((shown, out / Path(shown).with_suffix(".md"), _define(path)))
    found = [(name, page, model) for name, page, model in libraries if model is not None]

    index = ["# Reference", ""]
    for name, page, model in found:
        index.append(f"- [{name}]({page.relative_to(out).as_posix()})")
        index += [_summary(word, d) for word, d in model.define.items()]
        _write(page, f"# {name}\n\n" + "\n".join(_entry(w, d) for w, d in model.define.items()))
    _write(out / "index.md", "\n".join(index) + "\n")
    return [out / "index.md", *(page for _, page, _ in found)]


def _define(path: Path) -> DefineFile | None:
    try:
        file: LoadedFile = load_file(path)
    except (LoadError, OSError, UnicodeDecodeError):
        return None
    return file.model if isinstance(file.model, DefineFile) else None


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _summary(word: str, definition: Definition) -> str:
    """A word's line in the index."""
    return f"  - `{word}`: {definition.description}" if definition.description else f"  - `{word}`"


def _entry(word: str, definition: Definition) -> str:
    """A word's section of its library's page."""
    description = definition.description or "It has no description yet."
    parts = [f"## {word}", f"{definition.is_.capitalize()} word. {description}"]
    if definition.params:
        parts.append(
            "Params:\n\n" + "\n".join(f"- `{p}`: {t}" for p, t in definition.params.items())
        )
    defaults = [
        f"{key} `{value}`"
        for key, value in (("dimension", definition.dimension), ("severity", definition.severity))
        if value is not None
    ]
    if defaults:
        parts.append(f"Defaults: {', '.join(defaults)}.")
    parts.append("```yaml\n" + "".join(_yaml({"expect": {USE: _in_use(word, definition)}})) + "```")
    if definition.examples is not None:
        parts.append(_examples(definition))
    return "\n\n".join(parts) + "\n"


def _in_use(word: str, definition: Definition) -> dict[str, Any]:
    """The word where it goes in a check, with a placeholder for each param."""
    given: dict[str, Any] | bool = {p: f"<{t}>" for p, t in definition.params.items()} or True
    if definition.is_ == "matcher":
        return {"output": {word: given}}
    if definition.is_ == "event":
        return {"happened": {word: given}}
    if definition.is_ == "subject":
        return {word: {**(given if isinstance(given, dict) else {}), "exists": True}}
    return {word: given}


def _examples(definition: Definition) -> str:
    examples = definition.examples
    assert examples is not None
    given = ", ".join(f"`{key}: {_scalar(value)}`" for key, value in (examples.with_ or {}).items())
    head = f"Examples, with {given}:" if given else "Examples:"
    listed = [f"- pass: `{path}`" for path in examples.pass_]
    listed += [f"- fail: `{path}`" for path in examples.fail]
    return head + "\n\n" + "\n".join(listed)


def _yaml(node: dict[str, Any], indent: int = 0) -> Iterator[str]:
    """Block-style YAML for a snippet: nested maps of plain values."""
    pad = "  " * indent
    for key, value in node.items():
        if isinstance(value, dict):
            yield f"{pad}{key}:\n"
            yield from _yaml(value, indent + 1)
        else:
            yield f"{pad}{key}: {_scalar(value)}\n"


def _scalar(value: Any) -> str:
    return "true" if value is True else "false" if value is False else str(value)
