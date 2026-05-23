#!/usr/bin/env python3
"""
Multi-Agent Code Review System — CLI entry point.

Usage:
    python main.py --file path/to/code.py
    python main.py --file path/to/code.py --output json
    cat code.py | python main.py --output markdown
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys

from dotenv import load_dotenv

load_dotenv()

# Configure logging before importing agents so their loggers inherit the level
logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


def build_orchestrator(model: str | None = None):
    """Instantiate all agents and the orchestrator."""
    if model:
        os.environ["LLM_MODEL"] = model

    from agents.orchestrator_agent import OrchestratorAgent
    from agents.performance_agent import PerformanceAgent
    from agents.security_agent import SecurityAgent
    from agents.style_agent import StyleAgent

    agents = [SecurityAgent(), PerformanceAgent(), StyleAgent()]
    return OrchestratorAgent(agents)


def read_input(file_path: str | None) -> tuple[str, str]:
    """
    Return (code, filename).
    Reads from *file_path* if given, otherwise reads stdin.
    """
    if file_path:
        if not os.path.isfile(file_path):
            print(f"Error: file not found: {file_path}", file=sys.stderr)
            sys.exit(1)
        with open(file_path, "r", encoding="utf-8") as fh:
            return fh.read(), os.path.basename(file_path)
    else:
        if sys.stdin.isatty():
            print("Reading from stdin — paste your code and press Ctrl+D when done.\n", file=sys.stderr)
        return sys.stdin.read(), "<stdin>"


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="code-review",
        description="Multi-Agent Code Review System — security, performance, and style analysis.",
    )
    parser.add_argument(
        "--file", "-f",
        metavar="PATH",
        help="Path to the Python file to review. Reads from stdin if omitted.",
    )
    parser.add_argument(
        "--output", "-o",
        choices=["markdown", "json"],
        default="markdown",
        help="Output format (default: markdown).",
    )
    parser.add_argument(
        "--model", "-m",
        metavar="MODEL",
        default=None,
        help="LLM model name override (e.g. gpt-4o, gpt-4o-mini). "
             "Overrides the LLM_MODEL environment variable.",
    )
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="Skip LLM analysis and run static checks only (faster, no API key needed).",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable verbose logging.",
    )

    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    if args.no_llm:
        # Patch the LLM call to a no-op so no API key is needed
        import core.base_agent as _ba
        import utils.llm_client as _lc
        _ba.BaseAgent.llm_call = lambda self, prompt: ""  # type: ignore[method-assign]
        _lc.LLMClient.chat_complete = lambda self, messages, **kw: ""  # type: ignore[method-assign]

    code, filename = read_input(args.file)

    if not code.strip():
        print("Error: no code to review.", file=sys.stderr)
        sys.exit(1)

    orchestrator = build_orchestrator(args.model)

    print(f"Reviewing '{filename}' with {len(orchestrator.agents)} agents…", file=sys.stderr)

    report = orchestrator.review(code, filename)

    if args.output == "json":
        print(report.model_dump_json(indent=2))
    else:
        print(orchestrator.format_report(report))


if __name__ == "__main__":
    main()
