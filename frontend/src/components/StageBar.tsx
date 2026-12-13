import { AlertCircle, CheckCircle2, Circle, Loader2 } from "lucide-react";
import type { AgentEvent } from "../types";

interface StageBarProps {
  events: AgentEvent[];
  status: string;
}

const STAGES = [
  { key: "read", label: "Read Issue" },
  { key: "index", label: "Index Qdrant" },
  { key: "explore", label: "Search & Read" },
  { key: "fix", label: "Edit & Test" },
  { key: "pr", label: "PR Ready" },
];

function computeActiveStage(events: AgentEvent[], status: string): number {
  if (events.length === 0) return status === "running" || status === "queued" ? 0 : -1;
  let stage = 0;
  for (const e of events) {
    if (e.type === "indexing") stage = Math.max(stage, 1);
    if (e.type === "tool_call") {
      const tool = String(e.data?.tool || "");
      if (["list_files", "search_code", "semantic_search", "read_file"].includes(tool)) {
        stage = Math.max(stage, 2);
      }
      if (["edit_file", "run_tests", "finish"].includes(tool)) {
        stage = Math.max(stage, 3);
      }
    }
    if (e.type === "pr_created" || e.type === "completed") {
      stage = 4;
    }
  }
  return stage;
}

export function StageBar({ events, status }: StageBarProps) {
  const current = computeActiveStage(events, status);
  const isRunning = status === "running" || status === "queued";
  const isFailed = status === "failed";

  return (
    <div className="macos-glass p-4">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        {STAGES.map((stage, idx) => {
          const done = current > idx || (status === "completed" && current >= idx);
          const active = isRunning && current === idx;
          const failedHere = isFailed && current === idx;
          return (
            <div
              key={stage.key}
              className={`flex items-center gap-2.5 rounded-xl border px-3 py-2 text-xs font-medium transition ${
                done
                  ? "border-emerald-400/30 bg-emerald-500/10 text-emerald-200"
                  : failedHere
                    ? "border-rose-400/35 bg-rose-500/15 text-rose-200"
                    : active
                      ? "border-sky-400/40 bg-sky-500/15 text-sky-200"
                      : "border-white/[0.06] bg-white/[0.02] text-slate-400"
              }`}
            >
              {done ? (
                <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
              ) : failedHere ? (
                <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
              ) : active ? (
                <Loader2 className="h-4 w-4 shrink-0 animate-spin text-sky-400" />
              ) : (
                <Circle className="h-4 w-4 shrink-0 text-slate-600" />
              )}
              <span className="truncate">
                {idx + 1}. {stage.label}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
