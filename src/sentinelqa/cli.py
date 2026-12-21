"""Minimal CLI: `sentinelqa parse <report.xml>` and `sentinelqa run-pytest <target>`."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Sequence

from sentinelqa.analysis import AnalyzerConfig, FailureAnalysis, FailureAnalyzer
from sentinelqa.analysis.factory import make_llm
from sentinelqa.exceptions import SentinelQAError
from sentinelqa.models import Outcome, ParsedReport
from sentinelqa.parsing import parse_junit_file
from sentinelqa.runners import PytestRunner


_UNSAFE = re.compile("[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]")


def _safe(text: object) -> str:
    """Report text is untrusted: neutralise carriage returns, escapes and bidi overrides before it reaches a terminal."""
    return _UNSAFE.sub("?", str(text).replace("\r", " "))


def _non_negative_int(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be 0 or greater")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sentinelqa")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("parse", help="parse an existing JUnit XML report")
    p.add_argument("report", type=Path)
    p.add_argument("--language", default=None, help="tag results, e.g. python or cpp")

    r = sub.add_parser("run-pytest", help="run pytest, then parse its JUnit XML")
    r.add_argument("target", type=Path)
    r.add_argument("--junit", type=Path, default=Path(".sentinelqa/pytest-junit.xml"))
    r.add_argument("--timeout", type=float, default=300.0)
    r.add_argument("--strict", action="store_true", help="exit 1 if any test failed")

    a = sub.add_parser("analyze", help="classify failures in a JUnit report and (optionally) ask an LLM")
    a.add_argument("report", type=Path)
    a.add_argument("--language", default=None)
    a.add_argument("--llm", choices=("auto","gemini", "anthropic", "none"), default="auto",
                   help="auto = use the LLM only if ANTHROPIC_API_KEY is set")
    a.add_argument("--model", default=None)
    a.add_argument("--max-llm-calls", type=_non_negative_int, default=20)
    a.add_argument("--json", action="store_true", help="emit JSON")

    sub.add_parser("mcp", help="start the MCP server over stdio (try: sentinelqa mcp --help)", add_help=False)

    for sp in (p, r):
        sp.add_argument("--json", action="store_true", help="emit JSON")
        sp.add_argument("--traces", action="store_true", help="print full stack traces")
    return parser


def _print_report(report: ParsedReport, *, traces: bool) -> None:
    s = report.summary
    print(f"Report : {_safe(report.source)}")
    print(
        f"Totals : {s.total} tests | {s.passed} passed | {s.failed} failed | "
        f"{s.errors} errors | {s.skipped} skipped | {s.duration_s:.3f}s"
    )
    for result in report.results:
        if result.outcome is Outcome.FAILED or result.outcome is Outcome.ERROR:
            assert result.failure is not None
            kind = result.failure.exception_type or "unknown"
            print(f"\n{result.outcome.value.upper():7} {_safe(result.test_id)}  [{_safe(kind)}]")
            print(f"  message: {_safe(result.failure.message.splitlines()[0] if result.failure.message else '')}")
            if traces and result.failure.stacktrace:
                print("  " + _safe(result.failure.stacktrace).replace("\n", "\n  "))
        elif result.outcome is Outcome.SKIPPED:
            print(f"\nSKIPPED {_safe(result.test_id)}  ({_safe(result.skip_reason or 'no reason')})")


def _print_analyses(analyses: tuple[FailureAnalysis, ...]) -> None:
    for a in analyses:
        h = a.hypothesis
        print(f"\n{_safe(a.test_id)}")
        print(f"  category   : {a.failure_category.value}  (decided by {a.category_origin}, "
              f"rule {a.classification.rule_id} @ {a.classification.confidence:.2f})")
        mode = a.analysis_mode + (f" - {a.degraded_reason}" if a.degraded_reason else "")
        print(f"  mode       : {mode}")
        if a.duplicate_of:
            print(f"  duplicate  : same failure as {a.duplicate_of}")
        print("  OBSERVED FACTS")
        for fact in a.observed_facts:
            print(f"    - [{_safe(fact.source)}] {_safe(fact.text)}")
        print(f"  HYPOTHESIS ({h.generated_by}, confidence {h.confidence:.2f}) - {h.notice}")
        print(f"    likely cause: {_safe(h.likely_root_cause)}")
        for action in h.recommended_actions:
            print(f"    action: {_safe(action)}")
        if h.llm_suggested_category:
            print(f"    note: the LLM suggested category {h.llm_suggested_category}; rules kept {a.failure_category.value}")
        for quote in h.unverified_evidence:
            print(f"    unverified claim (not found in test output): {_safe(quote)}")


def main(argv: Sequence[str] | None = None) -> int:
    try:
        return _main(argv)
    except BrokenPipeError:  # e.g. `sentinelqa analyze ... | head`: stop quietly, as other Unix tools do
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except (OSError, ValueError):
            pass
        return 0


def _main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    raw = list(sys.argv[1:] if argv is None else argv)
    if raw and raw[0] == "mcp":  # separate entry: needs the optional `mcp` extra and must own stdout
        try:
            from sentinelqa.mcp_server.server import main as mcp_main
        except ImportError as exc:
            print(f"error: the MCP server needs the optional dependency: pip install 'sentinelqa[mcp]' ({exc})",
                  file=sys.stderr)
            return 2
        return mcp_main(raw[1:])
    args = build_parser().parse_args(raw)
    try:
        if args.command == "analyze":
            report = parse_junit_file(args.report, language=args.language)
            analyzer = FailureAnalyzer(make_llm(args.llm, args.model),
                                       config=AnalyzerConfig(max_llm_calls=args.max_llm_calls))
            analyses = analyzer.analyze_report(report)
            if args.json:
                print(json.dumps({"summary": report.summary.to_dict(),
                                  "analyses": [a.to_dict() for a in analyses]}, indent=2))
            else:
                s = report.summary
                print(f"{s.total} tests, {s.failed} failed, {s.errors} errors; analysing {len(analyses)} failure(s)")
                _print_analyses(analyses)
            return 0
        if args.command == "parse":
            report = parse_junit_file(args.report, language=args.language)
        else:
            result = PytestRunner(timeout_s=args.timeout).run(args.target, args.junit)
            if result.timed_out:
                print(f"pytest timed out after {args.timeout}s", file=sys.stderr)
                return 2
            if result.junit_path is None:
                print(f"pytest produced no JUnit XML (exit {result.exit_code}):\n"
                      f"{result.stderr or result.stdout}", file=sys.stderr)
                return 2
            report = parse_junit_file(result.junit_path, language="python")
    except SentinelQAError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        _print_report(report, traces=args.traces)
    strict = getattr(args, "strict", False)
    return 1 if strict and not report.summary.succeeded else 0


if __name__ == "__main__":
    raise SystemExit(main())
