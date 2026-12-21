#!/usr/bin/env python3
"""Print the toolchain versions CI depends on; exit 1 if CMake is missing or too old for `ctest --output-junit`."""
from __future__ import annotations

import platform
import re
import shutil
import subprocess
import sys

MIN_CMAKE = (3, 21)


def version_of(command: list[str]) -> str | None:
    if shutil.which(command[0]) is None:
        return None
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)  # noqa: S603
    except (OSError, subprocess.TimeoutExpired):
        return None
    lines = (result.stdout or result.stderr).strip().splitlines()
    return lines[0] if lines else "(no output)"


def parse_cmake_version(text: str) -> tuple[int, ...] | None:
    match = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", text)
    return tuple(int(g) for g in match.groups() if g is not None) if match else None


def main() -> int:
    print(f"platform : {platform.platform()}")
    print(f"python   : {sys.version.split()[0]} ({sys.executable})")
    cmake = version_of(["cmake", "--version"])
    ctest = version_of(["ctest", "--version"])
    gxx, ninja = version_of(["g++", "--version"]), version_of(["ninja", "--version"])
    for label, value in (("cmake", cmake), ("ctest", ctest), ("g++", gxx), ("ninja", ninja)):
        print(f"{label:9}: {value or 'not found'}")
    print("(MSVC, if used, is located by CMake itself via vswhere)")

    if cmake is None or ctest is None:
        print("error: cmake/ctest not found on PATH", file=sys.stderr)
        return 1
    version = parse_cmake_version(cmake)
    if version is None or version[:2] < MIN_CMAKE:
        print(f"error: CMake {'.'.join(map(str, MIN_CMAKE))}+ required (found {cmake!r})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
