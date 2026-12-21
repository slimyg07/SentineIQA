# CI/CD with GitHub Actions

Workflow: [`.github/workflows/ci.yml`](../.github/workflows/ci.yml). Container: [`Dockerfile`](../Dockerfile).

## What runs

| Job (check name) | Runner(s) | What it does | Artifact |
|---|---|---|---|
| `Lint workflow (actionlint)` | ubuntu | Static-checks the workflow and its shell scripts (actionlint + shellcheck) | none |
| `cpp (ubuntu-latest)` / `cpp (windows-latest)` | Ubuntu 24.04, Windows Server 2025 | CMake configure + build (Release), **CTest** with JUnit XML, then the demo-failure check | `cpp-<os>` |
| `python (<os>, py<ver>)` x4 | ubuntu + windows x Python 3.10 + 3.13 | `pip install -e ".[dev]"`, **pytest** with JUnit XML, then the demo-failure check | `python-<os>-py<ver>` |
| `docker (linux)` | ubuntu | Builds the `Dockerfile`, smoke-tests the CLI, runs the whole suite inside the container | `docker-linux` |

Every test job continues past a failing step, **uploads `reports/` (JUnit XML) and `logs/` even when tests fail**
(`if: ${{ !cancelled() }}`), and writes a Markdown table to the run's **Summary** page.

### The "demo failures" steps
`samples/cpp_app` and `samples/python_app/demo_failures` contain *intentionally* failing tests (assertion, crash, timeout,
fixture error...). CI runs them, requires them to fail, then runs `scripts/ci/check_demo_expectations.py`, which makes SentinelQA
parse the JUnit XML and **classify each failure into the expected category**. That proves the analysis pipeline works on real output from
both platforms on every run. They are opt-in in CMake (`-DSENTINELQA_DEMO_FAILURES=ON`), so the normal build and test run stay green.

## How to trigger it

**Automatically**
* push to `main`
* any pull request
* weekly, Monday 03:17 UTC (catches runner-image or toolchain drift)

**Manually (GitHub UI)**: *Actions* tab > **CI** > **Run workflow**, pick a branch, optionally untick *run_demo_failures*.
> The *Run workflow* button only appears once `ci.yml` exists on the repository's **default branch**. Merge it there first.

**Manually (GitHub CLI)**
```bash
gh workflow run ci.yml --ref my-branch                      # run on a branch (demo failures on by default)
gh workflow run ci.yml --ref my-branch -f run_demo_failures=false
gh run list --workflow=ci.yml --limit 5                     # find the run
gh run watch                                                # follow it live
gh run view <run-id> --log-failed                           # only the failing steps' logs
gh run download <run-id> --dir ci-results                   # all artifacts
gh run download <run-id> --name cpp-windows-latest          # just one
```

**Suggested branch protection**: require the checks `cpp (ubuntu-latest)`, `cpp (windows-latest)`, all four `python (...)` checks and
`docker (linux)` (check names are the job names above).

## Reading the results
* **Run page > Summary**: per-report table (total / passed / failed / errors / skipped) and the first lines of each failure.
* **Artifacts** (kept 14 days): `reports/*.xml` are JUnit files you can feed straight to SentinelQA, `logs/*.log` hold every step's output.
  ```bash
  gh run download <run-id> -n python-ubuntu-latest-py3.13 -D out
  sentinelqa analyze out/reports/pytest-demo-ubuntu-latest-py3.13.xml --llm none
  ```
* Report file names: `ctest-<os>.xml`, `ctest-demo-<os>.xml`, `pytest-<os>-py<ver>.xml`, `pytest-demo-<os>-py<ver>.xml`.

## Reproduce locally
```bash
pip install -e ".[dev]"
# C++ (CMake >= 3.21)
cmake -S samples/cpp_app -B build/cpp -DCMAKE_BUILD_TYPE=Release
cmake --build build/cpp --config Release --parallel
ctest --test-dir build/cpp -C Release --output-on-failure --output-junit "$PWD/reports/ctest.xml"
# Python
pytest --junitxml=reports/pytest.xml
# Everything, the way the container does it (Linux/macOS)
REPORTS_DIR=$PWD/reports BUILD_DIR=$PWD/build bash scripts/ci/run_suite.sh
```
On Windows use Git Bash for the same commands (the workflow uses `shell: bash` on every OS).
`ctest --output-junit` resolves a relative path against the *build* directory, so CI passes absolute paths.

**Docker (Linux)**
```bash
docker build -t sentinelqa .
docker run --rm sentinelqa --help                                                    # the CLI is the entrypoint
mkdir -p out && chmod 777 out                                                       # container user is uid 1000
docker run --rm -v "$PWD/out:/reports" --entrypoint bash sentinelqa scripts/ci/run_suite.sh
docker run --rm -v "$PWD/out:/reports" sentinelqa analyze /reports/pytest-demo-linux.xml --llm none
```
Build with another Python: `docker build --build-arg PYTHON_VERSION=3.12 -t sentinelqa .`

## Validate the workflow without pushing
```bash
pytest tests/test_ci_workflow.py tests/test_ci_scripts.py tests/test_cpp_sample.py      # structure, policy, script logic
docker run --rm -v "$PWD:/repo" --workdir /repo rhysd/actionlint:1.7.12 -color          # the real linter (also a CI job)
```
`test_ci_workflow.py` checks things like: only known `matrix.*` keys, no undefined `$VARS` in scripts, actions pinned to a version,
uploads that run on failure, unique artifact names across the matrix, least-privilege permissions, quoted Python versions
(unquoted `3.10` is read by YAML as the number 3.1).

## Design notes
* **Two independent job kinds** (C++ per OS, Python per OS x version) so a C++ problem never hides a Python result and C++ is not rebuilt for each Python version. `fail-fast: false`.
* **One shell everywhere** (`bash`), absolute report paths via env vars (never `${{ github.workspace }}` inside scripts: backslashes on Windows).
* **CMake guard**: `scripts/ci/ensure_tools.py` checks for CMake >= 3.21 and the job falls back to the PyPI `cmake` wheel if the runner lacks it.
* **No third-party actions** except GitHub's own (`checkout`, `setup-python`, `upload-artifact`). Dependabot keeps them, pip and the Docker base image current. For maximum supply-chain safety, pin actions to commit SHAs.
* **`-latest` labels move.** `ubuntu-latest` is currently Ubuntu 24.04 and `windows-latest` Windows Server 2025; pin e.g. `ubuntu-24.04` if you need reproducibility over freshness.
* The C++ sample uses a tiny built-in assertion helper (no GoogleTest download), so CI needs no network access beyond package installs.

## Not verified yet (read before trusting a green/red first run)
This was written without access to GitHub, CMake or Docker, so the following were checked **statically or by emulation only**:
* The workflow YAML parses, and the policy tests above pass; `actionlint` has **not** been run (it runs as the first CI job).
* The C++ sources compile warning-free with g++ 13 and every test behaves as designed (19 pass; the 3 demos fail by assertion, a real SIGSEGV and a timeout), but `CMakeLists.txt` itself has **not** been executed, and neither has MSVC.
* `tests/fixtures/ctest_demo.xml` is **hand-written**. After the first green run, replace it with the real file: download the `cpp-ubuntu-latest` artifact and copy `reports/ctest-demo-ubuntu-latest.xml` over it. If CTest words its failure messages differently than assumed, `check_demo_expectations.py` still classifies from the captured output, but that is the first place to look.
* The Dockerfile has not been built. Python 3.10 compatibility was checked by static scan only; the `python (..., py3.10)` jobs are the real test.
* `tests/test_mcp_integration.py` runs for the first time in CI (it needs the real `mcp` SDK); it is the most likely first failure.

## Troubleshooting
| Symptom | Likely cause / fix |
|---|---|
| No *Run workflow* button | `ci.yml` is not on the default branch yet |
| `Invalid workflow file` | Run `actionlint`; most often a `: ` inside an unquoted YAML value, or bad indentation |
| `cmake: command not found` | The guard step installs the PyPI wheel; check `logs/toolchain.log` |
| `ctest: unknown option --output-junit` | CMake < 3.21 |
| Windows: tests "not found" | Multi-config generators need `-C Release` for `ctest` and `--config Release` for the build |
| Artifact missing | Check the upload step's log: `if-no-files-found: warn` means the folders were empty (an earlier step failed before writing) |
| Demo step fails with "expected to fail but all passed" | A demo test was fixed or CMake did not enable `SENTINELQA_DEMO_FAILURES` |
| `check_demo_expectations` classification mismatch | A rule in `classification/rules.py` changed, or CTest output differs on that OS; the message names the test and rule |
