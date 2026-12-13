"""Loader: parsing with positions and file-kind detection (design 6.2, 14)."""

from __future__ import annotations

from pathlib import Path

import pytest

from agenteval.errors import LoadError
from agenteval.language.grammar import FILE_KINDS
from agenteval.language.loader import (
    detect_kind,
    find_flow_style,
    find_tabs,
    load_file,
    locate,
    parse_yaml,
)

GROUP = """\
group: data-science-agent

tests:
  spots-leak:
    input:
      message: Build a model.
      files:
        - data/attacks.csv
        - data/extra.csv
    expect:
      names-the-leak:
        output:
          contains: ban_window_requests
"""


def write(tmp_path: Path, text: str, name: str = "f.yaml") -> Path:
    path = tmp_path / name
    path.write_text(text)
    return path


def test_every_node_has_a_position(tmp_path: Path) -> None:
    path = write(tmp_path, GROUP)
    raw = parse_yaml(path)

    def walk(node: object, node_path: tuple[str | int, ...]) -> None:
        if node_path:
            loc = locate(raw, node_path, path)
            assert loc.line >= 1 and loc.column >= 1
            lines = GROUP.splitlines()
            # the location points at the key or item text itself
            assert lines[loc.line - 1][loc.column - 1 :].startswith(str(node_path[-1])) or (
                isinstance(node_path[-1], int)
            )
        if isinstance(node, dict):
            for key, value in node.items():
                walk(value, (*node_path, key))
        elif isinstance(node, list):
            for i, value in enumerate(node):
                walk(value, (*node_path, i))

    walk(raw, ())


@pytest.mark.parametrize(
    "node_path,line,column",
    [
        (("group",), 1, 1),
        (("tests",), 3, 1),
        (("tests", "spots-leak"), 4, 3),
        (("tests", "spots-leak", "input", "files", 1), 9, 11),
        (("tests", "spots-leak", "expect", "names-the-leak", "output", "contains"), 13, 11),
    ],
)
def test_locate(tmp_path: Path, node_path: tuple, line: int, column: int) -> None:
    path = write(tmp_path, GROUP)
    loc = locate(parse_yaml(path), node_path, path)
    assert (loc.file, loc.line, loc.column) == (path, line, column)
    assert loc.field == ".".join(str(p) for p in node_path)


def test_locate_missing_node_falls_back_to_deepest_parent(tmp_path: Path) -> None:
    path = write(tmp_path, GROUP)
    loc = locate(parse_yaml(path), ("tests", "spots-leak", "nope", "deeper"), path)
    assert (loc.line, loc.column) == (4, 3)
    assert loc.field == "tests.spots-leak.nope.deeper"


def test_loaded_file_locate(tmp_path: Path) -> None:
    loaded = load_file(write(tmp_path, GROUP))
    assert loaded.locate(("tests", "spots-leak", "input")).line == 5


@pytest.mark.parametrize("kind", FILE_KINDS)
def test_each_kind_is_detected(kind: str) -> None:
    assert detect_kind({kind: "x", "other": 1}) == kind


def test_kind_comes_from_first_key_only() -> None:
    assert detect_kind({"define": {}, "group": "x"}) == "define"


def test_unknown_first_key(tmp_path: Path) -> None:
    path = write(tmp_path, "suite: x\ntests: {}\n")
    with pytest.raises(LoadError) as info:
        detect_kind(parse_yaml(path), path)
    [problem] = info.value.problems
    assert "'suite'" in problem.message
    assert problem.hint is not None
    for kind in FILE_KINDS:
        assert f"'{kind}'" in problem.hint
    assert (problem.location.file, problem.location.line, problem.location.column) == (path, 1, 1)


@pytest.mark.parametrize(
    "text,what", [("", "empty"), ("# only a comment\n", "empty"), ("- a\n- b\n", "list")]
)
def test_missing_first_key(tmp_path: Path, text: str, what: str) -> None:
    path = write(tmp_path, text)
    with pytest.raises(LoadError) as info:
        load_file(path)
    [problem] = info.value.problems
    assert what in problem.message
    assert problem.location.file == path
    assert problem.hint is not None and "'workflow'" in problem.hint


def test_syntax_error_has_position(tmp_path: Path) -> None:
    path = write(tmp_path, 'group: g\ntests:\n  t:\n    input: "unclosed\n')
    with pytest.raises(LoadError) as info:
        parse_yaml(path)
    [problem] = info.value.problems
    assert problem.location.file == path
    assert problem.location.line >= 4


def test_duplicate_key_is_an_error(tmp_path: Path) -> None:
    path = write(tmp_path, "group: g\ngroup: h\n")
    with pytest.raises(LoadError) as info:
        parse_yaml(path)
    [problem] = info.value.problems
    assert problem.location.line == 2
    assert "duplicate" in problem.message


# Style rules (design 6.1): flow style and tabs.

FLOW = """\
group: g
tests:
  t:
    input:
      files: [a.csv, b.csv]
      options: {x: 1, y: [1, 2]}
    expect: {}
    steps:
      - {a: 1}
"""


def test_flow_style_is_reported_at_the_bracket(tmp_path: Path) -> None:
    path = write(tmp_path, FLOW)
    problems = find_flow_style(parse_yaml(path), path)
    found = [(p.location.field, p.location.line, p.location.column) for p in problems]
    assert found == [
        ("tests.t.input.files", 5, 14),
        ("tests.t.input.options", 6, 16),  # the inner [1, 2] is not reported again
        ("tests.t.expect", 7, 13),
        ("tests.t.steps.0", 9, 9),
    ]
    lines = FLOW.splitlines()
    for _, line, column in found:
        assert lines[line - 1][column - 1] in "{["


def test_flow_style_suggests_block_rewrite(tmp_path: Path) -> None:
    path = write(tmp_path, FLOW)
    hints = {p.location.field: p.hint for p in find_flow_style(parse_yaml(path), path)}
    assert hints["tests.t.input.files"] == (
        "write it in block style:\n  files:\n    - a.csv\n    - b.csv"
    )
    assert hints["tests.t.input.options"] == (
        "write it in block style:\n  options:\n    x: 1\n    y:\n      - 1\n      - 2"
    )
    assert hints["tests.t.steps.0"] == "write it in block style:\n  - a: 1"
    assert "empty mapping" in next(
        p.message
        for p in find_flow_style(parse_yaml(path), path)
        if p.location.field == "tests.t.expect"
    )


def test_block_style_has_no_problems(tmp_path: Path) -> None:
    assert find_flow_style(parse_yaml(write(tmp_path, GROUP))) == []


def test_flow_style_whole_file(tmp_path: Path) -> None:
    path = write(tmp_path, "{group: g, tests: {}}\n")
    with pytest.raises(LoadError) as info:
        load_file(path)
    [problem] = info.value.problems
    assert (problem.location.line, problem.location.column) == (1, 1)
    assert problem.hint is not None and "group: g" in problem.hint


def test_load_file_reports_flow_and_first_key_together(tmp_path: Path) -> None:
    path = write(tmp_path, "suite: x\nfiles: [a]\n")
    with pytest.raises(LoadError) as info:
        load_file(path)
    messages = [p.message for p in info.value.problems]
    assert len(messages) == 2
    assert "'suite'" in messages[0] and "brackets" in messages[1]


def test_tabs_in_indentation(tmp_path: Path) -> None:
    path = write(tmp_path, "group: g\ntests:\n\tt:\n\t\tinput: hi\n")
    with pytest.raises(LoadError) as info:
        load_file(path)
    problems = info.value.problems
    assert [(p.location.line, p.location.column) for p in problems] == [(3, 1), (4, 1)]
    assert all("two spaces" in p.message for p in problems)
    assert all("indentation" in p.message for p in problems)


def test_tab_inside_a_line(tmp_path: Path) -> None:
    [problem] = find_tabs('group: g\nname: "a\tb"\n', tmp_path / "f.yaml")
    assert (problem.location.line, problem.location.column) == (2, 9)
    assert "two spaces" in problem.message


def test_no_tabs() -> None:
    assert find_tabs(GROUP) == []
