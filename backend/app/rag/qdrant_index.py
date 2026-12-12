from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

from app.rag.chunker import CODE_EXTENSIONS, CodeChunk, chunk_source_file
from app.rag.embeddings import Embedder, GeminiEmbedder, LocalHashEmbedder
from app.sandbox.base import BaseSandbox


@dataclass
class SemanticHit:
    """A ranked code search hit returned from Qdrant."""

    path: str
    symbol: str
    start_line: int
    end_line: int
    score: float
    content: str


class QdrantCodeIndex:
    """Indexes repository code chunks into Qdrant for fast semantic retrieval."""

    def __init__(
        self,
        embedder: Embedder | None = None,
        qdrant_url: str = "",
        collection_name: str | None = None,
    ) -> None:
        self.embedder = embedder or LocalHashEmbedder()
        self.qdrant_url = qdrant_url.strip()
        self.collection_name = collection_name or f"repo_{uuid.uuid4().hex[:10]}"
        self.client = (
            QdrantClient(url=self.qdrant_url)
            if self.qdrant_url
            else QdrantClient(":memory:")
        )
        self.chunk_count = 0
        self.file_count = 0

    @classmethod
    def from_config(
        cls,
        *,
        qdrant_url: str = "",
        embedding_provider: str = "local",
        gemini_api_key: str = "",
    ) -> QdrantCodeIndex:
        if embedding_provider == "gemini" and gemini_api_key.strip():
            embedder: Embedder = GeminiEmbedder(api_key=gemini_api_key)
        else:
            embedder = LocalHashEmbedder()
        return cls(embedder=embedder, qdrant_url=qdrant_url)

    def _ensure_collection(self) -> None:
        if self.client.collection_exists(self.collection_name):
            self.client.delete_collection(self.collection_name)
        self.client.create_collection(
            collection_name=self.collection_name,
            vectors_config=VectorParams(
                size=self.embedder.dim,
                distance=Distance.COSINE,
            ),
        )

    def index_sandbox(self, sandbox: BaseSandbox) -> int:
        """Read eligible files in the sandbox, chunk them, and store vectors in Qdrant."""
        self._ensure_collection()
        chunks: list[CodeChunk] = []
        indexed_files = 0

        for rel_path in sandbox.list_files(max_files=500):
            if Path(rel_path).suffix.lower() not in CODE_EXTENSIONS:
                continue
            full_path = sandbox.resolve_path(rel_path)
            try:
                source = full_path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue

            file_chunks = chunk_source_file(rel_path, source)
            if file_chunks:
                indexed_files += 1
                chunks.extend(file_chunks)

        if not chunks:
            self.file_count = 0
            self.chunk_count = 0
            return 0

        texts = [
            f"File: {c.path}\nSymbol: {c.symbol}\n{c.content}"
            for c in chunks
        ]
        vectors = self.embedder.embed(texts)

        points = [
            PointStruct(
                id=idx + 1,
                vector=vec,
                payload={
                    "path": chunk.path,
                    "symbol": chunk.symbol,
                    "start_line": chunk.start_line,
                    "end_line": chunk.end_line,
                    "content": chunk.content,
                },
            )
            for idx, (chunk, vec) in enumerate(zip(chunks, vectors))
        ]
        self.client.upsert(collection_name=self.collection_name, points=points)
        self.file_count = indexed_files
        self.chunk_count = len(chunks)
        return self.chunk_count

    def search(self, query: str, limit: int = 5) -> list[SemanticHit]:
        """Search indexed code chunks by semantic similarity."""
        if self.chunk_count == 0 or not query.strip():
            return []

        query_vec = self.embedder.embed([query])[0]
        response = self.client.query_points(
            collection_name=self.collection_name,
            query=query_vec,
            limit=limit,
            with_payload=True,
        )
        hits: list[SemanticHit] = []
        for point in response.points:
            payload = point.payload or {}
            hits.append(
                SemanticHit(
                    path=str(payload.get("path", "")),
                    symbol=str(payload.get("symbol", "")),
                    start_line=int(payload.get("start_line", 1)),
                    end_line=int(payload.get("end_line", 1)),
                    score=float(point.score),
                    content=str(payload.get("content", "")),
                )
            )
        return hits
