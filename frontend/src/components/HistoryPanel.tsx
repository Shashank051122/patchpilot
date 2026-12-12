import { CheckCircle2, Clock, Loader2, XCircle } from "lucide-react";
import type { RunRecord } from "../types";

interface HistoryPanelProps {
  runs: RunRecord[];
  activeRunId: string | null;
  onSelectRun: (runId: string) => void;
}

export function HistoryPanel({ runs, activeRunId, onSelectRun }: HistoryPanelProps) {
  if (runs.length === 0) {
    return (
      <div className="macos-glass p-8 text-center text-sm text-slate-400">
        No runs yet. Launch an issue in Solver to see your history here.
      </div>
    );
  }

  return (
    <div className="macos-glass p-5">
      <div className="mb-4 flex items-center justify-between">
        <h3 className="text-sm font-semibold text-white">Run History</h3>
        <span className="text-xs text-slate-400">{runs.length} total</span>
      </div>
      <div className="space-y-2.5">
        {runs.map((r) => {
          const isSelected = activeRunId === r.id;
          return (
            <button
              key={r.id}
              type="button"
              onClick={() => onSelectRun(r.id)}
              className={`flex w-full flex-col gap-2 rounded-xl border p-3.5 text-left transition sm:flex-row sm:items-center sm:justify-between ${
                isSelected
                  ? "border-sky-400/50 bg-sky-500/15"
                  : "border-white/[0.08] bg-white/[0.03] hover:border-white/15 hover:bg-white/[0.06]"
              }`}
            >
              <div className="min-w-0 space-y-1">
                <div className="flex items-center gap-2">
                  {r.status === "completed" ? (
                    <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
                  ) : r.status === "failed" ? (
                    <XCircle className="h-4 w-4 shrink-0 text-rose-400" />
                  ) : (
                    <Loader2 className="h-4 w-4 shrink-0 animate-spin text-sky-400" />
                  )}
                  <span className="break-words text-sm font-medium text-white">{r.title}</span>
                </div>
                <div className="flex flex-wrap items-center gap-3 text-xs text-slate-400">
                  <span>{r.repo_label}</span>
                  {r.provider_used && <span className="font-mono text-sky-300">{r.provider_used}</span>}
                  <span className="inline-flex items-center gap-1">
                    <Clock className="h-3 w-3" /> {new Date(r.created_at).toLocaleTimeString()}
                  </span>
                </div>
              </div>

              <div className="flex items-center gap-2 text-xs">
                <span className="text-slate-400">{r.steps_taken} steps</span>
                <span
                  className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold uppercase ${
                    r.status === "completed"
                      ? "border-emerald-400/30 bg-emerald-500/15 text-emerald-300"
                      : r.status === "failed"
                        ? "border-rose-400/30 bg-rose-500/15 text-rose-300"
                        : "border-sky-400/30 bg-sky-500/15 text-sky-300"
                  }`}
                >
                  {r.status}
                </span>
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}
