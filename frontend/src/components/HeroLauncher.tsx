import { Bug, Github, Loader2, Play, Sparkles } from "lucide-react";
import type { RunRecord, SampleScenario } from "../types";

interface HeroLauncherProps {
  samples: SampleScenario[];
  sourceType: "github" | "sample";
  onChangeSourceType: (v: "github" | "sample") => void;
  selectedSampleId: string;
  onChangeSampleId: (id: string) => void;
  issueUrl: string;
  onChangeIssueUrl: (url: string) => void;
  preferredProvider: "auto" | "ollama" | "groq" | "gemini";
  onChangePreferredProvider: (p: "auto" | "ollama" | "groq" | "gemini") => void;
  sandboxMode: "auto" | "local" | "docker";
  onChangeSandboxMode: (s: "auto" | "local" | "docker") => void;
  useRag: boolean;
  onChangeUseRag: (v: boolean) => void;
  createPr: boolean;
  onChangeCreatePr: (v: boolean) => void;
  submitting: boolean;
  activeRun: RunRecord | null;
  error: string | null;
  onSubmit: (e: React.FormEvent) => void;
}

export function HeroLauncher({
  samples,
  sourceType,
  onChangeSourceType,
  selectedSampleId,
  onChangeSampleId,
  issueUrl,
  onChangeIssueUrl,
  preferredProvider,
  onChangePreferredProvider,
  sandboxMode,
  onChangeSandboxMode,
  useRag,
  onChangeUseRag,
  createPr,
  onChangeCreatePr,
  submitting,
  activeRun,
  error,
  onSubmit,
}: HeroLauncherProps) {
  const currentSample = samples.find((s) => s.id === selectedSampleId);
  const badgeText =
    activeRun?.status === "running" || activeRun?.status === "queued"
      ? "Running"
      : activeRun?.status === "completed"
        ? "Solved"
        : "Ready";

  return (
    <section className="grid grid-cols-1 items-center gap-10 py-6 lg:grid-cols-12 lg:py-10">
      {/* Left Hero Column */}
      <div className="space-y-6 lg:col-span-6">
        <span className="inline-flex items-center gap-2 rounded-full border border-sky-400/25 bg-sky-500/10 px-3.5 py-1 text-xs font-medium text-sky-300">
          <Sparkles className="h-3.5 w-3.5" /> Autonomous GitHub Engineer
        </span>

        <h1 className="text-4xl font-extrabold leading-[1.1] tracking-tight text-white sm:text-5xl">
          <span className="bg-gradient-to-r from-sky-400 via-cyan-300 to-blue-400 bg-clip-text text-transparent">
            PatchPilot
          </span>{" "}
          fixes your GitHub issues so you do not have to.
        </h1>

        <p className="max-w-xl text-base leading-relaxed text-slate-300">
          Paste a GitHub issue link or choose a sample bug. Watch the agent index your repo in
          Qdrant, edit code inside an isolated sandbox, verify tests, and prepare a pull request.
        </p>

        <div className="flex flex-wrap gap-2.5 text-xs font-medium text-slate-200">
          <span className="rounded-full border border-white/10 bg-white/[0.05] px-3.5 py-1.5">
            Qdrant Code Memory
          </span>
          <span className="rounded-full border border-white/10 bg-white/[0.05] px-3.5 py-1.5">
            Sandboxed Pytest
          </span>
          <span className="rounded-full border border-white/10 bg-white/[0.05] px-3.5 py-1.5">
            Live Step Tracking
          </span>
        </div>

        <p className="text-xs leading-relaxed text-slate-400">
          Tries <span className="text-slate-200">Ollama</span> locally first, and falls back to{" "}
          <span className="text-slate-200">Groq</span> or{" "}
          <span className="text-slate-200">Gemini</span> automatically. Use{" "}
          <span className="text-slate-200">Gemini First</span> for complex multi-file bugs.
        </p>
      </div>

      {/* Right macOS Glass Launcher Card */}
      <div className="lg:col-span-6">
        <form onSubmit={onSubmit} className="macos-glass space-y-4 p-5 sm:p-6">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-[#ff5f57]" />
                <span className="h-2.5 w-2.5 rounded-full bg-[#febc2e]" />
                <span className="h-2.5 w-2.5 rounded-full bg-[#28c840]" />
              </div>
              <h2 className="text-sm font-semibold text-white">Issue scanner</h2>
            </div>

            <span
              className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${
                badgeText === "Running"
                  ? "border-sky-400/40 bg-sky-500/15 text-sky-300"
                  : badgeText === "Solved"
                    ? "border-emerald-400/40 bg-emerald-500/15 text-emerald-300"
                    : "border-white/15 bg-white/5 text-slate-300"
              }`}
            >
              {badgeText}
            </span>
          </div>

          {/* Source Switch */}
          <div className="grid grid-cols-2 rounded-xl border border-white/10 bg-slate-950/60 p-1 text-xs">
            <button
              type="button"
              onClick={() => onChangeSourceType("github")}
              className={`inline-flex items-center justify-center gap-1.5 rounded-lg py-2 font-medium transition ${
                sourceType === "github"
                  ? "bg-white/10 text-white shadow"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <Github className="h-3.5 w-3.5" /> GitHub Issue Link
            </button>
            <button
              type="button"
              onClick={() => onChangeSourceType("sample")}
              className={`inline-flex items-center justify-center gap-1.5 rounded-lg py-2 font-medium transition ${
                sourceType === "sample"
                  ? "bg-white/10 text-white shadow"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <Bug className="h-3.5 w-3.5" /> Sample Bug Repo
            </button>
          </div>

          {/* Dropzone-style Input Area */}
          <div className="rounded-xl border border-dashed border-white/15 bg-slate-950/45 p-4">
            {sourceType === "github" ? (
              <div className="space-y-2.5">
                <label className="block text-xs font-medium text-slate-300">
                  Paste any public Python GitHub issue URL
                </label>
                <input
                  type="url"
                  value={issueUrl}
                  onChange={(e) => onChangeIssueUrl(e.target.value)}
                  placeholder="https://github.com/pallets/click/issues/3130"
                  className="w-full rounded-xl border border-white/10 bg-slate-900/80 px-3.5 py-2.5 text-sm text-white placeholder:text-slate-500 focus:border-sky-400 focus:outline-none"
                />
                <div className="flex items-center justify-between text-[11px] text-slate-400">
                  <span>Clones repo into sandbox &amp; searches code automatically</span>
                  <button
                    type="button"
                    onClick={() => onChangeIssueUrl("https://github.com/pallets/click/issues/3130")}
                    className="font-medium text-sky-400 hover:text-sky-300"
                  >
                    Use example
                  </button>
                </div>
              </div>
            ) : (
              <div className="space-y-2.5">
                <label className="block text-xs font-medium text-slate-300">
                  Select a local buggy project
                </label>
                <select
                  value={selectedSampleId}
                  onChange={(e) => onChangeSampleId(e.target.value)}
                  className="w-full rounded-xl border border-white/10 bg-slate-900/80 px-3 py-2.5 text-sm text-white focus:border-sky-400 focus:outline-none"
                >
                  {samples.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.title}
                    </option>
                  ))}
                </select>
                {currentSample && (
                  <div className="rounded-lg border border-white/[0.06] bg-white/[0.03] p-2.5 text-xs">
                    <div className="font-medium text-sky-300">
                      Issue: &ldquo;{currentSample.issue_text}&rdquo;
                    </div>
                    <div className="mt-1 text-slate-400">{currentSample.description}</div>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Clean Provider & Sandbox Controls */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-[11px] font-medium text-slate-400">
                AI Brain Priority
              </label>
              <select
                value={preferredProvider}
                onChange={(e) =>
                  onChangePreferredProvider(
                    e.target.value as "auto" | "ollama" | "groq" | "gemini"
                  )
                }
                className="w-full rounded-xl border border-white/10 bg-slate-950/70 px-3 py-2 text-xs text-slate-100 focus:border-sky-400 focus:outline-none"
              >
                <option value="auto">Auto (Ollama → Groq → Gemini)</option>
                <option value="ollama">Ollama First</option>
                <option value="groq">Groq First</option>
                <option value="gemini">Gemini First</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-[11px] font-medium text-slate-400">
                Execution Sandbox
              </label>
              <select
                value={sandboxMode}
                onChange={(e) =>
                  onChangeSandboxMode(e.target.value as "auto" | "local" | "docker")
                }
                className="w-full rounded-xl border border-white/10 bg-slate-950/70 px-3 py-2 text-xs text-slate-100 focus:border-sky-400 focus:outline-none"
              >
                <option value="auto">Auto (Docker if ready)</option>
                <option value="local">Local Isolated Folder</option>
                <option value="docker">Docker Container</option>
              </select>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-white/[0.06] bg-white/[0.02] px-3.5 py-2.5 text-xs text-slate-300">
            <label className="inline-flex cursor-pointer items-center gap-2">
              <input
                type="checkbox"
                checked={useRag}
                onChange={(e) => onChangeUseRag(e.target.checked)}
                className="rounded border-white/20 bg-slate-950 text-sky-500"
              />
              <span>Qdrant Code Memory</span>
            </label>
            <label className="inline-flex cursor-pointer items-center gap-2">
              <input
                type="checkbox"
                checked={createPr}
                onChange={(e) => onChangeCreatePr(e.target.checked)}
                className="rounded border-white/20 bg-slate-950 text-sky-500"
              />
              <span>Open real GitHub PR</span>
            </label>
          </div>

          {error && (
            <div className="rounded-xl border border-rose-500/30 bg-rose-500/15 px-3.5 py-2.5 text-xs text-rose-200">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-blue-500 to-sky-500 px-4 py-3 text-sm font-semibold text-white shadow-lg shadow-blue-500/25 transition hover:from-blue-400 hover:to-sky-400 disabled:opacity-50"
          >
            {submitting ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" /> Starting PatchPilot...
              </>
            ) : (
              <>
                <Play className="h-4 w-4 fill-current" /> Solve Issue
              </>
            )}
          </button>
        </form>
      </div>
    </section>
  );
}
