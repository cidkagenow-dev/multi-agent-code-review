"""
LLM client wrapper around the openai library.
"""

from __future__ import annotations

import logging
import os
from typing import List, Optional

logger = logging.getLogger(__name__)


class LLMClient:
    """
    Thin wrapper around the OpenAI client.

    Configuration is read from environment variables:
      - OPENAI_API_KEY   : API key (required for real calls)
      - OPENAI_BASE_URL  : Base URL for OpenAI-compatible endpoints
      - LLM_MODEL        : Model name (default: gpt-4o-mini)
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
    ) -> None:
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY", "")
        self.base_url = base_url or os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
        self.model = model or os.environ.get("LLM_MODEL", "gpt-4o-mini")

    def chat_complete(
        self,
        messages: List[dict],
        temperature: float = 0.2,
    ) -> str:
        """
        Send a chat completion request and return the assistant's message content.

        Returns an empty string if the call fails for any reason so callers can
        degrade gracefully without crashing.
        """
        try:
            from openai import OpenAI

            client = OpenAI(api_key=self.api_key, base_url=self.base_url)
            response = client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=temperature,
            )
            content = response.choices[0].message.content
            return content if content is not None else ""
        except ImportError:
            logger.error("openai package is not installed. Run: pip install openai>=1.0.0")
            return ""
        except Exception as exc:
            logger.warning("LLMClient.chat_complete failed: %s", exc)
            return ""
