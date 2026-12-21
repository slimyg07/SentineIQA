from __future__ import annotations

from typing import Protocol


class LLMClient(Protocol):
    """Port the analyzer depends on. Implementations raise LLMUnavailableError / LLMResponseError."""

    @property
    def model(self) -> str: ...

    def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> str: ...
