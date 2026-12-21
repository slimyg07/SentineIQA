# SentinelQA

```bash
pip install -e ".[dev]"
pytest                                                  # framework + sample API tests
pytest samples/python_app/demo_failures                 # intentionally broken suite

sentinelqa parse   tests/fixtures/pytest_mixed.xml
sentinelqa analyze tests/fixtures/pytest_mixed.xml      # rules only (no key needed)
ANTHROPIC_API_KEY=... sentinelqa analyze tests/fixtures/pytest_mixed.xml --json
```

## Failure analysis pipeline
`TestResult -> RuleClassifier -> Sanitizer -> LLM (optional) -> schema validation -> evidence verification -> FailureAnalysis`

* `classification/` deterministic, priority-ordered rules (ASSERTION, ENVIRONMENT, DEPENDENCY, TIMEOUT,
  APPLICATION_EXCEPTION, CRASH, UNKNOWN). Add rules in `classification/rules.py`.
* `analysis/sanitizer.py` redacts secrets/PII and truncates before anything leaves the machine.
* `analysis/anthropic_client.py` stdlib-only client; swap in any object with `.model` and `.complete()`.
* Output keeps **observed_facts** (quotes verified against the input) apart from the **hypothesis** (AI-generated).
* If the LLM is missing, down, rate-limited or returns invalid output, the rule-based result is still produced.

## MCP server
Read-only MCP server (stdio) with four tools: `get_test_results`, `get_failure_details`, `analyze_failure`,
`generate_qa_report`. See [docs/MCP_SETUP.md](docs/MCP_SETUP.md) for client setup and the security model.

```bash
pip install -e ".[mcp]"
sentinelqa mcp --reports-dir ./reports --llm none
```

## CI/CD
GitHub Actions (`.github/workflows/ci.yml`): Ubuntu + Windows, CMake/CTest and pytest with JUnit XML artifacts,
plus a Docker job. See [docs/CI.md](docs/CI.md) for triggers, artifacts and local reproduction.
