"""Result model. Facts and hypotheses live in separate fields and are labelled as such in JSON."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sentinelqa.classification.categories import FailureCategory
from sentinelqa.classification.models import Classification

ORIGIN_RULE = "rule_engine"
ORIGIN_LLM_VERIFIED = "llm_quote_verified"

NOTICE_LLM = "AI-generated hypothesis. Not verified against the system under test."
NOTICE_RULES = "Template-based hypothesis derived from the rule category. Not verified against the system under test."


@dataclass(frozen=True, slots=True)
class ObservedFact:
    """Something literally present in the test output (or deterministically derived from it)."""

    source: str  # message | stacktrace | system_out | system_err | exception_type | rule_engine
    text: str
    origin: str  # ORIGIN_RULE or ORIGIN_LLM_VERIFIED (quote found verbatim in the sanitized input)

    def to_dict(self) -> dict[str, str]:
        return {"source": self.source, "text": self.text, "origin": self.origin}


@dataclass(frozen=True, slots=True)
class Hypothesis:
    likely_root_cause: str
    recommended_actions: tuple[str, ...]
    confidence: float
    generated_by: str  # "llm:<model>" or "rule_templates"
    llm_suggested_category: str | None = None  # set when the LLM disagreed with the rules
    unverified_evidence: tuple[str, ...] = ()  # LLM "evidence" quotes NOT found in the input
    unsupported_specifics: tuple[str, ...] = ()  # file names/lines in the root cause that never appear in the input

    @property
    def notice(self) -> str:
        return NOTICE_LLM if self.generated_by.startswith("llm:") else NOTICE_RULES

    def to_dict(self) -> dict[str, Any]:
        return {
            "likely_root_cause": self.likely_root_cause,
            "recommended_actions": list(self.recommended_actions),
            "confidence": round(self.confidence, 2),
            "generated_by": self.generated_by,
            "llm_suggested_category": self.llm_suggested_category,
            "unverified_evidence": list(self.unverified_evidence),
            "unsupported_specifics": list(self.unsupported_specifics),
            "notice": self.notice,
        }


@dataclass(frozen=True, slots=True)
class FailureAnalysis:
    test_id: str
    signature: str
    failure_category: FailureCategory
    category_origin: str  # "rules" or "llm"
    classification: Classification
    observed_facts: tuple[ObservedFact, ...]
    hypothesis: Hypothesis
    analysis_mode: str  # "llm" | "rule_fallback" (LLM tried and failed) | "rule_only" (no LLM configured)
    model: str | None = None
    degraded_reason: str | None = None
    redactions: int = 0
    duplicate_of: str | None = None  # test_id whose analysis was reused (same failure signature)

    def to_dict(self) -> dict[str, Any]:
        return {
            "test_id": self.test_id,
            "signature": self.signature,
            "failure_category": self.failure_category.value,
            "category_origin": self.category_origin,
            "analysis_mode": self.analysis_mode,
            "model": self.model,
            "degraded_reason": self.degraded_reason,
            "duplicate_of": self.duplicate_of,
            "redactions": self.redactions,
            "classification": self.classification.to_dict(),
            "observed_facts": [f.to_dict() for f in self.observed_facts],
            "hypothesis": self.hypothesis.to_dict(),
        }
