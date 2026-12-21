"""Runs pytest in a subprocess and collects the JUnit XML it writes."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

from sentinelqa.exceptions import RunnerError

# Variables that look like credentials are NOT passed to the code under test: tests (especially untrusted ones) can
# read os.environ and print or exfiltrate it. Pass what a test really needs explicitly via `env=`.
_SENSITIVE_ENV = re.compile(r"(KEY|TOKEN|SECRET|PASSW|CREDENTIAL|^AWS_|^ANTHROPIC_|^OPENAI_|^GITHUB_|^GH_|^AZURE_|^GOOGLE_)", re.IGNORECASE)


def child_environment(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not _SENSITIVE_ENV.search(k)}
    env["PYTHONUTF8"] = "1"  # stable output on Windows consoles
    env.update(extra or {})
    return env


# pytest exit codes: 0 ok, 1 tests failed, 2 interrupted, 3 internal error,
# 4 usage error, 5 nothing collected.


@dataclass(frozen=True, slots=True)
class RunnerResult:
    command: tuple[str, ...]
    exit_code: int | None  # None => timed out
    junit_path: Path | None  # None => pytest produced no report
    stdout: str
    stderr: str
    duration_s: float
    timed_out: bool = False

    @property
    def tests_failed(self) -> bool:
        return self.exit_code == 1


class PytestRunner:
    """Adapter around `python -m pytest`. Knows nothing about parsing or analysis."""

    def __init__(self, python: str = sys.executable, timeout_s: float = 300.0) -> None:
        self._python = python
        self._timeout_s = timeout_s

    def run(
        self,
        target: str | Path,
        junit_path: str | Path,
        *,
        extra_args: Sequence[str] = (),
        cwd: str | Path | None = None,
        env: Mapping[str, str] | None = None,
    ) -> RunnerResult:
        """Run pytest on `target`, writing JUnit XML to `junit_path`.

        A non-zero pytest exit code is NOT an error (failing tests are the point).
        Raises RunnerError only if the process cannot be started.
        """
        junit = Path(junit_path).resolve()
        junit.parent.mkdir(parents=True, exist_ok=True)
        junit.unlink(missing_ok=True)  # never parse a stale report

        command = (
            self._python, "-m", "pytest", str(target),
            f"--junitxml={junit}",
            "-o", "junit_family=xunit2",
            "-o", "junit_logging=all",
            "-p", "no:cacheprovider",
            *extra_args,
        )
        child_env = child_environment(env)
        start = time.perf_counter()
        try:
            proc = subprocess.run(  # noqa: S603 - argument list, shell=False
                command, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=self._timeout_s, cwd=cwd, env=child_env, check=False,
            )
        except subprocess.TimeoutExpired as exc:
            return RunnerResult(
                command=command, exit_code=None,
                junit_path=junit if junit.exists() else None,
                stdout=_decode(exc.stdout), stderr=_decode(exc.stderr),
                duration_s=time.perf_counter() - start, timed_out=True,
            )
        except OSError as exc:
            raise RunnerError(f"Could not start pytest via {self._python!r}: {exc}") from exc

        return RunnerResult(
            command=command, exit_code=proc.returncode,
            junit_path=junit if junit.exists() else None,
            stdout=proc.stdout, stderr=proc.stderr,
            duration_s=time.perf_counter() - start,
        )


def _decode(value: str | bytes | None) -> str:
    # subprocess.TimeoutExpired hands back bytes even when text=True was requested.
    if value is None:
        return ""
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else value
