from __future__ import annotations

import inspect
import json
from typing import Any, Callable

from app.agent.events import AgentEvent, AgentRunResult
from app.llm.base import LLMMessage, LLMProviderError
from app.llm.router import LLMRouter, ProviderFallbackNotice
from app.sandbox.base import BaseSandbox
from app.tools.registry import ToolRegistry

SYSTEM_PROMPT = """You are an autonomous software engineer solving a GitHub issue inside an isolated sandbox.

Workflow:
1. Explore the repository with `list_files`, `semantic_search` (when available), and `search_code` to locate exact files and line numbers.
2. Read the relevant source and test files with `read_file`. For large files, pass `start_line` and `end_line` around the matching line numbers from `search_code` instead of reading from line 1 repeatedly.
3. Run the existing test suite with `run_tests` to reproduce the bug.
4. Make minimal, targeted fixes using `edit_file` that satisfy ALL test cases and edge cases (never repeat a failing edit unchanged).
5. Run `run_tests` again to confirm every test passes and no regressions were introduced.
6. Only once tests pass, call `finish` with a concise explanation of the root cause and fix.
"""


class AgentLoop:
    """ReAct / tool-calling manager loop that drives the LLM brain and sandbox tools."""

    def __init__(
        self,
        llm_router: LLMRouter,
        tools: ToolRegistry,
        sandbox: BaseSandbox,
        max_steps: int = 15,
    ) -> None:
        self.llm_router = llm_router
        self.tools = tools
        self.sandbox = sandbox
        self.max_steps = max_steps

    async def _emit(
        self,
        events: list[AgentEvent],
        on_event: Callable[[AgentEvent], Any] | None,
        event: AgentEvent,
    ) -> None:
        events.append(event)
        if on_event is not None:
            maybe_coro = on_event(event)
            if inspect.isawaitable(maybe_coro):
                await maybe_coro

    @staticmethod
    def _tool_signature(name: str, arguments: dict[str, Any]) -> str:
        return f"{name}:{json.dumps(arguments, sort_keys=True, default=str)}"

    @staticmethod
    def _trim_messages(messages: list[LLMMessage], max_tail: int = 16) -> list[LLMMessage]:
        """Keep system prompt, initial issue prompt, and most recent tool interactions."""
        if len(messages) <= max_tail + 2:
            return messages
        head = messages[:2]
        tail = messages[-max_tail:]
        # Avoid starting the tail on an orphaned tool message without its assistant call.
        while tail and tail[0].role == "tool":
            tail = tail[1:]
        return head + tail

    async def run(
        self,
        issue_text: str,
        on_event: Callable[[AgentEvent], Any] | None = None,
    ) -> AgentRunResult:
        events: list[AgentEvent] = []
        messages: list[LLMMessage] = [
            LLMMessage(role="system", content=SYSTEM_PROMPT),
            LLMMessage(role="user", content=f"GitHub Issue:\n{issue_text.strip()}"),
        ]
        tool_defs = self.tools.definitions()
        tests_passed = False
        provider_used = ""
        last_signature: str | None = None
        repeat_count = 0

        await self._emit(
            events,
            on_event,
            AgentEvent(
                step=0,
                type="started",
                title="Reading issue & preparing sandbox",
                detail=issue_text.strip(),
                data={"sandbox": self.sandbox.kind},
            ),
        )

        if self.tools.code_index is not None:
            chunk_count = self.tools.code_index.index_sandbox(self.sandbox)
            await self._emit(
                events,
                on_event,
                AgentEvent(
                    step=0,
                    type="indexing",
                    title="Indexed codebase in Qdrant",
                    detail=(
                        f"Indexed {chunk_count} code chunks across "
                        f"{self.tools.code_index.file_count} files."
                    ),
                    data={
                        "chunks": chunk_count,
                        "files": self.tools.code_index.file_count,
                    },
                ),
            )

        for step in range(1, self.max_steps + 1):
            fallback_notices: list[ProviderFallbackNotice] = []
            trimmed_messages = self._trim_messages(messages)

            try:
                response = await self.llm_router.generate(
                    trimmed_messages,
                    tool_defs,
                    on_fallback=fallback_notices.append,
                )
            except LLMProviderError as exc:
                for notice in fallback_notices:
                    await self._emit(
                        events,
                        on_event,
                        AgentEvent(
                            step=step,
                            type="provider_fallback",
                            title=f"Switched brain: {notice.failed_provider} -> {notice.next_provider}",
                            detail=notice.reason,
                        ),
                    )
                await self._emit(
                    events,
                    on_event,
                    AgentEvent(
                        step=step,
                        type="failed",
                        title="LLM provider error",
                        detail=str(exc),
                    ),
                )
                return AgentRunResult(
                    success=False,
                    summary=str(exc),
                    diff=self.sandbox.get_diff(),
                    steps_taken=step,
                    tests_passed=tests_passed,
                    provider_used=provider_used,
                    events=events,
                )

            provider_used = f"{response.provider}/{response.model}"

            for notice in fallback_notices:
                await self._emit(
                    events,
                    on_event,
                    AgentEvent(
                        step=step,
                        type="provider_fallback",
                        title=f"Switched brain: {notice.failed_provider} -> {notice.next_provider}",
                        detail=notice.reason,
                    ),
                )

            if response.content:
                await self._emit(
                    events,
                    on_event,
                    AgentEvent(
                        step=step,
                        type="thinking",
                        title="Analyzing next action",
                        detail=response.content,
                        data={"provider": provider_used},
                    ),
                )

            messages.append(
                LLMMessage(
                    role="assistant",
                    content=response.content,
                    tool_calls=response.tool_calls,
                )
            )

            if not response.tool_calls:
                summary = response.content or "Agent stopped without requesting further actions."
                await self._emit(
                    events,
                    on_event,
                    AgentEvent(
                        step=step,
                        type="completed" if tests_passed else "failed",
                        title="Agent concluded" if tests_passed else "Stopped without passing tests",
                        detail=summary,
                    ),
                )
                return AgentRunResult(
                    success=tests_passed,
                    summary=summary,
                    diff=self.sandbox.get_diff(),
                    steps_taken=step,
                    tests_passed=tests_passed,
                    provider_used=provider_used,
                    events=events,
                )

            for tc in response.tool_calls:
                sig = self._tool_signature(tc.name, tc.arguments)
                if sig == last_signature:
                    repeat_count += 1
                else:
                    last_signature = sig
                    repeat_count = 0

                await self._emit(
                    events,
                    on_event,
                    AgentEvent(
                        step=step,
                        type="tool_call",
                        title=f"Calling {tc.name}",
                        detail=str(tc.arguments),
                        data={"tool": tc.name, "arguments": tc.arguments},
                    ),
                )

                result = await self.tools.execute(tc.name, tc.arguments)
                if result.test_passed is not None:
                    tests_passed = result.test_passed

                tool_output = result.output
                if repeat_count >= 1 and tc.name != "run_tests":
                    tool_output += (
                        "\n\n[Hint: You just ran this exact same tool call. "
                        "Change arguments (e.g., pass start_line/end_line or provide a different old_text) "
                        "or try another tool.]"
                    )

                await self._emit(
                    events,
                    on_event,
                    AgentEvent(
                        step=step,
                        type="tool_result",
                        title=f"Result from {tc.name}",
                        detail=result.output[:1200],
                        data={
                            "tool": tc.name,
                            "is_error": result.is_error,
                            "test_passed": result.test_passed,
                        },
                    ),
                )

                messages.append(
                    LLMMessage(
                        role="tool",
                        name=tc.name,
                        tool_call_id=tc.id,
                        content=tool_output,
                    )
                )

                if result.finished:
                    summary = result.finish_summary or result.output
                    await self._emit(
                        events,
                        on_event,
                        AgentEvent(
                            step=step,
                            type="completed" if tests_passed else "failed",
                            title="Issue resolved" if tests_passed else "Finished (tests not passing)",
                            detail=summary,
                        ),
                    )
                    return AgentRunResult(
                        success=tests_passed,
                        summary=summary,
                        diff=self.sandbox.get_diff(),
                        steps_taken=step,
                        tests_passed=tests_passed,
                        provider_used=provider_used,
                        events=events,
                    )

        timeout_summary = f"Reached step limit ({self.max_steps}) before finishing."
        await self._emit(
            events,
            on_event,
            AgentEvent(
                step=self.max_steps,
                type="failed",
                title="Step limit reached",
                detail=timeout_summary,
            ),
        )
        return AgentRunResult(
            success=False,
            summary=timeout_summary,
            diff=self.sandbox.get_diff(),
            steps_taken=self.max_steps,
            tests_passed=tests_passed,
            provider_used=provider_used,
            events=events,
        )
