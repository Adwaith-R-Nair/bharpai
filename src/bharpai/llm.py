"""The only door to the model.

One fixed host, one endpoint, the key from the environment and sent in a header.
A reply is JSON or it is an error. Nothing here decides anything: see reader.py
for what the model is asked, and gate.py for why its answer cannot create a claim.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

HOST = "generativelanguage.googleapis.com"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
KEY_ENV = "GEMINI_API_KEY"
MODEL_ENV = "BHARPAI_MODEL"
RETRY_STATUS = {429, 500, 502, 503, 504}


class LlmError(Exception):
    """The model could not be reached or did not return usable JSON."""


@dataclass(frozen=True)
class Reply:
    data: dict[str, Any]
    raw: str
    model: str
    tokens_in: int
    tokens_out: int
    ms: int


def model_name() -> str:
    name = os.environ.get(MODEL_ENV, "").strip() or DEFAULT_MODEL
    if not all(ch.isalnum() or ch in "-._" for ch in name):
        raise LlmError("model name has unexpected characters")
    return name


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        return None


# The key goes to one host. It never follows a redirect and never passes through a proxy.
_OPENER = urllib.request.build_opener(_NoRedirect, urllib.request.ProxyHandler({}))


def _post(url: str, body: bytes, key: str, timeout: float) -> tuple[int, bytes]:
    if not url.startswith(f"https://{HOST}/"):
        raise LlmError("refusing to send the key to another host")
    request = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with _OPENER.open(request, timeout=timeout) as reply:
            return reply.status, reply.read(2_000_000)
    except urllib.error.HTTPError as err:
        return err.code, err.read(4000)


def generate(prompt: str, schema: dict[str, Any], *, timeout: float = 45.0, retries: int = 2,
             max_output_tokens: int = 4096, sleep: Callable[[float], None] = time.sleep,
             post: Callable[[str, bytes, str, float], tuple[int, bytes]] = _post) -> Reply:
    key = os.environ.get(KEY_ENV, "").strip()
    if not key:
        raise LlmError(f"{KEY_ENV} is not set")
    model = model_name()
    url = f"https://{HOST}/v1beta/models/{model}:generateContent"
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema,
                             "temperature": 0, "maxOutputTokens": max_output_tokens},
    }).encode("utf-8")
    started = time.monotonic()
    problem = "no attempt"
    for attempt in range(retries + 1):
        try:
            status, raw = post(url, body, key, timeout)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            status, raw, problem = 0, b"", f"network error: {type(exc).__name__}"
        if status == 200:
            return _parse(raw, model, int((time.monotonic() - started) * 1000))
        if status:
            problem = f"HTTP {status}"
            if status not in RETRY_STATUS:
                break
        if attempt < retries:
            sleep(4.0 * (2 ** attempt))
    raise LlmError(f"model call failed: {problem}")


def _parse(raw: bytes, model: str, ms: int) -> Reply:
    try:
        envelope = json.loads(raw.decode("utf-8"))
        candidate = envelope["candidates"][0]
        text = "".join(part.get("text", "") for part in candidate["content"]["parts"])
        data = json.loads(text)
        json.dumps(data, ensure_ascii=False).encode("utf-8")    # half a character cannot be stored or hashed
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise LlmError("model reply was not the JSON we asked for") from exc
    if not isinstance(data, dict):
        raise LlmError("model reply was not a JSON object")
    usage = envelope.get("usageMetadata", {})
    return Reply(data, text, model, int(usage.get("promptTokenCount", 0)),
                 int(usage.get("candidatesTokenCount", 0)), ms)
