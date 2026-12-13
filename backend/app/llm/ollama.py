from __future__ import annotations

import json
import re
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

PREFERRED_OLLAMA_PREFIXES = (
    "qwen2.5-coder",
    "qwen3",
    "llama3.1",
    "llama3.2",
    "llama3.3",
    "mistral",
    "deepseek-coder",
)


class OllamaProvider(LLMProvider):
    """Local Ollama chat/tool-calling provider via /api/chat."""

    name = "ollama"

    def __init__(
        self,
        base_url: str = "",
        model: str = "qwen2.5-coder:7b",
        timeout_seconds: float = 120.0,
    ) -> None:
        cleaned = base_url.strip().rstrip("/")
        if "://localhost" in cleaned:
            cleaned = cleaned.replace("://localhost", "://127.0.0.1", 1)
        self.base_url = cleaned
        self.model = model.strip() or "qwen2.5-coder:7b"
        self.timeout_seconds = timeout_seconds

    def is_configured(self) -> bool:
        return bool(self.base_url)

    @staticmethod
    def _serialize_messages(messages: list[LLMMessage]) -> list[dict[str, Any]]:
        payload: list[dict[str, Any]] = []
        for msg in messages:
            item: dict[str, Any] = {"role": msg.role, "content": msg.content or ""}
            if msg.role == "assistant" and msg.tool_calls:
                item["tool_calls"] = [
                    {
                        "type": "function",
                        "function": {
                            "name": tc.name,
                            "arguments": tc.arguments,
                        },
                    }
                    for tc in msg.tool_calls
                ]
            if msg.role == "tool" and msg.name:
                item["tool_name"] = msg.name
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
    def _pick_installed_model(installed: list[str], failed_model: str) -> str | None:
        candidates = [m for m in installed if m != failed_model and "embed" not in m.lower()]
        for prefix in PREFERRED_OLLAMA_PREFIXES:
            for candidate in candidates:
                if candidate.startswith(prefix):
                    return candidate
        return candidates[0] if candidates else None

    async def _discover_installed_model(
        self,
        client: httpx.AsyncClient,
        failed_model: str,
    ) -> str | None:
        try:
            resp = await client.get(f"{self.base_url}/api/tags")
            if resp.status_code >= 400:
                return None
            models = [str(m.get("name")) for m in (resp.json().get("models") or []) if m.get("name")]
            return self._pick_installed_model(models, failed_model)
        except httpx.HTTPError:
            return None

    async def generate(
        self,
        messages: list[LLMMessage],
        tools: list[ToolDefinition],
    ) -> LLMResponse:
        if not self.is_configured():
            raise LLMProviderError(
                "OLLAMA_BASE_URL is not configured.",
                provider=self.name,
                retryable=True,
            )

        body: dict[str, Any] = {
            "model": self.model,
            "messages": self._serialize_messages(messages),
            "stream": False,
            "options": {"temperature": 0.1, "num_ctx": 16384},
        }
        if tools:
            body["tools"] = self._serialize_tools(tools)

        chat_url = f"{self.base_url}/api/chat"
        timeout_cfg = httpx.Timeout(connect=3.0, read=self.timeout_seconds, write=30.0, pool=5.0)
        try:
            async with httpx.AsyncClient(timeout=timeout_cfg) as client:
                response = await client.post(chat_url, json=body)
                if response.status_code == 404:
                    alt_model = await self._discover_installed_model(client, self.model)
                    if alt_model:
                        self.model = alt_model
                        body["model"] = alt_model
                        response = await client.post(chat_url, json=body)
        except httpx.HTTPError as exc:
            raise LLMProviderError(
                f"Ollama connection error ({self.base_url}): {exc}",
                provider=self.name,
                retryable=True,
            ) from exc

        if response.status_code >= 400:
            raise LLMProviderError(
                f"Ollama API error ({response.status_code}): {response.text[:400]}",
                provider=self.name,
                status_code=response.status_code,
                retryable=True,
            )

        data = response.json()
        message = data.get("message") or {}
        content_text = message.get("content") or ""
        tool_calls: list[ToolCall] = []
        for raw_tc in message.get("tool_calls") or []:
            fn = raw_tc.get("function") or {}
            raw_args = fn.get("arguments") or {}
            if isinstance(raw_args, str):
                try:
                    parsed_args = json.loads(raw_args)
                except json.JSONDecodeError:
                    parsed_args = {}
            else:
                parsed_args = raw_args
            tool_calls.append(
                ToolCall(
                    id=raw_tc.get("id") or f"call_{uuid.uuid4().hex[:12]}",
                    name=fn.get("name") or "",
                    arguments=parsed_args if isinstance(parsed_args, dict) else {},
                )
            )

        if not tool_calls and content_text and tools:
            valid_names = {t.name for t in tools}
            tool_calls = self._extract_text_tool_calls(content_text, valid_names)

        return LLMResponse(
            content=content_text,
            tool_calls=tool_calls,
            provider=self.name,
            model=self.model,
        )

    @staticmethod
    def _extract_text_tool_calls(content: str, valid_names: set[str]) -> list[ToolCall]:
        """Recover tool calls when a local model emits {"name": ..., "arguments": ...} in text."""
        recovered: list[ToolCall] = []
        decoder = json.JSONDecoder()
        for match in re.finditer(r"\{", content):
            try:
                obj, _ = decoder.raw_decode(content[match.start() :])
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict):
                continue
            name = obj.get("name")
            if not isinstance(name, str) or name not in valid_names:
                continue
            args = obj.get("arguments")
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            recovered.append(
                ToolCall(
                    id=f"call_{uuid.uuid4().hex[:12]}",
                    name=name,
                    arguments=args if isinstance(args, dict) else {},
                )
            )
            break
        return recovered
