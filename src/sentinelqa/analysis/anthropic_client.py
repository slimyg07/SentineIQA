"""Anthropic Messages API client using only the standard library.

No SDK dependency keeps the install small and lets tests swap the transport. The API
key is read from ANTHROPIC_API_KEY (or passed in) and is never included in errors.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Callable, Mapping

from sentinelqa.exceptions import LLMResponseError, LLMUnavailableError

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"
DEFAULT_MODEL = "claude-sonnet-5-5"  # override with --model / SENTINELQA_MODEL if your account differs

Transport = Callable[[str, Mapping[str, str], bytes, float], tuple[int, bytes]]
_RETRYABLE_STATUS = {408, 409, 429}


def _urllib_transport(url: str, headers: Mapping[str, str], body: bytes, timeout: float) -> tuple[int, bytes]:
    request = urllib.request.Request(url, data=body, headers=dict(headers), method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https URL
            return response.status, response.read()
    except urllib.error.HTTPError as exc:  # non-2xx still carries a useful body
        return exc.code, exc.read()


class AnthropicClient:
    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        timeout_s: float = 30.0,
        url: str = API_URL,
        transport: Transport = _urllib_transport,
    ) -> None:
        self._api_key = api_key
        self._model = model or os.environ.get("SENTINELQA_MODEL") or DEFAULT_MODEL
        self._timeout_s = timeout_s
        self._url = url
        self._transport = transport

    @property
    def model(self) -> str:
        return self._model

    def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
        key = self._api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise LLMUnavailableError("ANTHROPIC_API_KEY is not set", retryable=False)

        body = json.dumps({
            "model": self._model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }).encode("utf-8")
        headers = {"content-type": "application/json", "x-api-key": key, "anthropic-version": API_VERSION}

        try:
            status, payload = self._transport(self._url, headers, body, self._timeout_s)
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
            reason = getattr(exc, "reason", None) or exc
            raise LLMUnavailableError(f"network error calling LLM API: {type(exc).__name__}: {reason}") from None

        if status == 200:
            return _extract_text(payload)
        detail = _error_detail(payload)
        if status in (401, 403):
            raise LLMUnavailableError(f"LLM API rejected credentials (HTTP {status})", retryable=False)
        if status in _RETRYABLE_STATUS or status >= 500:
            raise LLMUnavailableError(f"LLM API temporarily unavailable (HTTP {status}){detail}", retryable=True)
        raise LLMUnavailableError(f"LLM API rejected the request (HTTP {status}){detail}", retryable=False)


def _extract_text(payload: bytes) -> str:
    try:
        data = json.loads(payload.decode("utf-8"))
        blocks = data["content"]
        text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")
    except (ValueError, KeyError, TypeError, AttributeError, UnicodeDecodeError):
        raise LLMResponseError("LLM API returned a malformed response envelope") from None
    if not text.strip():
        raise LLMResponseError("LLM API returned no text content")
    return text


def _error_detail(payload: bytes) -> str:
    try:
        message = json.loads(payload.decode("utf-8"))["error"]["message"]
        return f": {str(message)[:200]}"
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        return ""
