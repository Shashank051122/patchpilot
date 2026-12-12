import { useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Database,
  FileCode2,
  FileSearch,
  FolderTree,
  GitPullRequest,
  Pencil,
  Play,
  Terminal,
  XCircle,
} from "lucide-react";
import type { AgentEvent } from "../types";

interface TimelineProps {
  events: AgentEvent[];
  status: string;
}

interface CleanStepItem {
  id: string;
  step: number;
  title: string;
  subtitle: string;
  detail: string;
  kind:
    | "started"
    | "indexing"
    | "search"
    | "read"
    | "edit"
    | "test_pass"
    | "test_fail"
    | "fallback"
    | "pr"
    | "done"
    | "error"
    | "list";
  testPassed?: boolean;
}

function summarizeToolAction(
  tool: string,
  args: Record<string, unknown>,
  resultEvent?: AgentEvent
): Pick<CleanStepItem, "title" | "subtitle" | "detail" | "kind" | "testPassed"> {
  const resultText = resultEvent?.detail || "";

  if (tool === "list_files") {
    return {
      title: "Exploring repository",
      subtitle: "Listed project files",
      detail: resultText,
      kind: "list",
    };
  }
  if (tool === "search_code" || tool === "semantic_search") {
    const query = String(args.query || "");
    return {
      title: "Searching code",
      subtitle: query ? `Query: "${query}"` : "Searched codebase",
      detail: resultText,
      kind: "search",
    };
  }
  if (tool === "read_file") {
    const path = String(args.path || "");
    return {
      title: "Reading file",
      subtitle: path || "Opened file",
      detail: resultText,
      kind: "read",
    };
  }
  if (tool === "edit_file") {
    const path = String(args.path || "");
    return {
      title: "Editing code",
      subtitle: path ? `Modified ${path}` : "Updated file",
      detail: resultText,
      kind: "edit",
    };
  }
  if (tool === "run_tests") {
    const passed = resultEvent?.data?.test_passed === true;
    const failed = resultEvent?.data?.test_passed === false;
    let summaryDetail = resultText;
    try {
      const parsed = JSON.parse(resultText);
      summaryDetail = [parsed.stdout, parsed.stderr].filter(Boolean).join("\n").trim();
    } catch {
      // Keep raw output if not valid JSON.
    }
    return {
      title: "Running tests",
      subtitle: passed
        ? "All tests passed in sandbox"
        : failed
          ? "Tests failed — checking errors"
          : "Executing pytest in sandbox...",
      detail: summaryDetail,
      kind: passed ? "test_pass" : "test_fail",
      testPassed: passed ? true : failed ? false : undefined,
    };
  }
  return {
    title: tool,
    subtitle: "",
    detail: resultText,
    kind: "list",
  };
}

function buildCleanSteps(events: AgentEvent[]): CleanStepItem[] {
  const items: CleanStepItem[] = [];

  for (let i = 0; i < events.length; i++) {
    const ev = events[i];

    if (ev.type === "thinking" || ev.type === "tool_result") {
      continue;
    }

    if (ev.type === "started") {
      items.push({
        id: `s-${i}`,
        step: ev.step,
        title: "Reading issue",
        subtitle: ev.detail.split("\n")[0] || "Prepared isolated sandbox",
        detail: ev.detail,
        kind: "started",
      });
      continue;
    }

    if (ev.type === "indexing") {
      items.push({
        id: `idx-${i}`,
        step: ev.step,
        title: "Indexing code in Qdrant",
        subtitle: ev.detail,
        detail: "",
        kind: "indexing",
      });
      continue;
    }

    if (ev.type === "provider_fallback") {
      items.push({
        id: `fb-${i}`,
        step: ev.step,
        title: ev.title,
        subtitle: "Switched to backup AI automatically",
        detail: ev.detail,
        kind: "fallback",
      });
      continue;
    }

    if (ev.type === "tool_call") {
      const tool = String(ev.data?.tool || "");
      if (tool === "finish") continue;
      const args = (ev.data?.arguments as Record<string, unknown>) || {};
      const next = events[i + 1];
      const pairedResult =
        next && next.type === "tool_result" && next.data?.tool === tool ? next : undefined;
      const summary = summarizeToolAction(tool, args, pairedResult);
      items.push({
        id: `tc-${i}`,
        step: ev.step,
        ...summary,
      });
      continue;
    }

    if (ev.type === "pr_created") {
      items.push({
        id: `pr-${i}`,
        step: ev.step,
        title: "Pull request ready",
        subtitle: ev.detail,
        detail: "",
        kind: "pr",
      });
      continue;
    }

    if (ev.type === "completed") {
      items.push({
        id: `done-${i}`,
        step: ev.step,
        title: "Fix verified",
        subtitle: "All tests passed — patch ready for review",
        detail: ev.detail,
        kind: "done",
      });
      continue;
    }

    if (ev.type === "failed") {
      items.push({
        id: `fail-${i}`,
        step: ev.step,
        title: ev.title,
        subtitle: ev.detail,
        detail: "",
        kind: "error",
      });
    }
  }

  return items;
}

function getVisual(kind: CleanStepItem["kind"]) {
  switch (kind) {
    case "started":
      return { icon: Play, badge: "border-sky-400/30 bg-sky-500/15 text-sky-300" };
    case "indexing":
      return { icon: Database, badge: "border-violet-400/30 bg-violet-500/15 text-violet-300" };
    case "list":
      return { icon: FolderTree, badge: "border-white/15 bg-white/5 text-slate-300" };
    case "search":
      return { icon: FileSearch, badge: "border-cyan-400/30 bg-cyan-500/15 text-cyan-300" };
    case "read":
      return { icon: FileCode2, badge: "border-indigo-400/30 bg-indigo-500/15 text-indigo-300" };
    case "edit":
      return { icon: Pencil, badge: "border-amber-400/30 bg-amber-500/15 text-amber-300" };
    case "test_pass":
    case "done":
      return { icon: CheckCircle2, badge: "border-emerald-400/30 bg-emerald-500/15 text-emerald-300" };
    case "test_fail":
    case "error":
      return { icon: XCircle, badge: "border-rose-400/30 bg-rose-500/15 text-rose-300" };
    case "fallback":
      return { icon: AlertTriangle, badge: "border-amber-400/30 bg-amber-500/15 text-amber-300" };
    case "pr":
      return { icon: GitPullRequest, badge: "border-fuchsia-400/30 bg-fuchsia-500/15 text-fuchsia-300" };
    default:
      return { icon: Terminal, badge: "border-white/15 bg-white/5 text-slate-300" };
  }
}

export function Timeline({ events, status }: TimelineProps) {
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const steps = useMemo(() => buildCleanSteps(events), [events]);

  if (steps.length === 0) {
    return (
      <div className="macos-subcard p-8 text-center text-sm text-slate-400">
        {status === "running" || status === "queued"
          ? "Starting sandbox and AI agent..."
          : "Launch an issue in Solver to watch the clean step-by-step progress here."}
      </div>
    );
  }

  return (
    <div className="space-y-2.5">
      {steps.map((item) => {
        const visual = getVisual(item.kind);
        const Icon = visual.icon;
        const isOpen = Boolean(expanded[item.id]);
        const hasDetail = Boolean(item.detail && item.detail.trim());

        return (
          <div
            key={item.id}
            className="macos-subcard overflow-hidden p-3.5 transition hover:border-white/15"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="flex min-w-0 flex-1 items-start gap-3">
                <div
                  className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border ${visual.badge}`}
                >
                  <Icon className="h-4 w-4" />
                </div>

                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="shrink-0 rounded-md border border-white/10 bg-white/[0.05] px-1.5 py-0.5 text-[11px] font-medium text-slate-300">
                      Step {item.step}
                    </span>
                    <h4 className="text-sm font-semibold text-white">{item.title}</h4>
                  </div>
                  {item.subtitle && (
                    <p className="mt-1 break-words text-xs leading-relaxed text-slate-400">
                      {item.subtitle}
                    </p>
                  )}
                </div>
              </div>

              <div className="flex shrink-0 items-center gap-2 pt-0.5">
                {item.testPassed === true && (
                  <span className="rounded-full border border-emerald-400/30 bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-medium text-emerald-300">
                    Tests Passed
                  </span>
                )}
                {item.testPassed === false && (
                  <span className="rounded-full border border-rose-400/30 bg-rose-500/15 px-2.5 py-0.5 text-[11px] font-medium text-rose-300">
                    Tests Failed
                  </span>
                )}
                {hasDetail && (
                  <button
                    type="button"
                    onClick={() => setExpanded((prev) => ({ ...prev, [item.id]: !isOpen }))}
                    className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-medium text-sky-400 hover:bg-white/5 hover:text-sky-300"
                  >
                    {isOpen ? (
                      <>
                        <ChevronDown className="h-3.5 w-3.5" /> Hide
                      </>
                    ) : (
                      <>
                        <ChevronRight className="h-3.5 w-3.5" /> Details
                      </>
                    )}
                  </button>
                )}
              </div>
            </div>

            {isOpen && hasDetail && (
              <pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-lg border border-white/[0.06] bg-slate-950/85 p-3 text-xs leading-relaxed text-slate-300">
                {item.detail}
              </pre>
            )}
          </div>
        );
      })}
    </div>
  );
}
