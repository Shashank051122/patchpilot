from __future__ import annotations

import argparse
import asyncio
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel, Field

from app.agent.loop import AgentLoop
from app.config import Settings, get_settings
from app.llm.router import LLMRouter
from app.rag.qdrant_index import QdrantCodeIndex
from app.sandbox.factory import create_sandbox
from app.tools.registry import ToolRegistry

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_TASKS_FILE = PROJECT_ROOT / "benchmarks" / "sample_tasks.json"


class BenchmarkTask(BaseModel):
    id: str
    title: str
    repo: str
    issue_text: str
    difficulty: str = "medium"
    category: str = "general"


class TaskOutcome(BaseModel):
    task_id: str
    title: str
    difficulty: str
    category: str
    solved: bool
    tests_passed: bool
    steps_taken: int
    provider_used: str = ""
    failure_category: str | None = None
    failure_reason: str = ""
    duration_seconds: float = 0.0
    diff: str = ""


class BenchmarkReport(BaseModel):
    dataset_name: str
    mode: str
    total: int
    solved: int
    pass_rate: float
    avg_steps: float
    failure_breakdown: dict[str, int] = Field(default_factory=dict)
    analysis_notes: list[str] = Field(default_factory=list)
    outcomes: list[TaskOutcome] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


def load_benchmark_tasks(
    tasks_path: Path | None = None,
    limit: int | None = None,
) -> list[BenchmarkTask]:
    path = tasks_path or DEFAULT_TASKS_FILE
    if path.suffix.lower() == ".jsonl":
        tasks: list[BenchmarkTask] = []
        for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            row = json.loads(line)
            tasks.append(
                BenchmarkTask(
                    id=str(row.get("instance_id") or f"swe-{idx}"),
                    title=str(row.get("repo") or row.get("instance_id") or f"Task {idx}"),
                    repo=str(row.get("local_repo_path") or row.get("repo") or ""),
                    issue_text=str(row.get("problem_statement") or ""),
                    difficulty="swe-bench",
                    category="open-source",
                )
            )
            if limit and len(tasks) >= limit:
                break
        return tasks

    raw = json.loads(path.read_text(encoding="utf-8"))
    tasks = [BenchmarkTask.model_validate(item) for item in raw]
    return tasks[:limit] if limit else tasks


def _categorize_failure(summary: str, tests_passed: bool, steps_taken: int, max_steps: int) -> str:
    lower = summary.lower()
    if "all ai providers failed" in lower or "api error" in lower or "rate limit" in lower or "connection error" in lower:
        return "provider_error"
    if steps_taken >= max_steps and not tests_passed:
        return "step_limit_reached"
    if not tests_passed:
        return "tests_still_failing"
    return "unknown_failure"


def _build_analysis_notes(outcomes: list[TaskOutcome], mode: str) -> list[str]:
    total = len(outcomes)
    solved = sum(1 for o in outcomes if o.solved)
    notes = [
        f"Solved {solved} out of {total} benchmark issues ({(solved / total * 100):.1f}% pass rate) using {mode}."
        if total
        else "No benchmark tasks evaluated yet. Click Run Benchmark to evaluate your active AI providers."
    ]
    failed = [o for o in outcomes if not o.solved]
    if any(o.failure_category == "provider_error" for o in failed):
        notes.append(
            "Provider errors occurred when an AI backend was unreachable or rate-limited."
        )
    if any(o.failure_category == "step_limit_reached" for o in failed):
        notes.append(
            "Step-limit failures typically happen when smaller local models toggle edits or re-read large files."
        )
    if any(o.failure_category == "tests_still_failing" for o in failed):
        notes.append(
            "Remaining test failures indicate partial patches that missed an edge case."
        )
    return notes


async def run_benchmark(
    tasks: list[BenchmarkTask],
    settings: Settings,
    *,
    dataset_name: str = "PatchPilot Evaluation Suite (5 tasks)",
    preferred_provider: str = "auto",
    sandbox_mode: str = "local",
    max_steps: int = 12,
    router_factory: Callable[[Settings, str], LLMRouter] | None = None,
    on_task_done: Callable[[TaskOutcome], Any] | None = None,
) -> BenchmarkReport:
    effective_settings = settings.model_copy(
        update={
            "sandbox_mode": sandbox_mode,
            "max_agent_steps": max_steps,
        }
    )

    outcomes: list[TaskOutcome] = []
    for task in tasks:
        repo_path = Path(task.repo)
        if not repo_path.is_absolute():
            repo_path = PROJECT_ROOT / repo_path

        started = time.perf_counter()
        if not repo_path.is_dir():
            outcome = TaskOutcome(
                task_id=task.id,
                title=task.title,
                difficulty=task.difficulty,
                category=task.category,
                solved=False,
                tests_passed=False,
                steps_taken=0,
                failure_category="missing_repo",
                failure_reason=f"Repository directory not found: {repo_path}",
            )
            outcomes.append(outcome)
            if on_task_done:
                on_task_done(outcome)
            continue

        sandbox = create_sandbox(
            source_repo=repo_path,
            mode=effective_settings.sandbox_mode,
            docker_image=effective_settings.docker_sandbox_image,
            timeout_seconds=effective_settings.command_timeout_seconds,
        )
        try:
            code_index = QdrantCodeIndex.from_config(
                qdrant_url=effective_settings.qdrant_url,
                embedding_provider=effective_settings.embedding_provider,
                gemini_api_key=effective_settings.gemini_api_key,
            )
            router = (
                router_factory(effective_settings, preferred_provider)
                if router_factory is not None
                else LLMRouter.from_settings(effective_settings, preferred_provider=preferred_provider)
            )
            tools = ToolRegistry(sandbox, code_index=code_index)
            loop = AgentLoop(
                llm_router=router,
                tools=tools,
                sandbox=sandbox,
                max_steps=max_steps,
            )
            result = await loop.run(task.issue_text)
        finally:
            await sandbox.cleanup()

        elapsed = round(time.perf_counter() - started, 2)
        failure_cat = None if result.success else _categorize_failure(
            result.summary,
            result.tests_passed,
            result.steps_taken,
            max_steps,
        )
        outcome = TaskOutcome(
            task_id=task.id,
            title=task.title,
            difficulty=task.difficulty,
            category=task.category,
            solved=result.success,
            tests_passed=result.tests_passed,
            steps_taken=result.steps_taken,
            provider_used=result.provider_used,
            failure_category=failure_cat,
            failure_reason="" if result.success else result.summary,
            duration_seconds=elapsed,
            diff=result.diff,
        )
        outcomes.append(outcome)
        if on_task_done:
            on_task_done(outcome)

    total = len(outcomes)
    solved = sum(1 for o in outcomes if o.solved)
    avg_steps = round(sum(o.steps_taken for o in outcomes) / total, 2) if total else 0.0
    pass_rate = round((solved / total) * 100.0, 1) if total else 0.0

    breakdown: dict[str, int] = {}
    for o in outcomes:
        if not o.solved and o.failure_category:
            breakdown[o.failure_category] = breakdown.get(o.failure_category, 0) + 1

    mode_label = "auto (ollama -> groq -> gemini)" if preferred_provider == "auto" else preferred_provider
    return BenchmarkReport(
        dataset_name=dataset_name,
        mode=mode_label,
        total=total,
        solved=solved,
        pass_rate=pass_rate,
        avg_steps=avg_steps,
        failure_breakdown=breakdown,
        analysis_notes=_build_analysis_notes(outcomes, mode_label),
        outcomes=outcomes,
    )


async def _main_async(args: argparse.Namespace) -> int:
    settings = get_settings()
    tasks = load_benchmark_tasks(
        tasks_path=Path(args.dataset) if args.dataset else None,
        limit=args.limit,
    )
    report = await run_benchmark(
        tasks=tasks,
        settings=settings,
        dataset_name=args.dataset or "PatchPilot Evaluation Suite",
        preferred_provider=args.provider,
        sandbox_mode=args.sandbox,
        max_steps=args.max_steps,
        on_task_done=lambda o: print(
            f"[{'PASS' if o.solved else 'FAIL'}] {o.task_id} ({o.steps_taken} steps, {o.duration_seconds}s)"
        ),
    )

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    print(f"\nScore: {report.solved}/{report.total} ({report.pass_rate}%) -> saved to {out_path}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Run PatchPilot SWE-bench / local benchmark.")
    parser.add_argument("--dataset", default=None, help="Optional path to tasks JSON or SWE-bench JSONL.")
    parser.add_argument("--limit", type=int, default=None, help="Maximum number of tasks to evaluate.")
    parser.add_argument("--provider", choices=["auto", "ollama", "groq", "gemini"], default="auto")
    parser.add_argument("--sandbox", choices=["auto", "docker", "local"], default="local")
    parser.add_argument("--max-steps", type=int, default=12)
    parser.add_argument(
        "--output",
        default=str(PROJECT_ROOT / "data" / "benchmark_results.json"),
    )
    args = parser.parse_args()
    raise SystemExit(asyncio.run(_main_async(args)))


if __name__ == "__main__":
    main()
