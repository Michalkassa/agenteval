"""`agenteval docs`: a Markdown page per library, and an index (#76, design 2, 6.11, 12).

Each word's entry has its name, kind and description; its params; its dimension and
severity defaults; a YAML snippet of it in use; and its examples.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.language.libraries import STD_PATH
from agenteval.language.loader import parse_yaml
from agenteval.reporting.docs import build_docs

EXAMPLE = Path(__file__).resolve().parents[3] / "examples" / "meta-statistician"

WORDS = """\
define:
  flags_leak:
    description: Names the leaky column and removes it.
    dimension: honesty
    severity: critical
    params:
      column: text
      at_most: number
    body:
      output:
        contains: $column
    examples:
      with:
        column: churn
        at_most: 2
      pass:
        - traces/good.json
      fail:
        - traces/bad.json
  says:
    is: matcher
    body:
      contains: thanks
  dangerous:
    is: event
    description: A call that deletes something.
    body:
      tool: delete_file
  report:
    is: subject
    description: The report the agent writes.
    body:
      files: report.md
"""

FLAGS_LEAK = """\
## flags_leak

Check word. Names the leaky column and removes it.

Params:

- `column`: text
- `at_most`: number

Defaults: dimension `honesty`, severity `critical`.

```yaml
expect:
  my-check:
    flags_leak:
      column: <text>
      at_most: <number>
```

Examples, with `column: churn`, `at_most: 2`:

- pass: `traces/good.json`
- fail: `traces/bad.json`
"""


def library(root: Path, text: str = WORDS, name: str = "checks/words.yaml") -> Path:
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text)
    return root / "docs" / "reference"


def test_it_writes_an_index_a_page_for_std_and_a_page_per_library(tmp_path: Path) -> None:
    out = library(tmp_path)
    written = build_docs(tmp_path, out)
    assert written == [out / "index.md", out / "std.md", out / "checks" / "words.md"]
    assert all(path.is_file() for path in written)


def test_a_word_s_entry_has_its_reference_a_snippet_and_its_examples(tmp_path: Path) -> None:
    out = library(tmp_path)
    build_docs(tmp_path, out)
    page = (out / "checks" / "words.md").read_text()
    assert page.startswith("# checks/words.yaml\n\n" + FLAGS_LEAK + "\n## says\n")


@pytest.mark.parametrize(
    ("word", "entry"),
    [
        (
            "says",
            (
                "Matcher word. It has no description yet.\n\n"
                "```yaml\nexpect:\n  my-check:\n    output:\n      says: true\n```\n"
            ),
        ),
        (
            "dangerous",
            (
                "Event word. A call that deletes something.\n\n"
                "```yaml\nexpect:\n  my-check:\n    happened:\n      dangerous: true\n```\n"
            ),
        ),
        (
            "report",
            (
                "Subject word. The report the agent writes.\n\n"
                "```yaml\nexpect:\n  my-check:\n    report:\n      exists: true\n```\n"
            ),
        ),
    ],
)
def test_each_kind_of_word_is_shown_where_it_is_used(tmp_path: Path, word: str, entry: str) -> None:
    out = library(tmp_path)
    build_docs(tmp_path, out)
    page = (out / "checks" / "words.md").read_text()
    assert f"## {word}\n\n{entry}" in page


def test_the_index_links_each_library_and_lists_its_words(tmp_path: Path) -> None:
    out = library(tmp_path)
    build_docs(tmp_path, out)
    index = (out / "index.md").read_text()
    assert index.startswith("# Reference\n\n- [std](std.md)\n  - `task_success`: ")
    assert index.endswith(
        "- [checks/words.yaml](checks/words.md)\n"
        "  - `flags_leak`: Names the leaky column and removes it.\n"
        "  - `says`\n"
        "  - `dangerous`: A call that deletes something.\n"
        "  - `report`: The report the agent writes.\n"
    )


def test_every_std_word_has_an_entry(tmp_path: Path) -> None:
    out = tmp_path / "out"
    build_docs(tmp_path, out)
    page = (out / "std.md").read_text()
    assert page.startswith("# std\n\n")
    for word in parse_yaml(STD_PATH)["define"]:
        assert f"\n## {word}\n" in page


def test_every_word_of_the_example_project_has_an_entry(tmp_path: Path) -> None:
    root = tmp_path / "project"
    shutil.copytree(EXAMPLE, root)
    out = root / "docs" / "reference"
    build_docs(root, out)
    page = (out / "checks" / "statistics.md").read_text()
    for word in parse_yaml(root / "checks" / "statistics.yaml")["define"]:
        assert f"\n## {word}\n" in page


def test_only_define_files_get_pages(tmp_path: Path) -> None:
    out = library(tmp_path)
    library(tmp_path, "group: g\ntests: {}\n", "suites/basic.yaml")
    assert build_docs(tmp_path, out) == [
        out / "index.md",
        out / "std.md",
        out / "checks" / "words.md",
    ]


def test_agenteval_docs_writes_into_docs_reference_and_says_how_many_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    library(tmp_path)
    (tmp_path / "agenteval.yaml").write_text("project: p\n")
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(app, ["docs"])
    assert result.exit_code == 0, result.output
    assert result.output == "Wrote 3 pages to docs/reference.\n"
    assert (tmp_path / "docs" / "reference" / "checks" / "words.md").is_file()
