"""Scripted LLM for tests, offline CI and demos. Not a mock of any one provider."""
from __future__ import annotations

from typing import Any, Iterable

from sentinelqa.exceptions import LLMUnavailableError


class FakeLLMClient:
    """Returns (or raises) the scripted items in order and records every call."""

    def __init__(self, responses: Iterable[str | Exception], *, model: str = "fake-model") -> None:
        self._responses = list(responses)
        self._model = model
        self.calls: list[dict[str, Any]] = []

    @property
    def model(self) -> str:
        return self._model

    def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str:
        self.calls.append({"system": system, "user": user, "max_tokens": max_tokens})
        if not self._responses:
            raise LLMUnavailableError("FakeLLMClient has no scripted responses left", retryable=False)
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item
