from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(default="PatchPilot")

    ollama_base_url: str = Field(default="http://127.0.0.1:11434")
    ollama_model: str = Field(default="qwen2.5-coder:7b")

    groq_api_key: str = Field(default="")
    groq_model: str = Field(default="llama-3.1-8b-instant")

    gemini_api_key: str = Field(default="")
    gemini_model: str = Field(default="gemini-3.8-flash")

    llm_provider_order: str = Field(default="ollama,groq,gemini")

    sandbox_mode: Literal["auto", "docker", "local"] = Field(default="auto")
    docker_sandbox_image: str = Field(default="issue-solver-sandbox:latest")
    command_timeout_seconds: int = Field(default=30, ge=1, le=300)

    max_agent_steps: int = Field(default=15, ge=1, le=50)

    qdrant_url: str = Field(default="")
    embedding_provider: Literal["local", "gemini"] = Field(default="local")

    github_token: str = Field(default="")

    @property
    def provider_order(self) -> list[str]:
        return [p.strip().lower() for p in self.llm_provider_order.split(",") if p.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
