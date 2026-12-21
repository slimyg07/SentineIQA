from __future__ import annotations

import os

from sentinelqa.analysis.anthropic_client import AnthropicClient
from sentinelqa.analysis.client import LLMClient
from sentinelqa.analysis.gemini_client import GeminiClient, _load_dotenv


def make_llm(choice: str, model: str | None = None) -> LLMClient | None:
    """choice: 'none' | 'gemini' | 'anthropic' | 'auto'."""
    _load_dotenv()

    if choice == "none":
        return None
    if choice == "gemini":
        return GeminiClient(model=model)
    if choice == "anthropic":
        return AnthropicClient(model=model)
    if choice == "auto":
        if os.environ.get("GEMINI_API_KEY"):
            return GeminiClient(model=model)
        if os.environ.get("ANTHROPIC_API_KEY"):
            return AnthropicClient(model=model)
        return None
    raise ValueError(f"Unknown LLM choice: {choice!r}")
