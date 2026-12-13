from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import AsyncGenerator

from app.agent.events import AgentEvent
from app.api.models import RunRecord, SampleScenario

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = PROJECT_ROOT / "data"
BENCHMARK_FILE = DATA_DIR / "benchmark_results.json"
RUNS_HISTORY_FILE = DATA_DIR / "runs_history.json"

BUILTIN_SAMPLES: list[SampleScenario] = [
    SampleScenario(
        id="coupon-100-percent",
        title="100% Coupon Discount Bug",
        repo_path=str(PROJECT_ROOT / "examples" / "sample_coupon_repo"),
        issue_text="Discount calculation gives wrong result for 100% coupons.",
        description="100% coupons return the original price unchanged instead of 0.0, and >100% fails to raise ValueError.",
    ),
    SampleScenario(
        id="upload-filename-spaces",
        title="File Upload Crash on Spaces",
        repo_path=str(PROJECT_ROOT / "examples" / "sample_upload_repo"),
        issue_text="When I upload a file with a space in its name, the app crashes.",
        description="build_storage_key raises ValueError when a filename contains spaces instead of sanitizing them.",
    ),
]


class RunStore:
    """In-memory run state + SSE event broadcaster + JSON persistence."""

    def __init__(
        self,
        benchmark_file: Path | None = None,
        history_file: Path | None = None,
    ) -> None:
        self._runs: dict[str, RunRecord] = {}
        self._subscribers: dict[str, list[asyncio.Queue[AgentEvent | None]]] = {}
        self.benchmark_file = benchmark_file or BENCHMARK_FILE
        self.history_file = history_file or (
            self.benchmark_file.parent / "runs_history.json"
            if benchmark_file is not None
            else RUNS_HISTORY_FILE
        )
        self._load_runs()

    def _load_runs(self) -> None:
        if not self.history_file.is_file():
            return
        try:
            raw = json.loads(self.history_file.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                for item in raw[:30]:
                    record = RunRecord.model_validate(item)
                    if record.status in {"queued", "running"}:
                        record.status = "failed"
                        record.summary = record.summary or "Interrupted by server restart."
                    self._runs[record.id] = record
        except (OSError, ValueError):
            pass

    def save_runs(self) -> None:
        try:
            self.history_file.parent.mkdir(parents=True, exist_ok=True)
            ordered = self.list_runs()[:30]
            payload = [r.model_dump(mode="json") for r in ordered]
            self.history_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except OSError:
            pass

    def list_samples(self) -> list[SampleScenario]:
        return BUILTIN_SAMPLES

    def get_sample(self, sample_id: str) -> SampleScenario | None:
        for sample in BUILTIN_SAMPLES:
            if sample.id == sample_id:
                return sample
        return None

    def create_run(self, record: RunRecord) -> RunRecord:
        self._runs[record.id] = record
        self._subscribers[record.id] = []
        self.save_runs()
        return record

    def get_run(self, run_id: str) -> RunRecord | None:
        return self._runs.get(run_id)

    def list_runs(self) -> list[RunRecord]:
        return sorted(self._runs.values(), key=lambda r: r.created_at, reverse=True)

    async def append_event(self, run_id: str, event: AgentEvent) -> None:
        record = self._runs.get(run_id)
        if record is None:
            return
        record.events.append(event)
        for queue in list(self._subscribers.get(run_id, [])):
            await queue.put(event)

    async def finish_stream(self, run_id: str) -> None:
        self.save_runs()
        for queue in list(self._subscribers.get(run_id, [])):
            await queue.put(None)

    async def stream_events(self, run_id: str) -> AsyncGenerator[AgentEvent, None]:
        record = self._runs.get(run_id)
        if record is None:
            return

        queue: asyncio.Queue[AgentEvent | None] = asyncio.Queue()
        self._subscribers.setdefault(run_id, []).append(queue)

        try:
            already_sent = len(record.events)
            for event in list(record.events):
                yield event

            if record.status in {"completed", "failed"}:
                return

            while True:
                item = await queue.get()
                if item is None:
                    break
                if already_sent > 0 and item in record.events[:already_sent]:
                    continue
                yield item
        finally:
            subs = self._subscribers.get(run_id, [])
            if queue in subs:
                subs.remove(queue)

    def load_benchmark_report(self) -> dict | None:
        if not self.benchmark_file.is_file():
            return None
        try:
            return json.loads(self.benchmark_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def save_benchmark_report(self, report: dict) -> None:
        self.benchmark_file.parent.mkdir(parents=True, exist_ok=True)
        self.benchmark_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
