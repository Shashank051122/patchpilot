import { useCallback, useEffect, useRef, useState } from "react";
import { CheckCircle2, ExternalLink, GitPullRequest, Sparkles } from "lucide-react";
import { BenchmarkPage } from "./components/BenchmarkPage";
import { DiffViewer } from "./components/DiffViewer";
import { HeroLauncher } from "./components/HeroLauncher";
import { HistoryPanel } from "./components/HistoryPanel";
import { Navbar, type NavSection } from "./components/Navbar";
import { StageBar } from "./components/StageBar";
import { Timeline } from "./components/Timeline";
import type {
  AgentEvent,
  HealthInfo,
  ProviderStatus,
  RunRecord,
  SampleScenario,
} from "./types";

const DEFAULT_PROVIDERS: ProviderStatus[] = [
  { name: "ollama", ready: false, model: "qwen2.5-coder:7b", detail: "off" },
  { name: "groq", ready: false, model: "llama-3.1-8b-instant", detail: "off" },
  { name: "gemini", ready: false, model: "gemini-3.8-flash", detail: "off" },
];

async function extractErrorMessage(resp: Response, fallback: string): Promise<string> {
  try {
    const raw = await resp.text();
    if (!raw) return fallback;
    const parsed = JSON.parse(raw);
    if (typeof parsed?.detail === "string") return parsed.detail;
    return raw;
  } catch {
    return fallback;
  }
}

export function App() {
  const [section, setSection] = useState<NavSection>("solver");
  const [resultsTab, setResultsTab] = useState<"history" | "benchmarks">("history");
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [samples, setSamples] = useState<SampleScenario[]>([]);
  const [runs, setRuns] = useState<RunRecord[]>([]);
  const [activeRun, setActiveRun] = useState<RunRecord | null>(null);
  const [liveEvents, setLiveEvents] = useState<AgentEvent[]>([]);

  const [sourceType, setSourceType] = useState<"github" | "sample">("github");
  const [selectedSampleId, setSelectedSampleId] = useState("coupon-100-percent");
  const [issueUrl, setIssueUrl] = useState("");
  const [preferredProvider, setPreferredProvider] = useState<
    "auto" | "ollama" | "groq" | "gemini"
  >("auto");
  const [sandboxMode, setSandboxMode] = useState<"auto" | "local" | "docker">("auto");
  const [useRag, setUseRag] = useState(true);
  const [createPr, setCreatePr] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const eventSourceRef = useRef<EventSource | null>(null);
  const pollTimerRef = useRef<number | null>(null);

  const stopLiveListeners = useCallback(() => {
    eventSourceRef.current?.close();
    eventSourceRef.current = null;
    if (pollTimerRef.current !== null) {
      window.clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  const refreshHealth = useCallback(async () => {
    try {
      const res = await fetch("/api/health");
      if (res.ok) setHealth(await res.json());
    } catch {
      // Backend might not be reachable yet.
    }
  }, []);

  const syncRunSnapshot = useCallback(
    async (runId: string) => {
      try {
        const [runRes, listRes] = await Promise.all([
          fetch(`/api/runs/${runId}`),
          fetch("/api/runs"),
        ]);
        if (runRes.ok) {
          const updated: RunRecord = await runRes.json();
          setActiveRun(updated);
          setLiveEvents(updated.events);
          if (updated.status === "completed" || updated.status === "failed") {
            stopLiveListeners();
          }
        }
        if (listRes.ok) setRuns(await listRes.json());
      } catch {
        // Ignore transient network errors during poll.
      }
    },
    [stopLiveListeners]
  );

  useEffect(() => {
    void (async () => {
      try {
        const [healthRes, samplesRes, runsRes] = await Promise.all([
          fetch("/api/health"),
          fetch("/api/samples"),
          fetch("/api/runs"),
        ]);
        if (healthRes.ok) setHealth(await healthRes.json());
        if (samplesRes.ok) {
          const sampleData: SampleScenario[] = await samplesRes.json();
          setSamples(sampleData);
          if (sampleData.length > 0) setSelectedSampleId(sampleData[0].id);
        }
        if (runsRes.ok) setRuns(await runsRes.json());
      } catch {
        // Backend may still be booting.
      }
    })();

    return () => {
      stopLiveListeners();
    };
  }, [stopLiveListeners]);

  function subscribeToRun(runId: string) {
    stopLiveListeners();

    const es = new EventSource(`/api/runs/${runId}/events`);
    eventSourceRef.current = es;

    es.onmessage = (msg) => {
      try {
        const evt: AgentEvent = JSON.parse(msg.data);
        setLiveEvents((prev) => {
          const duplicate = prev.some(
            (e) => e.step === evt.step && e.type === evt.type && e.timestamp === evt.timestamp
          );
          return duplicate ? prev : [...prev, evt];
        });
      } catch {
        // Ignore malformed frame.
      }
    };

    es.addEventListener("end", () => {
      void syncRunSnapshot(runId);
    });

    es.onerror = () => {
      es.close();
      eventSourceRef.current = null;
      void syncRunSnapshot(runId);
    };

    // Fallback poll ensures the UI never stalls if SSE is buffered by a proxy (e.g. Render).
    pollTimerRef.current = window.setInterval(() => {
      void syncRunSnapshot(runId);
    }, 2500);
  }

  async function handleStartRun(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (sourceType === "github" && !issueUrl.trim()) {
      setError("Paste a GitHub issue URL (for example: https://github.com/owner/repo/issues/1).");
      return;
    }

    setSubmitting(true);
    setLiveEvents([]);
    try {
      const resp = await fetch("/api/runs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          source_type: sourceType,
          sample_id: sourceType === "sample" ? selectedSampleId : null,
          issue_url: sourceType === "github" ? issueUrl.trim() : null,
          preferred_provider: preferredProvider,
          sandbox_mode: sandboxMode,
          use_rag: useRag,
          create_pr: createPr,
        }),
      });
      if (!resp.ok) {
        throw new Error(await extractErrorMessage(resp, `Failed to start run (${resp.status})`));
      }
      const created: RunRecord = await resp.json();
      setActiveRun(created);
      setRuns((prev) => [created, ...prev]);
      setSection("pipeline");
      subscribeToRun(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start agent run.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSelectRun(runId: string) {
    stopLiveListeners();
    const res = await fetch(`/api/runs/${runId}`);
    if (res.ok) {
      const full: RunRecord = await res.json();
      setActiveRun(full);
      setLiveEvents(full.events);
      setSection("pipeline");
      if (full.status === "queued" || full.status === "running") {
        subscribeToRun(full.id);
      }
    }
  }

  const providers = health?.providers?.length ? health.providers : DEFAULT_PROVIDERS;

  return (
    <div className="min-h-screen pb-16 text-slate-100">
      <Navbar
        activeSection={section}
        onSelectSection={setSection}
        providers={providers}
        onRefreshHealth={() => void refreshHealth()}
      />

      <main className="mx-auto mt-3 max-w-6xl space-y-6 px-4">
        {section === "solver" && (
          <>
            <HeroLauncher
              samples={samples}
              sourceType={sourceType}
              onChangeSourceType={setSourceType}
              selectedSampleId={selectedSampleId}
              onChangeSampleId={setSelectedSampleId}
              issueUrl={issueUrl}
              onChangeIssueUrl={setIssueUrl}
              preferredProvider={preferredProvider}
              onChangePreferredProvider={setPreferredProvider}
              sandboxMode={sandboxMode}
              onChangeSandboxMode={setSandboxMode}
              useRag={useRag}
              onChangeUseRag={setUseRag}
              createPr={createPr}
              onChangeCreatePr={setCreatePr}
              submitting={submitting}
              activeRun={activeRun}
              error={error}
              onSubmit={handleStartRun}
            />
            {activeRun && <StageBar events={liveEvents} status={activeRun.status} />}
          </>
        )}

        {section === "pipeline" && (
          <div className="space-y-6">
            <StageBar events={liveEvents} status={activeRun?.status || "idle"} />

            {activeRun?.pr && (
              <div className="macos-glass border-fuchsia-400/30 bg-fuchsia-500/10 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-sm font-semibold text-fuchsia-200">
                    <GitPullRequest className="h-4 w-4 shrink-0" />
                    <span className="break-words">{activeRun.pr.title}</span>
                  </div>
                  <a
                    href={activeRun.pr.url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 rounded-lg border border-fuchsia-400/30 bg-fuchsia-500/20 px-3 py-1 text-xs font-medium text-fuchsia-100 hover:bg-fuchsia-500/30"
                  >
                    {activeRun.pr.simulated ? "PR Compare Preview" : "View GitHub PR"}
                    <ExternalLink className="h-3 w-3" />
                  </a>
                </div>
                <p className="mt-1.5 break-words text-xs text-fuchsia-200/80">
                  Branch <span className="font-mono">{activeRun.pr.branch}</span> •{" "}
                  {activeRun.pr.message}
                </p>
              </div>
            )}

            {activeRun?.summary && (
              <div
                className={`macos-glass p-4 ${
                  activeRun.success
                    ? "border-emerald-400/30 bg-emerald-500/10"
                    : "border-rose-400/30 bg-rose-500/10"
                }`}
              >
                <div className="flex items-center gap-2 text-sm font-semibold text-white">
                  {activeRun.success ? (
                    <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
                  ) : (
                    <Sparkles className="h-4 w-4 shrink-0 text-rose-400" />
                  )}
                  <span>{activeRun.success ? "Fix Verified in Sandbox" : "Run Result"}</span>
                </div>
                <p className="mt-1.5 break-words text-xs leading-relaxed text-slate-200">
                  {activeRun.summary}
                </p>
              </div>
            )}

            <div className="macos-glass p-5">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                <div className="min-w-0">
                  <h2 className="text-sm font-semibold text-white">Agent Steps</h2>
                  <p className="break-words text-xs text-slate-400">
                    {activeRun ? activeRun.title : "No active run selected"}
                  </p>
                </div>
                {activeRun && (
                  <span className="rounded-full border border-white/10 bg-white/5 px-3 py-1 font-mono text-xs text-sky-300">
                    {activeRun.provider_used || activeRun.status}
                  </span>
                )}
              </div>
              <Timeline events={liveEvents} status={activeRun?.status || "idle"} />
            </div>

            <div className="macos-glass p-5">
              <h2 className="mb-4 text-sm font-semibold text-white">
                Code Changes (Before &amp; After)
              </h2>
              <DiffViewer diff={activeRun?.diff || ""} />
            </div>
          </div>
        )}

        {section === "results" && (
          <div className="space-y-6">
            <div className="flex justify-start">
              <div className="macos-glass inline-flex p-1 text-xs">
                <button
                  type="button"
                  onClick={() => setResultsTab("history")}
                  className={`rounded-xl px-4 py-2 font-medium transition ${
                    resultsTab === "history"
                      ? "bg-white/10 text-white"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  Run History
                </button>
                <button
                  type="button"
                  onClick={() => setResultsTab("benchmarks")}
                  className={`rounded-xl px-4 py-2 font-medium transition ${
                    resultsTab === "benchmarks"
                      ? "bg-white/10 text-white"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  Benchmark Score
                </button>
              </div>
            </div>

            {resultsTab === "history" ? (
              <HistoryPanel
                runs={runs}
                activeRunId={activeRun?.id || null}
                onSelectRun={(id) => void handleSelectRun(id)}
              />
            ) : (
              <BenchmarkPage />
            )}
          </div>
        )}
      </main>
    </div>
  );
}

export default App;
