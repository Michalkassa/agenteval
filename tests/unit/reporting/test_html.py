"""The static HTML report: the Markdown report as one page that opens offline (design 10)."""

from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

import pytest

from agenteval.reporting import html

VOID = {"meta", "br", "hr", "wbr", "col"}

REPORT = """# 20261209-quick

3 runs, 1 setting.

## Summary

| Setting | Pass rate |
| --- | --- |
| default | 67% (21%–94%) |

## Failure examples

### `basic/leak#1` (default)

- polite: **fail**: too rude
- names-the-leak: pass: ok

Trace: [traces/basic%2Fleak%231.jsonl](traces/basic%252Fleak%25231.jsonl)
"""


class Page(HTMLParser):
    """Every element in document order, as (tag, attributes, text); fails on unbalanced tags."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.found: list[tuple[str, dict[str, str | None], list[str]]] = []
        self.open: list[int] = []
        self.feed(text)
        self.close()
        assert not self.open, f"never closed: {[self.found[i][0] for i in self.open]}"

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.found.append((tag, dict(attrs), []))
        if tag not in VOID:
            self.open.append(len(self.found) - 1)

    def handle_endtag(self, tag: str) -> None:
        assert self.open and self.found[self.open[-1]][0] == tag, f"unexpected </{tag}>"
        self.open.pop()

    def handle_data(self, data: str) -> None:
        for i in self.open:
            self.found[i][2].append(data)

    def tags(self) -> list[str]:
        return [tag for tag, _, _ in self.found]

    def texts(self, tag: str) -> list[str]:
        return ["".join(text).strip() for name, _, text in self.found if name == tag]

    def attrs(self, tag: str) -> list[dict[str, str | None]]:
        return [attrs for name, attrs, _ in self.found if name == tag]


def page(markdown: str) -> Page:
    return Page(html.to_html(markdown))


def test_the_page_holds_the_headings_paragraphs_and_lists() -> None:
    found = page(REPORT)
    assert found.texts("h1") == ["20261209-quick"]
    assert found.texts("h2") == ["Summary", "Failure examples"]
    assert found.texts("h3") == ["basic/leak#1 (default)"]
    assert found.texts("p") == ["3 runs, 1 setting.", "Trace: traces/basic%2Fleak%231.jsonl"]
    items = [text for text in found.texts("li") if ": " in text]  # the nav may be a list too
    assert items == ["polite: fail: too rude", "names-the-leak: pass: ok"]
    assert "basic/leak#1" in found.texts("code")
    assert "fail" in found.texts("strong")


def test_the_document_declares_its_type_charset_and_title() -> None:
    text = html.to_html("# a <b> & c\n\nNo runs were saved.\n")
    assert text.startswith("<!DOCTYPE html>")
    assert {"charset": "utf-8"} in Page(text).attrs("meta")
    assert Page(text).texts("title") == ["a <b> & c"]


def test_a_table_has_a_header_row_and_no_separator_row() -> None:
    found = page("# r\n\n| Check | Passed |\n| --- | --- |\n| polite | 3 |\n| short | 1 |\n")
    assert found.texts("th") == ["Check", "Passed"]
    assert found.texts("td") == ["polite", "3", "short", "1"]
    assert (found.tags().count("thead"), found.tags().count("tr")) == (1, 3)


def test_a_table_may_have_an_empty_header() -> None:
    found = page("# r\n\n| | |\n| --- | --- |\n| model | q8 |\n")
    assert (found.texts("th"), found.texts("td")) == (["", ""], ["model", "q8"])


def test_an_escaped_pipe_in_a_cell_is_a_pipe() -> None:
    found = page("# r\n\n| A | B |\n| --- | --- |\n| x \\| y | `p\\|q` |\n")
    assert found.texts("td") == ["x | y", "p|q"]


@pytest.mark.parametrize("hostile", ["<script>alert(1)</script>", "</li></ul><b>&amp; &", "a < b"])
def test_agent_text_shows_as_text_everywhere(hostile: str) -> None:
    text = (
        f"# r\n\n## {hostile}\n\n{hostile}\n\n- `{hostile}`: **{hostile}**\n\n"
        f"| {hostile} |\n| --- |\n| {hostile} |\n\n[{hostile}](traces/a.jsonl)\n"
    )
    found = page(text)
    assert "script" not in found.tags() and "b" not in found.tags()
    for tag in ("h2", "p", "code", "strong", "th", "td"):
        assert hostile in found.texts(tag), tag
    assert found.texts("a").count(hostile) == 2  # the nav link and the trace link


def test_nothing_is_interpreted_inside_a_code_span() -> None:
    found = page("# r\n\n`**x** [y](traces/z.jsonl)`\n")
    assert found.texts("code") == ["**x** [y](traces/z.jsonl)"]
    assert not {"strong", "a"} & set(found.tags())


def test_a_relative_link_keeps_its_percent_encoding() -> None:
    assert page(REPORT).attrs("a")[-1]["href"] == "traces/basic%252Fleak%25231.jsonl"


def test_a_quote_in_a_link_stays_in_its_href() -> None:
    [link] = page('# r\n\n[t](traces/a"onclick="x&amp;.jsonl)\n').attrs("a")
    assert link["href"] == 'traces/a"onclick="x&amp;.jsonl'
    assert "onclick" not in link


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert",
        "JavaScript:alert",
        "http://evil.example/x",
        "data:text/html,x",
        "//evil.example/x",
    ],
)
def test_a_link_that_is_not_relative_stays_plain_text(url: str) -> None:
    found = page(f"# r\n\nSee [here]({url}).\n")
    assert "a" not in found.tags()
    assert found.texts("p") == [f"See [here]({url})."]


def test_the_nav_links_to_every_section_in_order() -> None:
    names = ["Summary", "Checks: a b", "Checks: a-b", "Checks: a b", "Checks: a b 2", "!", "<é>"]
    found = page("# r\n\n" + "\n\n".join(f"## {name}\n\ntext" for name in names) + "\n")
    ids = [str(attrs.get("id") or "") for attrs in found.attrs("h2")]
    assert len(set(ids)) == len(names) and all(ids)
    assert not any(c.isspace() for i in ids for c in i)
    assert [unquote(str(attrs["href"])) for attrs in found.attrs("a")] == [f"#{i}" for i in ids]
    assert found.texts("a") == names
    assert found.tags().index("nav") < found.tags().index("h2")


def test_the_page_loads_nothing_and_its_policy_forbids_it() -> None:
    text = html.to_html(REPORT)
    for outside in ("<script", "src=", "<link", "@import", "url("):
        assert outside not in text.lower()
    found = Page(text)
    assert found.tags().count("style") == 1
    [policy] = [m for m in found.attrs("meta") if "http-equiv" in m]
    assert str(policy["http-equiv"]).lower() == "content-security-policy"
    rules = [rule.strip() for rule in str(policy["content"]).split(";") if rule.strip()]
    assert rules == ["default-src 'none'", "style-src 'unsafe-inline'"]


def test_build_writes_the_markdown_file_as_report_html(tmp_path: Path) -> None:
    results = tmp_path / "results"
    results.mkdir()
    markdown = tmp_path / "other.md"
    markdown.write_text(REPORT, encoding="utf-8")
    path = html.build(results, markdown)
    assert path == results / "report.html"
    assert path.read_text(encoding="utf-8") == html.to_html(REPORT)
