"""Unit tests for sentinelqa.parsing.junit and the models it produces."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from sentinelqa.exceptions import ReportNotFoundError, ReportParseError
from sentinelqa.models import Outcome, ParsedReport
from sentinelqa.parsing import parse_junit_file, parse_junit_string
from sentinelqa.parsing.junit import NO_MESSAGE_PLACEHOLDER

FIXTURES = Path(__file__).parent / "fixtures"


def _by_name(report: ParsedReport) -> dict:
    return {r.name: r for r in report.results}


@pytest.fixture(scope="module")
def pytest_report() -> ParsedReport:
    return parse_junit_file(FIXTURES / "pytest_mixed.xml", language="python")


@pytest.fixture(scope="module")
def ctest_report() -> ParsedReport:
    return parse_junit_file(FIXTURES / "ctest_mixed.xml", language="cpp")


# ----------------------------- pytest dialect ----------------------------- #
class TestPytestReport:
    def test_counts_each_outcome(self, pytest_report):
        s = pytest_report.summary
        assert (s.total, s.passed, s.failed, s.errors, s.skipped) == (8, 1, 3, 1, 3)
        assert s.succeeded is False

    def test_passed_test_has_no_failure(self, pytest_report):
        result = _by_name(pytest_report)["test_baseline_passes"]
        assert result.outcome is Outcome.PASSED
        assert result.failure is None
        assert result.duration_s == pytest.approx(0.004)

    def test_assertion_failure_message_and_stacktrace(self, pytest_report):
        result = _by_name(pytest_report)["test_assertion_failure_wrong_status_code"]
        assert result.outcome is Outcome.FAILED
        assert result.failure is not None
        assert result.failure.message.splitlines()[0] == "assert 201 == 200"
        assert result.failure.exception_type == "AssertionError"
        assert "test_intentional_failures.py:36: AssertionError" in result.failure.stacktrace
        assert "E       assert 201 == 200" in result.failure.stacktrace

    def test_exception_type_comes_from_message_when_present(self, pytest_report):
        result = _by_name(pytest_report)["test_unhandled_exception_in_helper"]
        assert result.failure.message == "ZeroDivisionError: division by zero"
        assert result.failure.exception_type == "ZeroDivisionError"
        assert "return sum(values) / len(values)" in result.failure.stacktrace

    def test_setup_error_is_error_not_failure(self, pytest_report):
        result = _by_name(pytest_report)["test_setup_error_from_broken_fixture"]
        assert result.outcome is Outcome.ERROR
        assert result.failure.exception_type == "RuntimeError"  # found in the trace, not the message
        assert "connection refused" in result.failure.message

    def test_captured_output_is_kept(self, pytest_report):
        result = _by_name(pytest_report)["test_failure_with_captured_output"]
        assert "checkout started for order 42" in result.system_out
        assert "payment gateway timeout" in result.system_err

    def test_skip_reasons(self, pytest_report):
        by_name = _by_name(pytest_report)
        assert by_name["test_skipped_by_marker"].skip_reason == "feature flag 'bulk-import' is disabled"
        assert by_name["test_skipped_at_runtime"].skip_reason == "requires GPU runner"
        assert by_name["test_skipped_by_marker"].failure is None

    def test_xfail_is_reported_as_skipped(self, pytest_report):
        result = _by_name(pytest_report)["test_expected_failure"]
        assert result.outcome is Outcome.SKIPPED
        assert result.skip_reason == "known bug #123: float rounding"

    def test_failures_property_includes_failed_and_errors_only(self, pytest_report):
        assert {r.name for r in pytest_report.failures} == {
            "test_assertion_failure_wrong_status_code",
            "test_unhandled_exception_in_helper",
            "test_failure_with_captured_output",
            "test_setup_error_from_broken_fixture",
        }

    def test_test_id_and_language_are_populated(self, pytest_report):
        result = _by_name(pytest_report)["test_baseline_passes"]
        assert result.test_id.endswith("test_intentional_failures::test_baseline_passes")
        assert result.language == "python"
        assert result.suite == "pytest"

    def test_source_is_recorded(self, pytest_report):
        assert pytest_report.source is not None and pytest_report.source.endswith("pytest_mixed.xml")


# ------------------------------ CTest dialect ----------------------------- #
class TestCTestReport:
    def test_counts(self, ctest_report):
        s = ctest_report.summary
        assert (s.total, s.passed, s.failed, s.errors, s.skipped) == (5, 1, 3, 0, 1)

    def test_bare_testsuite_root_is_supported(self, ctest_report):
        assert ctest_report.results[0].suite == "(empty)"

    def test_empty_failure_message_gets_placeholder_and_keeps_stdout(self, ctest_report):
        result = _by_name(ctest_report)["null_deref_crash"]
        assert result.failure.message == NO_MESSAGE_PLACEHOLDER
        assert result.failure.exception_type is None
        assert "Segmentation fault" in result.system_out  # the real evidence lives here

    def test_explicit_failure_message_is_kept(self, ctest_report):
        result = _by_name(ctest_report)["slow_integration"]
        assert result.failure.message == "Timeout"
        assert result.duration_s == pytest.approx(10.0)

    def test_notrun_is_skipped_with_reason(self, ctest_report):
        result = _by_name(ctest_report)["needs_gpu"]
        assert result.outcome is Outcome.SKIPPED
        assert result.skip_reason == "Disabled"

    def test_test_id_without_classname_still_works(self):
        report = parse_junit_string('<testsuite><testcase name="solo"/></testsuite>')
        assert report.results[0].test_id == "solo"


# --------------------------- structure variations ------------------------- #
def test_nested_testsuites_are_flattened_with_their_own_suite_names():
    xml = """
    <testsuites>
      <testsuite name="outer"><testcase classname="a" name="t1"/>
        <testsuite name="inner"><testcase classname="b" name="t2"><failure message="boom"/></testcase></testsuite>
      </testsuite>
    </testsuites>"""
    report = parse_junit_string(xml)
    assert [(r.suite, r.name, r.outcome) for r in report.results] == [
        ("outer", "t1", Outcome.PASSED),
        ("inner", "t2", Outcome.FAILED),
    ]


def test_suite_attributes_are_ignored_in_favour_of_the_testcases():
    xml = '<testsuite name="s" tests="99" failures="99"><testcase name="only"/></testsuite>'
    assert parse_junit_string(xml).summary.total == 1


def test_error_element_wins_over_nothing_but_failure_wins_over_error():
    xml = """<testsuite><testcase name="t"><failure message="f"/><error message="e"/></testcase></testsuite>"""
    result = parse_junit_string(xml).results[0]
    assert result.outcome is Outcome.FAILED
    assert result.failure.message == "f"


def test_message_falls_back_to_first_line_of_body():
    xml = "<testsuite><testcase name='t'><failure>\n\n  first real line\nsecond</failure></testcase></testsuite>"
    assert parse_junit_string(xml).results[0].failure.message == "first real line"


def test_explicit_type_attribute_wins_over_inference():
    xml = '<testsuite><testcase name="t"><failure message="ValueError: x" type="CustomType"/></testcase></testsuite>'
    assert parse_junit_string(xml).results[0].failure.exception_type == "CustomType"


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("assert 1 == 2", "AssertionError"),
        ("requests.exceptions.ConnectionError: refused", "requests.exceptions.ConnectionError"),
        ("KeyError: 'id'", "KeyError"),
        ("something went wrong", None),
    ],
)
def test_exception_type_inference(message, expected):
    xml = f'<testsuite><testcase name="t"><failure message="{message}"/></testcase></testsuite>'
    assert parse_junit_string(xml).results[0].failure.exception_type == expected


def test_unicode_and_cdata_content_survive():
    xml = (
        '<?xml version="1.0" encoding="utf-8"?><testsuite><testcase name="t\u00e9st[\u65e5\u672c-1]">'
        "<failure message=\"m\"><![CDATA[E   Value: <tag> & \u2603]]></failure></testcase></testsuite>"
    )
    result = parse_junit_string(xml.encode("utf-8")).results[0]
    assert result.name == "t\u00e9st[\u65e5\u672c-1]"
    assert result.failure.stacktrace == "E   Value: <tag> & \u2603"


@pytest.mark.parametrize("raw", ["abc", "-3", "nan", "inf", ""])
def test_bad_durations_become_zero(raw):
    xml = f'<testsuite><testcase name="t" time="{raw}"/></testsuite>'
    assert parse_junit_string(xml).results[0].duration_s == 0.0


def test_missing_time_attribute_is_zero():
    assert parse_junit_string("<testsuite><testcase name='t'/></testsuite>").results[0].duration_s == 0.0


def test_empty_suite_gives_an_empty_report_with_zero_pass_rate():
    report = parse_junit_string("<testsuites/>")
    assert report.results == ()
    assert report.summary.total == 0
    assert report.summary.pass_rate == 0.0
    assert report.summary.succeeded is True  # nothing failed; callers decide if "nothing ran" is OK


def test_pass_rate_and_duration_are_computed():
    xml = '<testsuite><testcase name="a" time="1.5"/><testcase name="b" time="0.5"><failure message="x"/></testcase></testsuite>'
    summary = parse_junit_string(xml).summary
    assert summary.pass_rate == 0.5
    assert summary.duration_s == pytest.approx(2.0)


# --------------------------------- errors --------------------------------- #
@pytest.mark.parametrize("content", ["", "   \n", b"", "<testsuite><testcase"])
def test_empty_or_malformed_xml_raises_parse_error(content):
    with pytest.raises(ReportParseError):
        parse_junit_string(content)


def test_wrong_root_element_raises_parse_error():
    with pytest.raises(ReportParseError, match="Unexpected root element <html>"):
        parse_junit_string("<html><body/></html>")


def test_testcase_without_name_raises_parse_error():
    with pytest.raises(ReportParseError, match="without a name"):
        parse_junit_string("<testsuite><testcase classname='c'/></testsuite>")


@pytest.mark.parametrize(
    "payload",
    [
        '<!DOCTYPE testsuite [<!ENTITY x "boom">]><testsuite><testcase name="&x;"/></testsuite>',
        '<!DOCTYPE testsuite><testsuite><testcase name="t"/></testsuite>',
    ],
)
def test_dtd_and_entities_are_rejected(payload):
    with pytest.raises(ReportParseError, match="DTDs"):
        parse_junit_string(payload)


def test_missing_file_raises_not_found(tmp_path):
    with pytest.raises(ReportNotFoundError):
        parse_junit_file(tmp_path / "nope.xml")


def test_directory_instead_of_file_raises_parse_error(tmp_path):
    with pytest.raises(ReportParseError):
        parse_junit_file(tmp_path)


def test_oversized_file_is_rejected(tmp_path):
    path = tmp_path / "big.xml"
    path.write_text("<testsuite>" + " " * 200 + "</testsuite>", encoding="utf-8")
    with pytest.raises(ReportParseError, match="limit"):
        parse_junit_file(path, max_bytes=100)


def test_error_message_names_the_source_file(tmp_path):
    path = tmp_path / "broken.xml"
    path.write_text("<testsuite><oops>", encoding="utf-8")
    with pytest.raises(ReportParseError, match="broken.xml"):
        parse_junit_file(path)


def test_utf8_bom_is_tolerated(tmp_path):
    path = tmp_path / "bom.xml"
    path.write_bytes(b"\xef\xbb\xbf" + b'<?xml version="1.0"?><testsuite><testcase name="t"/></testsuite>')
    assert parse_junit_file(path).summary.total == 1


# ---------------------------------- models -------------------------------- #
def test_report_to_dict_is_json_serializable_and_stable(pytest_report):
    data = json.loads(json.dumps(pytest_report.to_dict()))
    assert data["summary"]["failed"] == 3
    assert data["summary"]["succeeded"] is False
    first_failure = next(r for r in data["results"] if r["outcome"] == "failed")
    assert set(first_failure) >= {"test_id", "outcome", "failure", "duration_s", "system_out"}
    assert first_failure["failure"]["exception_type"] == "AssertionError"


def test_dtd_rejection_names_the_report_it_came_from():
    with pytest.raises(ReportParseError, match=r"DTDs.*\(my-run\)"):
        parse_junit_string("<!DOCTYPE x><testsuite/>", source="my-run")
