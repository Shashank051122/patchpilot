from __future__ import annotations

import json
import uuid
from typing import Any

import httpx

from app.llm.base import (
    LLMMessage,
    LLMProvider,
    LLMProviderError,
    LLMResponse,
    ToolCall,
    ToolDefinition,
)

PREFERRED_GROQ_MODELS = (
    "llama-3.1-8b-instant",
    "llama-3.3-70b-versatile",
    "openai/gpt-oss-120b",
    "qwen/qwen3-32b",
    "meta-llama/llama-4-scout-17b-16e-instruct",
    "openai/gpt-oss-20b",
)
SKIP_MODEL_PREFIXES = ("whisper", "playai", "distil-whisper")
SKIP_MODEL_SUBSTRINGS = ("guard", "tts", "orpheus", "safeguard")


class GroqProvider(LLMProvider):
    """Groq OpenAI-compatible tool-calling provider."""

    name = "groq"
    ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
    MODELS_ENDPOINT = "https://api.groq.com/openai/v1/models"

    def __init__(
        self,
        api_key: str,
        model: str = "llama-3.1-8b-instant",
        timeout_seconds: float = 60.0,
    ) -> None:
        self.api_key = api_key.strip()
        self.model = model
        self.timeout_seconds = timeout_seconds

    def is_configured(self) -> bool:
        return bool(self.api_key)

    @staticmethod
    def _serialize_messages(messages: list[LLMMessage]) -> list[dict[str, Any]]:
        payload: list[dict[str, Any]] = []
        for msg in messages:
            item: dict[str, Any] = {"role": msg.role, "content": msg.content or ""}
            if msg.role == "assistant" and msg.tool_calls:
                item["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.name,
                            "arguments": json.dumps(tc.arguments),
                        },
                    }
                    for tc in msg.tool_calls
                ]
            if msg.role == "tool":
                item["tool_call_id"] = msg.tool_call_id or ""
                if msg.name:
                    item["name"] = msg.name
            payload.append(item)
        return payload

    @staticmethod
    def _serialize_tools(tools: list[ToolDefinition]) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                },
            }
            for tool in tools
        ]

    @staticmethod
    def _pick_accessible_model(available_ids: list[str], failed_model: str) -> str | None:
        candidates = [
            m
            for m in available_ids
            if m != failed_model
            and not m.startswith(SKIP_MODEL_PREFIXES)
            and not any(sub in m.lower() for sub in SKIP_MODEL_SUBSTRINGS)
        ]
        for preferred in PREFERRED_GROQ_MODELS:
            if preferred in candidates:
                return preferred
        return candidates[0] if candidates else None

    async def _discover_fallback_model(
        self,
        client: httpx.AsyncClient,
        headers: dict[str, str],
        failed_model: str,
    ) -> str | None:
        try:
            resp = await client.get(self.MODELS_ENDPOINT, headers=headers)
            if resp.status_code >= 400:
                return None
            ids = [str(m.get("id")) for m in (resp.json().get("data") or []) if m.get("id")]
            return self._pick_accessible_model(ids, failed_model)
        except httpx.HTTPError:
            return None

    async def generate(
        self,
        messages: list[LLMMessage],
        tools: list[ToolDefinition],
    ) -> LLMResponse:
        if not self.is_configured():
            raise LLMProviderError(
                "GROQ_API_KEY is not configured.",
                provider=self.name,
                retryable=True,
            )

        body: dict[str, Any] = {
            "model": self.model,
            "messages": self._serialize_messages(messages),
            "temperature": 0.1,
        }
        if tools:
            body["tools"] = self._serialize_tools(tools)
            body["tool_choice"] = "auto"

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.post(self.ENDPOINT, headers=headers, json=body)
                if response.status_code == 404:
                    alt_model = await self._discover_fallback_model(client, headers, self.model)
                    if alt_model:
                        self.model = alt_model
                        body["model"] = alt_model
                        response = await client.post(self.ENDPOINT, headers=headers, json=body)
        except httpx.HTTPError as exc:
            raise LLMProviderError(
                f"Groq network error: {exc}",
                provider=self.name,
                retryable=True,
            ) from exc

        if response.status_code >= 400:
            retryable = response.status_code in {401, 403, 404, 408, 409, 429} or response.status_code >= 500
            raise LLMProviderError(
                f"Groq API error ({response.status_code}): {response.text[:400]}",
                provider=self.name,
                status_code=response.status_code,
                retryable=retryable,
            )

        data = response.json()
        choices = data.get("choices") or []
        if not choices:
            raise LLMProviderError(
                "Groq API returned no choices.",
                provider=self.name,
                retryable=True,
            )

        message = choices[0].get("message") or {}
        tool_calls: list[ToolCall] = []
        for raw_tc in message.get("tool_calls") or []:
            fn = raw_tc.get("function") or {}
            raw_args = fn.get("arguments") or "{}"
            try:
                parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            except json.JSONDecodeError:
                parsed_args = {}
            tool_calls.append(
                ToolCall(
                    id=raw_tc.get("id") or f"call_{uuid.uuid4().hex[:12]}",
                    name=fn.get("name") or "",
                    arguments=parsed_args if isinstance(parsed_args, dict) else {},
                )
            )

        return LLMResponse(
            content=message.get("content") or "",
            tool_calls=tool_calls,
            provider=self.name,
            model=self.model,
        )
