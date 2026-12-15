"""Local review page behind `agenteval review <results>` (design 8, 14).

Shows one run (trace, files, final answer) and each check picked for review in plain
words, but never the automatic verdict or the run's settings. Verdicts go to the review
store. The page is served on this machine only; it answers only requests naming this
machine, and saves only verdicts sent with the token it put in the page.
"""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import cast
from urllib.parse import parse_qs

from agenteval.core.types import Run
from agenteval.review.page import done_page, render_page, script_hash
from agenteval.review.sampler import ReviewItem
from agenteval.review.status import judged, needed, picked
from agenteval.review.store import Verdict, load, save
from agenteval.traces.store import ResultsStore

__all__ = ["make_server", "render_page", "serve", "to_review"]

HOST = "127.0.0.1"
PORT = 8765
MAX_BODY = 64_000  # bytes; one run's verdicts and notes fit easily
TIMEOUT = 10  # seconds a request may stall before it is dropped
# Sec-Fetch-Site values a browser sends for the page itself or a typed address.
OWN_SITE = {"none", "same-origin"}
VERDICTS = {"pass": True, "fail": False}
# Only the page's own script and styles, no frames around it, forms back to itself.
PAGE_POLICY = (
    f"default-src 'none'; script-src '{script_hash()}'; style-src 'unsafe-inline'; "
    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
)


class ReviewServer(ThreadingHTTPServer):
    """The review page's server, bound to a host name and port (never a bytes address)."""

    server_address: tuple[str, int]


def to_review(results: Path, reviewer: str) -> list[ReviewItem]:
    """The picked checks still short of reviewers that `reviewer` has not judged, run by run.

    First come: anyone may take a check until it has as many reviewers as it needs.
    """
    runs = ResultsStore(results).load_runs()
    found = judged(load(results), runs)

    def open_to(run: Run, check: str) -> bool:
        who = found.get((run.id, check), {})
        return reviewer not in who and len(who) < needed(run, check)

    left = [
        ReviewItem(item.run, tuple(c for c in item.checks if open_to(item.run, c)))
        for item in picked(runs)
    ]
    return [item for item in left if item.checks]


def serve(results: Path, reviewer: str, host: str = HOST, port: int = PORT) -> None:
    """Serve the review page until stopped with Ctrl+C."""
    server = make_server(results, reviewer, host, port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def make_server(results: Path, reviewer: str, host: str = HOST, port: int = PORT) -> ReviewServer:
    """The review page for `reviewer`, ready to serve (port 0 picks a free one)."""
    token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        timeout = TIMEOUT

        def do_GET(self) -> None:
            if not self._from_here():
                return self.send_error(403)
            if self.path != "/":
                return self.send_error(404)
            items = to_review(results, reviewer)
            if not items:
                return self._send(done_page())
            # Opened through load_trace, so a held-out run is written to the held-out log.
            run = ResultsStore(results).load_trace(items[0].run.id, who=reviewer)
            self._send(render_page(ReviewItem(run, items[0].checks), token))

        def do_POST(self) -> None:
            if not self._from_here():
                return self.send_error(403)
            if self.path != "/verdict":
                return self.send_error(404)
            length = _length(self.headers.get("Content-Length"))
            if length is None:
                return self.send_error(400)
            if length > MAX_BODY:
                return self.send_error(413)
            text = self.rfile.read(length).decode("utf-8", errors="replace")
            form = parse_qs(text, keep_blank_values=True)
            fields = {key: values[-1] for key, values in form.items()}
            if not secrets.compare_digest(fields.get("token", "").encode(), token.encode()):
                return self.send_error(403)
            verdicts = _verdicts(fields, to_review(results, reviewer), reviewer)
            if verdicts is None:
                return self.send_error(400)
            for verdict in verdicts:
                save(results, verdict)
            self.send_response(303)
            self.send_header("Location", "/")
            self.end_headers()

        def _from_here(self) -> bool:
            """Named this machine, and not sent by another site through the browser (which
            could otherwise open runs, and fill the held-out log, without seeing them)."""
            port = cast(ReviewServer, self.server).server_address[1]
            site = self.headers.get("Sec-Fetch-Site")
            named_here = self.headers.get("Host") in {f"{HOST}:{port}", f"localhost:{port}"}
            return named_here and (site is None or site in OWN_SITE)

        def _send(self, page: str) -> None:
            body = page.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Security-Policy", PAGE_POLICY)
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            pass  # keep the terminal quiet

    return ReviewServer((host, port), Handler)


def _length(header: str | None) -> int | None:
    """The body's length from its header, or None if the header cannot be one."""
    try:
        length = int(header or 0)
    except ValueError:
        return None
    return length if length >= 0 else None


def _verdicts(
    fields: dict[str, str], left: list[ReviewItem], reviewer: str
) -> list[Verdict] | None:
    """The verdicts in a posted form, or None if any is for something not left to review."""
    item = next((i for i in left if i.run.id == fields.get("run")), None)
    if item is None:
        return None
    now = datetime.now(UTC)
    judges = {score.check: score.judged for score in item.run.scores}
    verdicts = []
    for key, value in fields.items():
        if not key.startswith("verdict:"):
            continue
        check = key.removeprefix("verdict:")
        if check not in item.checks or value not in VERDICTS:
            return None
        note = fields.get(f"note:{check}", "")
        passed = VERDICTS[value]
        verdicts.append(
            Verdict(item.run.id, check, reviewer, passed, note, now, judged=judges.get(check, ()))
        )
    return verdicts
