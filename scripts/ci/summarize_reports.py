#!/usr/bin/env python3
"""Summarise every JUnit XML in a directory as Markdown (for $GITHUB_STEP_SUMMARY). Never fails the build."""
from __future__ import annotations

import sys
from pathlib import Path

from sentinelqa.exceptions import SentinelQAError
from sentinelqa.parsing import parse_junit_file

MAX_FAILURES_LISTED = 15


def summarize(reports_dir: Path) -> str:
    files = sorted(reports_dir.glob("*.xml")) if reports_dir.is_dir() else []
    lines = ["## SentinelQA test summary", ""]
    if not files:
        return "\n".join(lines + [f"_No JUnit reports found in `{reports_dir.name}`._", ""])
    lines += ["| Report | Total | Passed | Failed | Errors | Skipped | Time (s) |", "|---|---|---|---|---|---|---|"]
    problems: list[str] = []
    for path in files:
        try:
            report = parse_junit_file(path)
        except SentinelQAError as exc:
            lines.append(f"| `{path.name}` | unreadable | | | | | |")
            problems.append(f"- `{path.name}`: {exc}")
            continue
        s = report.summary
        lines.append(f"| `{path.name}` | {s.total} | {s.passed} | {s.failed} | {s.errors} | {s.skipped} | {s.duration_s:.2f} |")
        for failure in report.failures[:MAX_FAILURES_LISTED]:
            assert failure.failure is not None
            first = next((ln.strip() for ln in failure.failure.message.splitlines() if ln.strip()), "")
            problems.append(f"- `{path.name}`: **{failure.outcome.value}** `{failure.test_id}`: {first[:160]}")
    if problems:
        lines += ["", "<details><summary>Failures and problems</summary>", ""] + problems + ["", "</details>"]
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    reports_dir = Path(argv[1]) if len(argv) > 1 else Path("reports")
    sys.stdout.write(summarize(reports_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
