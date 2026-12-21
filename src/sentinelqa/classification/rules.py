"""Deterministic classification rules.

Evaluation model
  * Every rule is checked; the matching rule with the lowest `priority` number wins.
  * Lower-priority matches are kept as secondary signals (visible to humans and the LLM).
  * Rules that look only at stdout/stderr ("log-only") have low confidence and the
    highest priority numbers, because logs routinely mention words like "timeout"
    in tests that failed for an unrelated reason.

Priority bands
    5  typed assertion     10  dependency     20  timeout      30  native crash
   38  C++ exception text  40  assertion text 50  environment  60  application exception
   70+ log-only, weak signals
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from sentinelqa.classification.categories import FailureCategory as C

EXC, MSG, STACK, OUT, ERR = "exception_type", "message", "stacktrace", "system_out", "system_err"
STRUCTURED = (EXC, MSG, STACK)
LOGS = (OUT, ERR)


@dataclass(frozen=True, slots=True)
class Rule:
    id: str
    category: C
    priority: int
    confidence: float
    description: str
    pattern: re.Pattern[str]
    fields: tuple[str, ...]
    # Native-framework signatures (gtest output, crash text...) in raw stdout/stderr are only trusted when the failure
    # has no structured exception: a failure that already carries a Python exception type is explained by it, and
    # application logs routinely contain look-alike text.
    logs_need_no_exception: bool = False


def _rule(
    id: str, category: C, priority: int, confidence: float, description: str,
    pattern: str, fields: tuple[str, ...], *, ignore_case: bool = False, logs_need_no_exception: bool = False,
) -> Rule:
    flags = re.MULTILINE | (re.IGNORECASE if ignore_case else 0)
    return Rule(id, category, priority, confidence, description, re.compile(pattern, flags), fields, logs_need_no_exception)


_DEP = (
    r"\b(?:ModuleNotFoundError|No module named|DLL load failed|error while loading shared libraries"
    r"|cannot open shared object file|DistributionNotFound|VersionConflict|0xC0000135|STATUS_DLL_NOT_FOUND)\b"
)
_ENV_NET = (
    r"\b(?:ConnectionRefusedError|ConnectionResetError|ConnectionAbortedError|ConnectionError"
    r"|BrokenPipeError|ECONNREFUSED|ECONNRESET|ENETUNREACH|EHOSTUNREACH)\b"
    r"|connection (?:refused|reset|aborted)|name or service not known|getaddrinfo failed"
    r"|temporary failure in name resolution|network is unreachable|no route to host"
    r"|certificate verify failed|database (?:is )?unavailable|service unavailable"
)
_ENV_RES = (
    r"\b(?:EMFILE|ENFILE|FileNotFoundError|PermissionError|IsADirectoryError|NotADirectoryError|MemoryError"
    r"|ENOENT|EACCES|ENOSPC|EADDRINUSE)\b"
    r"|no such file or directory|permission denied|too many open files|no space left on device|address already in use"
    r"|\bNoCredentialsError\b|unable to locate credentials|read-only file system|environment variable \S+ (?:is )?(?:not set|missing|undefined)"
    r"|command not found"
)
_TIMEOUT_STRONG = (
    r"\b(?:TimeoutError|TimeoutExpired|TimeoutException|ReadTimeout|ConnectTimeout|socket\.timeout)\b"
    r"|\btimed out\b|deadline exceeded|\bTimeout\s*>\s*[\d.]+\s*s\b|^\s*Timeout\s*$"
)

# Deliberately NOT matched: bare "aborted", "access violation" or "core dumped" in prose. Applications use those words
# ("Transaction aborted", "Access violation: user lacks permission", requests' "Connection aborted"), so they are
# only accepted in the forms real crash reporters print.
_CRASH = (
    r"\b(?:SIGSEGV|SIGABRT|SIGBUS|SIGILL|SIGFPE)\b|segmentation fault|\bsegfault\b|\(core dumped\)"
    r"|0xC0000005|0xC00000FD|0xC0000374|0xC0000409|\baccess violation (?:reading|writing|executing)\b"
    r"|stack smashing detected|double free or corruption|free\(\): invalid|munmap_chunk\(\)|malloc\(\): "
    r"|AddressSanitizer|Invalid (?:read|write) of size \d+"
    r"|terminate called (?:after throwing|without an active exception)|\bchild aborted\b"
    r"|Fatal Python error|worker '[^']*' crashed while running|^Aborted$"
)

DEFAULT_RULES: tuple[Rule, ...] = (
    _rule("AST-001", C.ASSERTION, 5, 0.95, "Exception type is AssertionError",
          r"^(?:[\w.]+\.)?AssertionError$", (EXC,)),
    _rule("APP-003", C.APPLICATION_EXCEPTION, 9, 0.90, "Circular import: a code bug that looks like a dependency problem",
          r"partially initialized module|most likely due to a circular import", STRUCTURED, ignore_case=True),
    _rule("DEP-001", C.DEPENDENCY, 10, 0.95, "Missing module, DLL or shared library",
          _DEP, STRUCTURED, ignore_case=True),
    _rule("DEP-002", C.DEPENDENCY, 11, 0.80, "Import failure",
          r"\b(?:ImportError|cannot import name)\b", STRUCTURED, ignore_case=True),
    _rule("TMO-001", C.TIMEOUT, 20, 0.95, "Timeout exception or explicit timeout message",
          _TIMEOUT_STRONG, STRUCTURED, ignore_case=True),
    _rule("CRS-001", C.CRASH, 30, 0.95, "Native crash signature",
          _CRASH, (MSG, STACK, OUT, ERR), ignore_case=True, logs_need_no_exception=True),
    _rule("APP-002", C.APPLICATION_EXCEPTION, 38, 0.65, "C++ exception surfaced by the test framework",
          r"C\+\+ exception with description|[Uu]nhandled [Ee]xception"
          r"|\bstd::(?:runtime_error|logic_error|exception|bad_alloc|out_of_range|invalid_argument|length_error|bad_function_call)\b",
          (MSG, OUT, ERR), logs_need_no_exception=True),
    _rule("AST-002", C.ASSERTION, 40, 0.85, "pytest-style assert failure text",
          r"^(?:E\s+)?assert\b", (MSG, STACK), ignore_case=True),
    _rule("AST-003", C.ASSERTION, 41, 0.85, "Native test framework assertion output (GoogleTest/Catch2/assert.h)",
          r"\bExpected equality of these values\b|\bDeath test:|\bWhich is:|\b(?:EXPECT|ASSERT)_[A-Z_]+\b"
          r"|^Value of: |^Expected: \(|\bactual: [^\n]+ vs |\bThe difference between \S+ and \S+ is\b"
          r"|\berror: in \"[^\"]*\": (?:critical )?check\b"
          r"|\bREQUIRE(?:_THAT)?\(|\bCHECK(?:_THAT)?\(|\bwith expansion:|\bAssertion failed\b",
          (MSG, STACK, OUT, ERR), logs_need_no_exception=True),
    _rule("AST-004", C.ASSERTION, 42, 0.80, "Explicit test failure (pytest.fail, DID NOT RAISE)",
          r"^(?:E\s+)?Failed:", (MSG, STACK)),
    _rule("ENV-001", C.ENVIRONMENT, 50, 0.90, "Network or backing-service problem",
          _ENV_NET, STRUCTURED, ignore_case=True),
    _rule("ENV-002", C.ENVIRONMENT, 51, 0.80, "Filesystem, permission or resource problem",
          _ENV_RES, STRUCTURED, ignore_case=True),
    _rule("APP-001", C.APPLICATION_EXCEPTION, 60, 0.70, "Unhandled exception raised by the code under test",
          r"(?:^|\s)(?:[\w.]+\.)?(?!AssertionError\b)(?:[A-Z]\w*(?:Error|Exception|Warning)"
          r"|StopIteration|StopAsyncIteration|KeyboardInterrupt|GeneratorExit|SystemExit)(?::|$)", STRUCTURED),
    # --- log-only, weak signals: only decide when nothing structured matched ---------
    _rule("DEP-003", C.DEPENDENCY, 70, 0.60, "Dependency problem mentioned only in logs",
          _DEP, LOGS, ignore_case=True),
    _rule("TMO-002", C.TIMEOUT, 71, 0.50, "Timeout mentioned only in logs",
          r"\btimed out\b|\btimeout\b|deadline exceeded", LOGS, ignore_case=True),
    _rule("ENV-003", C.ENVIRONMENT, 72, 0.50, "Environment problem mentioned only in logs",
          f"{_ENV_NET}|{_ENV_RES}", LOGS, ignore_case=True),
)
