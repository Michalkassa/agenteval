"""Resolving `use:` libraries into the words in scope (design 6.11)."""

from __future__ import annotations

import socket
from pathlib import Path

import pytest

from agenteval.errors import LoadError, Location
from agenteval.language.libraries import Vocabulary, resolve_use
from agenteval.language.loader import STD_PATH, LoadedFile, load_file, load_reachable
from agenteval.language.positions import NodePath
from agenteval.language.schema import GroupSpec

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "meta-statistician"


def word(name: str) -> str:
    return f"  {name}:\n    body:\n      output:\n        exists: true\n"


def project(tmp_path: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return tmp_path


def suite(root: Path, use: str) -> tuple[Vocabulary, list[str], LoadedFile]:
    """Write a suite with this `use:` block, resolve it, and return the messages."""
    path = root / "suites" / "s.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"group: s\nuse:\n{use}")
    loaded = load_file(path)
    assert isinstance(loaded.model, GroupSpec)

    def where(at: NodePath) -> Location:
        return loaded.locate(("use", *at))

    vocab, problems = resolve_use(loaded.model.use or [], where, root)
    shown = [f"{p.location.line}:{p.location.column} {p.message} {p.hint or ''}" for p in problems]
    return vocab, shown, loaded


def test_std_and_local_files_bring_their_words(tmp_path: Path) -> None:
    root = project(tmp_path, {"checks/a.yaml": "define:\n" + word("mine")})
    vocab, problems, _ = suite(root, "  - std\n  - checks/a\n")
    assert problems == []
    assert "task_success" in vocab.words and "mine" in vocab.words
    assert vocab.words["task_success"].source == "std"
    assert vocab.words["mine"].library == (root / "checks/a.yaml").resolve()
    assert vocab.words["mine"].location.line == 2
    assert vocab.known()["task_success"] == "std"
    assert vocab.lookup("mine") is vocab.words["mine"].definition


def test_as_prefixes_every_word(tmp_path: Path) -> None:
    root = project(tmp_path, {"checks/safety.yaml": "define:\n" + word("only_after_approval")})
    vocab, problems, _ = suite(root, "  - file: checks/safety.yaml\n    as: safety\n")
    assert problems == []
    assert list(vocab.words) == ["safety.only_after_approval"]
    found = vocab.words["safety.only_after_approval"]
    assert found.prefix == "safety" and found.defined_as == "only_after_approval"


def test_a_prefix_is_one_name(tmp_path: Path) -> None:
    project(tmp_path, {"checks/a.yaml": "define:\n" + word("w")})
    with pytest.raises(LoadError) as exc:
        suite(tmp_path, "  - file: checks/a.yaml\n    as: my.safety\n")
    problem = exc.value.problems[0]
    assert (problem.location.line, problem.location.column) == (4, 5)
    assert problem.message == "'my.safety' is not in the right form for 'as'."
    assert problem.hint == "Write one name without dots or spaces, such as safety."


def test_missing_library_is_reported_where_it_is_listed(tmp_path: Path) -> None:
    root = project(tmp_path, {"checks/statistics.yaml": "define:\n" + word("w")})
    _, problems, _ = suite(root, "  - std\n  - checks/statistcs.yaml\n")
    assert problems == [
        (
            "4:5 'checks/statistcs.yaml' does not exist (looked for checks/statistcs.yaml). "
            "Did you mean 'checks/statistics'?"
        )
    ]


def test_missing_file_in_long_form_points_at_the_path(tmp_path: Path) -> None:
    _, problems, _ = suite(tmp_path, "  - file: checks/nope\n    as: x\n")
    assert len(problems) == 1 and problems[0].startswith("3:5 'checks/nope' does not exist")


@pytest.mark.parametrize(
    "entry",
    ["https://example.com/words.yaml", "github:someone/words", "../outside.yaml"],
)
def test_nothing_is_ever_fetched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entry: str
) -> None:
    def no_network(*args: object, **kwargs: object) -> None:
        raise AssertionError("tried to open a network connection")

    monkeypatch.setattr(socket, "socket", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    root = tmp_path / "project"
    _, problems, _ = suite(root, f"  - {entry}\n")
    assert len(problems) == 1
    assert "not a local file" in problems[0] or "outside the project" in problems[0]


def test_a_library_must_be_a_define_file(tmp_path: Path) -> None:
    root = project(tmp_path, {"agents/a.yaml": "agent: a\nentry: python:m:C\n"})
    _, problems, _ = suite(root, "  - agents/a\n")
    assert problems == ["3:5 agents/a.yaml is an agent file, but 'use' needs a define file. "]


def test_a_broken_library_reports_its_own_problems(tmp_path: Path) -> None:
    root = project(tmp_path, {"checks/a.yaml": "define:\n  w:\n    is: nothing\n"})
    vocab, problems, _ = suite(root, "  - checks/a\n")
    assert vocab.words == {} and len(problems) >= 1


def test_two_libraries_defining_one_word_clash(tmp_path: Path) -> None:
    root = project(
        tmp_path,
        {
            "checks/a.yaml": "define:\n" + word("w") + word("x"),
            "checks/b.yaml": "define:\n" + word("w"),
        },
    )
    vocab, problems, _ = suite(root, "  - checks/a\n  - checks/b\n")
    assert problems == [
        (
            "4:5 'w' is defined in both checks/a.yaml and checks/b.yaml. "
            "Use one of them with a prefix: `file:` and `as:`, then write `<as>.<word>`."
        )
    ]
    assert vocab.words["w"].library.name == "a.yaml" and "x" in vocab.words


def test_a_prefix_settles_the_clash(tmp_path: Path) -> None:
    root = project(
        tmp_path,
        {"checks/a.yaml": "define:\n" + word("w"), "checks/b.yaml": "define:\n" + word("w")},
    )
    vocab, problems, _ = suite(root, "  - checks/a\n  - file: checks/b\n    as: b\n")
    assert problems == [] and set(vocab.words) == {"w", "b.w"}


def test_a_local_word_clashing_with_std_is_reported(tmp_path: Path) -> None:
    root = project(tmp_path, {"checks/a.yaml": "define:\n" + word("task_success")})
    _, problems, _ = suite(root, "  - std\n  - checks/a\n")
    assert len(problems) == 1 and "defined in both std and checks/a.yaml" in problems[0]


def test_the_same_library_twice_is_reported(tmp_path: Path) -> None:
    root = project(tmp_path, {"checks/a.yaml": "define:\n" + word("w")})
    _vocab, problems, _ = suite(root, "  - checks/a\n  - checks/a.yaml\n")
    assert problems == [
        "4:5 'checks/a.yaml' is already listed in this `use:` (entry 1). Remove one of them."
    ]
    _, problems, _ = suite(root, "  - checks/a\n  - file: checks/a\n    as: again\n")
    assert problems == []


def test_files_already_loaded_are_not_read_again(tmp_path: Path) -> None:
    root = project(tmp_path, {"checks/a.yaml": "define:\n" + word("w")})
    library = (root / "checks/a.yaml").resolve()
    loaded = {library: load_file(library)}
    (root / "checks/a.yaml").write_text("not: a define file\n")  # would fail if read again
    path = root / "s.yaml"
    path.write_text("group: s\nuse:\n  - checks/a\n")
    owner = load_file(path)
    assert isinstance(owner.model, GroupSpec)
    vocab, problems = resolve_use(
        owner.model.use or [], lambda at: owner.locate(("use", *at)), root, loaded
    )
    assert problems == [] and "w" in vocab.words


def test_example_suite_resolves_with_the_files_load_reachable_found() -> None:
    files, problems = load_reachable(EXAMPLE / "workflows" / "quick.yaml", EXAMPLE)
    assert problems == []
    owner = files[(EXAMPLE / "suites" / "meta-statistician-basic.yaml").resolve()]
    assert isinstance(owner.model, GroupSpec)
    vocab, problems = resolve_use(
        owner.model.use or [], lambda at: owner.locate(("use", *at)), EXAMPLE, files
    )
    assert problems == []
    assert {"mentions", "dropped", "flags_leak"} <= set(vocab.words)
    assert vocab.suggest("flag_leak") == "flags_leak"
    assert STD_PATH not in files  # the example does not use std
