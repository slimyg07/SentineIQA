"""Rule-based hypotheses used when the LLM is absent or fails. Deliberately generic and hedged."""
from __future__ import annotations

from sentinelqa.analysis.models import Hypothesis
from sentinelqa.classification.categories import FailureCategory as C
from sentinelqa.classification.models import Classification

_TEMPLATES: dict[C, tuple[str, tuple[str, ...]]] = {
    C.ASSERTION: (
        "The code under test produced a result that differs from what the test expects. This may be a "
        "regression in the code, or an expectation in the test that is now outdated.",
        ("Compare the expected and actual values in the assertion output.",
         "Review recent changes to the code under test and to this test.",
         "Re-run the test to rule out flakiness."),
    ),
    C.ENVIRONMENT: (
        "The test appears to have failed because of its surroundings (network, backing service, filesystem, "
        "permissions or resources) rather than the logic under test.",
        ("Check that required services, hosts and paths are reachable from the test environment.",
         "Verify permissions, disk space and required environment variables.",
         "Re-run on a known-good environment to confirm."),
    ),
    C.DEPENDENCY: (
        "A required module, library or version appears to be missing or incompatible in this environment.",
        ("Install or update the missing dependency named in the error.",
         "Compare dependency versions with the lock file or a passing environment.",
         "Rebuild the environment from scratch to rule out drift."),
    ),
    C.TIMEOUT: (
        "An operation or the whole test exceeded its time limit. Possible causes are a hang or deadlock, a "
        "slow or unavailable dependency, or a limit that is too tight for this environment.",
        ("Look for blocking calls or waits in the stack trace and logs.",
         "Check the load and health of services the test depends on.",
         "Re-run to see whether the timeout is intermittent before raising the limit."),
    ),
    C.APPLICATION_EXCEPTION: (
        "The code under test raised an exception that nothing handled. The exception type and stack trace "
        "point to where it started.",
        ("Open the deepest application frame in the stack trace.",
         "Reproduce locally with the same inputs.",
         "Decide whether the code or the test setup should handle this case."),
    ),
    C.CRASH: (
        "The test process terminated abnormally (for example a segmentation fault, abort or access violation), "
        "which usually points to a memory-safety or fatal-error problem in native code.",
        ("Re-run under a debugger or with AddressSanitizer/Valgrind.",
         "Inspect the last output before the crash and any core dump.",
         "Bisect recent native-code changes."),
    ),
    C.UNKNOWN: (
        "No rule recognised this failure, so there is not enough evidence to propose a cause.",
        ("Read the full failure output and stack trace manually.",
         "Add a classification rule if this failure pattern recurs."),
    ),
}
_MAX_FALLBACK_CONFIDENCE = 0.7


def rule_hypothesis(classification: Classification) -> Hypothesis:
    cause, actions = _TEMPLATES[classification.category]
    return Hypothesis(
        likely_root_cause=cause,
        recommended_actions=actions,
        confidence=min(classification.confidence, _MAX_FALLBACK_CONFIDENCE),
        generated_by="rule_templates",
    )


def category_actions(category: C) -> tuple[str, ...]:
    """Generic, hedged next steps for a category (used in aggregate reports)."""
    return _TEMPLATES[category][1]
