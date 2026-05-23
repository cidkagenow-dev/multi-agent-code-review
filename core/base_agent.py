"""
Abstract base class for all review agents.
"""

from __future__ import annotations

import json
import logging
import os
import re
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from core.models import AgentResult, Finding

logger = logging.getLogger(__name__)


class BaseAgent(ABC):
    """Abstract base for all code review agents."""

    name: str = "base"
    role: str = "Base Agent"

    def __init__(self) -> None:
        self._api_key = os.environ.get("OPENAI_API_KEY", "")
        self._base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
        self._model = os.environ.get("LLM_MODEL", "gpt-4o-mini")

    @abstractmethod
    def analyze(self, code: str, filename: str) -> AgentResult:
        """Analyze the given code and return an AgentResult."""
        ...

    def llm_call(self, prompt: str) -> str:
        """
        Call the OpenAI-compatible LLM API with a single user prompt.
        Returns the assistant message content, or an empty string on failure.
        """
        try:
            from openai import OpenAI

            client = OpenAI(api_key=self._api_key, base_url=self._base_url)
            response = client.chat.completions.create(
                model=self._model,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            f"You are a {self.role} performing a code review. "
                            "Respond only with valid JSON as instructed."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.2,
            )
            return response.choices[0].message.content or ""
        except Exception as exc:
            logger.warning("LLM call failed for agent %s: %s", self.name, exc)
            return ""

    def _parse_llm_findings(self, raw_json: str) -> List[Dict[str, Any]]:
        """
        Safely extract a list of finding dicts from an LLM response.
        Handles markdown code fences and malformed JSON gracefully.
        """
        if not raw_json:
            return []

        # Strip markdown code fences if present
        cleaned = re.sub(r"```(?:json)?\s*", "", raw_json).strip().rstrip("```").strip()

        # Try to locate a JSON array or object
        for pattern in (r"\[.*\]", r"\{.*\}"):
            match = re.search(pattern, cleaned, re.DOTALL)
            if match:
                cleaned = match.group(0)
                break

        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError:
            logger.debug("Could not parse LLM JSON for agent %s: %r", self.name, raw_json[:200])
            return []

        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
        if isinstance(data, dict):
            # Some models wrap the list: {"findings": [...]}
            for key in ("findings", "issues", "results"):
                if key in data and isinstance(data[key], list):
                    return [item for item in data[key] if isinstance(item, dict)]
            return [data]
        return []

    def _safe_finding(self, raw: Dict[str, Any], rule_id: str, name: str) -> Optional[Finding]:
        """Convert a raw dict from the LLM into a Finding, returning None on error."""
        from core.models import Severity

        try:
            severity_raw = str(raw.get("severity", "info")).lower()
            try:
                severity = Severity(severity_raw)
            except ValueError:
                severity = Severity.INFO

            return Finding(
                rule_id=raw.get("rule_id", rule_id),
                name=raw.get("name", name),
                severity=severity,
                line=raw.get("line") or raw.get("line_number"),
                snippet=raw.get("snippet") or raw.get("code"),
                description=raw.get("description") or raw.get("message") or "No description provided.",
                agent=self.name,
            )
        except Exception as exc:
            logger.debug("Could not build Finding from %r: %s", raw, exc)
            return None
