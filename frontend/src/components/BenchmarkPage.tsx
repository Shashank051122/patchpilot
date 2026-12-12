import { useEffect, useState } from "react";
import { BarChart3, CheckCircle2, Loader2, RefreshCw, XCircle } from "lucide-react";
import type { BenchmarkReport } from "../types";

export function BenchmarkPage() {
  const [report, setReport] = useState<BenchmarkReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [provider, setProvider] = useState<"auto" | "ollama" | "groq" | "gemini">("auto");
  const [error, setError] = useState<string | null>(null);

  async function fetchReport() {
    setLoading(true);
    setError(null);
    try {
      const resp = await fetch("/api/benchmarks");
      if (!resp.ok) throw new Error(`Failed to fetch benchmark report (${resp.status})`);
      const data: BenchmarkReport = await resp.json();
      setReport(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load benchmark results");
    } finally {
      setLoading(false);
    }
  }

  async function triggerRun() {
    setRunning(true);
    setError(null);
    try {
      const resp = await fetch(
        `/api/benchmarks/run?preferred_provider=${provider}&sandbox_mode=local`,
        { method: "POST" }
      );
      if (!resp.ok) throw new Error(`Benchmark run failed (${resp.status})`);
      const data: BenchmarkReport = await resp.json();
      setReport(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run benchmark");
    } finally {
      setRunning(false);
    }
  }

  useEffect(() => {
    void fetchReport();
  }, []);

  if (loading) {
    return (
      <div className="macos-glass flex items-center justify-center py-20 text-slate-300">
        <Loader2 className="mr-2 h-5 w-5 animate-spin text-sky-400" /> Loading benchmark results...
      </div>
    );
  }

  if (!report) {
    return (
      <div className="macos-glass border-rose-500/30 bg-rose-500/10 p-6 text-sm text-rose-200">
        {error || "No benchmark data available."}
      </div>
    );
  }

  const failureEntries = Object.entries(report.failure_breakdown || {});

  return (
    <div className="space-y-6">
      <div className="macos-glass flex flex-col gap-3 p-5 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <BarChart3 className="h-4 w-4 text-sky-400" />
            <span>{report.dataset_name}</span>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Brain: <span className="font-mono text-slate-200">{report.mode}</span> • Updated{" "}
            {new Date(report.generated_at).toLocaleString()}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={provider}
            onChange={(e) =>
              setProvider(e.target.value as "auto" | "ollama" | "groq" | "gemini")
            }
            className="rounded-xl border border-white/10 bg-slate-950/80 px-3 py-2 text-xs text-slate-200"
          >
            <option value="auto">Auto (Ollama → Groq → Gemini)</option>
            <option value="ollama">Ollama First</option>
            <option value="groq">Groq First</option>
            <option value="gemini">Gemini First</option>
          </select>
          <button
            type="button"
            onClick={() => void triggerRun()}
            disabled={running}
            className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-500 to-sky-500 px-4 py-2 text-xs font-semibold text-white shadow-lg shadow-blue-500/25 hover:from-blue-400 hover:to-sky-400 disabled:opacity-50"
          >
            {running ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" />
            )}
            {running ? "Evaluating 5 bugs..." : "Run Benchmark"}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/15 p-3 text-xs text-rose-200">
          {error}
        </div>
      )}

      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <div className="macos-glass p-4">
          <div className="text-xs text-slate-400">Solved Issues</div>
          <div className="mt-1 text-2xl font-bold text-white">
            {report.solved}{" "}
            <span className="text-sm font-normal text-slate-400">/ {report.total}</span>
          </div>
        </div>
        <div className="macos-glass p-4">
          <div className="text-xs text-slate-400">Pass Rate</div>
          <div className="mt-1 text-2xl font-bold text-emerald-400">{report.pass_rate}%</div>
        </div>
        <div className="macos-glass p-4">
          <div className="text-xs text-slate-400">Avg Steps</div>
          <div className="mt-1 text-2xl font-bold text-sky-400">{report.avg_steps}</div>
        </div>
        <div className="macos-glass p-4">
          <div className="text-xs text-slate-400">Failed Tasks</div>
          <div className="mt-1 text-2xl font-bold text-rose-400">
            {Math.max(0, report.total - report.solved)}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="macos-glass p-5">
          <h3 className="text-sm font-semibold text-white">Evaluation Notes</h3>
          <ul className="mt-3 space-y-2 text-xs leading-relaxed text-slate-300">
            {report.analysis_notes.map((note, idx) => (
              <li key={idx} className="macos-subcard p-3">
                {note}
              </li>
            ))}
          </ul>
        </div>

        <div className="macos-glass p-5">
          <h3 className="text-sm font-semibold text-white">Failure Breakdown</h3>
          {failureEntries.length === 0 ? (
            <p className="mt-3 text-xs text-slate-300">
              {report.outcomes.length === 0
                ? "Run the benchmark to measure pass rate and failure categories."
                : "Zero failures — every evaluated issue passed all tests."}
            </p>
          ) : (
            <div className="mt-3 space-y-3">
              {failureEntries.map(([category, count]) => {
                const pct = report.total ? Math.round((count / report.total) * 100) : 0;
                return (
                  <div key={category}>
                    <div className="flex justify-between text-xs text-slate-300">
                      <span className="font-mono">{category}</span>
                      <span>
                        {count} ({pct}%)
                      </span>
                    </div>
                    <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-white/10">
                      <div className="h-full rounded-full bg-amber-400" style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {report.outcomes.length > 0 && (
        <div className="macos-glass p-5">
          <h3 className="mb-3 text-sm font-semibold text-white">Task-by-Task Results</h3>
          <div className="space-y-2.5">
            {report.outcomes.map((outcome) => (
              <div
                key={outcome.task_id}
                className="macos-subcard flex flex-col gap-2 p-3.5 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    {outcome.solved ? (
                      <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
                    ) : (
                      <XCircle className="h-4 w-4 shrink-0 text-rose-400" />
                    )}
                    <span className="text-sm font-medium text-white">{outcome.title}</span>
                    <span className="rounded bg-white/10 px-1.5 py-0.5 text-[11px] text-slate-300">
                      {outcome.difficulty}
                    </span>
                    <span className="rounded bg-white/5 px-1.5 py-0.5 text-[11px] text-slate-400">
                      {outcome.category}
                    </span>
                  </div>
                  {!outcome.solved && outcome.failure_reason && (
                    <p className="break-words text-xs text-slate-400">{outcome.failure_reason}</p>
                  )}
                </div>

                <div className="flex shrink-0 flex-wrap items-center gap-3 text-xs text-slate-400">
                  {outcome.provider_used && (
                    <span className="font-mono text-sky-300">{outcome.provider_used}</span>
                  )}
                  <span>{outcome.steps_taken} steps</span>
                  <span>{outcome.duration_seconds}s</span>
                  <span
                    className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${
                      outcome.solved
                        ? "border-emerald-400/30 bg-emerald-500/15 text-emerald-300"
                        : "border-rose-400/30 bg-rose-500/15 text-rose-300"
                    }`}
                  >
                    {outcome.solved ? "SOLVED" : outcome.failure_category || "FAILED"}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
