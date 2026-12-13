from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from app.config import Settings
from app.llm.base import LLMMessage, LLMProvider, LLMProviderError, LLMResponse, ToolDefinition
from app.llm.gemini import GeminiProvider
from app.llm.groq import GroqProvider
from app.llm.ollama import OllamaProvider


@dataclass
class ProviderFallbackNotice:
    failed_provider: str
    next_provider: str
    reason: str


class LLMRouter:
    """Routes LLM calls across configured providers (Ollama -> Groq -> Gemini) with sticky fallback."""

    def __init__(self, providers: list[LLMProvider]) -> None:
        self.providers = providers
        self._deprioritized: set[str] = set()

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        preferred_provider: str | None = None,
    ) -> LLMRouter:
        order = list(settings.provider_order)
        if preferred_provider and preferred_provider.lower() in {"ollama", "groq", "gemini"}:
            pref = preferred_provider.lower()
            order = [pref] + [p for p in order if p != pref]

        ollama_url = settings.ollama_base_url.strip()
        if "ollama" in order and not ollama_url:
            ollama_url = "http://127.0.0.1:11434"

        registry: dict[str, LLMProvider] = {
            "ollama": OllamaProvider(
                base_url=ollama_url,
                model=settings.ollama_model,
            ),
            "groq": GroqProvider(
                api_key=settings.groq_api_key,
                model=settings.groq_model,
            ),
            "gemini": GeminiProvider(
                api_key=settings.gemini_api_key,
                model=settings.gemini_model,
            ),
        }
        ordered = [registry[name] for name in order if name in registry]
        return cls(providers=ordered)

    def active_providers(self) -> list[LLMProvider]:
        configured = [p for p in self.providers if p.is_configured()]
        if not configured:
            raise LLMProviderError(
                "No AI providers configured. Start Ollama (`ollama serve`) or set GROQ_API_KEY / GEMINI_API_KEY in .env.",
                provider="router",
                retryable=False,
            )

        healthy = [p for p in configured if p.name not in self._deprioritized]
        deprioritized = [p for p in configured if p.name in self._deprioritized]
        return healthy + deprioritized

    async def generate(
        self,
        messages: list[LLMMessage],
        tools: list[ToolDefinition],
        on_fallback: Callable[[ProviderFallbackNotice], None] | None = None,
    ) -> LLMResponse:
        candidates = self.active_providers()
        errors: list[str] = []

        for idx, provider in enumerate(candidates):
            try:
                response = await provider.generate(messages, tools)
                if provider.name in self._deprioritized:
                    self._deprioritized.discard(provider.name)
                return response
            except LLMProviderError as exc:
                errors.append(f"{provider.name}: {exc}")
                self._deprioritized.add(provider.name)
                has_next = idx + 1 < len(candidates)
                if not exc.retryable or not has_next:
                    raise LLMProviderError(
                        "All AI providers failed: " + " | ".join(errors),
                        provider=provider.name,
                        status_code=exc.status_code,
                        retryable=False,
                    ) from exc

                if on_fallback is not None:
                    on_fallback(
                        ProviderFallbackNotice(
                            failed_provider=provider.name,
                            next_provider=candidates[idx + 1].name,
                            reason=str(exc),
                        )
                    )

        raise LLMProviderError(
            "No AI providers available.",
            provider="router",
            retryable=False,
        )
