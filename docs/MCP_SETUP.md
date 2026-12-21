# Connecting an AI client to the SentinelQA MCP server

The server is **read-only** and talks to the client over **stdio** (the client launches it as a child process).
It exposes four tools:

| Tool | What the agent uses it for |
|---|---|
| `get_test_results` | List runs/tests, totals, failures per category; filter and page |
| `get_failure_details` | Full evidence for one failure (message, stack, logs, rule category) |
| `analyze_failure` | Classification + root-cause hypothesis (facts and hypothesis kept separate) |
| `generate_qa_report` | Run verdict and report as JSON, Markdown or HTML |

## 1. Install

```bash
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[mcp]"                                   # needs Python 3.10+ and the official `mcp` SDK (v2)
```

## 2. Put JUnit reports in one directory

The server serves `<run_id>.xml` files from a single directory. The file name (minus `.xml`) is the `run_id`.

```bash
mkdir -p reports
pytest --junitxml=reports/python-001.xml
# C++ (CMake >= 3.21): the path is relative to the build directory
(cd build && ctest --output-junit ../reports/cpp-001.xml)
```

## 3. Check that it starts

```bash
sentinelqa mcp --reports-dir ./reports --llm none      # same as: python -m sentinelqa mcp ...
```

It prints one line to **stderr** and then waits for a client on stdin (Ctrl+C to stop). Nothing is ever written
to stdout except protocol messages. If you use the MCP Inspector:
`npx @modelcontextprotocol/inspector python -m sentinelqa mcp --reports-dir ./reports --llm none`.

Options: `--llm auto|anthropic|none` (auto = use the LLM only if `ANTHROPIC_API_KEY` is set),
`--model NAME`, `--max-llm-calls N` (per server session, default 25), or env `SENTINELQA_REPORTS_DIR`.

## 4. Connect a client

Use **absolute paths** and the Python from the virtualenv that has SentinelQA installed.
Clients launch servers with a minimal environment, so pass secrets explicitly.

### Claude Code

```bash
claude mcp add --transport stdio --env ANTHROPIC_API_KEY=sk-ant-... sentinelqa -- \
  /abs/path/.venv/bin/python -m sentinelqa mcp --reports-dir /abs/path/reports
claude mcp list            # should show sentinelqa; inside a session, /mcp shows its status
```
Omit `--env` to run rule-based analysis only. Add `--scope project` to write a shared `.mcp.json`, or `--scope user`
to make it available everywhere.

### Claude Desktop

Edit `claude_desktop_config.json` (Settings > Developer > Edit Config; macOS
`~/Library/Application Support/Claude/`, Windows `%APPDATA%\Claude\`, Linux `~/.config/Claude/`), then restart the app:

```json
{
  "mcpServers": {
    "sentinelqa": {
      "command": "/abs/path/.venv/bin/python",
      "args": ["-m", "sentinelqa", "mcp", "--reports-dir", "/abs/path/reports"],
      "env": { "ANTHROPIC_API_KEY": "sk-ant-..." }
    }
  }
}
```
Windows: use forward slashes (`C:/Users/me/sentinelqa/.venv/Scripts/python.exe`) or double every backslash.

### Any other MCP client (Cursor, VS Code, ...)

The same three things everywhere: `command` = the venv's Python, `args` = `["-m","sentinelqa","mcp","--reports-dir","<dir>"]`,
optional `env`. (VS Code's `.vscode/mcp.json` uses a top-level `servers` key with `"type": "stdio"`; Cursor and Claude use `mcpServers`.)

## 5. Try it

Ask the agent:

* "What is the status of the latest test run? Which failures are there, grouped by category?"
* "Investigate the failing tests in `python-001`. For each, show the evidence and your best explanation, and say clearly what is
  observed versus hypothesised."
* "Generate a Markdown QA report for the latest run."

A typical tool sequence: `get_test_results(status="failures")` -> `get_failure_details(test_id=...)` ->
`analyze_failure(test_id=...)` -> `generate_qa_report(format="markdown")`.

## Security model

* **No execution:** there is no tool that runs tests, shells out or evaluates code, and no tool parameter accepts a path,
  command or URL. The served code imports no process-spawning modules (enforced by tests that scan the source).
* **Confined reads:** the only input that selects a file is `run_id`, restricted to `[A-Za-z0-9._-]`; it maps to
  `<reports-dir>/<run_id>.xml`, and symlinks pointing outside the directory are refused. Reports are size-capped and XML
  DTDs/entities are rejected.
* **No writes:** nothing is written to disk. `generate_qa_report` returns its output instead of saving it.
* **Redaction:** keys, tokens, credentials in URLs, emails and home directories are redacted from everything returned to the
  agent (best effort: it cannot recognise a secret that has no recognisable shape).
* **Untrusted content:** test output can contain text that tries to instruct the agent. Every response carries a
  `content_notice`, and the server instructions tell the agent to treat such text as data.
* **Data egress:** with an LLM enabled, `analyze_failure` / `generate_qa_report(use_llm=true)` send *sanitized, truncated*
  excerpts of the failure (message, stack trace, stdout/stderr) to the Anthropic API. Use `--llm none` to keep everything local.
* **Transport:** stdio is local-only and runs with your user's permissions. If you ever expose it over HTTP, add authentication
  first. This server does not provide it.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Server missing/greyed out in the client | Use absolute paths; restart the client; check its MCP log (the server logs to stderr) |
| `needs the optional dependency` | `pip install -e ".[mcp]"` in the *same* venv the client launches |
| `No reports found` | The directory must contain `*.xml` files directly (not in sub-folders) |
| `Run '...' not found` | `run_id` is the file name without `.xml`; the error lists the available runs |
| Analysis says `rule_only` | No `ANTHROPIC_API_KEY` reached the server; pass it via the client's `env` |
| Analysis says `rule_fallback` | The LLM call failed; `degraded_reason` explains why. Results are still useful (rule-based) |
