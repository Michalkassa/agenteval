"""The report as one HTML file that opens offline (design 10, 14).

It is made from `report.md`, so both always hold the same sections. Only the Markdown our
reports use is read: headings, paragraphs, tables, lists, code, bold and links. The text
comes from the agent, so everything is escaped, only relative links are kept, and the
page's own policy lets it load and run nothing.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from html import escape
from pathlib import Path

REPORT = "report.html"
INLINE = re.compile(
    r"`(?P<code>[^`]+)`|\*\*(?P<bold>.+?)\*\*|\[(?P<text>[^\]]*)\]\((?P<href>[^()\s]*)\)"
)
CELL_BREAK = re.compile(r"(?<!\\)\|")
DIVIDER = re.compile(r"\|( ?:?-+:? ?\|)+")
POLICY = "default-src 'none'; style-src 'unsafe-inline'"
STYLE = """
:root { color-scheme: light dark; --line: #8884; --soft: #8881; }
body { font: 16px/1.5 system-ui, sans-serif; max-width: 70rem; margin: 0 auto; padding: 1.5rem; }
h1, h2, h3 { line-height: 1.25; overflow-wrap: anywhere; }
h2 { margin-top: 2.5rem; border-bottom: 1px solid var(--line); padding-bottom: .25rem; }
nav { display: flex; flex-wrap: wrap; gap: .25rem 1rem; }
.table { overflow-x: auto; margin: 1rem 0; }
table { border-collapse: collapse; font-variant-numeric: tabular-nums; }
th, td { text-align: left; padding: .35rem .75rem; border-bottom: 1px solid var(--line); }
thead th { background: var(--soft); }
li { overflow-wrap: anywhere; }
code { background: var(--soft); padding: .1rem .3rem; border-radius: .25rem; }
"""


def build(results: Path, markdown: Path) -> Path:
    """Write `report.html` in the results folder from its Markdown report."""
    out = results / REPORT
    out.write_text(to_html(markdown.read_text(encoding="utf-8")), encoding="utf-8")
    return out


def to_html(markdown: str) -> str:
    lines = markdown.split("\n")
    title = next((line[2:] for line in lines if line.startswith("# ")), "Report")
    body: list[str] = []
    sections: list[tuple[str, str]] = []  # (id, heading) of every `## `
    at = 0
    while at < len(lines):
        line = lines[at]
        end = at + 1
        if line.startswith("## "):
            sections.append((_id(line[3:], {name for name, _ in sections}), line[3:]))
            body.append(f'<h2 id="{sections[-1][0]}">{_inline(line[3:])}</h2>')
        elif line.startswith(("# ", "### ")):
            hashes, _, text = line.partition(" ")
            body.append(f"<h{len(hashes)}>{_inline(text)}</h{len(hashes)}>")
        elif line.startswith("|"):
            end = _while(lines, at, lambda each: each.startswith("|"))
            body.append(_table(lines[at:end]))
        elif line.startswith("- "):
            end = _while(lines, at, lambda each: each.startswith("- "))
            items = "".join(f"<li>{_inline(item[2:])}</li>\n" for item in lines[at:end])
            body.append(f"<ul>\n{items}</ul>")
        elif line.strip():
            end = _while(
                lines, at, lambda each: bool(each.strip()) and not each.startswith(("#", "|", "- "))
            )
            end = max(end, at + 1)
            body.append(f"<p>{_inline(' '.join(lines[at:end]))}</p>")
        at = end
    links = "".join(
        f'<a href="#{name}">{_inline(text, links=False)}</a>\n' for name, text in sections
    )
    first = next((n + 1 for n, part in enumerate(body) if part.startswith("<h1>")), 0)
    body.insert(first, f"<nav>\n{links}</nav>")
    return "\n".join(
        [
            "<!DOCTYPE html>",
            '<html lang="en">',
            "<head>",
            '<meta charset="utf-8">',
            f'<meta http-equiv="Content-Security-Policy" content="{POLICY}">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            f"<title>{escape(title)}</title>",
            f"<style>{STYLE}</style>",
            "</head>",
            "<body>",
            *body,
            "</body>",
            "</html>",
            "",
        ]
    )


def _while(lines: list[str], start: int, belongs: Callable[[str], bool]) -> int:
    """The index after the run of lines from `start` that belong together."""
    end = start
    while end < len(lines) and belongs(lines[end]):
        end += 1
    return end


def _table(lines: list[str]) -> str:
    head, *rows = [_cells(line) for line in lines if not DIVIDER.fullmatch(line.strip())]
    parts = ['<div class="table"><table>', "<thead>", _row(head, "th"), "</thead>", "<tbody>"]
    parts += [_row(row, "td") for row in rows]
    return "\n".join([*parts, "</tbody>", "</table></div>"])


def _cells(line: str) -> list[str]:
    cells = CELL_BREAK.split(line.strip())[1:]
    if cells and not cells[-1].strip():  # what follows the last `|`
        cells = cells[:-1]
    return [cell.strip().replace("\\|", "|") for cell in cells]


def _row(cells: list[str], tag: str) -> str:
    return "<tr>" + "".join(f"<{tag}>{_inline(cell)}</{tag}>" for cell in cells) + "</tr>"


def _inline(text: str, links: bool = True) -> str:
    """Escaped text with its code, bold and relative links."""
    parts = []
    at = 0
    for found in INLINE.finditer(text):
        parts.append(escape(text[at : found.start()]))
        at = found.end()
        if found["code"] is not None:
            parts.append(f"<code>{escape(found['code'])}</code>")
        elif found["bold"] is not None:
            parts.append(f"<strong>{_inline(found['bold'], links)}</strong>")
        elif links and _is_relative(found["href"]):
            parts.append(f'<a href="{escape(found["href"])}">{escape(found["text"])}</a>')
        else:
            parts.append(escape(found[0]))
    return "".join([*parts, escape(text[at:])])


def _is_relative(href: str) -> bool:
    return bool(href) and not href.startswith("/") and ":" not in href and "\\" not in href


def _id(heading: str, taken: set[str]) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-") or "section"
    name, n = slug, 2
    while name in taken:
        name, n = f"{slug}-{n}", n + 1
    return name
