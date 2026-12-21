#!/usr/bin/env python3
"""Redact secrets from CI artifacts BEFORE they are uploaded. Fails closed: a file that cannot be scrubbed is deleted.

pytest/CTest capture everything tests print (junit_logging=all), and uploaded artifacts are downloadable by anyone
with read access to the repository (public for public repositories). GitHub masks only registered secrets in the
live log, not in files.  usage: scrub_reports.py DIR [DIR ...]
"""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from sentinelqa.analysis.sanitizer import Sanitizer
from sentinelqa.parsing import parse_junit_string

_SANITIZER = Sanitizer()
TEXT_SUFFIXES = {".log", ".txt", ".md", ".json"}


def _clean(text: str) -> str:
    return _SANITIZER.redact(text).text


def scrub_xml(path: Path) -> None:
    raw = path.read_bytes()
    parse_junit_string(raw, source=path.name)  # rejects DTDs/entities and malformed XML before ElementTree sees it
    root = ET.fromstring(raw)  # noqa: S314 - validated above
    for element in root.iter():
        if element.text:
            element.text = _clean(element.text)
        if element.tail:
            element.tail = _clean(element.tail)
        for key, value in list(element.attrib.items()):
            element.attrib[key] = _clean(value)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def scrub_text(path: Path) -> None:
    path.write_text(_clean(path.read_text(encoding="utf-8", errors="replace")), encoding="utf-8")


def scrub_directory(directory: Path) -> tuple[int, int]:
    """Returns (files scrubbed, files deleted because they could not be scrubbed)."""
    done = removed = 0
    for path in sorted(directory.rglob("*")):
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        if suffix != ".xml" and suffix not in TEXT_SUFFIXES:
            continue
        try:
            scrub_xml(path) if suffix == ".xml" else scrub_text(path)
            done += 1
        except Exception as exc:  # noqa: BLE001 - fail closed: never upload a file we could not clean
            print(f"scrub: removing {path.name}: {type(exc).__name__}", file=sys.stderr)
            path.unlink(missing_ok=True)
            removed += 1
    return done, removed


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: scrub_reports.py DIR [DIR ...]", file=sys.stderr)
        return 2
    total_done = total_removed = 0
    for name in argv:
        directory = Path(name)
        if directory.is_dir():
            done, removed = scrub_directory(directory)
            total_done, total_removed = total_done + done, total_removed + removed
    print(f"scrub: {total_done} file(s) scrubbed, {total_removed} removed")
    return 1 if total_removed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
