"""Tests for the deterministic failure classifier (rules, priorities, evidence, edge cases)."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from sentinelqa.classification import DEFAULT_RULES, FailureCategory, Rule, RuleClassifier
from sentinelqa.classification.classifier import MAX_EVIDENCE_CHARS, MAX_SCAN_CHARS
from sentinelqa.models import FailureDetail, Outcome, TestResult
from sentinelqa.parsing import parse_junit_file
from sentinelqa.parsing.junit import NO_MESSAGE_PLACEHOLDER

C = FailureCategory
FIXTURES = Path(__file__).parent / "fixtures"


def make_result(message="", stack="", exc=None, out="", err="", outcome=Outcome.FAILED) -> TestResult:
    return TestResult(
        suite="s", classname="mod", name="test_x", outcome=outcome,
        failure=FailureDetail(message=message, stacktrace=stack, exception_type=exc),
        system_out=out, system_err=err,
    )


@pytest.fixture(scope="module")
def classifier() -> RuleClassifier:
    return RuleClassifier()


# --------------------------------------------------------------------------- #
# One scenario per rule: (kwargs for make_result, expected category, expected rule id)
# --------------------------------------------------------------------------- #
SCENARIOS = [
    # assertions
    pytest.param(dict(exc="AssertionError", message="assert 1 == 2"), C.ASSERTION, "AST-001", id="assertion-typed"),
    pytest.param(dict(exc="builtins.AssertionError", message="x"), C.ASSERTION, "AST-001", id="assertion-qualified-type"),
    pytest.param(dict(message="assert 201 == 200"), C.ASSERTION, "AST-002", id="assertion-message-only"),
    pytest.param(dict(stack="    def t():\n>       x()\nE       assert 3 == 4"), C.ASSERTION, "AST-002", id="assertion-stack-E-line"),
    pytest.param(dict(out="Expected equality of these values:\n  a\n    Which is: 1"), C.ASSERTION, "AST-003", id="gtest-expected-equality"),
    pytest.param(dict(out="tests.cpp:12: FAILED:\n  REQUIRE( x == 3 )\nwith expansion:\n  2 == 3"), C.ASSERTION, "AST-003", id="catch2-require"),
    pytest.param(dict(err="Assertion failed: (ptr != NULL), file a.c, line 4"), C.ASSERTION, "AST-003", id="assert-h"),
    # dependencies
    pytest.param(dict(exc="ModuleNotFoundError", message="ModuleNotFoundError: No module named 'requests'"), C.DEPENDENCY, "DEP-001", id="module-not-found"),
    pytest.param(dict(exc="ImportError", message="ImportError: DLL load failed while importing _ssl"), C.DEPENDENCY, "DEP-001", id="windows-dll"),
    pytest.param(dict(exc="ImportError", message="ImportError: cannot import name 'x' from 'y'"), C.DEPENDENCY, "DEP-002", id="cannot-import-name"),
    pytest.param(dict(out="./app: error while loading shared libraries: libfoo.so.1"), C.DEPENDENCY, "DEP-003", id="shared-lib-only-in-logs"),
    # timeouts
    pytest.param(dict(exc="TimeoutError", message="TimeoutError: operation took too long"), C.TIMEOUT, "TMO-001", id="timeout-error"),
    pytest.param(dict(exc="Failed", message="Failed: Timeout >5.0s"), C.TIMEOUT, "TMO-001", id="pytest-timeout-plugin"),
    pytest.param(dict(message="Timeout"), C.TIMEOUT, "TMO-001", id="ctest-bare-timeout"),
    pytest.param(dict(exc="TimeoutExpired", message="Command 'x' timed out after 30 seconds"), C.TIMEOUT, "TMO-001", id="subprocess-timeout"),
    pytest.param(dict(out="worker pool timed out waiting for job"), C.TIMEOUT, "TMO-002", id="timeout-only-in-logs"),
    # crashes
    pytest.param(dict(out="loading...\nSegmentation fault (core dumped)"), C.CRASH, "CRS-001", id="segfault"),
    pytest.param(dict(err="Fatal: Access violation at 0xC0000005"), C.CRASH, "CRS-001", id="windows-access-violation"),
    pytest.param(dict(err="Program received signal SIGABRT"), C.CRASH, "CRS-001", id="sigabrt"),
    pytest.param(dict(message="***Exception: SegFault"), C.CRASH, "CRS-001", id="ctest-segfault-name"),
    pytest.param(dict(message="***Exception: Child aborted"), C.CRASH, "CRS-001", id="ctest-child-aborted"),
    pytest.param(dict(err="terminate called after throwing an instance of 'std::bad_alloc'"), C.CRASH, "CRS-001", id="uncaught-cpp-terminate"),
    # environment
    pytest.param(dict(exc="ConnectionRefusedError", message="ConnectionRefusedError: [Errno 111] Connection refused"), C.ENVIRONMENT, "ENV-001", id="connection-refused"),
    pytest.param(dict(exc="requests.exceptions.ConnectionError", message="HTTPSConnectionPool: max retries"), C.ENVIRONMENT, "ENV-001", id="requests-connection-error"),
    pytest.param(dict(message="socket.gaierror: Name or service not known"), C.ENVIRONMENT, "ENV-001", id="dns-failure"),
    pytest.param(dict(exc="RuntimeError", message='failed on setup with "RuntimeError: database unavailable"'), C.ENVIRONMENT, "ENV-001", id="service-unavailable-in-setup"),
    pytest.param(dict(exc="FileNotFoundError", message="FileNotFoundError: [Errno 2] No such file or directory: 'data.csv'"), C.ENVIRONMENT, "ENV-002", id="file-not-found"),
    pytest.param(dict(exc="PermissionError", message="PermissionError: [Errno 13] Permission denied"), C.ENVIRONMENT, "ENV-002", id="permission-denied"),
    pytest.param(dict(exc="OSError", message="OSError: [Errno 28] No space left on device"), C.ENVIRONMENT, "ENV-002", id="disk-full"),
    pytest.param(dict(err="could not bind: Address already in use"), C.ENVIRONMENT, "ENV-003", id="environment-only-in-logs"),
    # application exceptions
    pytest.param(dict(exc="ZeroDivisionError", message="ZeroDivisionError: division by zero"), C.APPLICATION_EXCEPTION, "APP-001", id="zero-division"),
    pytest.param(dict(exc="KeyError", message="KeyError: 'id'"), C.APPLICATION_EXCEPTION, "APP-001", id="key-error"),
    pytest.param(dict(exc="mylib.errors.InvoiceError", message="InvoiceError: bad total"), C.APPLICATION_EXCEPTION, "APP-001", id="custom-exception"),
    pytest.param(dict(stack="E       ValueError: bad input"), C.APPLICATION_EXCEPTION, "APP-001", id="exception-only-in-stack"),
    pytest.param(dict(out='unknown file: Failure\nC++ exception with description "bad value" thrown in the test body.'), C.APPLICATION_EXCEPTION, "APP-002", id="gtest-cpp-exception"),
    # added after the independent review
    pytest.param(dict(message="Failed: DID NOT RAISE <class 'ValueError'>"), C.ASSERTION, "AST-004", id="pytest-did-not-raise"),
    pytest.param(dict(message="Failed: expected the cache to be warm"), C.ASSERTION, "AST-004", id="pytest-fail-explicit"),
    pytest.param(dict(exc="ImportError", message="ImportError: cannot import name 'User' from partially initialized module 'app.models' (most likely due to a circular import)"), C.APPLICATION_EXCEPTION, "APP-003", id="circular-import-is-a-code-bug"),
    pytest.param(dict(out="a_test.cc:20: Failure\nValue of: ptr != nullptr\n  Actual: false\nExpected: true"), C.ASSERTION, "AST-003", id="gtest-expect-true"),
    pytest.param(dict(out="a_test.cc:30: Failure\nExpected: (a) < (b), actual: 5 vs 3"), C.ASSERTION, "AST-003", id="gtest-expect-lt"),
    pytest.param(dict(out='a.cpp(15): error: in "suite/test_add": check add(1,2) == 4 has failed [3 != 4]'), C.ASSERTION, "AST-003", id="boost-test"),
    pytest.param(dict(message="Exit code 0xc0000135"), C.DEPENDENCY, "DEP-001", id="windows-dll-not-found-exit-code"),
    pytest.param(dict(exc="botocore.exceptions.NoCredentialsError", message="botocore.exceptions.NoCredentialsError: Unable to locate credentials"), C.ENVIRONMENT, "ENV-002", id="missing-cloud-credentials"),
    pytest.param(dict(exc="OSError", message="OSError: [Errno 24] Too many open files"), C.ENVIRONMENT, "ENV-002", id="too-many-open-files"),
    pytest.param(dict(message="worker 'gw0' crashed while running 'tests/test_x.py::test_y'"), C.CRASH, "CRS-001", id="xdist-worker-crash"),
    pytest.param(dict(err="==99== Invalid read of size 4"), C.CRASH, "CRS-001", id="valgrind-invalid-read"),
    pytest.param(dict(err="munmap_chunk(): invalid pointer"), C.CRASH, "CRS-001", id="glibc-heap-corruption"),
    pytest.param(dict(message="Process exited with code 0xC0000374"), C.CRASH, "CRS-001", id="windows-heap-corruption"),
    pytest.param(dict(exc="StopIteration", message="StopIteration"), C.APPLICATION_EXCEPTION, "APP-001", id="builtin-exception-without-error-suffix"),
    # nothing recognisable
    pytest.param(dict(message="something odd happened"), C.UNKNOWN, "UNK-000", id="unknown-message"),
    pytest.param(dict(), C.UNKNOWN, "UNK-000", id="unknown-empty"),
]


@pytest.mark.parametrize(("fields", "category", "rule_id"), SCENARIOS)
def test_each_rule_classifies_its_scenario(classifier, fields, category, rule_id):
    result = classifier.classify(make_result(**fields))
    assert (result.category, result.rule_id) == (category, rule_id)
    assert result.matched_rule_ids == ((rule_id,) + result.secondary_signals if rule_id != "UNK-000" else ())


def test_every_default_rule_is_exercised_by_a_scenario():
    covered = {p.values[2] for p in SCENARIOS}
    assert {r.id for r in DEFAULT_RULES} - covered == set()


# --------------------------------------------------------------------------- #
# Priority and precedence: the cases where a naive keyword matcher goes wrong
# --------------------------------------------------------------------------- #
def test_typed_assertion_beats_timeout_words_in_message(classifier):
    result = classifier.classify(make_result(exc="AssertionError", message='assert "timed out" not in log'))
    assert result.category is C.ASSERTION
    assert "TMO-001" in result.secondary_signals


def test_assertion_about_a_timeout_variable_is_not_a_timeout(classifier):
    result = classifier.classify(make_result(message="assert timeout == 30\n +  where timeout = 31"))
    assert result.category is C.ASSERTION


def test_assertion_with_timeout_noise_in_stderr_stays_an_assertion(classifier):
    result = classifier.classify(make_result(exc="AssertionError", message="order not confirmed",
                                             err="payment gateway timeout after 30s"))
    assert result.category is C.ASSERTION
    assert result.secondary_signals == ("TMO-002",)


def test_dependency_beats_filesystem_when_a_library_cannot_be_opened(classifier):
    msg = "ImportError: libfoo.so.1: cannot open shared object file: No such file or directory"
    result = classifier.classify(make_result(exc="ImportError", message=msg))
    assert result.category is C.DEPENDENCY
    assert "ENV-002" in result.secondary_signals


def test_crash_beats_assertion_output_in_the_same_log(classifier):
    out = "Expected equality of these values:\n  1\n  2\nSegmentation fault (core dumped)"
    assert classifier.classify(make_result(out=out)).category is C.CRASH


def test_environment_beats_generic_exception_type(classifier):
    result = classifier.classify(make_result(exc="RuntimeError", message="RuntimeError: connection refused by db"))
    assert result.category is C.ENVIRONMENT
    assert "APP-001" in result.secondary_signals


def test_structured_exception_beats_weak_log_signals(classifier):
    result = classifier.classify(make_result(exc="ZeroDivisionError", message="ZeroDivisionError: x",
                                             err="connection refused, retrying"))
    assert result.category is C.APPLICATION_EXCEPTION
    assert "ENV-003" in result.secondary_signals


def test_source_context_lines_in_a_traceback_do_not_trigger_the_assertion_rule(classifier):
    stack = (
        "    def test_x():\n"
        "        assert helper() == 1\n"      # an unrelated assert shown as context
        ">       compute()\n"
        "E       ZeroDivisionError: division by zero"
    )
    result = classifier.classify(make_result(exc="ZeroDivisionError", stack=stack))
    assert result.category is C.APPLICATION_EXCEPTION


def test_lowercase_prose_ending_in_error_is_not_an_application_exception(classifier):
    assert classifier.classify(make_result(message="there was a connection error: retry")).category is C.UNKNOWN


# --------------------------------------------------------------------------- #
# Confidence and evidence
# --------------------------------------------------------------------------- #
def test_confidence_reflects_how_specific_the_signal_is(classifier):
    strong = classifier.classify(make_result(exc="AssertionError")).confidence
    generic = classifier.classify(make_result(exc="KeyError", message="KeyError: 'a'")).confidence
    weak = classifier.classify(make_result(out="request timed out")).confidence
    unknown = classifier.classify(make_result(message="???")).confidence
    assert strong > generic > weak > unknown
    assert strong >= 0.9 and unknown <= 0.3


def test_evidence_is_the_matching_line_and_names_its_field(classifier):
    out = "step 1 ok\nstep 2 ok\nSegmentation fault (core dumped)\nstep 3 never ran"
    result = classifier.classify(make_result(out=out))
    assert [(e.field, e.text) for e in result.evidence] == [("system_out", "Segmentation fault (core dumped)")]


def test_evidence_is_collected_from_every_field_the_rule_covers(classifier):
    result = classifier.classify(make_result(message="Segmentation fault", err="SIGSEGV received"))
    assert {e.field for e in result.evidence} == {"message", "system_err"}


def test_very_long_evidence_line_is_clipped(classifier):
    result = classifier.classify(make_result(out="Segmentation fault " + "x" * 5000))
    assert len(result.evidence[0].text) == MAX_EVIDENCE_CHARS + 3
    assert result.evidence[0].text.endswith("...")


def test_unknown_failure_keeps_its_first_message_line_as_evidence(classifier):
    result = classifier.classify(make_result(message="\n  weird thing\nsecond line"))
    assert [(e.field, e.text) for e in result.evidence] == [("message", "weird thing")]


def test_ctest_placeholder_message_is_ignored(classifier):
    result = classifier.classify(make_result(message=NO_MESSAGE_PLACEHOLDER, out="Segmentation fault"))
    assert result.category is C.CRASH
    placeholder_only = classifier.classify(make_result(message=NO_MESSAGE_PLACEHOLDER))
    assert placeholder_only.category is C.UNKNOWN and placeholder_only.evidence == ()


# --------------------------------------------------------------------------- #
# Behaviour guarantees
# --------------------------------------------------------------------------- #
def test_classification_is_deterministic(classifier):
    result = make_result(exc="KeyError", message="KeyError: 'a'", out="timeout", err="connection refused")
    assert classifier.classify(result) == classifier.classify(result)


def test_error_outcome_from_setup_is_classified_like_a_failure(classifier):
    result = make_result(exc="ModuleNotFoundError", message="No module named 'x'", outcome=Outcome.ERROR)
    assert classifier.classify(result).category is C.DEPENDENCY


@pytest.mark.parametrize("outcome", [Outcome.PASSED, Outcome.SKIPPED])
def test_results_without_a_failure_are_rejected(classifier, outcome):
    result = TestResult(suite="s", classname="c", name="n", outcome=outcome)
    with pytest.raises(ValueError, match="no failure"):
        classifier.classify(result)


def test_huge_output_is_scanned_at_head_and_tail_only(classifier):
    filler = "." * (MAX_SCAN_CHARS * 3)
    assert classifier.classify(make_result(out="Segmentation fault\n" + filler)).category is C.CRASH
    assert classifier.classify(make_result(out=filler + "\nSegmentation fault")).category is C.CRASH
    assert classifier.classify(make_result(out=filler + "\nSegmentation fault\n" + filler)).category is C.UNKNOWN


def test_scanning_large_logs_is_fast_enough_for_ci():
    import time
    noisy = ("INFO request ok 200\n" * 20000) + "ERROR: no match here\n"
    start = time.perf_counter()
    RuleClassifier().classify(make_result(out=noisy, err=noisy))
    assert time.perf_counter() - start < 2.0


def test_rule_ids_must_be_unique():
    rule = DEFAULT_RULES[0]
    with pytest.raises(ValueError, match="unique"):
        RuleClassifier([rule, rule])


def test_custom_rules_and_priorities_are_honoured():
    low = Rule("X-LOW", C.TIMEOUT, 50, 0.5, "d", re.compile("boom"), ("message",))
    high = Rule("X-HIGH", C.CRASH, 10, 0.9, "d", re.compile("boom"), ("message",))
    result = RuleClassifier([low, high]).classify(make_result(message="boom"))
    assert (result.rule_id, result.secondary_signals) == ("X-HIGH", ("X-LOW",))


def test_default_rules_are_internally_consistent():
    assert len({r.id for r in DEFAULT_RULES}) == len(DEFAULT_RULES)
    assert all(0 < r.confidence <= 1 for r in DEFAULT_RULES)
    log_only = [r for r in DEFAULT_RULES if set(r.fields) <= {"system_out", "system_err"}]
    structured_max = max(r.priority for r in DEFAULT_RULES if r not in log_only)
    assert all(r.priority > structured_max for r in log_only)  # logs never outrank structured evidence
    assert all(r.confidence <= 0.6 for r in log_only)


# --------------------------------------------------------------------------- #
# Real parsed reports (both dialects)
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("fixture", "expected"),
    [
        ("pytest_mixed.xml", {
            "test_assertion_failure_wrong_status_code": C.ASSERTION,
            "test_unhandled_exception_in_helper": C.APPLICATION_EXCEPTION,
            "test_setup_error_from_broken_fixture": C.ENVIRONMENT,
            "test_failure_with_captured_output": C.ASSERTION,
        }),
        ("ctest_mixed.xml", {
            "math_divide_by_zero": C.ASSERTION,
            "null_deref_crash": C.CRASH,
            "slow_integration": C.TIMEOUT,
        }),
    ],
)
def test_fixture_reports_classify_as_expected(classifier, fixture, expected):
    report = parse_junit_file(FIXTURES / fixture)
    actual = {r.name: classifier.classify(r).category for r in report.failures}
    assert actual == expected


# --------------------------------------------------------------------------- #
# Regression tests from the independent review: application text that looks like a crash/assertion signature
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "message",
    [
        "RuntimeError: Transaction aborted by user",
        "PermissionDenied: Access violation: user 'bob' cannot read resource 42",
        "requests.exceptions.ConnectionError: ('Connection aborted.', RemoteDisconnected('closed'))",
        "KeyError: 'Aborted'",
        "RuntimeError: worker 'primary' crashed, retrying later",
    ],
)
def test_application_text_that_merely_contains_crash_words_is_not_a_crash(classifier, message):
    exc = message.split(":")[0]
    assert classifier.classify(make_result(exc=exc, message=message)).category is not C.CRASH


def test_connection_aborted_is_an_environment_problem_not_a_crash(classifier):
    result = classifier.classify(make_result(exc="ConnectionError", message="ConnectionError: ('Connection aborted.', ...)"))
    assert (result.category, result.rule_id) == (C.ENVIRONMENT, "ENV-001")


@pytest.mark.parametrize("log", ["Value of: config\n  key missing", "Expected: (3) items\nactual: 2 vs 3",
                                 "AddressSanitizer-looking text in a log", "Segmentation fault handler installed"])
def test_native_signatures_in_logs_are_ignored_when_a_structured_exception_explains_the_failure(classifier, log):
    result = classifier.classify(make_result(exc="ValueError", message="ValueError: config rejected", out=log))
    assert result.category is C.APPLICATION_EXCEPTION


def test_the_same_native_signature_is_trusted_when_there_is_no_exception(classifier):
    assert classifier.classify(make_result(out="Value of: config\n  Actual: 1\nExpected: 2")).category is C.ASSERTION


def test_ambiguous_import_errors_do_not_get_the_final_say(classifier):
    result = classifier.classify(make_result(exc="ImportError", message="ImportError: cannot import name 'x' from 'y'"))
    assert result.category is C.DEPENDENCY and result.confidence < 0.85   # below the analyzer's authority threshold


def test_evidence_clipping_boundary_is_exact(classifier):
    exact = "Segmentation fault " + "x" * (MAX_EVIDENCE_CHARS - len("Segmentation fault "))
    assert classifier.classify(make_result(out=exact)).evidence[0].text == exact              # exactly at the limit
    longer = classifier.classify(make_result(out=exact + "y")).evidence[0].text
    assert longer == exact + "..." or (len(longer) == MAX_EVIDENCE_CHARS + 3 and longer.endswith("..."))


def test_results_are_immutable_value_objects(classifier):
    result = classifier.classify(make_result(exc="KeyError", message="KeyError: 'a'"))
    with pytest.raises(Exception):
        result.confidence = 1.0
