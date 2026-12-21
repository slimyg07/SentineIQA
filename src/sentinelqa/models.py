"""Normalized data model shared by every SentinelQA stage."""
from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import Any, ClassVar


class Outcome(str, enum.Enum):
    """Final state of one test case.

    ERROR means the test could not run properly (fixture/setup/teardown problem),
    which is a different signal from FAILED (the assertion or code under test was wrong).
    """

    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"
    SKIPPED = "skipped"


@dataclass(frozen=True, slots=True)
class FailureDetail:
    message: str
    stacktrace: str = ""
    exception_type: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "message": self.message,
            "stacktrace": self.stacktrace,
            "exception_type": self.exception_type,
        }


@dataclass(frozen=True, slots=True)
class TestResult:
    __test__: ClassVar[bool] = False  # stop pytest trying to collect this class

    suite: str
    classname: str
    name: str
    outcome: Outcome
    duration_s: float = 0.0
    failure: FailureDetail | None = None
    skip_reason: str | None = None
    system_out: str = ""
    system_err: str = ""
    language: str | None = None

    @property
    def test_id(self) -> str:
        return f"{self.classname}::{self.name}" if self.classname else self.name

    def to_dict(self) -> dict[str, Any]:
        return {
            "test_id": self.test_id,
            "suite": self.suite,
            "classname": self.classname,
            "name": self.name,
            "outcome": self.outcome.value,
            "duration_s": self.duration_s,
            "failure": self.failure.to_dict() if self.failure else None,
            "skip_reason": self.skip_reason,
            "system_out": self.system_out,
            "system_err": self.system_err,
            "language": self.language,
        }


@dataclass(frozen=True, slots=True)
class RunSummary:
    total: int
    passed: int
    failed: int
    errors: int
    skipped: int
    duration_s: float

    @property
    def succeeded(self) -> bool:
        """True when nothing failed or errored (skips are not failures)."""
        return self.failed == 0 and self.errors == 0

    @property
    def pass_rate(self) -> float:
        """passed / total, in [0, 1]. An empty run reports 0.0."""
        return self.passed / self.total if self.total else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "passed": self.passed,
            "failed": self.failed,
            "errors": self.errors,
            "skipped": self.skipped,
            "duration_s": round(self.duration_s, 6),
            "pass_rate": round(self.pass_rate, 4),
            "succeeded": self.succeeded,
        }


@dataclass(frozen=True, slots=True)
class ParsedReport:
    results: tuple[TestResult, ...]
    source: str | None = None

    def by_outcome(self, *outcomes: Outcome) -> tuple[TestResult, ...]:
        wanted = set(outcomes)
        return tuple(r for r in self.results if r.outcome in wanted)

    @property
    def passed(self) -> tuple[TestResult, ...]:
        return self.by_outcome(Outcome.PASSED)

    @property
    def failed(self) -> tuple[TestResult, ...]:
        return self.by_outcome(Outcome.FAILED)

    @property
    def errors(self) -> tuple[TestResult, ...]:
        return self.by_outcome(Outcome.ERROR)

    @property
    def skipped(self) -> tuple[TestResult, ...]:
        return self.by_outcome(Outcome.SKIPPED)

    @property
    def failures(self) -> tuple[TestResult, ...]:
        """Everything that needs investigation: FAILED and ERROR."""
        return self.by_outcome(Outcome.FAILED, Outcome.ERROR)

    @property
    def summary(self) -> RunSummary:
        return RunSummary(
            total=len(self.results),
            passed=len(self.passed),
            failed=len(self.failed),
            errors=len(self.errors),
            skipped=len(self.skipped),
            duration_s=sum(r.duration_s for r in self.results),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "summary": self.summary.to_dict(),
            "results": [r.to_dict() for r in self.results],
        }
