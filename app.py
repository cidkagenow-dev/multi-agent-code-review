"""
Flask web UI for the Multi-Agent Code Review System.
Run: python app.py
"""

from __future__ import annotations

import logging
import os
import sys

# Ensure project root is on the path so agent imports work
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Patch out LLM calls by default — no API key needed for demo
import core.base_agent as _ba
import utils.llm_client as _lc

_ba.BaseAgent.llm_call = lambda self, prompt: ""  # type: ignore[method-assign]
_lc.LLMClient.chat_complete = lambda self, messages, **kw: ""  # type: ignore[method-assign]

from flask import Flask, jsonify, render_template, request

from agents.orchestrator_agent import OrchestratorAgent
from agents.performance_agent import PerformanceAgent
from agents.security_agent import SecurityAgent
from agents.style_agent import StyleAgent

logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

app = Flask(__name__)

SAMPLE_CODE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "examples", "sample_code.py")


def build_orchestrator() -> OrchestratorAgent:
    agents = [SecurityAgent(), PerformanceAgent(), StyleAgent()]
    return OrchestratorAgent(agents)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/sample")
def sample():
    try:
        with open(SAMPLE_CODE_PATH, "r", encoding="utf-8") as fh:
            return fh.read(), 200, {"Content-Type": "text/plain; charset=utf-8"}
    except FileNotFoundError:
        return "Sample file not found.", 404


@app.route("/review", methods=["POST"])
def review():
    data = request.get_json(force=True, silent=True) or {}
    code: str = data.get("code", "").strip()
    filename: str = data.get("filename", "untitled.py").strip() or "untitled.py"

    if not code:
        return jsonify({"error": "No code provided."}), 400

    try:
        orchestrator = build_orchestrator()
        report = orchestrator.review(code, filename)
        markdown = orchestrator.format_report(report)

        # Build per-agent score map for the UI
        agent_scores = {ar.agent: round(ar.score, 1) for ar in report.agents_results}

        findings_count = sum(len(ar.findings) for ar in report.agents_results)
        high_count = report.high_count

        return jsonify(
            {
                "report": markdown,
                "score": report.overall_score,
                "findings_count": findings_count,
                "critical_count": report.critical_count,
                "high_count": high_count,
                "agent_scores": agent_scores,
            }
        )
    except Exception as exc:
        logging.exception("Review failed")
        return jsonify({"error": str(exc)}), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=7860, debug=False)
