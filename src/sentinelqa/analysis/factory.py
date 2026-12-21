from __future__ import annotations

import os

from sentinelqa.analysis.anthropic_client import AnthropicClient
from sentinelqa.analysis.client import LLMClient


def make_llm(choice: str, model: str | None = None) -> LLMClient | None:
    """choice: 'none' | 'anthropic' | 'auto' (auto = only if ANTHROPIC_API_KEY is set)."""
    if choice == "none" or (choice == "auto" and not os.environ.get("ANTHROPIC_API_KEY")):
        return None
    return AnthropicClient(model=model)
