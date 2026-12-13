from __future__ import annotations

import asyncio
import shutil
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.agent.events import AgentEvent
from app.agent.loop import AgentLoop
from app.api.models import CreateRunRequest, ProviderStatus, RunRecord, SampleScenario
from app.api.store import PROJECT_ROOT, RunStore
from app.benchmark.runner import BenchmarkReport, load_benchmark_tasks, run_benchmark
from app.config import Settings, get_settings
from app.github.client import GitHubClient, GitHubIssueData, parse_issue_url
from app.llm.router import LLMRouter
from app.rag.qdrant_index import QdrantCodeIndex
from app.sandbox.factory import create_sandbox
from app.tools.registry import ToolRegistry


async def _check_ollama_ready(base_url: str) -> bool:
    url = base_url.strip().rstrip("/")
    if not url:
        return False
    candidates = [url]
    if "://localhost" in url:
        candidates.append(url.replace("://localhost", "://127.0.0.1", 1))
    try:
        async with httpx.AsyncClient(timeout=1.5) as client:
            for candidate in candidates:
                try:
                    resp = await client.get(f"{candidate}/api/tags")
                    if resp.status_code == 200:
                        return True
                except httpx.HTTPError:
                    continue
    except httpx.HTTPError:
        return False
    return False


def create_app(
    store: RunStore | None = None,
    settings: Settings | None = None,
    router_factory: Callable[[Settings, str], LLMRouter] | None = None,
) -> FastAPI:
    app = FastAPI(
        title="PatchPilot AI API",
        version="1.0.0",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    run_store = store or RunStore()
    app_settings = settings or get_settings()

    @app.get("/api/health")
    async def health() -> dict:
        ollama_ready = await _check_ollama_ready(app_settings.ollama_base_url)
        groq_ready = bool(app_settings.groq_api_key.strip())
        gemini_ready = bool(app_settings.gemini_api_key.strip())

        providers = [
            ProviderStatus(
                name="ollama",
                ready=ollama_ready,
                model=app_settings.ollama_model,
                detail="ready" if ollama_ready else "off",
            ),
            ProviderStatus(
                name="groq",
                ready=groq_ready,
                model=app_settings.groq_model,
                detail="ready" if groq_ready else "off",
            ),
            ProviderStatus(
                name="gemini",
                ready=gemini_ready,
                model=app_settings.gemini_model,
                detail="ready" if gemini_ready else "off",
            ),
        ]
        return {
            "status": "ok",
            "app_name": app_settings.app_name,
            "provider_order": app_settings.provider_order,
            "providers": [p.model_dump() for p in providers],
            "qdrant_url": app_settings.qdrant_url or "embedded-memory",
            "sandbox_mode": app_settings.sandbox_mode,
        }

    @app.get("/api/samples", response_model=list[SampleScenario])
    async def list_samples() -> list[SampleScenario]:
        return run_store.list_samples()

    @app.get("/api/runs", response_model=list[RunRecord])
    async def list_runs() -> list[RunRecord]:
        return run_store.list_runs()

    @app.get("/api/runs/{run_id}", response_model=RunRecord)
    async def get_run(run_id: str) -> RunRecord:
        record = run_store.get_run(run_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Run not found")
        return record

    @app.get("/api/runs/{run_id}/events")
    async def stream_run_events(run_id: str) -> StreamingResponse:
        if run_store.get_run(run_id) is None:
            raise HTTPException(status_code=404, detail="Run not found")

        async def event_generator():
            async for event in run_store.stream_events(run_id):
                yield f"data: {event.model_dump_json()}\n\n"
            yield "event: end\ndata: {}\n\n"

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    async def _execute_run(run_id: str, req: CreateRunRequest) -> None:
        record = run_store.get_run(run_id)
        if record is None:
            return

        record.status = "running"
        clone_temp_dir: Path | None = None
        sandbox = None

        try:
            gh_client = GitHubClient(token=app_settings.github_token)
            issue_meta: GitHubIssueData | None = None

            if req.source_type == "sample":
                sample = run_store.get_sample(req.sample_id or "coupon-100-percent")
                if sample is None:
                    raise ValueError(f"Unknown sample scenario: {req.sample_id}")
                repo_dir = Path(sample.repo_path)
                issue_prompt = req.issue_text or sample.issue_text

            elif req.source_type == "local":
                if not req.repo_path or not req.issue_text:
                    raise ValueError("repo_path and issue_text are required for local runs.")
                repo_dir = Path(req.repo_path).resolve()
                issue_prompt = req.issue_text

            elif req.source_type == "github":
                if not req.issue_url:
                    raise ValueError("issue_url is required for GitHub runs.")
                issue_meta = await gh_client.fetch_issue(req.issue_url)
                record.title = f"#{issue_meta.issue_number}: {issue_meta.title}"
                record.repo_label = f"{issue_meta.owner}/{issue_meta.repo}"
                issue_prompt = f"{issue_meta.title}\n\n{issue_meta.body}".strip()
                record.issue_text = issue_prompt

                clone_temp_dir = Path(tempfile.mkdtemp(prefix="gh_clone_")).resolve()
                repo_dir = await gh_client.clone_repo(
                    issue_meta.clone_url,
                    clone_temp_dir / issue_meta.repo,
                )
            else:
                raise ValueError(f"Unsupported source_type: {req.source_type}")

            effective_settings = app_settings.model_copy(
                update={
                    "sandbox_mode": req.sandbox_mode,
                    "max_agent_steps": req.max_steps,
                }
            )

            sandbox = create_sandbox(
                source_repo=repo_dir,
                mode=effective_settings.sandbox_mode,
                docker_image=effective_settings.docker_sandbox_image,
                timeout_seconds=effective_settings.command_timeout_seconds,
            )

            code_index = (
                QdrantCodeIndex.from_config(
                    qdrant_url=effective_settings.qdrant_url,
                    embedding_provider=effective_settings.embedding_provider,
                    gemini_api_key=effective_settings.gemini_api_key,
                )
                if req.use_rag
                else None
            )
            router = (
                router_factory(effective_settings, req.preferred_provider)
                if router_factory is not None
                else LLMRouter.from_settings(
                    effective_settings,
                    preferred_provider=None if req.preferred_provider == "auto" else req.preferred_provider,
                )
            )
            tools = ToolRegistry(sandbox, code_index=code_index)
            loop = AgentLoop(
                llm_router=router,
                tools=tools,
                sandbox=sandbox,
                max_steps=req.max_steps,
            )

            async def handle_event(event: AgentEvent) -> None:
                await run_store.append_event(run_id, event)

            result = await loop.run(issue_prompt, on_event=handle_event)
            record.provider_used = result.provider_used
            record.steps_taken = result.steps_taken
            record.tests_passed = result.tests_passed
            record.success = result.success
            record.summary = result.summary
            record.diff = result.diff

            if result.success and result.diff:
                if issue_meta is not None:
                    pr_result = await gh_client.create_pull_request(
                        sandbox.workspace_path,
                        owner=issue_meta.owner,
                        repo=issue_meta.repo,
                        issue_number=issue_meta.issue_number,
                        issue_title=issue_meta.title,
                        summary=result.summary,
                        diff=result.diff,
                        base_branch=issue_meta.default_branch,
                        create_remote_pr=req.create_pr,
                        run_id=run_id,
                    )
                else:
                    pr_result = await gh_client.create_pull_request(
                        sandbox.workspace_path,
                        owner="local-workspace",
                        repo=record.repo_label,
                        issue_number=1,
                        issue_title=record.title,
                        summary=result.summary,
                        diff=result.diff,
                        create_remote_pr=False,
                        run_id=run_id,
                    )
                record.pr = pr_result
                await run_store.append_event(
                    run_id,
                    AgentEvent(
                        step=result.steps_taken,
                        type="pr_created",
                        title="Pull request ready" if pr_result.created else "Pull request preview ready",
                        detail=f"{pr_result.branch} — {pr_result.message}",
                        data=pr_result.model_dump(),
                    ),
                )

            record.status = "completed" if result.success else "failed"
            record.completed_at = datetime.now(timezone.utc)
        except Exception as exc:  # noqa: BLE001
            record.status = "failed"
            record.error = str(exc)
            record.summary = str(exc)
            record.completed_at = datetime.now(timezone.utc)
            await run_store.append_event(
                run_id,
                AgentEvent(
                    step=0,
                    type="failed",
                    title="Run failed",
                    detail=str(exc),
                ),
            )
        finally:
            if sandbox is not None:
                await sandbox.cleanup()
            if clone_temp_dir is not None:
                shutil.rmtree(clone_temp_dir, ignore_errors=True)
            await run_store.finish_stream(run_id)

    @app.post("/api/runs", response_model=RunRecord)
    async def start_run(req: CreateRunRequest) -> RunRecord:
        run_id = uuid.uuid4().hex[:12]

        if req.source_type == "sample":
            sample = run_store.get_sample(req.sample_id or "coupon-100-percent")
            if sample is None:
                raise HTTPException(status_code=400, detail=f"Unknown sample_id: {req.sample_id}")
            title = sample.title
            issue_text = req.issue_text or sample.issue_text
            repo_label = Path(sample.repo_path).name
        elif req.source_type == "github":
            if not req.issue_url:
                raise HTTPException(status_code=400, detail="issue_url is required for github runs")
            try:
                ref = parse_issue_url(req.issue_url)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            title = f"{ref.owner}/{ref.repo} #{ref.issue_number}"
            issue_text = req.issue_url
            repo_label = f"{ref.owner}/{ref.repo}"
        else:
            if not req.repo_path or not req.issue_text:
                raise HTTPException(status_code=400, detail="repo_path and issue_text are required")
            title = Path(req.repo_path).name
            issue_text = req.issue_text
            repo_label = Path(req.repo_path).name

        record = RunRecord(
            id=run_id,
            status="queued",
            title=title,
            issue_text=issue_text,
            repo_label=repo_label,
            issue_url=req.issue_url,
            preferred_provider=req.preferred_provider,
            sandbox_mode=req.sandbox_mode,
        )
        run_store.create_run(record)
        asyncio.create_task(_execute_run(run_id, req))
        return record

    @app.get("/api/benchmarks")
    async def get_benchmark_report() -> dict:
        existing = run_store.load_benchmark_report()
        if existing is not None:
            return existing

        tasks = load_benchmark_tasks()
        empty_report = BenchmarkReport(
            dataset_name="PatchPilot Evaluation Suite (5 tasks)",
            mode="not run yet",
            total=len(tasks),
            solved=0,
            pass_rate=0.0,
            avg_steps=0.0,
            failure_breakdown={},
            analysis_notes=[
                "Click 'Run Benchmark' to evaluate Ollama, Groq, and Gemini across all 5 benchmark tasks."
            ],
            outcomes=[],
        )
        return empty_report.model_dump(mode="json")

    @app.post("/api/benchmarks/run")
    async def trigger_benchmark_run(
        preferred_provider: str = "auto",
        sandbox_mode: str = "local",
    ) -> BenchmarkReport:
        tasks = load_benchmark_tasks()
        report = await run_benchmark(
            tasks=tasks,
            settings=app_settings,
            dataset_name="PatchPilot Evaluation Suite (5 tasks)",
            preferred_provider=preferred_provider,
            sandbox_mode=sandbox_mode,
            max_steps=12,
            router_factory=router_factory,
        )
        run_store.save_benchmark_report(report.model_dump(mode="json"))
        return report

    frontend_dist = PROJECT_ROOT / "frontend" / "dist"
    if frontend_dist.is_dir():
        assets_dir = frontend_dist / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str):
            candidate = (frontend_dist / full_path).resolve()
            if full_path and frontend_dist in candidate.parents and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(frontend_dist / "index.html")

    return app


app = create_app()
