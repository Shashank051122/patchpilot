from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Literal

from pydantic import BaseModel, Field


class ToolCall(BaseModel):
    """A structured tool invocation requested by the LLM."""

    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    thought_signature: str | None = None


class ToolDefinition(BaseModel):
    """JSON-schema definition of a tool exposed to the LLM."""

    name: str
    description: str
    parameters: dict[str, Any]


class LLMMessage(BaseModel):
    """Provider-agnostic chat message."""

    role: Literal["system", "user", "assistant", "tool"]
    content: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    tool_call_id: str | None = None
    name: str | None = None


class LLMResponse(BaseModel):
    """Normalized response returned by any LLM provider."""

    content: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    provider: str
    model: str


class LLMProviderError(Exception):
    """Raised when an LLM provider fails or hits a rate/quota limit."""

    def __init__(
        self,
        message: str,
        *,
        provider: str,
        status_code: int | None = None,
        retryable: bool = True,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code
        self.retryable = retryable


class LLMProvider(ABC):
    """Abstract base class for all LLM brain providers."""

    name: str
    model: str

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True if this provider has credentials/configuration to run."""

    @abstractmethod
    async def generate(
        self,
        messages: list[LLMMessage],
        tools: list[ToolDefinition],
    ) -> LLMResponse:
        """Generate the next assistant turn given conversation history and tools."""
