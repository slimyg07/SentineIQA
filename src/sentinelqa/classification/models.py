from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sentinelqa.classification.categories import FailureCategory


@dataclass(frozen=True, slots=True)
class Evidence:
    """One observed line of text that triggered a rule. `field` says where it was found."""

    field: str
    text: str

    def to_dict(self) -> dict[str, str]:
        return {"field": self.field, "text": self.text}


@dataclass(frozen=True, slots=True)
class Classification:
    category: FailureCategory
    confidence: float
    rule_id: str
    evidence: tuple[Evidence, ...]
    matched_rule_ids: tuple[str, ...]  # winner first, then every lower-priority rule that also matched

    @property
    def secondary_signals(self) -> tuple[str, ...]:
        return self.matched_rule_ids[1:]

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category.value,
            "confidence": self.confidence,
            "rule_id": self.rule_id,
            "matched_rule_ids": list(self.matched_rule_ids),
            "evidence": [e.to_dict() for e in self.evidence],
        }
