"""
Pydantic models for the multi-agent code review system.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class Severity(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class Finding(BaseModel):
    rule_id: str = Field(..., description="Unique rule identifier, e.g. SEC-001")
    name: str = Field(..., description="Short human-readable rule name")
    severity: Severity
    line: Optional[int] = Field(None, description="Line number where the issue was found")
    snippet: Optional[str] = Field(None, description="Relevant code snippet")
    description: str = Field(..., description="Detailed description of the issue")
    agent: str = Field(..., description="Name of the agent that produced this finding")


class AgentResult(BaseModel):
    agent: str = Field(..., description="Agent name")
    role: str = Field(..., description="Agent role description")
    findings: List[Finding] = Field(default_factory=list)
    score: float = Field(..., ge=0, le=100, description="Agent score 0-100")
    summary: str = Field(..., description="Short summary from this agent")


class ReviewReport(BaseModel):
    filename: str
    agents_results: List[AgentResult] = Field(default_factory=list)
    overall_score: float = Field(..., ge=0, le=100)
    critical_count: int = Field(default=0)
    high_count: int = Field(default=0)
    final_summary: str = Field(..., description="2-3 sentence overall summary")
    recommendations: List[str] = Field(default_factory=list, description="Top 5 recommendations")
    timestamp: datetime = Field(default_factory=datetime.utcnow)
