from __future__ import annotations

import json

import httpx
import pytest

from app.config import Settings
from app.llm.base import LLMMessage, LLMProvider, LLMProviderError, LLMResponse, ToolDefinition
from app.llm.gemini import GeminiProvider
from app.llm.groq import GroqProvider
from app.llm.ollama import OllamaProvider
from app.llm.router import LLMRouter, ProviderFallbackNotice


class _FailingProvider(LLMProvider):
    name = "ollama"
    model = "qwen2.5-coder:7b"

    def is_configured(self) -> bool:
        return True

    async def generate(self, messages, tools) -> LLMResponse:
        raise LLMProviderError(
            "Rate limit or connection failure",
            provider=self.name,
            status_code=429,
            retryable=True,
        )


class _WorkingProvider(LLMProvider):
    name = "gemini"
    model = "gemini-2.5-flash"

    def is_configured(self) -> bool:
        return True

    async def generate(self, messages, tools) -> LLMResponse:
        return LLMResponse(
            content="Recovered on fallback provider.",
            tool_calls=[],
            provider=self.name,
            model=self.model,
        )


async def test_router_falls_back_across_providers() -> None:
    notices: list[ProviderFallbackNotice] = []
    router = LLMRouter(providers=[_FailingProvider(), _WorkingProvider()])

    resp = await router.generate(
        messages=[LLMMessage(role="user", content="Fix bug")],
        tools=[],
        on_fallback=notices.append,
    )
    assert resp.provider == "gemini"
    assert resp.content == "Recovered on fallback provider."
    assert len(notices) == 1
    assert notices[0].failed_provider == "ollama"
    assert notices[0].next_provider == "gemini"

    # Subsequent calls in the same run go straight to gemini without retrying ollama first.
    notices_2: list[ProviderFallbackNotice] = []
    resp2 = await router.generate(
        messages=[LLMMessage(role="user", content="Next step")],
        tools=[],
        on_fallback=notices_2.append,
    )
    assert resp2.provider == "gemini"
    assert len(notices_2) == 0


async def test_router_raises_when_no_providers_configured() -> None:
    router = LLMRouter(
        providers=[OllamaProvider(base_url=""), GroqProvider(api_key=""), GeminiProvider(api_key="")]
    )
    with pytest.raises(LLMProviderError, match="No AI providers configured"):
        router.active_providers()


async def test_groq_and_gemini_serialization_and_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    def groq_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer test-groq"
        payload = json.loads(request.content.decode("utf-8"))
        assert payload["model"] == "llama-3.1-8b-instant"
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": "Checking files",
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "list_files",
                                        "arguments": '{"directory": "."}',
                                    },
                                }
                            ],
                        }
                    }
                ]
            },
        )

    def gemini_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-goog-api-key"] == "test-gemini"
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": "Reading pricing.py"},
                                {
                                    "functionCall": {
                                        "name": "read_file",
                                        "args": {"path": "pricing.py"},
                                    }
                                },
                            ]
                        }
                    }
                ]
            },
        )

    real_async_client = httpx.AsyncClient

    class _MockClientFactory:
        def __init__(self, transport: httpx.MockTransport) -> None:
            self.transport = transport

        def __call__(self, *args, **kwargs):
            kwargs["transport"] = self.transport
            return real_async_client(*args, **kwargs)

    tools = [
        ToolDefinition(
            name="list_files",
            description="List files",
            parameters={"type": "object", "properties": {}},
        )
    ]

    monkeypatch.setattr(httpx, "AsyncClient", _MockClientFactory(httpx.MockTransport(groq_handler)))
    groq = GroqProvider(api_key="test-groq")
    groq_resp = await groq.generate([LLMMessage(role="user", content="hi")], tools)
    assert groq_resp.tool_calls[0].name == "list_files"
    assert groq_resp.tool_calls[0].arguments == {"directory": "."}

    monkeypatch.setattr(httpx, "AsyncClient", _MockClientFactory(httpx.MockTransport(gemini_handler)))
    gemini = GeminiProvider(api_key="test-gemini")
    gemini_resp = await gemini.generate(
        [
            LLMMessage(role="system", content="Be concise"),
            LLMMessage(role="user", content="hi"),
        ],
        tools,
    )
    assert gemini_resp.content == "Reading pricing.py"
    assert gemini_resp.tool_calls[0].name == "read_file"
    assert gemini_resp.tool_calls[0].arguments == {"path": "pricing.py"}


async def test_gemini_preserves_thought_signature_and_handles_cross_provider_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        captured_bodies.append(body)
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "functionCall": {
                                        "name": "read_file",
                                        "args": {"path": "a.py"},
                                    },
                                    "thoughtSignature": "sig_abc_123",
                                }
                            ]
                        }
                    }
                ]
            },
        )

    real_async_client = httpx.AsyncClient

    class _MockClientFactory:
        def __call__(self, *args, **kwargs):
            kwargs["transport"] = httpx.MockTransport(handler)
            return real_async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _MockClientFactory())
    gemini = GeminiProvider(api_key="test-gemini")

    # History contains a prior tool call from Groq (no thought_signature) AND one from Gemini (with sig).
    from app.llm.base import ToolCall

    msgs = [
        LLMMessage(role="user", content="fix bug"),
        LLMMessage(
            role="assistant",
            tool_calls=[ToolCall(id="groq_1", name="list_files", arguments={})],
        ),
        LLMMessage(role="tool", name="list_files", tool_call_id="groq_1", content="a.py"),
        LLMMessage(
            role="assistant",
            tool_calls=[
                ToolCall(
                    id="gem_1",
                    name="search_code",
                    arguments={"query": "foo"},
                    thought_signature="sig_prev",
                )
            ],
        ),
        LLMMessage(role="tool", name="search_code", tool_call_id="gem_1", content="a.py:1: foo"),
    ]
    resp = await gemini.generate(msgs, [])
    assert resp.tool_calls[0].thought_signature == "sig_abc_123"

    contents = captured_bodies[0]["contents"]
    # Groq call serialized as text (no invalid functionCall without thoughtSignature)
    assert "text" in contents[1]["parts"][0]
    assert "functionCall" not in contents[1]["parts"][0]
    # Gemini call preserved functionCall + thoughtSignature
    assert contents[3]["parts"][0]["functionCall"]["name"] == "search_code"
    assert contents[3]["parts"][0]["thoughtSignature"] == "sig_prev"


async def test_groq_and_gemini_404_autodiscovery(monkeypatch: pytest.MonkeyPatch) -> None:
    def groq_auto_recover_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "openai/gpt-oss-120b"}]})
        payload = json.loads(request.content.decode("utf-8"))
        if payload["model"] == "missing-groq":
            return httpx.Response(404, json={"error": {"code": "model_not_found"}})
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "ok", "tool_calls": []}}]},
        )

    def gemini_auto_recover_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/v1beta/models"):
            return httpx.Response(
                200,
            json={
                "models": [
                    {
                        "name": "models/gemini-3.8-flash",
                        "supportedGenerationMethods": ["generateContent"],
                    }
                ]
            },
        )
        if "missing-gemini" in str(request.url):
            return httpx.Response(404, json={"error": {"message": "not found"}})
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "ok"}]}}]},
        )

    real_async_client = httpx.AsyncClient

    class _MockClientFactory:
        def __init__(self, transport: httpx.MockTransport) -> None:
            self.transport = transport

        def __call__(self, *args, **kwargs):
            kwargs["transport"] = self.transport
            return real_async_client(*args, **kwargs)

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        _MockClientFactory(httpx.MockTransport(groq_auto_recover_handler)),
    )
    groq = GroqProvider(api_key="test-groq", model="missing-groq")
    resp = await groq.generate([LLMMessage(role="user", content="hi")], [])
    assert resp.model == "openai/gpt-oss-120b"

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        _MockClientFactory(httpx.MockTransport(gemini_auto_recover_handler)),
    )
    gemini = GeminiProvider(api_key="test-gemini", model="missing-gemini")
    g_resp = await gemini.generate([LLMMessage(role="user", content="hi")], [])
    assert g_resp.model == "gemini-3.8-flash"


async def test_ollama_tool_calls_autodiscovery_and_text_recovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def ollama_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/api/tags"):
            return httpx.Response(
                200,
                json={"models": [{"name": "nomic-embed-text"}, {"name": "qwen2.5-coder:7b"}]},
            )
        payload = json.loads(request.content.decode("utf-8"))
        if payload["model"] == "missing-model":
            return httpx.Response(404, json={"error": "model not found"})
        return httpx.Response(
            200,
            json={
                "message": {
                    "role": "assistant",
                    "content": 'Checking layout\n```json\n{"name": "list_files", "arguments": {}}\n```',
                }
            },
        )

    real_async_client = httpx.AsyncClient

    class _MockClientFactory:
        def __call__(self, *args, **kwargs):
            kwargs["transport"] = httpx.MockTransport(ollama_handler)
            return real_async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _MockClientFactory())
    ollama = OllamaProvider(base_url="http://localhost:11434", model="missing-model")
    tools = [
        ToolDefinition(
            name="list_files",
            description="List files",
            parameters={"type": "object", "properties": {}},
        )
    ]
    resp = await ollama.generate([LLMMessage(role="user", content="fix bug")], tools)
    assert resp.provider == "ollama"
    assert resp.model == "qwen2.5-coder:7b"
    assert resp.tool_calls[0].name == "list_files"


def test_router_default_order_puts_ollama_first() -> None:
    settings = Settings(groq_api_key="gsk_x", gemini_api_key="aiza_x")
    router = LLMRouter.from_settings(settings)
    assert [p.name for p in router.active_providers()] == ["ollama", "groq", "gemini"]

    groq_first = LLMRouter.from_settings(settings, preferred_provider="groq")
    assert [p.name for p in groq_first.active_providers()] == ["groq", "ollama", "gemini"]
