"""The HTML of the blind review page (design 8).

Built from what a reviewer may see: the test's message, the trace, the final files and
the agent's answer, and each check in plain words. Scores, settings and the run record
are never read here. Everything from the run is escaped, so it shows as text.
"""

from __future__ import annotations

import base64
import hashlib
import json
from html import escape

from agenteval.core.types import Run, Step
from agenteval.review.sampler import ReviewItem

STYLE = """
body { font: 15px/1.5 system-ui, sans-serif; max-width: 980px; margin: 2em auto; padding: 0 1em;
       color: #1d2330; }
h1 { font-size: 1.3em; } h2 { font-size: 1.05em; margin-top: 1.6em; }
pre { background: #f4f5f8; padding: .7em 1em; border-radius: 6px; white-space: pre-wrap; }
.step { margin: .3em 0; } .who { color: #6b7385; font-size: .85em; }
fieldset { border: 1px solid #d5d9e2; border-radius: 8px; margin: 1em 0; padding: .8em 1em; }
fieldset.current { border-color: #3b6fe0; box-shadow: 0 0 0 2px #3b6fe033; }
.words { white-space: pre-wrap; margin: 0 0 .5em; } .name { color: #6b7385; font-size: .85em; }
textarea { width: 100%; min-height: 2.5em; } kbd { border: 1px solid #ccd; padding: 0 .3em; }
"""

# p / f mark the current check pass or fail and move to the next; n saves and goes on.
KEYS = """
const boxes = [...document.querySelectorAll('fieldset')];
let at = 0;
const show = () => boxes.forEach((b, i) => b.classList.toggle('current', i === at));
document.addEventListener('keydown', (e) => {
  if (e.target.tagName === 'TEXTAREA' || e.metaKey || e.ctrlKey) return;
  const pick = { p: 'pass', f: 'fail' }[e.key];
  if (pick && boxes[at]) {
    boxes[at].querySelector(`input[value="${pick}"]`).checked = true;
    at = Math.min(at + 1, boxes.length - 1); show();
  } else if (e.key === 'n') { document.forms[0].submit(); }
});
show();
"""


def script_hash() -> str:
    """The page's script as a Content-Security-Policy source, so only it can run."""
    digest = hashlib.sha256(KEYS.encode()).digest()
    return "sha256-" + base64.b64encode(digest).decode()


def render_page(item: ReviewItem, token: str) -> str:
    """The page for one run and the checks on it left to review."""
    run = item.run
    checks = "".join(_check(run, name) for name in item.checks)
    body = (
        f"<h1>Review: {escape(run.test.id)}</h1>"
        f"<h2>The task</h2><pre>{escape(run.test.message or '')}</pre>"
        f"<h2>What happened</h2>{''.join(_step(step) for step in run.trace)}"
        f"<h2>Final answer</h2><pre>{escape(_answer(run))}</pre>"
        f"<h2>Files at the end</h2>{_files(run)}"
        "<h2>Checks</h2>"
        "<p>Judge each check from the run alone. <kbd>p</kbd> pass, <kbd>f</kbd> fail, "
        "<kbd>n</kbd> save and go to the next run. A check left blank is asked again later.</p>"
        '<form method="post" action="/verdict">'
        f'<input type="hidden" name="token" value="{escape(token)}">'
        f'<input type="hidden" name="run" value="{escape(run.id)}">'
        f'{checks}<button type="submit">Save and next</button></form>'
        f"<script>{KEYS}</script>"
    )
    return _document(body)


def done_page() -> str:
    return _document("<h1>Nothing left to review</h1><p>Every picked check has a verdict.</p>")


def _document(body: str) -> str:
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f"<title>agenteval review</title><style>{STYLE}</style></head><body>{body}</body></html>"
    )


def _check(run: Run, name: str) -> str:
    words = run.test.descriptions.get(name, name)
    field = escape(name)
    choices = "".join(
        f'<label><input type="radio" name="verdict:{field}" value="{value}"> {label}</label> '
        for value, label in (("pass", "Pass"), ("fail", "Fail"))
    )
    return (
        f'<fieldset><p class="words">{escape(words)}</p>'
        + (f'<p class="name">{field}</p>' if words != name else "")
        + f'{choices}<textarea name="note:{field}" placeholder="Note (optional)"></textarea>'
        "</fieldset>"
    )


def _step(step: Step) -> str:
    if step.type == "tool_call":
        what = f"calls {step.tool}({json.dumps(step.args or {}, ensure_ascii=False)})"
    elif step.type == "tool_result":
        what = f"{step.tool} returned: {step.result if step.result is not None else ''}"
        what += f"\n{step.text}" if step.text else ""
    else:
        what = step.text or ""
    who = f"{step.actor} · {step.type}"
    return (
        f'<div class="step"><span class="who">{escape(who)}</span><pre>{escape(what)}</pre></div>'
    )


def _answer(run: Run) -> str:
    said = [s.text for s in run.trace if s.type == "message" and s.actor == "agent" and s.text]
    return said[-1] if said else "(no answer)"


def _files(run: Run) -> str:
    if not run.files:
        return "<p>(none)</p>"
    shown = []
    for path, content in sorted(run.files.items()):
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            text = f"(binary, {len(content)} bytes)"
        shown.append(f"<p><b>{escape(path)}</b></p><pre>{escape(text)}</pre>")
    return "".join(shown)
