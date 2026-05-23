"""
Unit tests for the multi-agent code review system.
All LLM calls are mocked so tests run without a real API key.
"""

from __future__ import annotations

import sys
import os

# Ensure project root is on the path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from unittest.mock import MagicMock, patch

import pytest

from agents.security_agent import SecurityAgent
from agents.performance_agent import PerformanceAgent
from agents.style_agent import StyleAgent
from agents.orchestrator_agent import OrchestratorAgent
from core.models import ReviewReport, Severity


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_llm_empty(monkeypatch):
    """Patch BaseAgent.llm_call to return an empty string (no LLM findings)."""
    monkeypatch.setattr("core.base_agent.BaseAgent.llm_call", lambda self, prompt: "")


@pytest.fixture
def mock_llm_client_empty(monkeypatch):
    """Patch LLMClient.chat_complete to return empty string."""
    monkeypatch.setattr("utils.llm_client.LLMClient.chat_complete", lambda self, **kw: "")


# ---------------------------------------------------------------------------
# SecurityAgent tests
# ---------------------------------------------------------------------------

class TestSecurityAgent:
    def test_finds_hardcoded_password(self, mock_llm_empty):
        agent = SecurityAgent()
        code = 'password = "hunter2"\n'
        result = agent.analyze(code, "test.py")
        rule_ids = [f.rule_id for f in result.findings]
        assert "SEC-001" in rule_ids

    def test_finds_hardcoded_api_key(self, mock_llm_empty):
        agent = SecurityAgent()
        code = 'api_key = "sk-abc123secretkey"\n'
        result = agent.analyze(code, "test.py")
        rule_ids = [f.rule_id for f in result.findings]
        assert "SEC-001" in rule_ids

    def test_finds_sql_injection(self, mock_llm_empty):
        agent = SecurityAgent()
        code = 'cursor.execute(f"SELECT * FROM users WHERE id = \'{user_id}\'")\n'
        result = agent.analyze(code, "test.py")
        rule_ids = [f.rule_id for f in result.findings]
        assert "SEC-002" in rule_ids

    def test_finds_eval_usage(self, mock_llm_empty):
        agent = SecurityAgent()
        code = "result = eval(user_input)\n"
        result = agent.analyze(code, "test.py")
        rule_ids = [f.rule_id for f in result.findings]
        assert "SEC-007" in rule_ids

    def test_finds_debug_mode(self, mock_llm_empty):
        agent = SecurityAgent()
        code = "app.run(host='0.0.0.0', debug=True)\n"
        result = agent.analyze(code, "test.py")
        rule_ids = [f.rule_id for f in result.findings]
        assert "SEC-006" in rule_ids

    def test_finds_weak_crypto(self, mock_llm_empty):
        agent = SecurityAgent()
        code = "digest = hashlib.md5(data).hexdigest()\n"
        result = agent.analyze(code, "test.py")
        rule_ids = [f.rule_id for f in result.findings]
        assert "SEC-005" in rule_ids

    def test_score_decreases_with_findings(self, mock_llm_empty):
        agent = SecurityAgent()
        code = 'password = "secret"\nresult = eval(x)\n'
        result = agent.analyze(code, "test.py")
        assert result.score < 100

    def test_clean_code_scores_100(self, mock_llm_empty):
        agent = SecurityAgent()
        code = "def add(a, b):\n    return a + b\n"
        result = agent.analyze(code, "test.py")
        assert result.score == 100.0
        assert result.findings == []

    def test_result_has_correct_agent_name(self, mock_llm_empty):
        agent = SecurityAgent()
        result = agent.analyze("x = 1\n", "test.py")
        assert result.agent == "security"

    def test_finding_line_numbers_are_set(self, mock_llm_empty):
        agent = SecurityAgent()
        code = "x = 1\npassword = 'abc123'\ny = 2\n"
        result = agent.analyze(code, "test.py")
        sec001 = [f for f in result.findings if f.rule_id == "SEC-001"]
        assert sec001
        assert sec001[0].line == 2


# ---------------------------------------------------------------------------
# PerformanceAgent tests
# ---------------------------------------------------------------------------

class TestPerformanceAgent:
    def test_finds_nested_loops(self, mock_llm_empty):
        agent = PerformanceAgent()
        code = (
            "for i in range(10):\n"
            "    for j in range(10):\n"
            "        print(i, j)\n"
        )
        result = agent.analyze(code, "test.py")
        rule_ids = [f.rule_id for f in result.findings]
        assert "PERF-001" in rule_ids

    def test_finds_db_call_in_loop(self, mock_llm_empty):
        agent = PerformanceAgent()
        code = (
            "for user in users:\n"
            "    profile = db.query(Profile).filter(id=user.id).all()\n"
        )
        result = agent.analyze(code, "test.py")
        rule_ids = [f.rule_id for f in result.findings]
        assert "PERF-002" in rule_ids

    def test_finds_missing_pagination(self, mock_llm_empty):
        agent = PerformanceAgent()
        code = "users = session.query(User).all()\n"
        result = agent.analyze(code, "test.py")
        rule_ids = [f.rule_id for f in result.findings]
        assert "PERF-003" in rule_ids

    def test_finds_sync_sleep_in_async(self, mock_llm_empty):
        agent = PerformanceAgent()
        code = (
            "import time\n"
            "async def handler():\n"
            "    time.sleep(1)\n"
        )
        result = agent.analyze(code, "test.py")
        rule_ids = [f.rule_id for f in result.findings]
        assert "PERF-004" in rule_ids

    def test_no_findings_on_clean_code(self, mock_llm_empty):
        agent = PerformanceAgent()
        code = (
            "def add(a, b):\n"
            "    return a + b\n"
        )
        result = agent.analyze(code, "test.py")
        assert result.score == 100.0

    def test_nested_loop_finding_has_line(self, mock_llm_empty):
        agent = PerformanceAgent()
        code = (
            "x = 1\n"
            "for i in items:\n"
            "    for j in items:\n"
            "        pass\n"
        )
        result = agent.analyze(code, "test.py")
        perf001 = [f for f in result.findings if f.rule_id == "PERF-001"]
        assert perf001
        assert perf001[0].line == 3  # inner loop is on line 3


# ---------------------------------------------------------------------------
# StyleAgent tests
# ---------------------------------------------------------------------------

class TestStyleAgent:
    def test_finds_missing_docstring_on_function(self, mock_llm_empty):
        agent = StyleAgent()
        code = "def my_function(x):\n    return x * 2\n"
        result = agent.analyze(code, "test.py")
        rule_ids = [f.rule_id for f in result.findings]
        assert "STYLE-002" in rule_ids

    def test_no_missing_docstring_when_present(self, mock_llm_empty):
        agent = StyleAgent()
        code = (
            "def my_function(x):\n"
            '    """Double the input."""\n'
            "    return x * 2\n"
        )
        result = agent.analyze(code, "test.py")
        rule_ids = [f.rule_id for f in result.findings]
        assert "STYLE-002" not in rule_ids

    def test_finds_magic_number(self, mock_llm_empty):
        agent = StyleAgent()
        code = "timeout = 3600\n"
        result = agent.analyze(code, "test.py")
        rule_ids = [f.rule_id for f in result.findings]
        assert "STYLE-003" in rule_ids

    def test_finds_too_many_args(self, mock_llm_empty):
        agent = StyleAgent()
        code = "def process(a, b, c, d, e, f):\n    pass\n"
        result = agent.analyze(code, "test.py")
        rule_ids = [f.rule_id for f in result.findings]
        assert "STYLE-004" in rule_ids

    def test_finds_todo_comment(self, mock_llm_empty):
        agent = StyleAgent()
        code = "x = 1  # TODO: fix this later\n"
        result = agent.analyze(code, "test.py")
        rule_ids = [f.rule_id for f in result.findings]
        assert "STYLE-006" in rule_ids

    def test_finds_deep_nesting(self, mock_llm_empty):
        agent = StyleAgent()
        code = (
            "def f():\n"
            "    if a:\n"
            "        if b:\n"
            "            if c:\n"
            "                if d:\n"
            "                    if e:\n"
            "                        x = 1\n"
        )
        result = agent.analyze(code, "test.py")
        rule_ids = [f.rule_id for f in result.findings]
        assert "STYLE-005" in rule_ids

    def test_private_functions_skip_docstring_check(self, mock_llm_empty):
        agent = StyleAgent()
        code = "def _private(x):\n    return x\n"
        result = agent.analyze(code, "test.py")
        rule_ids = [f.rule_id for f in result.findings]
        assert "STYLE-002" not in rule_ids

    def test_score_is_100_for_clean_code(self, mock_llm_empty):
        agent = StyleAgent()
        code = (
            "def add(a: int, b: int) -> int:\n"
            '    """Return the sum of a and b."""\n'
            "    return a + b\n"
        )
        result = agent.analyze(code, "test.py")
        assert result.score == 100.0


# ---------------------------------------------------------------------------
# OrchestratorAgent tests
# ---------------------------------------------------------------------------

class TestOrchestratorAgent:
    def _make_orchestrator(self, monkeypatch):
        """Build an orchestrator with all three agents, LLM fully mocked."""
        monkeypatch.setattr("core.base_agent.BaseAgent.llm_call", lambda self, prompt: "")
        monkeypatch.setattr(
            "utils.llm_client.LLMClient.chat_complete",
            lambda self, messages, **kw: "",
        )
        agents = [SecurityAgent(), PerformanceAgent(), StyleAgent()]
        return OrchestratorAgent(agents)

    def test_review_returns_review_report(self, monkeypatch):
        orch = self._make_orchestrator(monkeypatch)
        code = "def foo():\n    pass\n"
        report = orch.review(code, "test.py")
        assert isinstance(report, ReviewReport)

    def test_report_has_three_agent_results(self, monkeypatch):
        orch = self._make_orchestrator(monkeypatch)
        code = "x = 1\n"
        report = orch.review(code, "test.py")
        assert len(report.agents_results) == 3

    def test_report_filename_matches(self, monkeypatch):
        orch = self._make_orchestrator(monkeypatch)
        report = orch.review("x = 1\n", "myfile.py")
        assert report.filename == "myfile.py"

    def test_overall_score_in_range(self, monkeypatch):
        orch = self._make_orchestrator(monkeypatch)
        report = orch.review('password = "secret"\neval(x)\n', "bad.py")
        assert 0 <= report.overall_score <= 100

    def test_critical_count_correct(self, monkeypatch):
        orch = self._make_orchestrator(monkeypatch)
        # Two critical findings: hardcoded secret + eval
        code = 'password = "secret123"\nresult = eval(user_input)\n'
        report = orch.review(code, "test.py")
        assert report.critical_count >= 2

    def test_format_report_returns_string(self, monkeypatch):
        orch = self._make_orchestrator(monkeypatch)
        report = orch.review("x = 1\n", "test.py")
        formatted = orch.format_report(report)
        assert isinstance(formatted, str)
        assert "Code Review Report" in formatted

    def test_format_report_contains_score(self, monkeypatch):
        orch = self._make_orchestrator(monkeypatch)
        report = orch.review("x = 1\n", "test.py")
        formatted = orch.format_report(report)
        assert "Overall Score" in formatted

    def test_recommendations_list_populated(self, monkeypatch):
        orch = self._make_orchestrator(monkeypatch)
        code = 'password = "secret"\neval(x)\n'
        report = orch.review(code, "test.py")
        assert isinstance(report.recommendations, list)
        assert len(report.recommendations) > 0

    def test_weighted_score_security_heavy(self, monkeypatch):
        """Security issues should drag the overall score down more than style issues."""
        monkeypatch.setattr("core.base_agent.BaseAgent.llm_call", lambda self, prompt: "")
        monkeypatch.setattr(
            "utils.llm_client.LLMClient.chat_complete",
            lambda self, messages, **kw: "",
        )
        agents = [SecurityAgent(), PerformanceAgent(), StyleAgent()]
        orch = OrchestratorAgent(agents)

        # Code with only a critical security issue
        sec_code = 'password = "hunter2"\n'
        sec_report = orch.review(sec_code, "sec.py")

        # Code with only a style issue (missing docstring)
        style_code = "def foo(x):\n    return x\n"
        style_report = orch.review(style_code, "style.py")

        # Security-heavy code should score lower overall
        assert sec_report.overall_score < style_report.overall_score


# ---------------------------------------------------------------------------
# Integration: sample_code.py should trigger multiple agents
# ---------------------------------------------------------------------------

class TestSampleCodeIntegration:
    def test_sample_code_triggers_security_findings(self, monkeypatch):
        monkeypatch.setattr("core.base_agent.BaseAgent.llm_call", lambda self, prompt: "")
        agent = SecurityAgent()
        sample_path = os.path.join(os.path.dirname(__file__), "..", "examples", "sample_code.py")
        with open(sample_path) as f:
            code = f.read()
        result = agent.analyze(code, "sample_code.py")
        assert len(result.findings) >= 3  # password, sql injection, eval, debug, md5

    def test_sample_code_triggers_performance_findings(self, monkeypatch):
        monkeypatch.setattr("core.base_agent.BaseAgent.llm_call", lambda self, prompt: "")
        agent = PerformanceAgent()
        sample_path = os.path.join(os.path.dirname(__file__), "..", "examples", "sample_code.py")
        with open(sample_path) as f:
            code = f.read()
        result = agent.analyze(code, "sample_code.py")
        rule_ids = [f.rule_id for f in result.findings]
        assert "PERF-001" in rule_ids  # nested loop

    def test_sample_code_triggers_style_findings(self, monkeypatch):
        monkeypatch.setattr("core.base_agent.BaseAgent.llm_call", lambda self, prompt: "")
        agent = StyleAgent()
        sample_path = os.path.join(os.path.dirname(__file__), "..", "examples", "sample_code.py")
        with open(sample_path) as f:
            code = f.read()
        result = agent.analyze(code, "sample_code.py")
        rule_ids = [f.rule_id for f in result.findings]
        assert "STYLE-002" in rule_ids  # missing docstrings
