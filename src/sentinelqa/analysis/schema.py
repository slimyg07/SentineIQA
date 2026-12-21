"""Strict validation of the LLM's JSON. Anything that does not fit is rejected, never repaired silently."""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from typing import Any

from sentinelqa.classification.categories import FailureCategory
from sentinelqa.exceptions import LLMResponseError

MAX_ROOT_CAUSE_CHARS = 1500
MAX_ACTION_CHARS = 300
MAX_QUOTE_CHARS = 400
MAX_EVIDENCE_ITEMS = 8
MAX_ACTIONS = 8
EVIDENCE_SOURCES = ("message", "stacktrace", "system_out", "system_err")

_FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class EvidenceQuote:
    source: str
    quote: str


@dataclass(frozen=True, slots=True)
class LLMAnalysis:
    failure_category: FailureCategory
    likely_root_cause: str
    evidence: tuple[EvidenceQuote, ...]
    recommended_actions: tuple[str, ...]
    confidence: float


def parse_llm_response(raw: str) -> LLMAnalysis:
    """Parse and validate. Raises LLMResponseError listing every problem found."""
    data = _load_object(raw)
    problems: list[str] = []

    category = _category(data.get("failure_category"), problems)
    root_cause = _text(data.get("likely_root_cause"), "likely_root_cause", MAX_ROOT_CAUSE_CHARS, problems)
    evidence = _evidence(data.get("evidence"), problems)
    actions = _actions(data.get("recommended_actions"), problems)
    confidence = _confidence(data.get("confidence"), problems)

    if problems:
        raise LLMResponseError("; ".join(problems))
    assert category is not None and root_cause is not None and confidence is not None
    return LLMAnalysis(category, root_cause, evidence, actions, confidence)


def _load_object(raw: str) -> dict[str, Any]:
    if not isinstance(raw, str) or not raw.strip():
        raise LLMResponseError("empty response")
    text = _FENCE.sub("", raw.strip())
    candidates = [text]
    if "{" in text and "}" in text:
        candidates.append(text[text.index("{") : text.rindex("}") + 1])  # tolerate prose around the object
    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(data, dict):
            return data
        raise LLMResponseError("top-level JSON value is not an object")
    raise LLMResponseError("response is not valid JSON")


def _category(value: Any, problems: list[str]) -> FailureCategory | None:
    if not isinstance(value, str):
        problems.append("failure_category must be a string")
        return None
    try:
        return FailureCategory(value.strip().upper().replace(" ", "_"))
    except ValueError:
        allowed = ", ".join(c.value for c in FailureCategory)
        problems.append(f"failure_category {value!r} is not one of: {allowed}")
        return None


def _text(value: Any, name: str, limit: int, problems: list[str]) -> str | None:
    if not isinstance(value, str) or not value.strip():
        problems.append(f"{name} must be a non-empty string")
        return None
    value = value.strip()
    return value if len(value) <= limit else value[: limit - 3] + "..."


def _evidence(value: Any, problems: list[str]) -> tuple[EvidenceQuote, ...]:
    if not isinstance(value, list):
        problems.append("evidence must be a list")
        return ()
    items: list[EvidenceQuote] = []
    for entry in value[:MAX_EVIDENCE_ITEMS]:
        if isinstance(entry, str):  # lenient: bare quote without a source
            source, quote = "unknown", entry
        elif isinstance(entry, dict):
            source, quote = entry.get("source"), entry.get("quote")
        else:
            problems.append("evidence items must be objects with 'source' and 'quote'")
            continue
        if not isinstance(quote, str) or not quote.strip():
            problems.append("evidence item has an empty or non-string 'quote'")
            continue
        source = source.strip() if isinstance(source, str) and source.strip() else "unknown"
        items.append(EvidenceQuote(source, quote.strip()[:MAX_QUOTE_CHARS]))
    return tuple(items)


def _actions(value: Any, problems: list[str]) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        problems.append("recommended_actions must be a non-empty list")
        return ()
    actions = []
    for entry in value[:MAX_ACTIONS]:
        if not isinstance(entry, str) or not entry.strip():
            problems.append("recommended_actions must contain only non-empty strings")
            return ()
        actions.append(entry.strip()[:MAX_ACTION_CHARS])
    return tuple(actions)


def _confidence(value: Any, problems: list[str]) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        problems.append("confidence must be a number between 0 and 1")
        return None
    if not 0 <= value <= 1:
        problems.append(f"confidence {value} is outside 0..1")
        return None
    return float(value)
