import { useMemo, useState } from "react";
import { FileCode2 } from "lucide-react";

interface DiffViewerProps {
  diff: string;
}

interface ParsedFileDiff {
  filename: string;
  lines: { kind: "meta" | "hunk" | "add" | "remove" | "context"; text: string }[];
}

function parseUnifiedDiff(diff: string): ParsedFileDiff[] {
  if (!diff.trim()) return [];
  const files: ParsedFileDiff[] = [];
  let current: ParsedFileDiff | null = null;

  for (const line of diff.split("\n")) {
    if (line.startsWith("--- ")) {
      current = {
        filename: line.replace(/^---\s+(a\/)?/, ""),
        lines: [{ kind: "meta", text: line }],
      };
      files.push(current);
      continue;
    }
    if (!current) {
      current = { filename: "patch.diff", lines: [] };
      files.push(current);
    }
    if (line.startsWith("+++ ")) {
      current.filename = line.replace(/^\+\+\+\s+(b\/)?/, "");
      current.lines.push({ kind: "meta", text: line });
    } else if (line.startsWith("@@")) {
      current.lines.push({ kind: "hunk", text: line });
    } else if (line.startsWith("+")) {
      current.lines.push({ kind: "add", text: line });
    } else if (line.startsWith("-")) {
      current.lines.push({ kind: "remove", text: line });
    } else {
      current.lines.push({ kind: "context", text: line });
    }
  }
  return files;
}

export function DiffViewer({ diff }: DiffViewerProps) {
  const [viewMode, setViewMode] = useState<"unified" | "split">("split");
  const files = useMemo(() => parseUnifiedDiff(diff), [diff]);

  if (!diff.trim()) {
    return (
      <div className="macos-subcard p-8 text-center text-sm text-slate-400">
        No code patch generated for this run yet.
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs font-medium text-slate-300">
          {files.length} file{files.length === 1 ? "" : "s"} modified
        </span>
        <div className="inline-flex rounded-xl border border-white/10 bg-slate-950/70 p-0.5 text-xs">
          <button
            type="button"
            onClick={() => setViewMode("split")}
            className={`rounded-lg px-3 py-1 font-medium transition ${
              viewMode === "split" ? "bg-white/10 text-white" : "text-slate-400 hover:text-slate-200"
            }`}
          >
            Before / After
          </button>
          <button
            type="button"
            onClick={() => setViewMode("unified")}
            className={`rounded-lg px-3 py-1 font-medium transition ${
              viewMode === "unified" ? "bg-white/10 text-white" : "text-slate-400 hover:text-slate-200"
            }`}
          >
            Unified
          </button>
        </div>
      </div>

      {files.map((file, fIdx) => {
        const beforeLines = file.lines.filter(
          (l) => l.kind === "remove" || l.kind === "context" || l.kind === "hunk"
        );
        const afterLines = file.lines.filter(
          (l) => l.kind === "add" || l.kind === "context" || l.kind === "hunk"
        );

        return (
          <div
            key={`${file.filename}-${fIdx}`}
            className="overflow-hidden rounded-xl border border-white/10 bg-slate-950/85"
          >
            <div className="flex items-center gap-2 border-b border-white/10 bg-white/[0.04] px-3.5 py-2.5 text-xs font-medium text-slate-200">
              <FileCode2 className="h-4 w-4 shrink-0 text-sky-400" />
              <span className="truncate">{file.filename}</span>
            </div>

            {viewMode === "unified" ? (
              <div className="overflow-x-auto p-3 text-xs leading-5">
                {file.lines.map((line, lIdx) => {
                  const rowClass =
                    line.kind === "add"
                      ? "bg-emerald-500/15 text-emerald-200"
                      : line.kind === "remove"
                        ? "bg-rose-500/15 text-rose-200"
                        : line.kind === "hunk"
                          ? "bg-sky-500/10 text-sky-300"
                          : line.kind === "meta"
                            ? "text-slate-500"
                            : "text-slate-300";
                  return (
                    <pre key={lIdx} className={`rounded px-2.5 py-0.5 font-mono ${rowClass}`}>
                      {line.text || " "}
                    </pre>
                  );
                })}
              </div>
            ) : (
              <div className="grid grid-cols-1 divide-y divide-white/10 md:grid-cols-2 md:divide-x md:divide-y-0">
                <div className="min-w-0 overflow-x-auto p-3 text-xs leading-5">
                  <div className="mb-1.5 px-2 text-[11px] font-semibold uppercase tracking-wide text-rose-400">
                    Before
                  </div>
                  {beforeLines.map((line, idx) => (
                    <pre
                      key={idx}
                      className={`rounded px-2 py-0.5 font-mono ${
                        line.kind === "remove"
                          ? "bg-rose-500/15 text-rose-200"
                          : line.kind === "hunk"
                            ? "mt-1 bg-sky-500/10 text-sky-300"
                            : "text-slate-400"
                      }`}
                    >
                      {line.text || " "}
                    </pre>
                  ))}
                </div>
                <div className="min-w-0 overflow-x-auto p-3 text-xs leading-5">
                  <div className="mb-1.5 px-2 text-[11px] font-semibold uppercase tracking-wide text-emerald-400">
                    After
                  </div>
                  {afterLines.map((line, idx) => (
                    <pre
                      key={idx}
                      className={`rounded px-2 py-0.5 font-mono ${
                        line.kind === "add"
                          ? "bg-emerald-500/15 text-emerald-200"
                          : line.kind === "hunk"
                            ? "mt-1 bg-sky-500/10 text-sky-300"
                            : "text-slate-300"
                      }`}
                    >
                      {line.text || " "}
                    </pre>
                  ))}
                </div>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
