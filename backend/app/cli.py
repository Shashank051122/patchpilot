from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from app.agent.events import AgentEvent
from app.agent.loop import AgentLoop
from app.config import get_settings
from app.llm.router import LLMRouter
from app.rag.qdrant_index import QdrantCodeIndex
from app.sandbox.factory import create_sandbox
from app.tools.registry import ToolRegistry


def _print_event(event: AgentEvent) -> None:
    print(f"[Step {event.step:02d}] [{event.type.upper()}] {event.title}")
    if event.detail:
        preview = event.detail.strip().splitlines()
        for line in preview[:6]:
            print(f"    {line}")
        if len(preview) > 6:
            print(f"    ... ({len(preview) - 6} more lines)")


async def _run_cli(args: argparse.Namespace) -> int:
    settings = get_settings()
    if args.sandbox:
        settings = settings.model_copy(update={"sandbox_mode": args.sandbox})
    if args.max_steps:
        settings = settings.model_copy(update={"max_agent_steps": args.max_steps})

    sandbox = create_sandbox(
        source_repo=Path(args.repo),
        mode=settings.sandbox_mode,
        docker_image=settings.docker_sandbox_image,
        timeout_seconds=settings.command_timeout_seconds,
    )
    try:
        router = LLMRouter.from_settings(settings, preferred_provider=args.provider)
        code_index = QdrantCodeIndex.from_config(
            qdrant_url=settings.qdrant_url,
            embedding_provider=settings.embedding_provider,
            gemini_api_key=settings.gemini_api_key,
        )
        tools = ToolRegistry(sandbox, code_index=code_index)
        loop = AgentLoop(
            llm_router=router,
            tools=tools,
            sandbox=sandbox,
            max_steps=settings.max_agent_steps,
        )
        result = await loop.run(args.issue, on_event=_print_event)
    finally:
        await sandbox.cleanup()

    print("\n=== SUMMARY ===")
    print(f"Success      : {result.success}")
    print(f"Tests Passed : {result.tests_passed}")
    print(f"Brain Used   : {result.provider_used or 'none'}")
    print(f"Steps Taken  : {result.steps_taken}")
    print(f"Summary      : {result.summary}")
    if result.diff:
        print("\n=== CODE DIFF ===")
        print(result.diff)
    return 0 if result.success else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Run PatchPilot AI issue-solving agent.")
    parser.add_argument("--repo", required=True, help="Path to target repository.")
    parser.add_argument("--issue", required=True, help="Issue description or bug report.")
    parser.add_argument(
        "--provider",
        choices=["auto", "ollama", "groq", "gemini"],
        default="auto",
        help="Preferred starting AI provider.",
    )
    parser.add_argument(
        "--sandbox",
        choices=["auto", "docker", "local"],
        default=None,
        help="Sandbox mode override.",
    )
    parser.add_argument("--max-steps", type=int, default=None, help="Maximum agent steps.")

    args = parser.parse_args()
    raise SystemExit(asyncio.run(_run_cli(args)))


if __name__ == "__main__":
    main()
