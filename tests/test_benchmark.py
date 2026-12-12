from __future__ import annotations

from app.benchmark.runner import load_benchmark_tasks, run_benchmark
from app.config import Settings
from app.llm.base import LLMMessage, LLMProvider, LLMResponse, ToolCall, ToolDefinition
from app.llm.router import LLMRouter


class _MockBenchmarkProvider(LLMProvider):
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
        user_msg = next((m.content for m in messages if m.role == "user"), "")
        called = [m.name for m in messages if m.role == "tool"]

        if "100% coupons" in user_msg:
            if "edit_file" not in called:
                return LLMResponse(
                    content="Fixing coupon",
                    tool_calls=[
                        ToolCall(
                            id="1",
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
                    content="Testing",
                    tool_calls=[ToolCall(id="2", name="run_tests", arguments={})],
                    provider=self.name,
                    model=self.model,
                )
            return LLMResponse(
                content="Solved",
                tool_calls=[ToolCall(id="3", name="finish", arguments={"summary": "Fixed"})],
                provider=self.name,
                model=self.model,
            )

        return LLMResponse(
            content="Running tests",
            tool_calls=[ToolCall(id="1", name="run_tests", arguments={})],
            provider=self.name,
            model=self.model,
        )


async def test_benchmark_runner_produces_honest_score_and_breakdown() -> None:
    tasks = load_benchmark_tasks()
    assert len(tasks) == 5

    report = await run_benchmark(
        tasks=tasks,
        settings=Settings(sandbox_mode="local"),
        preferred_provider="ollama",
        sandbox_mode="local",
        max_steps=3,
        router_factory=lambda s, p: LLMRouter(providers=[_MockBenchmarkProvider()]),
    )

    assert report.total == 5
    assert report.solved == 1
    assert report.pass_rate == 20.0
    assert report.failure_breakdown.get("step_limit_reached") == 4
    assert report.analysis_notes
