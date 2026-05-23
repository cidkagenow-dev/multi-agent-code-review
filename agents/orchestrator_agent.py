"""
Orchestrator Agent — runs all agents in parallel and merges results into a ReviewReport.
"""

from __future__ import annotations

import logging
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import List, Optional

from core.base_agent import BaseAgent
from core.models import AgentResult, Finding, ReviewReport, Severity
from utils.llm_client import LLMClient

logger = logging.getLogger(__name__)


class OrchestratorAgent:
    """
    Coordinates multiple review agents, runs them in parallel, and merges
    their results into a single ReviewReport with an LLM-generated summary.
    """

    # Weighted contribution of each agent to the overall score
    SCORE_WEIGHTS = {
        "security": 0.40,
        "performance": 0.35,
        "style": 0.25,
    }

    def __init__(self, agents: List[BaseAgent], max_workers: int = 4) -> None:
        self.agents = agents
        self.max_workers = max_workers
        self._llm = LLMClient()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def review(self, code: str, filename: str) -> ReviewReport:
        """
        Run all agents in parallel against *code* and return a ReviewReport.
        """
        agent_results: List[AgentResult] = self._run_agents_parallel(code, filename)

        overall_score = self._compute_overall_score(agent_results)
        critical_count = sum(
            1 for ar in agent_results for f in ar.findings if f.severity == Severity.CRITICAL
        )
        high_count = sum(
            1 for ar in agent_results for f in ar.findings if f.severity == Severity.HIGH
        )

        final_summary, recommendations = self._llm_synthesize(agent_results, filename, overall_score)

        return ReviewReport(
            filename=filename,
            agents_results=agent_results,
            overall_score=round(overall_score, 1),
            critical_count=critical_count,
            high_count=high_count,
            final_summary=final_summary,
            recommendations=recommendations,
            timestamp=datetime.utcnow(),
        )

    def format_report(self, report: ReviewReport) -> str:
        """Render a ReviewReport as a pretty Markdown string."""
        lines: List[str] = []

        # Header
        lines.append(f"# Code Review Report: `{report.filename}`")
        lines.append(f"\n> Generated at {report.timestamp.strftime('%Y-%m-%d %H:%M:%S UTC')}\n")

        # Score banner
        score_emoji = self._score_emoji(report.overall_score)
        lines.append(f"## Overall Score: {score_emoji} {report.overall_score:.1f}/100\n")
        lines.append(f"- 🔴 Critical issues: **{report.critical_count}**")
        lines.append(f"- 🟠 High issues: **{report.high_count}**\n")

        # Summary
        lines.append("## Summary\n")
        lines.append(report.final_summary + "\n")

        # Recommendations
        if report.recommendations:
            lines.append("## Top Recommendations\n")
            for i, rec in enumerate(report.recommendations, start=1):
                lines.append(f"{i}. {rec}")
            lines.append("")

        # Per-agent results
        lines.append("## Agent Results\n")
        for ar in report.agents_results:
            lines.append(f"### {ar.agent.title()} Agent — Score: {ar.score:.0f}/100")
            lines.append(f"*{ar.summary}*\n")
            if ar.findings:
                lines.append("| Severity | Rule | Line | Description |")
                lines.append("|----------|------|------|-------------|")
                for f in ar.findings:
                    line_str = str(f.line) if f.line else "—"
                    desc = f.description[:80] + "…" if len(f.description) > 80 else f.description
                    lines.append(
                        f"| {f.severity.value.upper()} | {f.rule_id}: {f.name} | {line_str} | {desc} |"
                    )
                lines.append("")
            else:
                lines.append("✅ No issues found.\n")

        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _run_agents_parallel(self, code: str, filename: str) -> List[AgentResult]:
        results: List[AgentResult] = []
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            future_to_agent = {
                executor.submit(agent.analyze, code, filename): agent
                for agent in self.agents
            }
            for future in as_completed(future_to_agent):
                agent = future_to_agent[future]
                try:
                    result = future.result()
                    results.append(result)
                except Exception as exc:
                    logger.error("Agent %s raised an exception: %s", agent.name, exc)
                    # Produce a minimal fallback result so the report is still complete
                    results.append(
                        AgentResult(
                            agent=agent.name,
                            role=agent.role,
                            findings=[],
                            score=100.0,
                            summary=f"Agent failed with error: {exc}",
                        )
                    )
        return results

    def _compute_overall_score(self, agent_results: List[AgentResult]) -> float:
        """Weighted average: security 40%, performance 35%, style 25%."""
        weighted_sum = 0.0
        total_weight = 0.0
        for ar in agent_results:
            weight = self.SCORE_WEIGHTS.get(ar.agent, 0.0)
            weighted_sum += ar.score * weight
            total_weight += weight

        if total_weight == 0:
            # Fallback: simple average
            return sum(ar.score for ar in agent_results) / len(agent_results) if agent_results else 100.0

        # Normalise in case not all agents ran
        return weighted_sum / total_weight

    def _llm_synthesize(
        self, agent_results: List[AgentResult], filename: str, overall_score: float
    ):
        """Ask the LLM to produce a final summary and top-5 recommendations."""
        findings_text = []
        for ar in agent_results:
            for f in ar.findings:
                findings_text.append(
                    f"[{f.severity.value.upper()}] {f.rule_id} ({ar.agent}): {f.description}"
                )

        findings_block = "\n".join(findings_text) if findings_text else "No issues found."

        prompt = f"""You are a senior engineering lead summarising a code review for '{filename}'.
Overall score: {overall_score:.1f}/100.

Findings from all agents:
{findings_block}

Produce a JSON object with exactly two keys:
  "summary": a 2-3 sentence plain-English summary of the code quality and main concerns.
  "recommendations": a JSON array of exactly 5 concise, actionable recommendations (strings).

Return only the JSON object, no prose."""

        raw = self._llm.chat_complete(
            messages=[
                {
                    "role": "system",
                    "content": "You are a senior engineering lead. Respond only with valid JSON.",
                },
                {"role": "user", "content": prompt},
            ]
        )

        summary, recommendations = self._parse_synthesis(raw, agent_results, overall_score)
        return summary, recommendations

    def _parse_synthesis(
        self,
        raw: str,
        agent_results: List[AgentResult],
        overall_score: float,
    ):
        """Parse the LLM synthesis response, falling back to auto-generated text."""
        import json
        import re

        if raw:
            cleaned = re.sub(r"```(?:json)?\s*", "", raw).strip().rstrip("`").strip()
            match = re.search(r"\{.*\}", cleaned, re.DOTALL)
            if match:
                try:
                    data = json.loads(match.group(0))
                    summary = data.get("summary", "")
                    recs = data.get("recommendations", [])
                    if summary and isinstance(recs, list) and recs:
                        return summary, [str(r) for r in recs[:5]]
                except json.JSONDecodeError:
                    pass

        # Fallback: build summary from agent results
        all_findings: List[Finding] = [f for ar in agent_results for f in ar.findings]
        critical = [f for f in all_findings if f.severity == Severity.CRITICAL]
        high = [f for f in all_findings if f.severity == Severity.HIGH]

        if not all_findings:
            summary = (
                f"The code review found no issues across all agents. "
                f"Overall score is {overall_score:.0f}/100, indicating high quality code."
            )
        else:
            summary = (
                f"The review identified {len(all_findings)} issue(s) across security, performance, "
                f"and style dimensions with an overall score of {overall_score:.0f}/100. "
                f"There are {len(critical)} critical and {len(high)} high severity findings that "
                f"require immediate attention."
            )

        recs: List[str] = []
        for f in sorted(all_findings, key=lambda x: list(Severity).index(x.severity))[:5]:
            recs.append(f"[{f.rule_id}] {f.name}: {f.description[:100]}")

        while len(recs) < 5:
            recs.append("Continue monitoring code quality with automated reviews on every PR.")

        return summary, recs[:5]

    @staticmethod
    def _score_emoji(score: float) -> str:
        if score >= 90:
            return "🟢"
        if score >= 70:
            return "🟡"
        if score >= 50:
            return "🟠"
        return "🔴"
