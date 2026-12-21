# SentinelQA

[![CI](https://github.com/slimyg07/SentineIQA/actions/workflows/ci.yml/badge.svg)](https://github.com/slimyg07/SentineIQA/actions/workflows/ci.yml)
[![Live Report](https://img.shields.io/badge/Live%20Report-GitHub%20Pages-2ea44f?logo=githubpages&logoColor=white)](https://slimyg07.github.io/SentineIQA/report.html)
[![Python](https://img.shields.io/badge/Python-3.10%20%7C%203.13-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![C++](https://img.shields.io/badge/C%2B%2B-CMake%20%2B%20CTest-00599C?logo=cplusplus&logoColor=white)](https://cmake.org/)
[![Docker](https://img.shields.io/badge/Docker-Ready-2496ED?logo=docker&logoColor=white)](Dockerfile)

**Cross-platform CI/CD test-failure analyzer for C++ (CTest) and Python (pytest)** with deterministic rule-based classification, optional LLM root-cause analysis (Gemini / Anthropic), automatic secret redaction, and graceful rule fallback.

---

## Live Demo Report

Every push to `main` runs the Python and C++ test suites in GitHub Actions, analyzes the intentionally failing demo suite, and automatically publishes the latest JSON report to GitHub Pages:

- **[View Live Analysis Report](https://slimyg07.github.io/SentineIQA/report.html)**
- **[Landing Page](https://slimyg07.github.io/SentineIQA/)**

---

## Key Features

- **Unified JUnit XML Parsing:** Ingests test results from both `pytest --junitxml` and `ctest --output-junit` (CMake >= 3.21).
- **Two-Stage Failure Analysis:**
  1. **Rule Engine (Deterministic):** Fast, zero-dependency classification (`ASSERTION`, `APPLICATION_EXCEPTION`, `ENVIRONMENT`, etc.) with matched rule IDs, confidence scores, and extracted evidence.
  2. **Optional LLM Enrichment (`--llm auto`):** Uses **Gemini** (`GEMINI_API_KEY`) or **Anthropic** (`ANTHROPIC_API_KEY`) to generate root-cause hypotheses and recommended actions.
- **Resilient Fallback:** If an API key is missing, rate-limited (HTTP 503), times out, or returns invalid JSON, SentinelQA gracefully falls back to `rule_fallback` without breaking your CI pipeline.
- **Zero-Dependency Core:** Uses Python's standard library (`urllib`, `xml`, `json`) for runtime execution and LLM HTTP calls.
- **Secret Scrubbing:** Built-in redaction and CI artifact scrubbing (`scripts/ci/scrub_reports.py`) prevent leaking tokens or credentials into uploaded logs.
- **Cross-Platform CI Matrix:** Verified on **Linux**, **Windows**, **Python 3.10 & 3.13**, and **Docker**.

---

## How It Works

```text
  pytest / ctest (JUnit XML)
             │
             ▼
  ┌─────────────────────┐
  │  Rule Engine        │  → Category, Rule ID, Evidence, Confidence
  └─────────────────────┘
             │
             ▼
  ┌─────────────────────┐
  │  LLM Analyzer       │  → Auto-detects GEMINI_API_KEY / ANTHROPIC_API_KEY
  │  (--llm auto)       │     (Falls back to rule templates on error/timeout)
  └─────────────────────┘
             │
             ▼
  Structured JSON Report  →  GitHub Actions Artifact  →  GitHub Pages UI
```

---

## Quick Start

### 1. Install

```bash
git clone https://github.com/slimyg07/SentineIQA.git
cd SentineIQA
python -m pip install -e ".[dev]"
```

### 2. Run Analysis (Rule-Only)

```bash
sentinelqa analyze tests/fixtures/pytest_mixed.xml --llm none --json
```

### 3. Enable Optional LLM Analysis

Copy `.env.example` to `.env` and add your API key (never commit `.env`):

```env
GEMINI_API_KEY=your_key_here
SENTINELQA_MODEL=gemini-3.6-flash
```

Then run with `--llm auto`:

```bash
sentinelqa analyze tests/fixtures/pytest_mixed.xml --llm auto --json
```

---

## CLI Reference

| Flag | Values / Example | Description |
| :--- | :--- | :--- |
| `<report.xml>` | `tests/fixtures/pytest_mixed.xml` | Path to a pytest or CTest JUnit XML report |
| `--language` | `python`, `cpp` | Hints the parser/rule engine for source language |
| `--llm` | `auto` *(default)*, `gemini`, `anthropic`, `none` | Controls LLM enrichment (`auto` uses available key or falls back to rules) |
| `--model` | `gemini-3.6-flash` | Overrides `SENTINELQA_MODEL` for the selected provider |
| `--json` | *(flag)* | Prints structured JSON output suitable for CI and dashboards |

---

## Example JSON Output

```json
{
  "summary": {
    "total": 8,
    "passed": 1,
    "failed": 3,
    "errors": 1,
    "skipped": 3,
    "duration_s": 0.014,
    "pass_rate": 0.125,
    "succeeded": false
  },
  "analyses": [
    {
      "test_id": "samples.python_app.demo_failures.test_intentional_failures::test_assertion_failure_wrong_status_code",
      "failure_category": "ASSERTION",
      "category_origin": "rules",
      "analysis_mode": "rule_fallback",
      "classification": {
        "category": "ASSERTION",
        "confidence": 0.95,
        "rule_id": "AST-001"
      }
    }
  ]
}
```

---

## CI/CD Pipeline

The [`.github/workflows/ci.yml`](.github/workflows/ci.yml) workflow runs on every push to `main`, pull request, manual dispatch, and weekly schedule:

| Job | Platform / Runtime | What It Verifies |
| :--- | :--- | :--- |
| `workflow-lint` | Ubuntu + `actionlint` | Validates workflow YAML and shell scripts |
| `cpp` | Ubuntu & Windows | CMake build, CTest JUnit XML export, demo failure classification |
| `python` | Ubuntu & Windows (py3.10, py3.13) | pytest suite, demo failure analysis, `sample-report.json` export |
| `docker` | Ubuntu + Docker | Image build, CLI smoke test, containerized full test suite |
| `deploy-pages` | GitHub Pages | Copies the latest `sample-report.json` into `docs/` and deploys live |

### Repository Secrets (Optional)

To enable LLM analysis inside GitHub Actions:
1. Go to **Settings → Secrets and variables → Actions**.
2. Add `GEMINI_API_KEY` as a new repository secret.
3. Without it, CI still passes cleanly using `rule_fallback`.

---

## Project Structure

```text
.
├── .github/workflows/ci.yml      # Cross-platform CI & Pages deployment
├── docs/                         # GitHub Pages site (index.html, report.html)
├── samples/
│   ├── cpp_app/                  # Sample CMake + CTest app & demo failures
│   └── python_app/               # Sample Python app & demo failures
├── scripts/ci/                   # Toolchain checks, summaries, secret scrubbing
├── src/sentinelqa/
│   ├── analysis/                 # Rule engine, factory, GeminiClient
│   └── cli.py                    # CLI entrypoint
└── tests/                        # Unit tests & JUnit XML fixtures
```

---

## License

Add your preferred license (e.g., MIT) in a `LICENSE` file.
