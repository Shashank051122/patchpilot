from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

from app.agent.events import AgentEvent
from app.github.client import PullRequestResult


class CreateRunRequest(BaseModel):
    source_type: Literal["github", "sample", "local"] = "github"
    sample_id: str | None = "coupon-100-percent"
    issue_url: str | None = None
    repo_path: str | None = None
    issue_text: str | None = None
    preferred_provider: Literal["auto", "ollama", "groq", "gemini"] = "auto"
    sandbox_mode: Literal["auto", "docker", "local"] = "auto"
    create_pr: bool = False
    use_rag: bool = True
    max_steps: int = Field(default=15, ge=1, le=50)


class SampleScenario(BaseModel):
    id: str
    title: str
    repo_path: str
    issue_text: str
    description: str


class ProviderStatus(BaseModel):
    name: str
    ready: bool
    model: str
    detail: str


class RunRecord(BaseModel):
    id: str
    status: Literal["queued", "running", "completed", "failed"] = "queued"
    title: str
    issue_text: str
    repo_label: str
    issue_url: str | None = None
    preferred_provider: str = "auto"
    sandbox_mode: str = "auto"
    provider_used: str = ""
    steps_taken: int = 0
    tests_passed: bool = False
    success: bool = False
    summary: str = ""
    diff: str = ""
    pr: PullRequestResult | None = None
    events: list[AgentEvent] = Field(default_factory=list)
    error: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: datetime | None = None
