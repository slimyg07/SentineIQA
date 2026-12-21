"""Read-only access to JUnit reports in ONE configured directory.

Security model
  * A run is addressed only by `run_id`, which must match RUN_ID_PATTERN (no separators, no dots at
    the start), and maps to `<root>/<run_id>.xml`. Callers can never supply a path.
  * The resolved file must live directly inside the root, so a symlink pointing elsewhere is refused.
  * Reports are size-capped and parsed with the hardened parser (no DTDs/entities).
  * Nothing here writes, executes or shells out.
"""
from __future__ import annotations

import dataclasses
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from sentinelqa.exceptions import ReportParseError, RunNotFoundError, ToolInputError
from sentinelqa.models import ParsedReport
from sentinelqa.parsing.junit import DEFAULT_MAX_BYTES, parse_junit_string

RUN_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$"
_RUN_ID_RE = re.compile(RUN_ID_PATTERN)
_MEMORY_FACTOR = 4  # measured ~3.6x during the review


def validate_run_id(value: object, *, optional: bool = True) -> str | None:
    if value is None:
        if optional:
            return None
        raise ToolInputError("run_id is required")
    if not isinstance(value, str) or not _RUN_ID_RE.fullmatch(value):
        raise ToolInputError(
            "run_id must be 1-100 characters: letters, digits, '.', '_' or '-', starting with a letter or digit. "
            "It is the report file name without '.xml'; omit it to use the latest run."
        )
    return value


@dataclass(frozen=True, slots=True)
class RunInfo:
    run_id: str
    modified_at: str
    size_bytes: int

    def to_dict(self) -> dict[str, object]:
        return {"run_id": self.run_id, "modified_at": self.modified_at, "size_bytes": self.size_bytes}


@dataclass(frozen=True, slots=True)
class LoadedRun:
    run_id: str
    report: ParsedReport
    modified_at: str
    mtime_ns: int
    memo: dict = field(default_factory=dict, compare=False, repr=False)  # per-run derived data (classifications...)


class RunStore:
    def __init__(self, root: str | Path, *, max_report_bytes: int = DEFAULT_MAX_BYTES, cache_size: int = 16,
                 cache_budget_bytes: int = 256 * 1024 * 1024) -> None:
        resolved = Path(root).expanduser().resolve()
        if not resolved.is_dir():
            raise ValueError(f"Reports directory does not exist or is not a directory: {resolved}")
        self._root = resolved
        self._max_bytes = max_report_bytes
        self._cache: OrderedDict[tuple[str, int, int], LoadedRun] = OrderedDict()
        self._cache_size = cache_size
        self._cache_budget = cache_budget_bytes
        self._costs: dict[tuple[str, int, int], int] = {}
        self._lock = threading.Lock()

    @property
    def root(self) -> Path:
        return self._root

    def list_runs(self) -> list[RunInfo]:
        """Newest first. Only `<valid-id>.xml` regular files that resolve inside the root are listed."""
        found: list[tuple[int, RunInfo]] = []
        for entry in self._root.iterdir():
            if entry.suffix.lower() != ".xml" or not _RUN_ID_RE.fullmatch(entry.stem):
                continue
            try:
                resolved = entry.resolve(strict=True)
                if resolved.parent != self._root or not resolved.is_file():
                    continue
                st = resolved.stat()
            except OSError:
                continue
            info = RunInfo(entry.stem, _iso(st.st_mtime), st.st_size)
            found.append((st.st_mtime_ns, info))
        found.sort(key=lambda item: (-item[0], item[1].run_id))
        return [info for _, info in found]

    def load(self, run_id: str | None) -> LoadedRun:
        """Load a run by id, or the latest run when `run_id` is None."""
        run_id = validate_run_id(run_id)
        if run_id is None:
            runs = self.list_runs()
            if not runs:
                raise RunNotFoundError("No reports found in the configured reports directory.")
            run_id = runs[0].run_id

        path = self._resolve(run_id)
        try:
            st = path.stat()
            key = (run_id, st.st_mtime_ns, st.st_size)
            with self._lock:
                cached = self._cache.get(key)
                if cached is not None:
                    self._cache.move_to_end(key)
                    return cached
            with path.open("rb") as handle:
                data = handle.read(self._max_bytes + 1)
        except OSError as exc:  # permissions, file vanished mid-request, ...: say so instead of a generic internal error
            raise ReportParseError(f"Report '{run_id}' could not be read ({type(exc).__name__})") from None
        if len(data) > self._max_bytes:
            raise ReportParseError(f"Report '{run_id}' is larger than the {self._max_bytes}-byte limit")
        report = _with_language(parse_junit_string(data, source=run_id))
        loaded = LoadedRun(run_id, report, _iso(st.st_mtime), st.st_mtime_ns)

        with self._lock:
            self._cache[key] = loaded
            self._costs[key] = len(data) * _MEMORY_FACTOR  # parsed objects take several times the XML size
            while len(self._cache) > 1 and (len(self._cache) > self._cache_size or sum(self._costs.values()) > self._cache_budget):
                oldest, _ = self._cache.popitem(last=False)
                self._costs.pop(oldest, None)
        return loaded

    def _resolve(self, run_id: str) -> Path:
        candidate = self._root / f"{run_id}.xml"
        try:
            resolved = candidate.resolve(strict=True)
            ok = resolved.parent == self._root and resolved.is_file()
        except OSError:
            ok = False
        if not ok:
            available = ", ".join(r.run_id for r in self.list_runs()[:10]) or "none"
            raise RunNotFoundError(f"Run '{run_id}' not found. Available runs (newest first): {available}")
        return resolved


def _iso(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _infer_language(report: ParsedReport) -> str | None:
    """Heuristic from the producing tool: pytest names its suite 'pytest'; CTest uses '(empty)'/'CTest'."""
    suite = report.results[0].suite if report.results else ""
    if suite == "pytest":
        return "python"
    if suite in ("(empty)", "CTest"):
        return "cpp"
    return None


def _with_language(report: ParsedReport) -> ParsedReport:
    language = _infer_language(report)
    if language is None:
        return report
    return dataclasses.replace(
        report, results=tuple(dataclasses.replace(r, language=language) for r in report.results)
    )
