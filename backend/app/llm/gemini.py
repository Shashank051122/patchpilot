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

PREFERRED_GEMINI_MODELS = (
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-2.5-flash",
)


class GeminiProvider(LLMProvider):
    """Google Gemini REST tool-calling provider with thoughtSignature & 404 model discovery."""

    name = "gemini"
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-3.8-flash",
        timeout_seconds: float = 60.0,
    ) -> None:
        self.api_key = api_key.strip()
        self.model = model
        self.timeout_seconds = timeout_seconds

    def is_configured(self) -> bool:
        return bool(self.api_key)

    @staticmethod
    def _serialize_messages(
        messages: list[LLMMessage],
    ) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        system_parts: list[dict[str, str]] = []
        contents: list[dict[str, Any]] = []
        # Track tool_call_ids whose functionCall could not be emitted natively (missing thought_signature).
        text_fallback_tool_ids: set[str] = set()

        for msg in messages:
            if msg.role == "system":
                if msg.content:
                    system_parts.append({"text": msg.content})
                continue

            if msg.role == "user":
                contents.append({"role": "user", "parts": [{"text": msg.content}]})
                continue

            if msg.role == "assistant":
                parts: list[dict[str, Any]] = []
                if msg.content:
                    parts.append({"text": msg.content})
                for tc in msg.tool_calls:
                    if tc.thought_signature:
                        parts.append(
                            {
                                "functionCall": {
                                    "name": tc.name,
                                    "args": tc.arguments,
                                },
                                "thoughtSignature": tc.thought_signature,
                            }
                        )
                    else:
                        # Prior tool calls from another provider (Groq/Ollama) lack Gemini's
                        # thoughtSignature; represent them as plain text so Gemini 3.x accepts them.
                        text_fallback_tool_ids.add(tc.id)
                        parts.append(
                            {
                                "text": (
                                    f"[Previous tool call `{tc.name}` with arguments "
                                    f"{json.dumps(tc.arguments)}]"
                                )
                            }
                        )
                if parts:
                    contents.append({"role": "model", "parts": parts})
                continue

            if msg.role == "tool":
                if msg.tool_call_id and msg.tool_call_id in text_fallback_tool_ids:
                    contents.append(
                        {
                            "role": "user",
                            "parts": [
                                {
                                    "text": f"[Result from `{msg.name or 'tool'}`]:\n{msg.content}"
                                }
                            ],
                        }
                    )
                else:
                    contents.append(
                        {
                            "role": "user",
                            "parts": [
                                {
                                    "functionResponse": {
                                        "name": msg.name or "tool",
                                        "response": {"output": msg.content},
                                    }
                                }
                            ],
                        }
                    )

        system_instruction = {"parts": system_parts} if system_parts else None
        return system_instruction, contents

    @staticmethod
    def _serialize_tools(tools: list[ToolDefinition]) -> list[dict[str, Any]]:
        return [
            {
                "functionDeclarations": [
                    {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.parameters,
                    }
                    for tool in tools
                ]
            }
        ]

    @staticmethod
    def _rank_accessible_models(available_ids: list[str], failed_model: str) -> list[str]:
        candidates = [
            m
            for m in available_ids
            if m != failed_model
            and "embedding" not in m.lower()
            and "tts" not in m.lower()
            and "image" not in m.lower()
        ]
        ranked: list[str] = [p for p in PREFERRED_GEMINI_MODELS if p in candidates]
        for c in candidates:
            if c not in ranked:
                ranked.append(c)
        return ranked

    async def _discover_fallback_models(
        self,
        client: httpx.AsyncClient,
        headers: dict[str, str],
        failed_model: str,
    ) -> list[str]:
        try:
            resp = await client.get(self.BASE_URL, headers=headers)
            if resp.status_code >= 400:
                return []
            models = resp.json().get("models") or []
            ids: list[str] = []
            for m in models:
                methods = m.get("supportedGenerationMethods") or []
                if "generateContent" not in methods:
                    continue
                raw_name = str(m.get("name") or "")
                ids.append(raw_name.removeprefix("models/"))
            return self._rank_accessible_models(ids, failed_model)
        except httpx.HTTPError:
            return []

    async def generate(
        self,
        messages: list[LLMMessage],
        tools: list[ToolDefinition],
    ) -> LLMResponse:
        if not self.is_configured():
            raise LLMProviderError(
                "GEMINI_API_KEY is not configured.",
                provider=self.name,
                retryable=True,
            )

        system_instruction, contents = self._serialize_messages(messages)
        body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": 0.1},
        }
        if system_instruction:
            body["systemInstruction"] = system_instruction
        if tools:
            body["tools"] = self._serialize_tools(tools)

        headers = {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                url = f"{self.BASE_URL}/{self.model}:generateContent"
                response = await client.post(url, headers=headers, json=body)
                if response.status_code == 404:
                    alt_models = await self._discover_fallback_models(client, headers, self.model)
                    for alt_model in alt_models[:4]:
                        self.model = alt_model
                        retry_url = f"{self.BASE_URL}/{alt_model}:generateContent"
                        response = await client.post(retry_url, headers=headers, json=body)
                        if response.status_code != 404:
                            break
        except httpx.HTTPError as exc:
            raise LLMProviderError(
                f"Gemini network error: {exc}",
                provider=self.name,
                retryable=True,
            ) from exc

        if response.status_code >= 400:
            retryable = response.status_code in {401, 403, 404, 408, 409, 429} or response.status_code >= 500
            raise LLMProviderError(
                f"Gemini API error ({response.status_code}): {response.text[:400]}",
                provider=self.name,
                status_code=response.status_code,
                retryable=retryable,
            )

        data = response.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise LLMProviderError(
                "Gemini API returned no candidates.",
                provider=self.name,
                retryable=True,
            )

        parts = (candidates[0].get("content") or {}).get("parts") or []
        text_chunks: list[str] = []
        tool_calls: list[ToolCall] = []

        for part in parts:
            if "text" in part and part["text"]:
                text_chunks.append(part["text"])
            if "functionCall" in part:
                fc = part["functionCall"] or {}
                args = fc.get("args") or {}
                sig = part.get("thoughtSignature") or part.get("thought_signature")
                tool_calls.append(
                    ToolCall(
                        id=f"call_{uuid.uuid4().hex[:12]}",
                        name=fc.get("name") or "",
                        arguments=args if isinstance(args, dict) else {},
                        thought_signature=str(sig) if sig else None,
                    )
                )

        return LLMResponse(
            content="\n".join(text_chunks).strip(),
            tool_calls=tool_calls,
            provider=self.name,
            model=self.model,
        )
