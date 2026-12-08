"""Library resolution for `use:` (design 6.11).

Supported entries:
  - std                                  built-in judges for the ten dimensions
  - checks/statistics.yaml               a file in the project, from the project folder
  - file: checks/shared.yaml / as: safety   prefixed as safety.<word>

Libraries are always local: nothing is fetched over the network. Paths are found
the way `loader.resolve` finds every reference (design 6.2); this module turns the
definitions in those files into the words in scope.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from agenteval.errors import Location, Problem, suggest
from agenteval.language.loader import (
    STD,
    STD_PATH,
    LoadedFile,
    Reference,
    _shown,
    _wrong_kind,
    load_files,
    resolve,
)
from agenteval.language.positions import NodePath
from agenteval.language.schema.common import UseEntry, UseFile
from agenteval.language.schema.define import DefineFile, Definition


@dataclass(frozen=True)
class Word:
    """One word in scope, and where it comes from."""

    name: str  # as tests write it: `only_after_approval`, or `safety.only_after_approval`
    definition: Definition
    library: Path  # the `define:` file
    location: Location  # where the word is defined in that file
    prefix: str | None = None  # the `as:` of the library it came through

    @property
    def defined_as(self) -> str:
        """The name in its own library, without the prefix."""
        return self.name.removeprefix(f"{self.prefix}.") if self.prefix else self.name

    @property
    def source(self) -> Path | str:
        """The library as people know it: `std`, or the file's path."""
        return STD if self.library == STD_PATH else self.library


class Vocabulary:
    """All words visible in a scope, keyed by the name tests write (with `as:` prefixes)."""

    def __init__(self, words: dict[str, Word] | None = None):
        self.words: dict[str, Word] = dict(words or {})

    def lookup(self, name: str) -> Definition | None:
        word = self.words.get(name)
        return word.definition if word else None

    def known(self) -> dict[str, Path | str]:
        """Every word with its library, for `errors.unknown_word`."""
        return {name: word.source for name, word in self.words.items()}

    def suggest(self, name: str) -> str | None:
        """Closest known word, for 'Did you mean ...?' messages."""
        return suggest(name, self.words)


def resolve_use(
    entries: Sequence[UseEntry],
    where: Callable[[NodePath], Location],
    project: Path,
    loaded: dict[Path, LoadedFile] | None = None,
) -> tuple[Vocabulary, list[Problem]]:
    """The words a `use:` list brings into scope, and every problem with it.

    `where` gives the location of a node under the `use:` list, such as `(0,)` for
    the first entry or `(1, "file")` for the path in a `file:`/`as:` entry. Paths are
    read from `project`. Library files already in `loaded` (keyed by resolved path,
    as `load_reachable` returns them) are not read again; others are loaded and
    added to it.

    Problems: a library that is not `std` or a file in the project (it is never
    fetched), a missing file, a file that is not a `define:` file, the same library
    listed twice under the same name, and a word that two libraries both define.
    """
    cache = loaded if loaded is not None else {}
    words: dict[str, Word] = {}
    problems: list[Problem] = []
    listed: dict[tuple[Path, str | None], int] = {}

    for index, entry in enumerate(entries):
        at: NodePath
        if isinstance(entry, UseFile):
            target, prefix, at = entry.file, entry.as_, (index, "file")
        else:
            target, prefix, at = entry, None, (index,)
        location = where(at)
        reference = Reference(location, "use", target, "define")
        path, problem = resolve(reference, project)
        if problem is not None or path is None:
            problems += [problem] if problem else []
            continue
        path = path.resolve()

        if (path, prefix) in listed:
            problems.append(
                Problem(
                    location=location,
                    message=f"{target!r} is already listed in this `use:` "
                    f"(entry {listed[path, prefix] + 1}).",
                    hint="Remove one of them.",
                )
            )
            continue
        listed[path, prefix] = index

        library, file_problems = _load(path, cache)
        problems += file_problems
        if library is None:
            continue
        if not isinstance(library.model, DefineFile):
            problems += _wrong_kind(reference, library, project)
            continue

        for name, definition in library.model.define.items():
            word = Word(
                name=f"{prefix}.{name}" if prefix else name,
                definition=definition,
                library=path,
                location=library.locate(("define", name)),
                prefix=prefix,
            )
            other = words.get(word.name)
            if other is not None:
                problems.append(_clash(word, other, location, project))
                continue
            words[word.name] = word
    return Vocabulary(words), problems


def _load(path: Path, cache: dict[Path, LoadedFile]) -> tuple[LoadedFile | None, list[Problem]]:
    if path in cache:
        return cache[path], []
    found, problems = load_files([path])
    cache.update(found)
    return found.get(path), problems


def _clash(word: Word, other: Word, location: Location, project: Path) -> Problem:
    def shown(w: Word) -> str:
        return w.source if isinstance(w.source, str) else _shown(w.source, project)

    return Problem(
        location=location,
        message=f"{word.name!r} is defined in both {shown(other)} and {shown(word)}.",
        hint="Use one of them with a prefix: `file:` and `as:`, then write `<as>.<word>`.",
    )
