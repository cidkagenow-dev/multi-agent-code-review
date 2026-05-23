# Multi-Agent Code Review System

![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)
![License MIT](https://img.shields.io/badge/license-MIT-green.svg)
![Tests](https://img.shields.io/badge/tests-pytest-orange.svg)

> Automated code review powered by three specialised AI agents running in parallel — security, performance, and style — orchestrated into a single actionable report.

---

## Architecture

```
                        ┌─────────────────────────────┐
                        │        Your Code File        │
                        └──────────────┬──────────────┘
                                       │
                    ┌──────────────────┼──────────────────┐
                    │ (parallel)       │                   │
                    ▼                  ▼                   ▼
           ┌──────────────┐  ┌──────────────┐  ┌──────────────┐
           │   Security   │  │ Performance  │  │    Style     │
           │    Agent     │  │    Agent     │  │    Agent     │
           │              │  │              │  │              │
           │ • Secrets    │  │ • Nested     │  │ • Docstrings │
           │ • SQLi       │  │   loops      │  │ • Magic nums │
           │ • Shell inj  │  │ • N+1 DB     │  │ • Nesting    │
           │ • Weak crypto│  │ • No cache   │  │ • Long fns   │
           │ • eval()     │  │ • Sync sleep │  │ • TODO/FIXME │
           │ + LLM scan   │  │ + LLM scan   │  │ + LLM scan   │
           └──────┬───────┘  └──────┬───────┘  └──────┬───────┘
                  │                 │                  │
                  └─────────────────┼──────────────────┘
                                    │
                                    ▼
                        ┌───────────────────────┐
                        │   Orchestrator Agent  │
                        │                       │
                        │ • Merges all findings │
                        │ • Weighted scoring    │
                        │   (sec 40%, perf 35%, │
                        │    style 25%)         │
                        │ • LLM final summary   │
                        │ • Top 5 recs          │
                        └───────────┬───────────┘
                                    │
                                    ▼
                        ┌───────────────────────┐
                        │     Review Report     │
                        │  Markdown  │  JSON    │
                        └───────────────────────┘
```

---

## Features

- **Parallel execution** — all three agents run concurrently via `ThreadPoolExecutor`, keeping review time low even with LLM calls
- **Static + LLM analysis** — fast regex/AST rules catch obvious issues; the LLM adds contextual reasoning for subtler problems
- **8 security rules** — hardcoded secrets, SQL injection, shell injection, insecure deserialization, weak crypto, debug mode, `eval()`, open redirects
- **6 performance rules** — O(n²) nested loops, N+1 DB queries, missing pagination, sync sleep in async, large list comprehensions, missing cache hints
- **6 style rules** — functions >50 lines, missing docstrings, magic numbers, too many arguments, deep nesting, TODO/FIXME comments
- **Weighted scoring** — security carries 40% of the overall score, performance 35%, style 25%
- **Two output formats** — pretty Markdown for humans, JSON for CI pipelines
- **OpenAI-compatible** — works with any endpoint that speaks the OpenAI chat API (OpenAI, Azure, Ollama, vLLM, etc.)
- **No-LLM mode** — `--no-llm` flag runs static checks only, no API key required

---

## Quick Start

### 1. Install

```bash
git clone https://github.com/your-org/multi-agent-code-review.git
cd multi-agent-code-review
pip install -r requirements.txt
```

### 2. Set environment variables

```bash
export OPENAI_API_KEY="sk-..."          # required for LLM analysis
export OPENAI_BASE_URL="https://api.openai.com/v1"  # optional, change for other providers
export LLM_MODEL="gpt-4o-mini"          # optional, default: gpt-4o-mini
```

Or create a `.env` file in the project root:

```env
OPENAI_API_KEY=sk-...
OPENAI_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
```

### 3. Run on the sample file

```bash
python main.py --file examples/sample_code.py
```

### 4. Run static-only (no API key needed)

```bash
python main.py --file examples/sample_code.py --no-llm
```

### 5. Get JSON output for CI

```bash
python main.py --file mycode.py --output json | jq '.overall_score'
```

### 6. Review from stdin

```bash
cat mycode.py | python main.py --output markdown
```

---

## How It Works

### Security Agent
Scans for vulnerabilities using compiled regex patterns against every line of code, then passes the full file to the LLM for contextual analysis. Findings are deduplicated by `(rule_id, line)`. Critical findings deduct 25 points each from a 100-point score.

### Performance Agent
Uses regex and indent-tracking to detect algorithmic inefficiencies: nested loops (O(n²)), N+1 database query patterns, unbounded `.all()` calls, blocking `time.sleep()` inside `async def`, and functions that look expensive but lack caching decorators. The LLM then reviews for higher-level complexity issues.

### Style Agent
Leverages Python's `ast` module for accurate structural analysis — function length, missing docstrings, argument counts — and regex for magic numbers, deep nesting, and TODO comments. The LLM adds a pass for naming conventions and code clarity.

### Orchestrator Agent
Dispatches all three agents in parallel using `ThreadPoolExecutor`. Once all results are collected it computes a weighted overall score, counts critical/high findings, and calls the LLM once more to synthesise a 2–3 sentence summary and five prioritised recommendations.

---

## Example Output

```
# Code Review Report: `sample_code.py`

> Generated at 2026-05-23 08:00:00 UTC

## Overall Score: 🔴 12.5/100

- 🔴 Critical issues: **3**
- 🟠 High issues: **2**

## Summary

The code contains multiple critical security vulnerabilities including hardcoded
credentials, SQL injection, and unsafe use of eval(). Performance is impacted by
an O(n²) nested loop and repeated database calls inside a loop. Significant
refactoring is required before this code is production-ready.

## Top Recommendations

1. [SEC-001] Replace hardcoded passwords and API keys with environment variables or a secrets manager.
2. [SEC-002] Use parameterised queries instead of f-string SQL interpolation to prevent SQL injection.
3. [SEC-007] Remove eval() and replace with ast.literal_eval() or a safe expression parser.
4. [PERF-001] Replace the O(n²) nested loop in find_common_users() with a set-based O(n) lookup.
5. [SEC-006] Disable debug=True before deploying to production.

## Agent Results

### Security Agent — Score: 0/100
*Found 5 security issue(s): 3 critical, 2 high. Score: 0/100.*

| Severity | Rule | Line | Description |
|----------|------|------|-------------|
| CRITICAL | SEC-001: Hardcoded Secret | 12 | A secret or credential appears to be hardcoded… |
| CRITICAL | SEC-002: SQL Injection | 22 | User-controlled input is interpolated directly… |
| HIGH     | SEC-006: Debug Mode Enabled | 68 | Debug mode exposes stack traces to end users… |
| CRITICAL | SEC-007: Dangerous eval() Usage | 44 | eval() executes arbitrary Python code… |
| MEDIUM   | SEC-005: Weak Cryptography | 30 | MD5 and SHA-1 are cryptographically broken… |
```

---

## Configuration

| Environment Variable | Default | Description |
|---|---|---|
| `OPENAI_API_KEY` | *(required)* | API key for the LLM provider |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | Base URL — change for Azure, Ollama, vLLM, etc. |
| `LLM_MODEL` | `gpt-4o-mini` | Model name passed to the chat completions endpoint |

### Using a local model (Ollama)

```bash
export OPENAI_BASE_URL="http://localhost:11434/v1"
export OPENAI_API_KEY="ollama"
export LLM_MODEL="llama3"
python main.py --file examples/sample_code.py
```

### Using Azure OpenAI

```bash
export OPENAI_BASE_URL="https://<your-resource>.openai.azure.com/openai/deployments/<deployment>"
export OPENAI_API_KEY="<azure-key>"
export LLM_MODEL="gpt-4o"
python main.py --file examples/sample_code.py
```

---

## Running Tests

```bash
pip install -r requirements.txt
pytest tests/ -v
```

Tests mock all LLM calls so no API key is needed:

```
tests/test_agents.py::TestSecurityAgent::test_finds_hardcoded_password PASSED
tests/test_agents.py::TestSecurityAgent::test_finds_sql_injection PASSED
tests/test_agents.py::TestPerformanceAgent::test_finds_nested_loops PASSED
tests/test_agents.py::TestStyleAgent::test_finds_missing_docstring_on_function PASSED
tests/test_agents.py::TestOrchestratorAgent::test_review_returns_review_report PASSED
...
```

---

## Project Structure

```
multi-agent-code-review/
├── agents/
│   ├── security_agent.py      # SEC-001 to SEC-008 + LLM scan
│   ├── performance_agent.py   # PERF-001 to PERF-006 + LLM scan
│   ├── style_agent.py         # STYLE-001 to STYLE-006 + LLM scan
│   └── orchestrator_agent.py  # Parallel runner + report merger
├── core/
│   ├── base_agent.py          # Abstract base with llm_call helpers
│   └── models.py              # Pydantic models (Finding, AgentResult, ReviewReport)
├── utils/
│   └── llm_client.py          # OpenAI-compatible client wrapper
├── examples/
│   └── sample_code.py         # Demo file with intentional bugs
├── tests/
│   └── test_agents.py         # pytest suite (30+ tests, LLM mocked)
├── main.py                    # CLI entry point
└── requirements.txt
```

---

## Contributing

1. Fork the repository and create a feature branch: `git checkout -b feat/my-feature`
2. Add your changes with tests — new rules should include at least one positive and one negative test case
3. Ensure the test suite passes: `pytest tests/ -v`
4. Keep rule IDs consistent: static rules use `AGENT-NNN`, LLM-generated findings use `AGENT-LLM-N`
5. Open a pull request with a clear description of what the rule detects and why it matters

### Adding a new rule

1. Add a tuple to the `*_RULES` list in the relevant agent (or add a new `_check_*` method for structural checks)
2. Add a description entry to `_rule_description()` (security agent) or inline in the `Finding`
3. Write a test in `tests/test_agents.py` that triggers the rule with minimal code

---

## License

MIT © 2026 — see [LICENSE](LICENSE) for details.
