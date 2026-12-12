export type AgentEventType =
  | "started"
  | "indexing"
  | "thinking"
  | "provider_fallback"
  | "tool_call"
  | "tool_result"
  | "pr_created"
  | "completed"
  | "failed";

export interface AgentEvent {
  step: number;
  type: AgentEventType;
  title: string;
  detail: string;
  data: Record<string, unknown>;
  timestamp: string;
}

export interface PullRequestResult {
  created: boolean;
  simulated: boolean;
  url: string;
  branch: string;
  title: string;
  body: string;
  message: string;
}

export interface RunRecord {
  id: string;
  status: "queued" | "running" | "completed" | "failed";
  title: string;
  issue_text: string;
  repo_label: string;
  issue_url: string | null;
  preferred_provider: string;
  sandbox_mode: string;
  provider_used: string;
  steps_taken: number;
  tests_passed: boolean;
  success: boolean;
  summary: string;
  diff: string;
  pr: PullRequestResult | null;
  events: AgentEvent[];
  error: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface SampleScenario {
  id: string;
  title: string;
  repo_path: string;
  issue_text: string;
  description: string;
}

export interface ProviderStatus {
  name: string;
  ready: boolean;
  model: string;
  detail: string;
}

export interface HealthInfo {
  status: string;
  app_name: string;
  provider_order: string[];
  providers: ProviderStatus[];
  qdrant_url: string;
  sandbox_mode: string;
}

export interface TaskOutcome {
  task_id: string;
  title: string;
  difficulty: string;
  category: string;
  solved: boolean;
  tests_passed: boolean;
  steps_taken: number;
  provider_used: string;
  failure_category: string | null;
  failure_reason: string;
  duration_seconds: number;
  diff: string;
}

export interface BenchmarkReport {
  dataset_name: string;
  mode: string;
  total: number;
  solved: number;
  pass_rate: number;
  avg_steps: number;
  failure_breakdown: Record<string, number>;
  analysis_notes: string[];
  outcomes: TaskOutcome[];
  generated_at: string;
}
