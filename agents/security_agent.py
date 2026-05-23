"""
Security Agent — static pattern matching + LLM contextual analysis.
"""

from __future__ import annotations

import re
from typing import List, NamedTuple

from core.base_agent import BaseAgent
from core.models import AgentResult, Finding, Severity


class SecurityRule(NamedTuple):
    rule_id: str
    name: str
    severity: Severity
    pattern: re.Pattern


def _r(rule_id: str, name: str, severity: Severity, pattern: str, flags: int = re.IGNORECASE) -> SecurityRule:
    return SecurityRule(rule_id, name, severity, re.compile(pattern, flags))


SECURITY_RULES: List[SecurityRule] = [
    _r(
        "SEC-001",
        "Hardcoded Secret",
        Severity.CRITICAL,
        r'(password|passwd|secret|api_key|apikey|token|auth_token)\s*=\s*["\'][^"\']{4,}["\']',
    ),
    _r(
        "SEC-002",
        "SQL Injection",
        Severity.CRITICAL,
        r'(execute|cursor\.execute|raw\(|\.query\()\s*[(\s]*f["\']'
        r'|(execute|cursor\.execute|raw\(|\.query\()\s*[(\s]*["\'][^"\']*%\s*\(',
    ),
    _r(
        "SEC-003",
        "Shell Injection",
        Severity.HIGH,
        r'(os\.system|subprocess\.call|subprocess\.run|popen)\s*\(\s*f["\']'
        r'|(os\.system|subprocess\.call|subprocess\.run|popen)\s*\(\s*["\'][^"\']*%',
    ),
    _r(
        "SEC-004",
        "Insecure Deserialization",
        Severity.HIGH,
        r'pickle\.loads?\s*\(|yaml\.load\s*\([^)]*\)',
    ),
    _r(
        "SEC-005",
        "Weak Cryptography",
        Severity.MEDIUM,
        r'hashlib\.(md5|sha1)\s*\(',
    ),
    _r(
        "SEC-006",
        "Debug Mode Enabled",
        Severity.HIGH,
        r'app\.run\s*\([^)]*debug\s*=\s*True|(?<!["\'])DEBUG\s*=\s*True',
    ),
    SecurityRule(
        "SEC-007",
        "Dangerous eval() Usage",
        Severity.CRITICAL,
        re.compile(r'\beval\s*\('),
    ),
    _r(
        "SEC-008",
        "Unvalidated Redirect",
        Severity.MEDIUM,
        r'redirect\s*\(\s*request\.|HttpResponseRedirect\s*\(\s*request\.',
    ),
]

SEVERITY_DEDUCTIONS = {
    Severity.CRITICAL: 25,
    Severity.HIGH: 15,
    Severity.MEDIUM: 8,
    Severity.LOW: 3,
    Severity.INFO: 0,
}


class SecurityAgent(BaseAgent):
    name = "security"
    role = "Security Analyst"

    def analyze(self, code: str, filename: str) -> AgentResult:
        findings: List[Finding] = []
        lines = code.splitlines()

        # --- Static pattern analysis ---
        for rule in SECURITY_RULES:
            for lineno, line in enumerate(lines, start=1):
                if rule.pattern.search(line):
                    findings.append(
                        Finding(
                            rule_id=rule.rule_id,
                            name=rule.name,
                            severity=rule.severity,
                            line=lineno,
                            snippet=line.strip(),
                            description=self._rule_description(rule.rule_id),
                            agent=self.name,
                        )
                    )

        # --- LLM contextual analysis ---
        llm_findings = self._llm_security_analysis(code, filename)
        findings.extend(llm_findings)

        # Deduplicate by (rule_id, line)
        seen: set = set()
        unique: List[Finding] = []
        for f in findings:
            key = (f.rule_id, f.line)
            if key not in seen:
                seen.add(key)
                unique.append(f)

        score = self._compute_score(unique)
        summary = self._build_summary(unique, score)

        return AgentResult(
            agent=self.name,
            role=self.role,
            findings=unique,
            score=score,
            summary=summary,
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _rule_description(self, rule_id: str) -> str:
        descriptions = {
            "SEC-001": (
                "A secret or credential appears to be hardcoded in the source. "
                "Use environment variables or a secrets manager instead."
            ),
            "SEC-002": (
                "User-controlled input is interpolated directly into a SQL query, "
                "enabling SQL injection. Use parameterised queries."
            ),
            "SEC-003": (
                "User-controlled data is passed to a shell command, enabling "
                "command injection. Use subprocess with a list of arguments."
            ),
            "SEC-004": (
                "Deserialising untrusted data with pickle or unsafe yaml.load can "
                "execute arbitrary code. Use safe alternatives."
            ),
            "SEC-005": (
                "MD5 and SHA-1 are cryptographically broken. Use SHA-256 or stronger."
            ),
            "SEC-006": (
                "Debug mode exposes stack traces and interactive debuggers to end users. "
                "Disable in production."
            ),
            "SEC-007": (
                "eval() executes arbitrary Python code. Avoid it; use ast.literal_eval "
                "for safe expression evaluation."
            ),
            "SEC-008": (
                "Redirecting to a URL taken directly from the request can enable open "
                "redirect attacks. Validate the target URL against an allowlist."
            ),
        }
        return descriptions.get(rule_id, "Security issue detected.")

    def _llm_security_analysis(self, code: str, filename: str) -> List[Finding]:
        prompt = f"""You are reviewing the following Python file for security vulnerabilities.
File: {filename}

```python
{code}
```

Identify any security issues NOT already covered by these rule IDs: {[r[0] for r in SECURITY_RULES]}.
Return a JSON array of findings. Each finding must have:
  - rule_id (string, e.g. "SEC-LLM-1")
  - name (string)
  - severity ("critical"|"high"|"medium"|"low"|"info")
  - line (integer or null)
  - snippet (string or null)
  - description (string)

Return only the JSON array, no prose."""

        raw = self.llm_call(prompt)
        raw_findings = self._parse_llm_findings(raw)
        results: List[Finding] = []
        for i, item in enumerate(raw_findings, start=1):
            finding = self._safe_finding(item, f"SEC-LLM-{i}", item.get("name", "LLM Security Finding"))
            if finding:
                results.append(finding)
        return results

    def _compute_score(self, findings: List[Finding]) -> float:
        score = 100.0
        for f in findings:
            score -= SEVERITY_DEDUCTIONS.get(f.severity, 0)
        return max(0.0, score)

    def _build_summary(self, findings: List[Finding], score: float) -> str:
        if not findings:
            return f"No security issues detected. Score: {score:.0f}/100."
        counts = {}
        for f in findings:
            counts[f.severity] = counts.get(f.severity, 0) + 1
        parts = [f"{v} {k.value}" for k, v in counts.items()]
        return (
            f"Found {len(findings)} security issue(s): {', '.join(parts)}. "
            f"Score: {score:.0f}/100."
        )
