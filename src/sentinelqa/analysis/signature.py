"""Stable fingerprint of a failure, so identical failures cost one LLM call, not fifty."""
from __future__ import annotations

import hashlib
import re

from sentinelqa.classification.models import Classification
from sentinelqa.models import TestResult
from sentinelqa.parsing.junit import NO_MESSAGE_PLACEHOLDER

_VOLATILE = (
    (re.compile(r"0x[0-9a-fA-F]+"), "<hex>"),
    (re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"), "<uuid>"),
    (re.compile(r"(?:[A-Za-z]:\\|/)[^\s:'\"]+"), "<path>"),
    (re.compile(r"\d+"), "<n>"),
)


_LOCATION = re.compile(r"([\w.\\/-]+\.(?:py|cpp|cc|cxx|c|hpp|h|js|ts|java|go|rs)):(\d+)")


def _location(result: TestResult) -> str:
    """Where it failed (file:line). Without this, generic messages such as 'assert False' from unrelated tests
    would share one signature, and therefore one (wrong) LLM analysis."""
    failure = result.failure
    assert failure is not None
    deepest = _LOCATION.findall(failure.stacktrace)  # pytest prints the failing frame last
    if deepest:
        path, line = deepest[-1]
    else:
        first = _LOCATION.search(result.system_out) or _LOCATION.search(result.system_err)  # gtest: "file.cc:12: Failure"
        if not first:
            return ""
        path, line = first.groups()
    return f"{path.replace(chr(92), '/').rsplit('/', 1)[-1]}:{line}"


def _failing_statement(result: TestResult) -> str:
    """pytest marks the failing source line with '>' in the traceback; useful when no file:line is printed."""
    failure = result.failure
    assert failure is not None
    lines = [ln[1:].strip() for ln in failure.stacktrace.splitlines() if ln.startswith(">")]
    return " ".join(lines[-1].split())[:160] if lines else ""


def failure_signature(result: TestResult, classification: Classification) -> str:
    failure = result.failure
    if failure is None:
        raise ValueError(f"{result.test_id} has no failure")
    message = "" if failure.message == NO_MESSAGE_PLACEHOLDER else failure.message
    key_line = next((ln.strip() for ln in message.splitlines() if ln.strip()), "")
    if not key_line and classification.evidence:  # e.g. CTest: the useful line is in the logs
        key_line = classification.evidence[0].text
    for pattern, token in _VOLATILE:
        key_line = pattern.sub(token, key_line)
    key = "|".join((classification.category.value, failure.exception_type or "",
                    " ".join(key_line.split())[:200], _location(result), _failing_statement(result)))
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]  # noqa: S324 - fingerprint, not security
