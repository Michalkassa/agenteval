"""Markdown report (design 10).

Sections: summary per setting; results by dimension and group; dev vs held-out;
baseline comparison; cost and speed; judge-human agreement (unconfirmed marked);
coverage; controls; held-out log; run record; worst-run failure examples.
"""

from __future__ import annotations

from pathlib import Path


def build(results: Path, out: Path, baseline: Path | None = None) -> Path:
    raise NotImplementedError
