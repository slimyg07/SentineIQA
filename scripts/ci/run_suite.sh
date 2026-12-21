#!/usr/bin/env bash
# Runs the whole verification suite on Linux/macOS (used inside the Docker image; also handy locally).
# Every stage runs even if an earlier one fails, so all reports and logs exist; exit status is non-zero if any
# real stage failed. Intentional-failure demos are run AND verified (their failures are expected).
set -uo pipefail

REPORTS_DIR="${REPORTS_DIR:-/reports}"
LOGS_DIR="${LOGS_DIR:-$REPORTS_DIR/logs}"
BUILD_DIR="${BUILD_DIR:-/tmp/sentinelqa-build}"
RUN_TAG="${RUN_TAG:-linux}"
CPP_SRC="${CPP_SRC:-samples/cpp_app}"
mkdir -p "$REPORTS_DIR" "$LOGS_DIR" "$BUILD_DIR"
status=0
stage() { echo; echo "=== $* ==="; }

stage "toolchain"
python scripts/ci/ensure_tools.py 2>&1 | tee "$LOGS_DIR/toolchain.log" || status=1

stage "C++: configure, build, ctest"
cmake -S "$CPP_SRC" -B "$BUILD_DIR/cpp" -DCMAKE_BUILD_TYPE=Release 2>&1 | tee "$LOGS_DIR/cmake-configure.log" || status=1
cmake --build "$BUILD_DIR/cpp" --config Release --parallel 2>&1 | tee "$LOGS_DIR/cmake-build.log" || status=1
ctest --test-dir "$BUILD_DIR/cpp" -C Release --output-on-failure \
  --output-junit "$REPORTS_DIR/ctest-$RUN_TAG.xml" 2>&1 | tee "$LOGS_DIR/ctest.log" || status=1

stage "Python: pytest"
python -m pytest --junitxml="$REPORTS_DIR/pytest-$RUN_TAG.xml" -o junit_family=xunit2 -o junit_logging=all \
  -p no:cacheprovider 2>&1 | tee "$LOGS_DIR/pytest.log" || status=1

stage "Demo failures (expected to fail) + SentinelQA verification"
cmake -S "$CPP_SRC" -B "$BUILD_DIR/cpp-demo" -DCMAKE_BUILD_TYPE=Release -DSENTINELQA_DEMO_FAILURES=ON 2>&1 | tee "$LOGS_DIR/cmake-demo-configure.log" || status=1
cmake --build "$BUILD_DIR/cpp-demo" --config Release --parallel 2>&1 | tee "$LOGS_DIR/cmake-demo-build.log" || status=1
ctest --test-dir "$BUILD_DIR/cpp-demo" -C Release -R '^demo\.' \
  --output-junit "$REPORTS_DIR/ctest-demo-$RUN_TAG.xml" > "$LOGS_DIR/ctest-demo.log" 2>&1   # failures expected
python -m pytest samples/python_app/demo_failures --junitxml="$REPORTS_DIR/pytest-demo-$RUN_TAG.xml" \
  -o junit_family=xunit2 -o junit_logging=all -p no:cacheprovider > "$LOGS_DIR/pytest-demo.log" 2>&1  # failures expected
python scripts/ci/check_demo_expectations.py --ctest-xml "$REPORTS_DIR/ctest-demo-$RUN_TAG.xml" \
  --pytest-xml "$REPORTS_DIR/pytest-demo-$RUN_TAG.xml" 2>&1 | tee "$LOGS_DIR/demo-check.log" || status=1

stage "summary"
python scripts/ci/summarize_reports.py "$REPORTS_DIR" | tee "$LOGS_DIR/summary.md"
echo; echo "overall status: $status"
exit "$status"
