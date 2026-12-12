from __future__ import annotations

import hashlib
import re
from abc import ABC, abstractmethod

import httpx
import numpy as np

TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+")


def _split_identifier(token: str) -> list[str]:
    """Split snake_case and camelCase identifiers into sub-tokens for better recall."""
    snake_parts = token.split("_")
    tokens: list[str] = []
    for part in snake_parts:
        if not part:
            continue
        camel_parts = re.sub(r"([a-z])([A-Z])", r"\1 \2", part).split()
        for cp in camel_parts:
            low = cp.lower()
            if len(low) >= 2:
                tokens.append(low)
    return tokens


class Embedder(ABC):
    """Abstract text embedding interface."""

    dim: int

    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]:
        """Return L2-normalized embedding vectors for each input text."""


class LocalHashEmbedder(Embedder):
    """Zero-download local feature-hashing embedder over code sub-tokens & bigrams."""

    def __init__(self, dim: int = 384) -> None:
        self.dim = dim

    def _embed_one(self, text: str) -> list[float]:
        vec = np.zeros(self.dim, dtype=np.float32)
        raw_tokens = TOKEN_RE.findall(text)
        terms: list[str] = []
        for tok in raw_tokens:
            terms.append(tok.lower())
            terms.extend(_split_identifier(tok))

        # Include character 3-grams for partial symbol/filename matching
        for idx in range(len(terms) - 1):
            terms.append(f"{terms[idx]}__{terms[idx + 1]}")

        for term in terms:
            digest = hashlib.blake2b(term.encode("utf-8"), digest_size=8).digest()
            val = int.from_bytes(digest, "little")
            bucket = val % self.dim
            sign = 1.0 if ((val >> 8) & 1) == 0 else -1.0
            vec[bucket] += sign

        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec /= norm
        else:
            vec[0] = 1.0
        return vec.tolist()

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]


class GeminiEmbedder(Embedder):
    """Optional Gemini text-embedding-004 embedder with LocalHashEmbedder fallback."""

    ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/text-embedding-004:batchEmbedContents"

    def __init__(self, api_key: str, dim: int = 768) -> None:
        self.api_key = api_key.strip()
        self.dim = dim
        self._fallback = LocalHashEmbedder(dim=dim)

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not self.api_key or not texts:
            return self._fallback.embed(texts)

        requests_payload = [
            {
                "model": "models/text-embedding-004",
                "content": {"parts": [{"text": t[:6000]}]},
            }
            for t in texts
        ]
        try:
            with httpx.Client(timeout=20.0) as client:
                resp = client.post(
                    self.ENDPOINT,
                    headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
                    json={"requests": requests_payload},
                )
            if resp.status_code >= 400:
                return self._fallback.embed(texts)
            embeddings = resp.json().get("embeddings") or []
            vectors = [item.get("values") or [] for item in embeddings]
            if len(vectors) != len(texts) or any(len(v) != self.dim for v in vectors):
                return self._fallback.embed(texts)
            return vectors
        except httpx.HTTPError:
            return self._fallback.embed(texts)
