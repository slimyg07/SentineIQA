"""JUnit XML -> ParsedReport.

One parser serves both ecosystems:
  * pytest      (`--junitxml`, xunit2)  - full traceback in the <failure> text
  * CTest       (`--output-junit`)      - terse/empty <failure>, real output in <system-out>

Design notes
  * Counts are derived from the <testcase> elements, never from the suite's
    `tests=`/`failures=` attributes, which tools fill in inconsistently.
  * Reports are untrusted input: DTDs/entities are rejected (XML bomb / XXE
    defence) and file size is capped.
"""
from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from xml.parsers import expat

from sentinelqa.exceptions import ReportNotFoundError, ReportParseError
from sentinelqa.models import FailureDetail, Outcome, ParsedReport, TestResult

DEFAULT_MAX_BYTES = 50 * 1024 * 1024
NO_MESSAGE_PLACEHOLDER = "Test failed (no failure message reported)"

_EXC_RE = re.compile(
    r"^(?:E\s+)?((?:[A-Za-z_]\w*\.)*[A-Z]\w*(?:Error|Exception|Exit|Interrupt))\b"
)


def parse_junit_file(
    path: str | Path,
    *,
    language: str | None = None,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> ParsedReport:
    """Parse a JUnit XML file.

    Raises:
        ReportNotFoundError: the file does not exist.
        ReportParseError: unreadable, too large, malformed or not JUnit XML.
    """
    p = Path(path)
    if not p.exists():
        raise ReportNotFoundError(f"Report not found: {p}")
    try:
        size = p.stat().st_size
        if size > max_bytes:
            raise ReportParseError(f"Report {p} is {size} bytes; limit is {max_bytes}")
        data = p.read_bytes()
    except OSError as exc:
        raise ReportParseError(f"Cannot read report {p}: {exc}") from exc
    return parse_junit_string(data, source=str(p), language=language)


def parse_junit_string(
    xml: str | bytes,
    *,
    source: str | None = None,
    language: str | None = None,
) -> ParsedReport:
    """Parse JUnit XML held in memory. Same errors as `parse_junit_file`."""
    if not xml or not xml.strip():
        raise ReportParseError(f"Report is empty{_where(source)}")

    root = _parse_xml(xml, source)

    if root.tag not in ("testsuites", "testsuite"):
        raise ReportParseError(
            f"Unexpected root element <{root.tag}>{_where(source)}; "
            "expected <testsuites> or <testsuite>"
        )

    results: list[TestResult] = []
    _walk(root, root.get("name") or "", language, results, source)
    return ParsedReport(results=tuple(results), source=source)


# --------------------------------------------------------------------------- #
# internals
# --------------------------------------------------------------------------- #
def _where(source: str | None) -> str:
    return f" ({source})" if source else ""


def _reject_dtd(*_args: Any) -> None:
    raise ReportParseError("DTDs and XML entities are not allowed in reports")


def _parse_xml(xml: str | bytes, source: str | None) -> ET.Element:
    """Build an element tree with expat directly.

    The C-accelerated ElementTree parser does not expose its expat handle, so
    we cannot hook DTD/entity declarations through it. Doing the (tiny) tree
    construction ourselves keeps the rejection explicit and version-independent.
    """
    parser = expat.ParserCreate(encoding="utf-8" if isinstance(xml, str) else None)
    parser.StartDoctypeDeclHandler = _reject_dtd
    parser.EntityDeclHandler = _reject_dtd

    stack: list[ET.Element] = []
    roots: list[ET.Element] = []

    def start(tag: str, attrs: dict[str, str]) -> None:
        element = ET.Element(tag, attrs)
        if stack:
            stack[-1].append(element)
        else:
            roots.append(element)
        stack.append(element)

    def end(_tag: str) -> None:
        stack.pop()

    def text(data: str) -> None:
        if not stack:
            return
        parent = stack[-1]
        if len(parent):  # text after a child element belongs to that child's tail
            parent[-1].tail = (parent[-1].tail or "") + data
        else:
            parent.text = (parent.text or "") + data

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = text
    try:
        parser.Parse(xml.encode("utf-8") if isinstance(xml, str) else xml, True)
    except ReportParseError as exc:  # raised by our DTD/entity hook: add which report it was
        raise ReportParseError(f"{exc}{_where(source)}") from None
    except expat.ExpatError as exc:
        raise ReportParseError(f"Malformed XML{_where(source)}: {exc}") from exc
    if not roots:
        raise ReportParseError(f"No root element found{_where(source)}")
    return roots[0]


def _walk(
    element: ET.Element,
    suite_name: str,
    language: str | None,
    out: list[TestResult],
    source: str | None,
) -> None:
    for child in element:
        if child.tag in ("testsuite", "testsuites"):
            _walk(child, child.get("name") or suite_name, language, out, source)
        elif child.tag == "testcase":
            out.append(_parse_case(child, suite_name, language, source))


def _parse_case(
    case: ET.Element, suite: str, language: str | None, source: str | None
) -> TestResult:
    name = (case.get("name") or "").strip()
    if not name:
        raise ReportParseError(f"<testcase> without a name attribute{_where(source)}")

    system_out = _text(case.find("system-out"))
    failure_el = case.find("failure")
    error_el = case.find("error")
    skipped_el = case.find("skipped")

    outcome = Outcome.PASSED
    failure: FailureDetail | None = None
    skip_reason: str | None = None

    if failure_el is not None:
        outcome, failure = Outcome.FAILED, _failure_detail(failure_el)
    elif error_el is not None:
        outcome, failure = Outcome.ERROR, _failure_detail(error_el)
    elif skipped_el is not None:
        outcome = Outcome.SKIPPED
        skip_reason = (skipped_el.get("message") or "").strip() or _first_line(
            _text(skipped_el)
        )

    return TestResult(
        suite=suite,
        classname=(case.get("classname") or "").strip(),
        name=name,
        outcome=outcome,
        duration_s=_parse_duration(case.get("time")),
        failure=failure,
        skip_reason=skip_reason or None,
        system_out=system_out,
        system_err=_text(case.find("system-err")),
        language=language,
    )


def _failure_detail(element: ET.Element) -> FailureDetail:
    stacktrace = _text(element)
    message = (element.get("message") or "").strip() or _first_line(stacktrace)
    message = message or NO_MESSAGE_PLACEHOLDER
    exception_type = (element.get("type") or "").strip() or _infer_exception_type(
        message, stacktrace
    )
    return FailureDetail(message=message, stacktrace=stacktrace, exception_type=exception_type)


def _infer_exception_type(message: str, stacktrace: str) -> str | None:
    """Best effort: pytest does not record the exception class as an attribute."""
    candidates = [_first_line(message)]
    candidates += [ln[1:].strip() for ln in stacktrace.splitlines() if ln.startswith("E ")]
    for line in candidates:
        match = _EXC_RE.match(line)
        if match:
            return match.group(1)
        if line == "assert" or line.startswith("assert "):
            return "AssertionError"
    return None


def _text(element: ET.Element | None) -> str:
    return "".join(element.itertext()).strip() if element is not None else ""


def _first_line(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return ""


def _parse_duration(raw: str | None) -> float:
    try:
        value = float(raw) if raw is not None else 0.0
    except ValueError:
        return 0.0
    return value if math.isfinite(value) and value >= 0 else 0.0
