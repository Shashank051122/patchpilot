import { GitPullRequest } from "lucide-react";
import type { ProviderStatus } from "../types";

export type NavSection = "solver" | "pipeline" | "results";

interface NavbarProps {
  activeSection: NavSection;
  onSelectSection: (section: NavSection) => void;
  providers: ProviderStatus[];
  onRefreshHealth: () => void;
}

const NAV_ITEMS: { id: NavSection; label: string }[] = [
  { id: "solver", label: "Solver" },
  { id: "pipeline", label: "Pipeline" },
  { id: "results", label: "Results" },
];

function formatProviderName(name: string): string {
  if (name === "ollama") return "Ollama";
  if (name === "groq") return "Groq";
  if (name === "gemini") return "Gemini";
  return name;
}

export function Navbar({
  activeSection,
  onSelectSection,
  providers,
  onRefreshHealth,
}: NavbarProps) {
  return (
    <div className="sticky top-0 z-30 bg-gradient-to-b from-[#070c18] via-[#070c18]/90 to-transparent pb-3 pt-4">
      <header className="mx-auto max-w-6xl px-4">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-white/12 bg-[#0c1426]/90 px-4 py-2.5 shadow-[0_18px_45px_-12px_rgba(0,0,0,0.75)] backdrop-blur-2xl sm:px-5">
          <button
            type="button"
            onClick={() => onSelectSection("solver")}
            className="flex items-center gap-2.5 text-left"
          >
            <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-sky-400 to-blue-600 text-white shadow-lg shadow-sky-500/30">
              <GitPullRequest className="h-4 w-4" />
            </div>
            <span className="bg-gradient-to-r from-white via-sky-200 to-sky-400 bg-clip-text text-base font-bold tracking-tight text-transparent">
              PatchPilot
            </span>
          </button>

          <nav className="flex items-center gap-1 rounded-xl border border-white/[0.06] bg-white/[0.03] p-1 text-xs sm:text-sm">
            {NAV_ITEMS.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => onSelectSection(item.id)}
                className={`rounded-lg px-3.5 py-1.5 font-medium transition ${
                  activeSection === item.id
                    ? "bg-white/12 text-white shadow-sm"
                    : "text-slate-400 hover:bg-white/5 hover:text-white"
                }`}
              >
                {item.label}
              </button>
            ))}
          </nav>

          <div className="flex flex-wrap items-center gap-1.5">
            {providers.map((p) => (
              <button
                key={p.name}
                type="button"
                onClick={onRefreshHealth}
                title={`${formatProviderName(p.name)} (${p.model}) — click to refresh`}
                className={`rounded-full border px-2.5 py-1 text-[11px] font-medium transition ${
                  p.ready
                    ? "border-emerald-400/40 bg-emerald-500/15 text-emerald-300"
                    : "border-white/10 bg-white/[0.04] text-slate-400 hover:text-slate-200"
                }`}
              >
                {formatProviderName(p.name)} {p.ready ? "ready" : "off"}
              </button>
            ))}
          </div>
        </div>
      </header>
    </div>
  );
}
