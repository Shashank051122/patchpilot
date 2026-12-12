# PatchPilot — Autonomous GitHub Issue Solver

PatchPilot reads GitHub issues, indexes repository code in Qdrant RAG, edits files inside an isolated sandbox, verifies fixes with tests, prepares pull requests, and tracks performance with an evaluation benchmark — wrapped in a macOS-inspired glassmorphic web UI.

## Folder Structure

```text
issue-solver-agent/
├── backend/app/
│   ├── agent/          # ReAct AgentLoop + live step events
│   ├── api/            # FastAPI server, SSE streaming, RunStore
│   ├── benchmark/      # 5-task & SWE-bench JSONL evaluation runner
│   ├── github/         # Issue parser/fetcher, shallow clone, PR creator
│   ├── llm/            # Ollama (1st) -> Groq (2nd) -> Gemini (3rd) router
│   ├── rag/            # AST/window code chunker + Qdrant vector index
│   ├── sandbox/        # Isolated LocalSandbox & hardened DockerSandbox
│   ├── tools/          # list_files, search_code, semantic_search, read_file, edit_file, run_tests, finish
│   ├── cli.py          # Terminal CLI runner
│   └── config.py       # Pydantic Settings loaded from .env
├── frontend/src/
│   ├── components/     # Navbar, HeroLauncher, StageBar, Timeline, DiffViewer, HistoryPanel, BenchmarkPage
│   ├── App.tsx         # Main PatchPilot React app
│   ├── index.css       # macOS dark glass theme
│   └── types.ts        # Shared API TypeScript models
├── benchmarks/         # Curated evaluation tasks & mini-repos
├── examples/           # Sample buggy repositories (coupon & upload)
├── sandbox/            # Hardened Docker sandbox image definition
└── tests/              # Pytest unit & integration suite
```

## Quick Start

1. **Terminal 1 — Start Ollama:**
   ```bash
   ollama serve
   ```
2. **Terminal 2 — Start PatchPilot (Backend + Built UI):**
   ```bash
   cd /Users/s/.gemini/antigravity/scratch/issue-solver-agent
   .venv/bin/uvicorn app.api.main:app --app-dir backend --port 8000
   ```
3. Open **`http://127.0.0.1:8000`** in your browser.
