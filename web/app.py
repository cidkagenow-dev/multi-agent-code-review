"""
Web UI for Multi-Agent Code Review System.
Flask app with a simple paste-and-review interface.
"""

import os
import sys
from pathlib import Path
from flask import Flask, render_template, request, jsonify

# Add parent dir to path so we can import the agents
sys.path.insert(0, str(Path(__file__).parent.parent))

from agents.security_agent import SecurityAgent
from agents.performance_agent import PerformanceAgent
from agents.style_agent import StyleAgent
from agents.orchestrator_agent import OrchestratorAgent

app = Flask(__name__)


def build_orchestrator() -> OrchestratorAgent:
    """Build orchestrator with all three agents."""
    agents = [
        SecurityAgent(),
        PerformanceAgent(),
        StyleAgent(),
    ]
    return OrchestratorAgent(agents=agents)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/review", methods=["POST"])
def review():
    data = request.get_json(silent=True) or {}
    code = (data.get("code") or "").strip()
    filename = data.get("filename") or "snippet.py"
    use_llm = bool(data.get("use_llm", False))

    if not code:
        return jsonify({"error": "No code provided"}), 400

    if len(code) > 50000:
        return jsonify({"error": "Code too large (max 50KB)"}), 400

    # Toggle LLM by setting/unsetting env. The agents read OPENAI_API_KEY at call time.
    original_key = os.environ.get("OPENAI_API_KEY")
    try:
        if not use_llm:
            os.environ["OPENAI_API_KEY"] = ""
        orchestrator = build_orchestrator()
        report = orchestrator.review(code=code, filename=filename)
        return jsonify(report.model_dump(mode="json"))
    except Exception as exc:
        return jsonify({"error": f"Review failed: {exc}"}), 500
    finally:
        if original_key is not None:
            os.environ["OPENAI_API_KEY"] = original_key


@app.route("/api/sample")
def sample():
    """Return the demo sample with intentional bugs."""
    sample_path = Path(__file__).parent.parent / "examples" / "sample_code.py"
    if not sample_path.exists():
        return jsonify({"code": ""})
    return jsonify({"code": sample_path.read_text()})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5050))
    app.run(host="0.0.0.0", port=port, debug=False)
