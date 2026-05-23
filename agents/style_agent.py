"""
Style Agent — static pattern matching + LLM naming/clarity analysis.
"""

from __future__ import annotations

import ast
import re
from typing import List

from core.base_agent import BaseAgent
from core.models import AgentResult, Finding, Severity


SEVERITY_DEDUCTIONS = {
    Severity.CRITICAL: 25,
    Severity.HIGH: 15,
    Severity.MEDIUM: 8,
    Severity.LOW: 3,
    Severity.INFO: 0,
}


class StyleAgent(BaseAgent):
    name = "style"
    role = "Code Style Reviewer"

    def analyze(self, code: str, filename: str) -> AgentResult:
        findings: List[Finding] = []
        lines = code.splitlines()

        findings.extend(self._check_long_functions(code, lines))
        findings.extend(self._check_missing_docstrings(code, lines))
        findings.extend(self._check_magic_numbers(lines))
        findings.extend(self._check_too_many_args(code, lines))
        findings.extend(self._check_deep_nesting(lines))
        findings.extend(self._check_todo_fixme(lines))

        llm_findings = self._llm_style_analysis(code, filename)
        findings.extend(llm_findings)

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
    # Static checks
    # ------------------------------------------------------------------

    def _check_long_functions(self, code: str, lines: List[str]) -> List[Finding]:
        """Flag functions longer than 50 lines using AST."""
        findings: List[Finding] = []
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return findings

        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                start = node.lineno
                end = node.end_lineno or start
                length = end - start + 1
                if length > 50:
                    findings.append(
                        Finding(
                            rule_id="STYLE-001",
                            name="Function Too Long (>50 lines)",
                            severity=Severity.MEDIUM,
                            line=start,
                            snippet=lines[start - 1].strip() if start <= len(lines) else None,
                            description=(
                                f"Function '{node.name}' is {length} lines long. "
                                "Functions longer than 50 lines are hard to read and test. "
                                "Consider breaking it into smaller, focused functions."
                            ),
                            agent=self.name,
                        )
                    )
        return findings

    def _check_missing_docstrings(self, code: str, lines: List[str]) -> List[Finding]:
        """Flag public functions/classes that lack a docstring."""
        findings: List[Finding] = []
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return findings

        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                # Skip private/dunder names
                if node.name.startswith("_"):
                    continue
                if not (node.body and isinstance(node.body[0], ast.Expr) and
                        isinstance(node.body[0].value, ast.Constant) and
                        isinstance(node.body[0].value.value, str)):
                    kind = "Class" if isinstance(node, ast.ClassDef) else "Function"
                    findings.append(
                        Finding(
                            rule_id="STYLE-002",
                            name=f"Missing Docstring on Public {kind}",
                            severity=Severity.LOW,
                            line=node.lineno,
                            snippet=lines[node.lineno - 1].strip() if node.lineno <= len(lines) else None,
                            description=(
                                f"Public {kind.lower()} '{node.name}' has no docstring. "
                                "Add a docstring to describe its purpose, parameters, and return value."
                            ),
                            agent=self.name,
                        )
                    )
        return findings

    def _check_magic_numbers(self, lines: List[str]) -> List[Finding]:
        """Flag numeric literals that are not 0, 1, or -1 outside of assignments to constants."""
        findings: List[Finding] = []
        # Match bare numeric literals in expressions (not in assignments like CONSTANT = 42)
        magic_pattern = re.compile(r"(?<![=\w])\b([2-9]\d{1,}|\d{3,})\b")
        constant_assign = re.compile(r"^[A-Z_][A-Z0-9_]*\s*=")

        for lineno, line in enumerate(lines, start=1):
            stripped = line.strip()
            # Skip comments, constant definitions, and import lines
            if stripped.startswith("#") or constant_assign.match(stripped) or stripped.startswith("import"):
                continue
            for match in magic_pattern.finditer(line):
                findings.append(
                    Finding(
                        rule_id="STYLE-003",
                        name="Magic Number",
                        severity=Severity.LOW,
                        line=lineno,
                        snippet=line.strip(),
                        description=(
                            f"Magic number '{match.group()}' found. "
                            "Replace with a named constant to improve readability."
                        ),
                        agent=self.name,
                    )
                )
                break  # One finding per line is enough

        return findings

    def _check_too_many_args(self, code: str, lines: List[str]) -> List[Finding]:
        """Flag functions with more than 5 parameters (excluding self/cls)."""
        findings: List[Finding] = []
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return findings

        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                args = node.args
                all_args = args.args + args.posonlyargs + args.kwonlyargs
                # Exclude self and cls
                param_names = [a.arg for a in all_args if a.arg not in ("self", "cls")]
                if len(param_names) > 5:
                    findings.append(
                        Finding(
                            rule_id="STYLE-004",
                            name="Too Many Arguments (>5)",
                            severity=Severity.MEDIUM,
                            line=node.lineno,
                            snippet=lines[node.lineno - 1].strip() if node.lineno <= len(lines) else None,
                            description=(
                                f"Function '{node.name}' has {len(param_names)} parameters. "
                                "Consider grouping related parameters into a dataclass or config object."
                            ),
                            agent=self.name,
                        )
                    )
        return findings

    def _check_deep_nesting(self, lines: List[str]) -> List[Finding]:
        """Flag lines indented more than 4 levels (16 spaces / 4 tabs)."""
        findings: List[Finding] = []
        reported_blocks: set = set()

        for lineno, line in enumerate(lines, start=1):
            if not line.strip() or line.strip().startswith("#"):
                continue
            # Count leading spaces (treat tab as 4 spaces)
            expanded = line.expandtabs(4)
            indent = len(expanded) - len(expanded.lstrip())
            level = indent // 4

            if level > 4:
                # Report once per contiguous deep block
                block_key = (lineno // 5)
                if block_key not in reported_blocks:
                    reported_blocks.add(block_key)
                    findings.append(
                        Finding(
                            rule_id="STYLE-005",
                            name="Deeply Nested Code (>4 levels)",
                            severity=Severity.MEDIUM,
                            line=lineno,
                            snippet=line.strip(),
                            description=(
                                f"Code is nested {level} levels deep at line {lineno}. "
                                "Deep nesting reduces readability. Consider early returns, "
                                "guard clauses, or extracting logic into helper functions."
                            ),
                            agent=self.name,
                        )
                    )
        return findings

    def _check_todo_fixme(self, lines: List[str]) -> List[Finding]:
        """Flag TODO and FIXME comments."""
        findings: List[Finding] = []
        pattern = re.compile(r"#.*\b(TODO|FIXME|HACK|XXX)\b", re.IGNORECASE)

        for lineno, line in enumerate(lines, start=1):
            match = pattern.search(line)
            if match:
                findings.append(
                    Finding(
                        rule_id="STYLE-006",
                        name="TODO/FIXME Comment",
                        severity=Severity.INFO,
                        line=lineno,
                        snippet=line.strip(),
                        description=(
                            f"'{match.group(1).upper()}' comment found. "
                            "Track unfinished work in an issue tracker rather than inline comments."
                        ),
                        agent=self.name,
                    )
                )
        return findings

    # ------------------------------------------------------------------
    # LLM analysis
    # ------------------------------------------------------------------

    def _llm_style_analysis(self, code: str, filename: str) -> List[Finding]:
        prompt = f"""You are reviewing the following Python file for code style and clarity issues.
File: {filename}

```python
{code}
```

Focus on: poor naming conventions, unclear variable names, overly complex expressions,
inconsistent style, and readability problems NOT already covered by STYLE-001 through STYLE-006.

Return a JSON array of findings. Each finding must have:
  - rule_id (string, e.g. "STYLE-LLM-1")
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
            finding = self._safe_finding(item, f"STYLE-LLM-{i}", item.get("name", "LLM Style Finding"))
            if finding:
                results.append(finding)
        return results

    # ------------------------------------------------------------------
    # Scoring & summary
    # ------------------------------------------------------------------

    def _compute_score(self, findings: List[Finding]) -> float:
        score = 100.0
        for f in findings:
            score -= SEVERITY_DEDUCTIONS.get(f.severity, 0)
        return max(0.0, score)

    def _build_summary(self, findings: List[Finding], score: float) -> str:
        if not findings:
            return f"No style issues detected. Score: {score:.0f}/100."
        counts: dict = {}
        for f in findings:
            counts[f.severity] = counts.get(f.severity, 0) + 1
        parts = [f"{v} {k.value}" for k, v in counts.items()]
        return (
            f"Found {len(findings)} style issue(s): {', '.join(parts)}. "
            f"Score: {score:.0f}/100."
        )
