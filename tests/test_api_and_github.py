from __future__ import annotations

import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.api.store import RunStore
from app.config import Settings
from app.github.client import GitHubClient, parse_issue_url
from app.llm.base import LLMMessage, LLMProvider, LLMResponse, ToolCall, ToolDefinition
from app.llm.router import LLMRouter


class _MockCouponSolver(LLMProvider):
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
        if "edit_file" not in called:
            return LLMResponse(
                content="Fixing coupon edge case",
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
                content="Running tests",
                tool_calls=[ToolCall(id="2", name="run_tests", arguments={})],
                provider=self.name,
                model=self.model,
            )
        return LLMResponse(
            content="Done",
            tool_calls=[ToolCall(id="3", name="finish", arguments={"summary": "Fixed 100% coupon."})],
            provider=self.name,
            model=self.model,
        )


def test_parse_github_issue_url() -> None:
    ref = parse_issue_url("https://github.com/octocat/hello-world/issues/42")
    assert ref.owner == "octocat"
    assert ref.repo == "hello-world"
    assert ref.issue_number == 42

    with pytest.raises(ValueError):
        parse_issue_url("https://gitlab.com/octocat/hello-world/issues/42")


async def test_github_client_fetch_issue_mocked(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/issues/7"):
            return httpx.Response(
                200,
                json={
                    "title": "Crash on upload",
                    "body": "Filename with space fails",
                    "html_url": "https://github.com/acme/app/issues/7",
                },
            )
        return httpx.Response(
            200,
            json={
                "clone_url": "https://github.com/acme/app.git",
                "default_branch": "main",
            },
        )

    real_client = httpx.AsyncClient

    def mock_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", mock_client)
    gh = GitHubClient(token="ghp_test")
    issue = await gh.fetch_issue("https://github.com/acme/app/issues/7")
    assert issue.title == "Crash on upload"
    assert issue.default_branch == "main"
    assert issue.clone_url == "https://github.com/acme/app.git"


async def test_github_client_falls_back_to_html_on_403_rate_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.github.com":
            return httpx.Response(403, json={"message": "API rate limit exceeded"})
        return httpx.Response(
            200,
            text=(
                '<html><head>'
                '<meta property="og:title" content="Fix 100% coupon bug · Issue #1 · acme/app" />'
                '<meta property="og:description" content="100% coupon returns full price" />'
                "</head></html>"
            ),
        )

    real_client = httpx.AsyncClient

    def mock_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", mock_client)
    gh = GitHubClient()
    issue = await gh.fetch_issue("https://github.com/acme/app/issues/1")
    assert issue.title == "Fix 100% coupon bug"
    assert "100% coupon returns full price" in issue.body
    assert issue.clone_url == "https://github.com/acme/app.git"


def test_fastapi_run_lifecycle_and_benchmarks(tmp_path: Path) -> None:
    store = RunStore(benchmark_file=tmp_path / "bench.json")
    app = create_app(
        store=store,
        settings=Settings(ollama_base_url="", sandbox_mode="local"),
        router_factory=lambda s, p: LLMRouter(providers=[_MockCouponSolver()]),
    )

    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        payload = health.json()
        assert payload["status"] == "ok"
        assert payload["app_name"] == "PatchPilot"
        assert [p["name"] for p in payload["providers"]] == ["ollama", "groq", "gemini"]

        sample_repo = Path(__file__).resolve().parent.parent / "examples" / "sample_coupon_repo"
        created = client.post(
            "/api/runs",
            json={
                "source_type": "local",
                "repo_path": str(sample_repo),
                "issue_text": "Discount calculation gives wrong result for 100% coupons.",
                "preferred_provider": "ollama",
                "sandbox_mode": "local",
                "use_rag": True,
            },
        )
        assert created.status_code == 200
        run_id = created.json()["id"]

        final_run = None
        for _ in range(40):
            resp = client.get(f"/api/runs/{run_id}")
            assert resp.status_code == 200
            data = resp.json()
            if data["status"] in {"completed", "failed"}:
                final_run = data
                break
            time.sleep(0.1)

        assert final_run is not None
        assert final_run["status"] == "completed"
        assert final_run["success"] is True
        assert final_run["tests_passed"] is True
        assert "--- a/pricing.py" in final_run["diff"]
        assert final_run["pr"]["simulated"] is True

        bench = client.get("/api/benchmarks")
        assert bench.status_code == 200
        assert bench.json()["total"] == 5

        bad_url = client.post(
            "/api/runs",
            json={
                "source_type": "github",
                "issue_url": "https://github.com/octocat/hello-world",
            },
        )
        assert bad_url.status_code == 400

        missing_token_pr = client.post(
            "/api/runs",
            json={
                "source_type": "github",
                "issue_url": "https://github.com/octocat/hello-world/issues/1",
                "create_pr": True,
            },
        )
        assert missing_token_pr.status_code == 400
        assert "Token" in missing_token_pr.json()["detail"]

    # Reload RunStore from persisted history file
    reloaded = RunStore(benchmark_file=tmp_path / "bench.json")
    assert reloaded.get_run(run_id) is not None
