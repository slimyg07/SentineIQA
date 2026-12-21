"""Orchestrates: classify (rules) -> sanitize -> ask LLM -> validate -> verify evidence -> merge.

Guarantees
  * Never raises because of the LLM: any failure degrades to a rule-based result.
  * Nothing reaches the LLM (or the report) without passing through the Sanitizer.
  * LLM "evidence" counts as fact only if it appears verbatim in the sanitized input.
  * When the rules are confident they keep the final say on the category.
"""
from __future__ import annotations

import dataclasses
import logging
import re
import time
from dataclasses import dataclass
from typing import Callable

from sentinelqa.analysis.client import LLMClient
from sentinelqa.analysis.fallback import rule_hypothesis
from sentinelqa.analysis.models import (
    ORIGIN_LLM_VERIFIED, ORIGIN_RULE, FailureAnalysis, Hypothesis, ObservedFact,
)
from sentinelqa.analysis.prompts import SYSTEM_PROMPT, build_user_prompt, repair_hint
from sentinelqa.analysis.sanitizer import Sanitizer
from sentinelqa.analysis.schema import LLMAnalysis, parse_llm_response
from sentinelqa.analysis.signature import failure_signature
from sentinelqa.classification import Classification, Evidence, FailureCategory, RuleClassifier
from sentinelqa.exceptions import LLMError, LLMResponseError, LLMUnavailableError
from sentinelqa.models import ParsedReport, TestResult
from sentinelqa.parsing.junit import NO_MESSAGE_PLACEHOLDER

log = logging.getLogger(__name__)

MIN_QUOTE_CHARS = 8  # a 3-letter substring ("ror") is not evidence of anything
UNSUPPORTED_SPECIFICS_CONFIDENCE_CAP = 0.5
FLAG_PREFIX = "[review before running: contains a shell command] "
_RISKY_ACTION = re.compile(
    r"(?i)\b(?:curl|wget)\b[^\n]*\|\s*(?:sudo\s+)?(?:ba|z)?sh\b|\brm\s+-[a-z]*r[a-z]*f?\b|\bsudo\b|\bchmod\s+(?:-R\s+)?[0-7]*7{2}\b"
    r"|\bmkfs\b|\bdd\s+if=|\beval\b|\|\s*(?:ba|z)?sh\b|>\s*/dev/sd|\bgit\s+push\s+(?:-f|--force)\b|\bdrop\s+(?:table|database)\b"
)
_FILE_REF = re.compile(r"([\w.\\/-]+\.(?:py|cpp|cc|cxx|c|hpp|h|js|ts|java|go|rs))(?::(\d+))?")


@dataclass(frozen=True, slots=True)
class AnalyzerConfig:
    rule_authority_threshold: float = 0.85  # rules at/above this keep the final say on category
    max_llm_calls: int = 20                 # cost guard per analyze_report() run
    max_attempts: int = 2                   # 1 try + 1 retry/repair
    retry_backoff_s: float = 1.0
    max_message_chars: int = 1000
    max_stacktrace_chars: int = 4000
    max_log_chars: int = 3000
    max_tokens: int = 1024
    unverified_confidence_cap: float = 0.4  # applied when the LLM cited no verifiable evidence


@dataclass
class _Session:
    llm_calls: int = 0
    disabled_reason: str | None = None  # circuit breaker: stop hammering a dead API


class FailureAnalyzer:
    def __init__(
        self,
        llm: LLMClient | None = None,
        *,
        classifier: RuleClassifier | None = None,
        sanitizer: Sanitizer | None = None,
        config: AnalyzerConfig | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._llm = llm
        self._classifier = classifier or RuleClassifier()
        self._sanitizer = sanitizer or Sanitizer()
        self._config = config or AnalyzerConfig()
        self._sleep = sleep

    # ------------------------------------------------------------------ API
    def analyze_report(self, report: ParsedReport) -> tuple[FailureAnalysis, ...]:
        """Analyze every FAILED/ERROR test; identical failures share one analysis."""
        session = _Session()
        by_signature: dict[str, FailureAnalysis] = {}
        out: list[FailureAnalysis] = []
        for result in report.failures:
            classification = self._classifier.classify(result)
            signature = failure_signature(result, classification)
            first = by_signature.get(signature)
            if first is not None:
                out.append(dataclasses.replace(first, test_id=result.test_id, duplicate_of=first.test_id))
                continue
            analysis = self._analyze(result, classification, signature, session)
            by_signature[signature] = analysis
            out.append(analysis)
        return tuple(out)

    def analyze(self, result: TestResult) -> FailureAnalysis:
        if result.failure is None:
            raise ValueError(f"{result.test_id} did not fail (outcome={result.outcome.value})")
        classification = self._classifier.classify(result)
        return self._analyze(result, classification, failure_signature(result, classification), _Session())

    # ------------------------------------------------------------- internals
    def _analyze(self, result: TestResult, classification: Classification, signature: str,
                 session: _Session) -> FailureAnalysis:
        classification = self._redact_classification(classification)
        material, redactions = self._prepare_material(result)
        facts = self._rule_facts(classification)

        def rules_only(mode: str, reason: str | None) -> FailureAnalysis:
            return FailureAnalysis(
                test_id=result.test_id, signature=signature, failure_category=classification.category,
                category_origin="rules", classification=classification, observed_facts=facts,
                hypothesis=rule_hypothesis(classification), analysis_mode=mode,
                model=None, degraded_reason=reason, redactions=redactions,
            )

        if self._llm is None:
            return rules_only("rule_only", None)
        if session.disabled_reason:
            return rules_only("rule_fallback", session.disabled_reason)
        if session.llm_calls >= self._config.max_llm_calls:
            return rules_only("rule_fallback", f"LLM call budget exhausted ({self._config.max_llm_calls})")

        session.llm_calls += 1
        try:
            parsed = self._query_llm(result, classification, material)
        except LLMUnavailableError as exc:
            session.disabled_reason = f"LLM unavailable: {exc}"
            return rules_only("rule_fallback", session.disabled_reason)
        except LLMResponseError as exc:
            return rules_only("rule_fallback", f"LLM returned an invalid response: {exc}")
        except LLMError as exc:
            return rules_only("rule_fallback", f"LLM error: {exc}")
        except Exception as exc:  # a buggy client must never break the report
            log.exception("Unexpected LLM client failure")
            return rules_only("rule_fallback", f"Unexpected LLM client error: {type(exc).__name__}")

        return self._merge(result, classification, signature, facts, parsed, material, redactions)

    def _query_llm(self, result: TestResult, classification: Classification,
                   material: dict[str, str]) -> LLMAnalysis:
        assert self._llm is not None
        failure = result.failure
        assert failure is not None
        base_prompt = build_user_prompt(
            test_id=self._sanitizer.redact(result.test_id).text,
            language=result.language,
            outcome=result.outcome.value,
            classification=classification,
            evidence_lines=[f"[{e.field}] {self._sanitizer.redact(e.text).text}" for e in classification.evidence],
            material=material,
        )
        prompt, last_error = base_prompt, None
        for attempt in range(1, self._config.max_attempts + 1):
            try:
                raw = self._llm.complete(system=SYSTEM_PROMPT, user=prompt, max_tokens=self._config.max_tokens)
                return parse_llm_response(raw)
            except LLMResponseError as exc:  # one repair attempt with the validation error as feedback
                last_error = exc
                prompt = base_prompt + repair_hint(str(exc))
            except LLMUnavailableError as exc:
                if not exc.retryable or attempt == self._config.max_attempts:
                    raise
                self._sleep(self._config.retry_backoff_s * 2 ** (attempt - 1))
        assert last_error is not None
        raise last_error

    def _merge(self, result: TestResult, classification: Classification, signature: str,
               rule_facts: tuple[ObservedFact, ...], parsed: LLMAnalysis,
               material: dict[str, str], redactions: int) -> FailureAnalysis:
        assert self._llm is not None
        verified, unverified = _verify_evidence(parsed, material)
        facts = _dedupe((*rule_facts, *verified))

        confidence = parsed.confidence
        if not verified:
            confidence = min(confidence, self._config.unverified_confidence_cap)
        unsupported = _unsupported_specifics(parsed.likely_root_cause, material)
        if unsupported:
            confidence = min(confidence, UNSUPPORTED_SPECIFICS_CONFIDENCE_CAP)

        rules_decide = (
            classification.category is not FailureCategory.UNKNOWN
            and classification.confidence >= self._config.rule_authority_threshold
        )
        if rules_decide or parsed.failure_category is classification.category:
            category, origin = classification.category, "rules"
        elif verified:  # the LLM may only override weak rules when it quoted real evidence
            category, origin = parsed.failure_category, "llm"
        else:
            category, origin = classification.category, "rules"
        suggested = parsed.failure_category.value if parsed.failure_category is not category else None

        hypothesis = Hypothesis(
            likely_root_cause=parsed.likely_root_cause,
            recommended_actions=tuple(FLAG_PREFIX + a if _RISKY_ACTION.search(a) else a for a in parsed.recommended_actions),
            confidence=confidence,
            generated_by=f"llm:{self._llm.model}",
            llm_suggested_category=suggested,
            unverified_evidence=tuple(unverified),
            unsupported_specifics=tuple(unsupported),
        )
        return FailureAnalysis(
            test_id=result.test_id, signature=signature, failure_category=category, category_origin=origin,
            classification=classification, observed_facts=facts, hypothesis=hypothesis,
            analysis_mode="llm", model=self._llm.model, degraded_reason=None, redactions=redactions,
        )

    def _prepare_material(self, result: TestResult) -> tuple[dict[str, str], int]:
        failure = result.failure
        assert failure is not None
        cfg = self._config
        message = "" if failure.message == NO_MESSAGE_PLACEHOLDER else failure.message
        raw = (
            ("message", message, cfg.max_message_chars),
            ("stacktrace", failure.stacktrace, cfg.max_stacktrace_chars),
            ("system_out", result.system_out, cfg.max_log_chars),
            ("system_err", result.system_err, cfg.max_log_chars),
        )
        material: dict[str, str] = {}
        redactions = 0
        for name, text, limit in raw:
            clean = self._sanitizer.sanitize(text, max_chars=limit)
            material[name] = clean.text
            redactions += clean.redaction_count
        return material, redactions

    def _redact_classification(self, classification: Classification) -> Classification:
        """Evidence lines are raw log text; they must be clean before they can reach any report or API."""
        cleaned = tuple(Evidence(e.field, self._sanitizer.redact(e.text).text) for e in classification.evidence)
        return dataclasses.replace(classification, evidence=cleaned)

    def _rule_facts(self, classification: Classification) -> tuple[ObservedFact, ...]:
        facts = [ObservedFact(e.field, self._sanitizer.redact(e.text).text, ORIGIN_RULE)
                 for e in classification.evidence]
        facts.append(ObservedFact(
            "rule_engine",
            f"Rule {classification.rule_id} matched: {classification.category.value} "
            f"(confidence {classification.confidence:.2f})",
            ORIGIN_RULE,
        ))
        return tuple(facts)


def _norm(text: str) -> str:
    return " ".join(text.split())


def _verify_evidence(parsed: LLMAnalysis, material: dict[str, str]) -> tuple[list[ObservedFact], list[str]]:
    """Split the model's evidence into quotes that really occur in the input and ones that do not."""
    normalized = {name: _norm(text) for name, text in material.items()}
    verified: list[ObservedFact] = []
    unverified: list[str] = []
    for item in parsed.evidence:
        quote = _norm(item.quote)
        if len(quote) < MIN_QUOTE_CHARS:
            unverified.append(item.quote)
            continue
        # Claimed source first, then the rest: a real quote with a wrong label is still real evidence,
        # and the fact records where the text was actually found.
        sources = [item.source, *normalized] if item.source in normalized else list(normalized)
        match = next((s for s in sources if quote in normalized[s]), None)
        if match is None:
            unverified.append(item.quote)
        else:
            verified.append(ObservedFact(match, quote, ORIGIN_LLM_VERIFIED))
    return verified, unverified


def _unsupported_specifics(root_cause: str, material: dict[str, str]) -> list[str]:
    """File names / line numbers the model mentions that appear nowhere in the material it was given."""
    haystack = " ".join(material.values()).replace("\\", "/").casefold()
    missing: list[str] = []
    for path, line in _FILE_REF.findall(root_cause):
        name = path.replace("\\", "/").rsplit("/", 1)[-1].casefold()
        found = name in haystack and (not line or f":{line}" in haystack or f"line {line}" in haystack)
        reference = f"{path}:{line}" if line else path
        if not found and reference not in missing:
            missing.append(reference)
    return missing


def _dedupe(facts: tuple[ObservedFact, ...]) -> tuple[ObservedFact, ...]:
    seen: set[tuple[str, str]] = set()
    out = []
    for fact in facts:
        key = (fact.source, _norm(fact.text))
        if key not in seen:
            seen.add(key)
            out.append(fact)
    return tuple(out)
