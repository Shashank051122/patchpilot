import { Github, Loader2, Play, Sparkles } from "lucide-react";
import type { RunRecord } from "../types";

interface HeroLauncherProps {
  issueUrl: string;
  onChangeIssueUrl: (url: string) => void;
  githubToken: string;
  onChangeGithubToken: (token: string) => void;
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
  issueUrl,
  onChangeIssueUrl,
  githubToken,
  onChangeGithubToken,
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
          Paste any GitHub issue URL. Watch the agent clone the repository, index code in Qdrant,
          edit fixes inside an isolated sandbox, verify tests, and open a pull request.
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

          {/* GitHub Issue Input */}
          <div className="rounded-xl border border-dashed border-white/15 bg-slate-950/45 p-4">
            <div className="space-y-2.5">
              <label className="flex items-center gap-2 text-xs font-medium text-slate-200">
                <Github className="h-4 w-4 text-sky-400" />
                <span>GitHub Issue URL</span>
              </label>
              <input
                type="url"
                required
                value={issueUrl}
                onChange={(e) => onChangeIssueUrl(e.target.value)}
                placeholder="https://github.com/owner/repo/issues/1"
                className="w-full rounded-xl border border-white/10 bg-slate-900/80 px-3.5 py-2.5 text-sm text-white placeholder:text-slate-500 focus:border-sky-400 focus:outline-none"
              />
              <p className="text-[11px] text-slate-400">
                Clones the repository into an isolated sandbox, fixes the issue, runs tests, and
                prepares a pull request.
              </p>
            </div>
          </div>

          {/* Provider & Sandbox Controls */}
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

          {createPr && (
            <div className="space-y-1.5 rounded-xl border border-sky-400/20 bg-sky-500/5 p-3">
              <label className="block text-[11px] font-medium text-sky-200">
                Your GitHub Token (used only for this run, never saved)
              </label>
              <input
                type="password"
                autoComplete="off"
                value={githubToken}
                onChange={(e) => onChangeGithubToken(e.target.value)}
                placeholder="ghp_... or github_pat_... (needs repo / PR write scope)"
                className="w-full rounded-lg border border-white/10 bg-slate-950/80 px-3 py-2 text-xs text-white placeholder:text-slate-500 focus:border-sky-400 focus:outline-none"
              />
            </div>
          )}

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
