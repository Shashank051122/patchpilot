from __future__ import annotations

from pathlib import Path

from app.agent.loop import AgentLoop
from app.llm.base import LLMMessage, LLMProvider, LLMResponse, ToolCall, ToolDefinition
from app.llm.router import LLMRouter
from app.sandbox.local import LocalSandbox
from app.tools.registry import ToolRegistry

SAMPLE_REPO = Path(__file__).resolve().parent.parent / "examples" / "sample_coupon_repo"


class _ScriptedCouponFixProvider(LLMProvider):
    """Test double simulating a real tool-calling LLM fixing the coupon bug."""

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
        if "list_files" not in called:
            return LLMResponse(
                content="Listing files",
                tool_calls=[ToolCall(id="1", name="list_files", arguments={})],
                provider=self.name,
                model=self.model,
            )
        if "read_file" not in called:
            return LLMResponse(
                content="Reading pricing.py",
                tool_calls=[ToolCall(id="2", name="read_file", arguments={"path": "pricing.py"})],
                provider=self.name,
                model=self.model,
            )
        if "edit_file" not in called:
            return LLMResponse(
                content="Fixing 100% coupon logic",
                tool_calls=[
                    ToolCall(
                        id="3",
                        name="edit_file",
                        arguments={
                            "path": "pricing.py",
                            "old_text": "    if discount_percent >= 100:\n        return price",
                            "new_text": (
                                "    if discount_percent > 100:\n"
                                '        raise ValueError("Discount percent cannot exceed 100")\n'
                                "    if discount_percent == 100:\n"
                                "        return 0.0"
                            ),
                        },
                    )
                ],
                provider=self.name,
                model=self.model,
            )
        if "run_tests" not in called:
            return LLMResponse(
                content="Running pytest",
                tool_calls=[ToolCall(id="4", name="run_tests", arguments={})],
                provider=self.name,
                model=self.model,
            )
        return LLMResponse(
            content="All tests pass",
            tool_calls=[ToolCall(id="5", name="finish", arguments={"summary": "Fixed 100% coupon bug."})],
            provider=self.name,
            model=self.model,
        )


async def test_agent_loop_solves_sample_coupon_issue_end_to_end() -> None:
    sandbox = LocalSandbox(SAMPLE_REPO)
    try:
        router = LLMRouter(providers=[_ScriptedCouponFixProvider()])
        tools = ToolRegistry(sandbox)
        loop = AgentLoop(llm_router=router, tools=tools, sandbox=sandbox, max_steps=12)

        seen_events = []
        result = await loop.run(
            "Discount calculation gives wrong result for 100% coupons.",
            on_event=seen_events.append,
        )

        assert result.success is True
        assert result.tests_passed is True
        assert result.provider_used == "ollama/qwen2.5-coder:7b"
        assert "--- a/pricing.py" in result.diff
        assert "if discount_percent == 100:" in result.diff

        event_types = [e.type for e in seen_events]
        assert event_types[0] == "started"
        assert "tool_call" in event_types
        assert "tool_result" in event_types
        assert event_types[-1] == "completed"
    finally:
        await sandbox.cleanup()


class _EndlessLoopProvider(LLMProvider):
    name = "loop"
    model = "endless"

    def is_configured(self) -> bool:
        return True

    async def generate(self, messages, tools) -> LLMResponse:
        return LLMResponse(
            content="Listing files again",
            tool_calls=[ToolCall(id="c1", name="list_files", arguments={})],
            provider=self.name,
            model=self.model,
        )


async def test_agent_loop_respects_max_steps() -> None:
    sandbox = LocalSandbox(SAMPLE_REPO)
    try:
        router = LLMRouter(providers=[_EndlessLoopProvider()])
        tools = ToolRegistry(sandbox)
        loop = AgentLoop(llm_router=router, tools=tools, sandbox=sandbox, max_steps=3)

        result = await loop.run("Any issue")
        assert result.success is False
        assert result.steps_taken == 3
        assert "step limit" in result.summary.lower()
    finally:
        await sandbox.cleanup()
