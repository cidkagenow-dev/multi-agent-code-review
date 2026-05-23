"""
Performance Agent — static pattern matching + LLM algorithmic analysis.
"""

from __future__ import annotations

import re
from typing import List, Tuple

from core.base_agent import BaseAgent
from core.models import AgentResult, Finding, Severity


SEVERITY_DEDUCTIONS = {
    Severity.CRITICAL: 25,
    Severity.HIGH: 15,
    Severity.MEDIUM: 8,
    Severity.LOW: 3,
    Severity.INFO: 0,
}


class PerformanceAgent(BaseAgent):
    name = "performance"
    role = "Performance Engineer"

    def analyze(self, code: str, filename: str) -> AgentResult:
        findings: List[Finding] = []
        lines = code.splitlines()

        findings.extend(self._check_nested_loops(lines))
        findings.extend(self._check_db_calls_in_loop(lines))
        findings.extend(self._check_missing_pagination(lines))
        findings.extend(self._check_sync_sleep_in_async(lines))
        findings.extend(self._check_large_list_comprehension(lines))
        findings.extend(self._check_missing_cache(lines))

        llm_findings = self._llm_performance_analysis(code, filename)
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

    def _check_nested_loops(self, lines: List[str]) -> List[Finding]:
        """Detect for/while loops nested inside another for/while loop."""
        findings: List[Finding] = []
        loop_pattern = re.compile(r"^\s*(for |while )")
        indent_stack: List[int] = []

        for lineno, line in enumerate(lines, start=1):
            stripped = line.lstrip()
            indent = len(line) - len(stripped)

            # Pop stack entries that are at a deeper or equal indent (we've left those blocks)
            while indent_stack and indent_stack[-1] >= indent:
                indent_stack.pop()

            if loop_pattern.match(line):
                if indent_stack:  # There's already an outer loop on the stack
                    findings.append(
                        Finding(
                            rule_id="PERF-001",
                            name="Nested Loop (O(n²) or worse)",
                            severity=Severity.HIGH,
                            line=lineno,
                            snippet=line.strip(),
                            description=(
                                "A loop is nested inside another loop, resulting in at least O(n²) "
                                "time complexity. Consider flattening the logic or using a set/dict "
                                "for O(1) lookups."
                            ),
                            agent=self.name,
                        )
                    )
                indent_stack.append(indent)

        return findings

    def _check_db_calls_in_loop(self, lines: List[str]) -> List[Finding]:
        """Detect ORM/DB query calls inside a loop body."""
        findings: List[Finding] = []
        db_pattern = re.compile(
            r"(?i)\.(filter|get|all|execute|query|find|find_one|fetchone|fetchall|save|update|delete)\s*\("
        )
        loop_pattern = re.compile(r"^\s*(for |while )")
        in_loop_indent: List[int] = []

        for lineno, line in enumerate(lines, start=1):
            indent = len(line) - len(line.lstrip())

            # Maintain loop indent stack
            while in_loop_indent and in_loop_indent[-1] >= indent:
                in_loop_indent.pop()

            if loop_pattern.match(line):
                in_loop_indent.append(indent)
                continue

            if in_loop_indent and db_pattern.search(line):
                findings.append(
                    Finding(
                        rule_id="PERF-002",
                        name="Repeated DB Call in Loop",
                        severity=Severity.HIGH,
                        line=lineno,
                        snippet=line.strip(),
                        description=(
                            "A database query is executed inside a loop. This causes N+1 query "
                            "problems. Batch the query outside the loop or use select_related/prefetch."
                        ),
                        agent=self.name,
                    )
                )

        return findings

    def _check_missing_pagination(self, lines: List[str]) -> List[Finding]:
        """Flag .all() or fetchall() without any LIMIT/offset/paginate nearby."""
        findings: List[Finding] = []
        all_pattern = re.compile(r"(?i)\.(all|fetchall)\s*\(\s*\)")

        for lineno, line in enumerate(lines, start=1):
            if all_pattern.search(line):
                # Check surrounding 5 lines for pagination hints
                start = max(0, lineno - 3)
                end = min(len(lines), lineno + 3)
                context = " ".join(lines[start:end]).lower()
                if not any(kw in context for kw in ("limit", "offset", "paginate", "paginator", "page")):
                    findings.append(
                        Finding(
                            rule_id="PERF-003",
                            name="Missing Pagination",
                            severity=Severity.MEDIUM,
                            line=lineno,
                            snippet=line.strip(),
                            description=(
                                "Fetching all records without pagination can cause memory exhaustion "
                                "and slow responses on large datasets. Add LIMIT/OFFSET or use a paginator."
                            ),
                            agent=self.name,
                        )
                    )

        return findings

    def _check_sync_sleep_in_async(self, lines: List[str]) -> List[Finding]:
        """Detect time.sleep() inside an async def."""
        findings: List[Finding] = []
        async_def_pattern = re.compile(r"^\s*async\s+def\s+")
        sleep_pattern = re.compile(r"\btime\.sleep\s*\(")
        in_async = False
        async_indent = -1

        for lineno, line in enumerate(lines, start=1):
            indent = len(line) - len(line.lstrip())
            if async_def_pattern.match(line):
                in_async = True
                async_indent = indent
            elif in_async and line.strip() and indent <= async_indent and not line.strip().startswith("#"):
                # We've left the async function body
                if not async_def_pattern.match(line):
                    in_async = False

            if in_async and sleep_pattern.search(line):
                findings.append(
                    Finding(
                        rule_id="PERF-004",
                        name="Synchronous sleep() in Async Function",
                        severity=Severity.HIGH,
                        line=lineno,
                        snippet=line.strip(),
                        description=(
                            "time.sleep() blocks the entire event loop. "
                            "Use 'await asyncio.sleep()' inside async functions."
                        ),
                        agent=self.name,
                    )
                )

        return findings

    def _check_large_list_comprehension(self, lines: List[str]) -> List[Finding]:
        """Flag list comprehensions that iterate over potentially large collections."""
        findings: List[Finding] = []
        # Heuristic: list comp with .all(), range with large literal, or nested comprehension
        pattern = re.compile(
            r"\[.+\s+for\s+.+\s+in\s+.+\.(all|fetchall)\s*\(\s*\)"
            r"|\[.+\s+for\s+.+\s+in\s+\[.+\s+for\s+"  # nested comprehension
        )

        for lineno, line in enumerate(lines, start=1):
            if pattern.search(line):
                findings.append(
                    Finding(
                        rule_id="PERF-005",
                        name="Large List Comprehension",
                        severity=Severity.MEDIUM,
                        line=lineno,
                        snippet=line.strip(),
                        description=(
                            "Building a large list in memory via a comprehension over an unbounded "
                            "source can exhaust memory. Consider a generator expression or lazy iteration."
                        ),
                        agent=self.name,
                    )
                )

        return findings

    def _check_missing_cache(self, lines: List[str]) -> List[Finding]:
        """Flag expensive-looking functions that lack caching decorators."""
        findings: List[Finding] = []
        expensive_pattern = re.compile(
            r"(?i)def\s+\w*(fetch|load|compute|calculate|process|generate|build)\w*\s*\("
        )
        cache_decorators = {"@cache", "@lru_cache", "@cached_property", "@cached", "@memoize"}

        for lineno, line in enumerate(lines, start=1):
            if expensive_pattern.search(line):
                # Check the two lines above for a cache decorator
                prev_lines = [lines[i].strip() for i in range(max(0, lineno - 3), lineno - 1)]
                if not any(dec in " ".join(prev_lines) for dec in cache_decorators):
                    findings.append(
                        Finding(
                            rule_id="PERF-006",
                            name="Missing Caching Hint",
                            severity=Severity.LOW,
                            line=lineno,
                            snippet=line.strip(),
                            description=(
                                "This function name suggests an expensive operation but has no "
                                "caching decorator. Consider @functools.lru_cache or @functools.cache "
                                "if the function is pure."
                            ),
                            agent=self.name,
                        )
                    )

        return findings

    # ------------------------------------------------------------------
    # LLM analysis
    # ------------------------------------------------------------------

    def _llm_performance_analysis(self, code: str, filename: str) -> List[Finding]:
        prompt = f"""You are reviewing the following Python file for performance issues.
File: {filename}

```python
{code}
```

Focus on algorithmic complexity, inefficient data structures, and scalability problems
NOT already covered by these rule IDs: PERF-001 through PERF-006.

Return a JSON array of findings. Each finding must have:
  - rule_id (string, e.g. "PERF-LLM-1")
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
            finding = self._safe_finding(item, f"PERF-LLM-{i}", item.get("name", "LLM Performance Finding"))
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
            return f"No performance issues detected. Score: {score:.0f}/100."
        counts: dict = {}
        for f in findings:
            counts[f.severity] = counts.get(f.severity, 0) + 1
        parts = [f"{v} {k.value}" for k, v in counts.items()]
        return (
            f"Found {len(findings)} performance issue(s): {', '.join(parts)}. "
            f"Score: {score:.0f}/100."
        )
