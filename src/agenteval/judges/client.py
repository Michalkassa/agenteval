"""Asking the judge model through an OpenAI-compatible server (design 6.16, 14).

One `POST <url>/chat/completions` per judge check, with the prompt as one user message and
temperature 0, and `POST <url>/embeddings` for `similar_to`, using only the standard library. Every failure is a `JudgeError`, which
makes the check an error, never a pass or a fail. The key never appears in an error.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from agenteval.errors import AgentEvalError
from agenteval.language.schema.project import JudgeSettings

TIMEOUT = 120.0  # seconds to wait for the judge's answer
QUOTED = 200  # characters of a server's body quoted in an error
SCHEMES = ("http://", "https://")


class JudgeError(AgentEvalError):
    """The judge model could not be asked, or gave no usable answer."""


def ask(prompt: str, model: str, settings: JudgeSettings, timeout: float = TIMEOUT) -> str:
    """The judge model's reply to `prompt`: the text of its first choice."""
    body: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
    }
    if settings.reasoning_effort is not None:
        body["reasoning_effort"] = settings.reasoning_effort
    text, url, key = _post("chat/completions", body, settings, timeout)
    reply = _reply_text(text)
    if reply is None:
        raise JudgeError(
            f"the judge server at {url} sent no reply text (choices → message → content): "
            f"{_quote(text, key)}"
        )
    return reply


def embed(
    texts: list[str], model: str, settings: JudgeSettings, timeout: float = TIMEOUT
) -> list[list[float]]:
    """One embedding per text, in the order of `texts`."""
    text, url, key = _post("embeddings", {"model": model, "input": texts}, settings, timeout)
    embeddings = _embeddings(text, len(texts))
    if embeddings is None:
        raise JudgeError(
            f"the judge server at {url} sent no embedding for each text (data → embedding): "
            f"{_quote(text, key)}"
        )
    return embeddings


def _post(
    path: str, body: dict[str, Any], settings: JudgeSettings, timeout: float
) -> tuple[str, str, str | None]:
    """The body the server answers `body` with at `<url>/<path>`, the url and the key."""
    url = settings.url.rstrip("/")
    if not url.startswith(SCHEMES):
        raise JudgeError(f"the judge url {url!r} must start with http:// or https://.")
    key = _key(settings.api_key_env)
    headers = {"Content-Type": "application/json"}
    if key is not None:
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(
        f"{url}/{path}", data=json.dumps(body).encode(), headers=headers
    )
    return _send(request, url, key, timeout), url, key


def _key(api_key_env: str | None) -> str | None:
    """The key from the variable `api_key_env` names, if it names one."""
    if api_key_env is None:
        return None
    key = os.environ.get(api_key_env)
    if not key:
        raise JudgeError(
            f"api_key_env names {api_key_env}, but that environment variable is not set."
        )
    return key


def _send(request: urllib.request.Request, url: str, key: str | None, timeout: float) -> str:
    """The body the server answers with, or a `JudgeError` saying why there is none."""
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return str(response.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as failed:
        body = failed.read().decode("utf-8", errors="replace")
        raise JudgeError(
            f"the judge server at {url} answered {failed.code}: {_quote(body, key)}"
        ) from None
    except (TimeoutError, urllib.error.URLError) as failed:
        reason = getattr(failed, "reason", failed)
        if isinstance(reason, TimeoutError):
            raise JudgeError(
                f"the judge server at {url} gave no answer within {timeout:g} seconds."
            ) from None
        raise JudgeError(f"could not reach the judge server at {url}: {reason}") from None


def _reply_text(text: str) -> str | None:
    """`choices[0].message.content` from the server's body, if it is there."""
    try:
        data: Any = json.loads(text)
        content = data["choices"][0]["message"]["content"]
    except (ValueError, LookupError, TypeError):
        return None
    return content if isinstance(content, str) else None


def _embeddings(text: str, count: int) -> list[list[float]] | None:
    """`data[*].embedding` from the server's body, in `index` order, if there is one per text."""
    try:
        data: Any = json.loads(text)
        items = sorted(data["data"], key=lambda item: item["index"])
        embeddings = [item["embedding"] for item in items]
    except (ValueError, LookupError, TypeError):
        return None
    if len(embeddings) != count or not all(_is_vector(e) for e in embeddings):
        return None
    return [[float(x) for x in e] for e in embeddings]


def _is_vector(value: Any) -> bool:
    return isinstance(value, list) and all(
        isinstance(x, int | float) and not isinstance(x, bool) for x in value
    )


def _quote(text: str, key: str | None) -> str:
    """The start of `text`, with the key blanked out wherever it appears."""
    if key:
        text = text.replace(key, "***")
    return text[:QUOTED]
