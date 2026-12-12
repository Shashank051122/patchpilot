from __future__ import annotations

from pathlib import Path

from app.agent.loop import AgentLoop
from app.llm.base import LLMMessage, LLMProvider, LLMResponse, ToolCall, ToolDefinition
from app.llm.router import LLMRouter
from app.rag.chunker import chunk_source_file
from app.rag.qdrant_index import QdrantCodeIndex
from app.sandbox.local import LocalSandbox
from app.tools.registry import ToolRegistry

COUPON_REPO = Path(__file__).resolve().parent.parent / "examples" / "sample_coupon_repo"
UPLOAD_REPO = Path(__file__).resolve().parent.parent / "examples" / "sample_upload_repo"


class _ScriptedUploadFixProvider(LLMProvider):
    name = "ollama"
    model = "qwen2.5-coder:7b"

    def is_configured(self) -> bool:
        return True

    async def generate(
        self,
        messages: list[LLMMessage],
        tools: list[ToolDefinition],
    ) -> LLMResponse:
        del tools
        called = [m.name for m in messages if m.role == "tool"]
        if "semantic_search" not in called:
            return LLMResponse(
                content="Searching Qdrant memory",
                tool_calls=[
                    ToolCall(
                        id="1",
                        name="semantic_search",
                        arguments={"query": "upload filename space"},
                    )
                ],
                provider=self.name,
                model=self.model,
            )
        if "edit_file" not in called:
            return LLMResponse(
                content="Fixing space sanitization",
                tool_calls=[
                    ToolCall(
                        id="2",
                        name="edit_file",
                        arguments={
                            "path": "uploader.py",
                            "old_text": (
                                "    # BUG: Rejects filenames containing spaces instead of sanitizing them!\n"
                                '    if " " in cleaned:\n'
                                '        raise ValueError(f"Invalid filename with spaces: {cleaned}")'
                            ),
                            "new_text": '    cleaned = cleaned.replace(" ", "_")',
                        },
                    )
                ],
                provider=self.name,
                model=self.model,
            )
        if "run_tests" not in called:
            return LLMResponse(
                content="Running pytest",
                tool_calls=[ToolCall(id="3", name="run_tests", arguments={})],
                provider=self.name,
                model=self.model,
            )
        return LLMResponse(
            content="Verified",
            tool_calls=[ToolCall(id="4", name="finish", arguments={"summary": "Sanitized spaces."})],
            provider=self.name,
            model=self.model,
        )


def test_python_ast_chunker_extracts_functions() -> None:
    src = (COUPON_REPO / "pricing.py").read_text(encoding="utf-8")
    chunks = chunk_source_file("pricing.py", src)
    assert len(chunks) == 1
    assert chunks[0].symbol == "apply_discount"
    assert chunks[0].start_line >= 4


async def test_qdrant_index_and_semantic_search() -> None:
    sandbox = LocalSandbox(COUPON_REPO)
    try:
        index = QdrantCodeIndex()
        count = index.index_sandbox(sandbox)
        assert count >= 4

        hits = index.search("100 percent coupon discount price", limit=3)
        assert hits
        assert hits[0].path == "pricing.py"

        tools = ToolRegistry(sandbox, code_index=index)
        res = await tools.execute("semantic_search", {"query": "coupon discount"})
        assert "pricing.py" in res.output
    finally:
        await sandbox.cleanup()


async def test_agent_loop_with_qdrant_solves_upload_spaces_issue() -> None:
    sandbox = LocalSandbox(UPLOAD_REPO)
    try:
        index = QdrantCodeIndex()
        tools = ToolRegistry(sandbox, code_index=index)
        router = LLMRouter(providers=[_ScriptedUploadFixProvider()])
        loop = AgentLoop(llm_router=router, tools=tools, sandbox=sandbox, max_steps=12)

        events = []
        result = await loop.run(
            "When I upload a file with a space in its name, the app crashes.",
            on_event=events.append,
        )
        assert result.success is True
        assert result.tests_passed is True
        assert "--- a/uploader.py" in result.diff
        assert any(e.type == "indexing" for e in events)
        assert any(e.type == "tool_call" and e.data.get("tool") == "semantic_search" for e in events)
    finally:
        await sandbox.cleanup()
