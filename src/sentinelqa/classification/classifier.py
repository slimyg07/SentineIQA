"""Applies the rules to one failed TestResult. Pure, deterministic, no I/O."""
from __future__ import annotations

from typing import Sequence

from sentinelqa.classification.categories import FailureCategory
from sentinelqa.classification.models import Classification, Evidence
from sentinelqa.classification.rules import DEFAULT_RULES, Rule
from sentinelqa.models import TestResult
from sentinelqa.parsing.junit import NO_MESSAGE_PLACEHOLDER

UNKNOWN_RULE_ID = "UNK-000"
UNKNOWN_CONFIDENCE = 0.2
MAX_EVIDENCE_CHARS = 240
# Huge logs are scanned head + tail only, which bounds worst-case regex time.
MAX_SCAN_CHARS = 200_000


class RuleClassifier:
    def __init__(self, rules: Sequence[Rule] = DEFAULT_RULES) -> None:
        ids = [r.id for r in rules]
        if len(ids) != len(set(ids)):
            raise ValueError("Rule ids must be unique")
        self._rules = tuple(sorted(rules, key=lambda r: (r.priority, r.id)))

    def classify(self, result: TestResult) -> Classification:
        """Classify a FAILED/ERROR result. Raises ValueError for tests that did not fail."""
        if result.failure is None:
            raise ValueError(f"{result.test_id} has no failure to classify (outcome={result.outcome.value})")
        fields = _fields_of(result)

        matches: list[tuple[Rule, tuple[Evidence, ...]]] = []
        for rule in self._rules:
            evidence = _match(rule, fields)
            if evidence:
                matches.append((rule, evidence))

        if not matches:
            first = _first_line(fields["message"])
            evidence = (Evidence("message", _clip(first)),) if first else ()
            return Classification(FailureCategory.UNKNOWN, UNKNOWN_CONFIDENCE, UNKNOWN_RULE_ID, evidence, ())

        winner, evidence = matches[0]
        return Classification(
            category=winner.category,
            confidence=winner.confidence,
            rule_id=winner.id,
            evidence=evidence,
            matched_rule_ids=tuple(rule.id for rule, _ in matches),
        )


def _fields_of(result: TestResult) -> dict[str, str]:
    failure = result.failure
    assert failure is not None
    message = "" if failure.message == NO_MESSAGE_PLACEHOLDER else failure.message
    return {
        "exception_type": failure.exception_type or "",
        "message": message,
        "stacktrace": failure.stacktrace,
        "system_out": result.system_out,
        "system_err": result.system_err,
    }


def _match(rule: Rule, fields: dict[str, str]) -> tuple[Evidence, ...]:
    found: list[Evidence] = []
    structured_exception = bool(fields.get("exception_type"))
    for name in rule.fields:
        if rule.logs_need_no_exception and structured_exception and name in ("system_out", "system_err"):
            continue
        text = _scan_window(fields.get(name, ""))
        hit = rule.pattern.search(text)
        if hit:
            found.append(Evidence(name, _clip(_line_at(text, hit.start()))))
    return tuple(found)


def _scan_window(text: str) -> str:
    if len(text) <= MAX_SCAN_CHARS:
        return text
    half = MAX_SCAN_CHARS // 2
    return text[:half] + "\n" + text[-half:]


def _line_at(text: str, pos: int) -> str:
    start = text.rfind("\n", 0, pos) + 1
    end = text.find("\n", pos)
    return text[start : len(text) if end == -1 else end].strip()


def _first_line(text: str) -> str:
    return next((ln.strip() for ln in text.splitlines() if ln.strip()), "")


def _clip(line: str) -> str:
    return line if len(line) <= MAX_EVIDENCE_CHARS else line[:MAX_EVIDENCE_CHARS] + "..."
