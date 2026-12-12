from __future__ import annotations

import ast
from dataclasses import dataclass

CODE_EXTENSIONS = {
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".md",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
}


@dataclass
class CodeChunk:
    """A searchable unit of source code with file and line metadata."""

    path: str
    symbol: str
    start_line: int
    end_line: int
    content: str


def _chunk_python_ast(path: str, source: str) -> list[CodeChunk]:
    lines = source.splitlines()
    if not lines:
        return []

    try:
        tree = ast.parse(source)
    except SyntaxError:
        return _chunk_sliding_window(path, source)

    chunks: list[CodeChunk] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = node.lineno
            end = getattr(node, "end_lineno", start) or start
            snippet = "\n".join(lines[start - 1 : end])
            chunks.append(
                CodeChunk(
                    path=path,
                    symbol=node.name,
                    start_line=start,
                    end_line=end,
                    content=snippet,
                )
            )

    if not chunks:
        return _chunk_sliding_window(path, source)

    return chunks


def _chunk_sliding_window(
    path: str,
    source: str,
    window_lines: int = 40,
    overlap_lines: int = 8,
) -> list[CodeChunk]:
    lines = source.splitlines()
    if not lines:
        return []

    chunks: list[CodeChunk] = []
    step = max(1, window_lines - overlap_lines)
    for idx in range(0, len(lines), step):
        end_idx = min(len(lines), idx + window_lines)
        snippet = "\n".join(lines[idx:end_idx])
        if snippet.strip():
            chunks.append(
                CodeChunk(
                    path=path,
                    symbol=f"lines_{idx + 1}_{end_idx}",
                    start_line=idx + 1,
                    end_line=end_idx,
                    content=snippet,
                )
            )
        if end_idx >= len(lines):
            break
    return chunks


def chunk_source_file(path: str, source: str) -> list[CodeChunk]:
    """Split a source file into AST-level or line-window chunks."""
    if path.endswith(".py"):
        return _chunk_python_ast(path, source)
    return _chunk_sliding_window(path, source)
