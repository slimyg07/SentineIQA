#!/usr/bin/env python3
"""Verify that SentinelQA parses AND classifies the intentionally failing demo suites as designed.

CI runs the demo tests, which are SUPPOSED to fail, then calls this script: it exits 0 only if exactly the
expected tests failed and each was classified into the expected category.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sentinelqa.classification import RuleClassifier
from sentinelqa.exceptions import SentinelQAError
from sentinelqa.models import ParsedReport
from sentinelqa.parsing import parse_junit_file

EXPECTED_CTEST = {
    "demo.assertion_mismatch": "ASSERTION",
    "demo.null_deref_crash": "CRASH",
    "demo.hangs_forever": "TIMEOUT",
}
EXPECTED_PYTEST = {
    "test_assertion_failure_wrong_status_code": "ASSERTION",
    "test_unhandled_exception_in_helper": "APPLICATION_EXCEPTION",
    "test_setup_error_from_broken_fixture": "ENVIRONMENT",
    "test_failure_with_captured_output": "ASSERTION",
}
EXPECTED_PYTEST_COUNTS = {"passed": 1, "failed": 3, "errors": 1, "skipped": 3}


def check(report: ParsedReport, expected: dict[str, str], label: str) -> list[str]:
    problems: list[str] = []
    classifier = RuleClassifier()
    failing = {r.name: r for r in report.failures}
    for name in sorted(set(expected) - set(failing)):
        problems.append(f"{label}: {name} was expected to fail but did not")
    for name in sorted(set(failing) - set(expected)):
        problems.append(f"{label}: unexpected failure {name}")
    for name, want in expected.items():
        if name in failing:
            got = classifier.classify(failing[name])
            if got.category.value != want:
                problems.append(f"{label}: {name} classified {got.category.value} (rule {got.rule_id}), expected {want}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ctest-xml", type=Path)
    parser.add_argument("--pytest-xml", type=Path)
    args = parser.parse_args(argv)
    if not (args.ctest_xml or args.pytest_xml):
        parser.error("give --ctest-xml and/or --pytest-xml")

    problems: list[str] = []
    try:
        if args.ctest_xml:
            problems += check(parse_junit_file(args.ctest_xml, language="cpp"), EXPECTED_CTEST, "ctest")
        if args.pytest_xml:
            report = parse_junit_file(args.pytest_xml, language="python")
            problems += check(report, EXPECTED_PYTEST, "pytest")
            s = report.summary
            actual = {"passed": s.passed, "failed": s.failed, "errors": s.errors, "skipped": s.skipped}
            if actual != EXPECTED_PYTEST_COUNTS:
                problems.append(f"pytest: counts {actual} != expected {EXPECTED_PYTEST_COUNTS}")
    except SentinelQAError as exc:
        print(f"FAILED: could not read report: {exc}", file=sys.stderr)
        return 1

    if problems:
        print("FAILED: SentinelQA did not analyse the demo failures as expected:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    checked = [name for name, value in (("ctest", args.ctest_xml), ("pytest", args.pytest_xml)) if value]
    print(f"OK: demo failures parsed and classified as expected ({', '.join(checked)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
