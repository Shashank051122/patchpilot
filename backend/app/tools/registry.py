from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from app.llm.base import ToolDefinition
from app.sandbox.base import BaseSandbox

if TYPE_CHECKING:
    from app.rag.qdrant_index import QdrantCodeIndex


@dataclass
class ToolExecutionResult:
    """Outcome of running a single agent tool call."""

    output: str
    is_error: bool = False
    finished: bool = False
    finish_summary: str | None = None
    test_passed: bool | None = None


class ToolRegistry:
    """Provides tool schemas and executes tool calls against a sandbox and optional RAG index."""

    def __init__(
        self,
        sandbox: BaseSandbox,
        code_index: QdrantCodeIndex | None = None,
    ) -> None:
        self.sandbox = sandbox
        self.code_index = code_index

    def definitions(self) -> list[ToolDefinition]:
        defs = [
            ToolDefinition(
                name="list_files",
                description="List files in the repository workspace.",
                parameters={
                    "type": "object",
                    "properties": {
                        "directory": {
                            "type": "string",
                            "description": "Relative directory path (defaults to '.').",
                        }
                    },
                },
            ),
            ToolDefinition(
                name="search_code",
                description="Search repository files for an exact keyword or snippet (case-insensitive).",
                parameters={
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "Text or symbol name to search for.",
                        },
                        "directory": {
                            "type": "string",
                            "description": "Optional relative subdirectory to narrow the search.",
                        },
                    },
                    "required": ["query"],
                },
            ),
        ]

        if self.code_index is not None:
            defs.append(
                ToolDefinition(
                    name="semantic_search",
                    description="Search the Qdrant vector index semantically to locate relevant code chunks.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "query": {
                                "type": "string",
                                "description": "Natural-language description of the feature or bug area.",
                            },
                            "limit": {
                                "type": "integer",
                                "description": "Maximum chunks to return (default 5).",
                            },
                        },
                        "required": ["query"],
                    },
                )
            )

        defs.extend(
            [
                ToolDefinition(
                    name="read_file",
                    description="Read a file with line numbers.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "path": {"type": "string", "description": "Relative path to the file."},
                            "start_line": {
                                "type": "integer",
                                "description": "1-based start line (optional).",
                            },
                            "end_line": {
                                "type": "integer",
                                "description": "1-based inclusive end line (optional).",
                            },
                        },
                        "required": ["path"],
                    },
                ),
                ToolDefinition(
                    name="edit_file",
                    description="Replace an exact unique block of text in a file.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "path": {"type": "string", "description": "Relative path to the file."},
                            "old_text": {
                                "type": "string",
                                "description": "Exact existing snippet to replace (must match uniquely).",
                            },
                            "new_text": {
                                "type": "string",
                                "description": "Replacement code snippet.",
                            },
                        },
                        "required": ["path", "old_text", "new_text"],
                    },
                ),
                ToolDefinition(
                    name="run_tests",
                    description="Run the project's test suite inside the isolated sandbox.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "test_command": {
                                "type": "string",
                                "description": "Test command to execute (defaults to 'pytest -q').",
                            }
                        },
                    },
                ),
                ToolDefinition(
                    name="finish",
                    description="Call this once tests pass and the fix is ready to report.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "summary": {
                                "type": "string",
                                "description": "Concise explanation of the root cause and fix.",
                            }
                        },
                        "required": ["summary"],
                    },
                ),
            ]
        )
        return defs

    async def execute(self, name: str, arguments: dict[str, Any]) -> ToolExecutionResult:
        try:
            if name == "list_files":
                directory = str(arguments.get("directory") or ".")
                files = self.sandbox.list_files(directory=directory, max_files=500)
                if not files:
                    return ToolExecutionResult(output="(no files found)")
                shown = files[:120]
                text = "\n".join(shown)
                if len(files) > 120:
                    text += f"\n... ({len(files) - 120} more files; pass `directory` to narrow)"
                return ToolExecutionResult(output=text)

            if name == "search_code":
                query = str(arguments.get("query") or "")
                directory = str(arguments.get("directory") or ".")
                matches = self.sandbox.search_code(query=query, directory=directory, max_results=25)
                return ToolExecutionResult(
                    output="\n".join(matches) if matches else f"No matches found for '{query}'."
                )

            if name == "semantic_search":
                if self.code_index is None:
                    return ToolExecutionResult(
                        output="Semantic search index is not initialized.",
                        is_error=True,
                    )
                query = str(arguments.get("query") or "")
                limit = int(arguments.get("limit") or 5)
                hits = self.code_index.search(query=query, limit=limit)
                if not hits:
                    return ToolExecutionResult(output=f"No semantic hits found for '{query}'.")
                formatted = [
                    f"{hit.path}:{hit.start_line}-{hit.end_line} ({hit.symbol}, score={hit.score:.3f})\n{hit.content}"
                    for hit in hits
                ]
                return ToolExecutionResult(output="\n---\n".join(formatted))

            if name == "read_file":
                path = str(arguments.get("path") or "")
                start_line = int(arguments.get("start_line") or 1)
                end_line_raw = arguments.get("end_line")
                end_line = int(end_line_raw) if end_line_raw is not None else None
                content = self.sandbox.read_file(
                    path=path,
                    start_line=start_line,
                    end_line=end_line,
                )
                return ToolExecutionResult(output=content)

            if name == "edit_file":
                path = str(arguments.get("path") or "")
                old_text = str(arguments.get("old_text") or "")
                new_text = str(arguments.get("new_text") or "")
                msg = self.sandbox.edit_file(path=path, old_text=old_text, new_text=new_text)
                return ToolExecutionResult(output=msg)

            if name == "run_tests":
                test_command = str(arguments.get("test_command") or "pytest -q")
                result = await self.sandbox.run_command(test_command)
                passed = result.exit_code == 0 and not result.timed_out
                no_tests = result.exit_code == 5
                payload: dict[str, Any] = {
                    "passed": passed,
                    "exit_code": result.exit_code,
                    "timed_out": result.timed_out,
                    "stdout": result.stdout[-2500:],
                    "stderr": result.stderr[-1000:],
                }
                if no_tests:
                    payload["no_tests_found"] = True
                    payload["hint"] = (
                        "pytest collected 0 tests (exit code 5). Try `python -m unittest discover` "
                        "or verify syntax with `python -m py_compile <file>`."
                    )
                return ToolExecutionResult(
                    output=json.dumps(payload, indent=2),
                    is_error=not passed,
                    test_passed=passed,
                )

            if name == "finish":
                summary = str(arguments.get("summary") or "Completed issue resolution.")
                return ToolExecutionResult(
                    output=summary,
                    finished=True,
                    finish_summary=summary,
                )

            return ToolExecutionResult(
                output=f"Unknown tool: {name}",
                is_error=True,
            )
        except Exception as exc:  # noqa: BLE001
            return ToolExecutionResult(
                output=f"Tool '{name}' failed: {exc}",
                is_error=True,
            )
