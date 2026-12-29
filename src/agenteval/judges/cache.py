"""Judge replies cached by a hash of the prompt and the model (design 6.16, 14).

One JSON line per reply in `results/judge-cache.jsonl`, so judging the same answer again
asks nothing, even after a restart, and any change to the prompt or the model asks
again. Only replies are kept: never the prompt, the settings or the key. A line that
cannot be read is skipped, so that reply is asked for again.
"""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path

CACHE_FILE = "judge-cache.jsonl"  # in the results folder, beside the run folders


def cache_key(prompt: str, model: str) -> str:
    return hashlib.sha256(json.dumps([model, prompt]).encode()).hexdigest()


class ReplyCache:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()  # runs judged at the same time share one cache
        self._replies: dict[str, str] | None = None  # read on first use
        self._ends_mid_line = False  # a torn last line: start the next on a new line

    def get(self, prompt: str, model: str) -> str | None:
        with self._lock:
            return self._load().get(cache_key(prompt, model))

    def put(self, prompt: str, model: str, reply: str) -> None:
        key = cache_key(prompt, model)
        line = json.dumps({"key": key, "model": model, "reply": reply}, ensure_ascii=False)
        with self._lock:
            replies = self._load()
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as file:
                file.write(("\n" if self._ends_mid_line else "") + line + "\n")
            self._ends_mid_line = False
            replies[key] = reply

    def _load(self) -> dict[str, str]:
        if self._replies is None:
            text = self.path.read_text(encoding="utf-8") if self.path.is_file() else ""
            self._ends_mid_line = bool(text) and not text.endswith("\n")
            self._replies = dict(_entries(text))
        return self._replies


def _entries(text: str) -> list[tuple[str, str]]:
    """Each readable line's key and reply."""
    entries = []
    for line in text.split("\n"):  # splitlines() also splits on characters inside a reply
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if isinstance(data, dict):
            key, reply = data.get("key"), data.get("reply")
            if isinstance(key, str) and isinstance(reply, str):
                entries.append((key, reply))
    return entries
