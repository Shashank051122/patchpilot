from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

AgentEventType = Literal[
    "started",
    "indexing",
    "thinking",
    "provider_fallback",
    "tool_call",
    "tool_result",
    "pr_created",
    "completed",
    "failed",
]


class AgentEvent(BaseModel):
    """Structured event emitted during an agent run for CLI or live UI streaming."""

    step: int
    type: AgentEventType
    title: str
    detail: str = ""
    data: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AgentRunResult(BaseModel):
    """Final outcome of an autonomous issue-solving run."""

    success: bool
    summary: str
    diff: str = ""
    steps_taken: int
    tests_passed: bool = False
    provider_used: str = ""
    events: list[AgentEvent] = Field(default_factory=list)
