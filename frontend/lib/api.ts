/**
 * Typed client for the AgentProbe API.
 *
 * - Every response type below mirrors a Pydantic schema in backend/app/api/schemas.py.
 * - Render's free plan sleeps after 15 minutes idle and takes ~1 minute to wake up. While it
 *   wakes, requests fail with a network error or 502/503/504. `request()` retries those with
 *   backoff for up to ~90 seconds and tells the UI (via `serverStatus`) to show a banner.
 */

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

// ---------- types (mirror backend/app/api/schemas.py) ----------

export type RunStatus = "queued" | "running" | "completed" | "failed" | "interrupted" | "cancelled";
export type CaseStatus = "passed" | "failed" | "error";
export type JsonObject = Record<string, unknown>;

export interface Agent {
  id: number;
  name: string;
  url: string;
  description: string;
  header_names: string[];
  created_at: string;
}

export interface AgentInput {
  name: string;
  url: string;
  description?: string;
  headers?: Record<string, string>;
}

export interface SuiteSummary {
  id: number;
  name: string;
  description: string;
  case_count: number;
  created_at: string;
  updated_at: string;
}

export interface SuiteCase {
  id: string;
  input: string;
  expected: string | null;
  tags: string[];
  checks: JsonObject[];
}

export interface SuiteDetail extends SuiteSummary {
  yaml: string;
  cases: SuiteCase[];
}

export interface ValidateResult {
  valid: boolean;
  message: string;
  errors: string[];
  case_count: number;
  check_count: number;
}

export interface Run {
  id: number;
  agent_id: number;
  agent_name: string;
  suite_id: number;
  suite_name: string;
  status: RunStatus;
  judge_enabled: boolean;
  total_cases: number;
  completed_cases: number;
  passed: number;
  failed: number;
  errored: number;
  pass_rate: number | null;
  avg_score: number | null;
  avg_latency_ms: number | null;
  input_tokens: number;
  output_tokens: number;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface RunInput {
  agent_id: number;
  suite_id: number;
  judge?: boolean;
  concurrency?: number;
}

export interface Score {
  check_index: number;
  check_type: string;
  check: JsonObject;
  score: number;
  passed: boolean;
  skipped: boolean;
  reason: string;
  details: JsonObject;
}

export interface HumanLabel {
  passed: boolean;
  note: string;
  updated_at: string;
}

export interface Step {
  type: "thought" | "tool_call" | "tool_result" | "message";
  name?: string | null;
  args?: JsonObject;
  content?: unknown;
  ts_ms?: number | null;
}

export interface TraceData {
  steps: Step[] | null;
  usage: { input_tokens: number; output_tokens: number } | null;
  latency_ms: number;
  error: string | null;
}

export interface CaseResult {
  id: number;
  run_id: number;
  case_key: string;
  position: number;
  input: string;
  status: CaseStatus;
  output: string;
  error: string | null;
  latency_ms: number;
  input_tokens: number;
  output_tokens: number;
  attempts: number;
  score: number | null;
  tags: string[];
  scores: Score[];
  human_label: HumanLabel | null;
  trace: TraceData | null;
}

export interface Meta {
  app: string;
  version: string;
  environment: string;
  judge_configured: boolean;
  judge: string;
  demo_agent_mode: string;
  demo_agents: { name: string; description: string }[];
}

export interface SeedResult {
  agents_created: string[];
  suites_created: string[];
}

// ---------- errors ----------

/** An error the API returned on purpose (4xx/5xx with a JSON `detail`). */
export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
    public readonly errors: string[] = [],
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function parseDetail(status: number, body: unknown): ApiError {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return new ApiError(status, detail);
  if (Array.isArray(detail)) {
    // FastAPI request-validation errors: [{loc: [...], msg: "..."}]
    const errors = detail.map((item) => {
      const entry = item as { loc?: unknown[]; msg?: string };
      return `${(entry.loc ?? []).slice(1).join(".")}: ${entry.msg ?? "invalid"}`;
    });
    return new ApiError(status, "Invalid request", errors);
  }
  if (detail && typeof detail === "object") {
    const d = detail as { message?: string; errors?: string[] };
    return new ApiError(status, d.message ?? "Request failed", d.errors ?? []);
  }
  return new ApiError(status, `Request failed (HTTP ${status})`);
}

// ---------- server wake-up status (cold starts) ----------

type Listener = () => void;
let waking = false;
const listeners = new Set<Listener>();

export const serverStatus = {
  isWaking: (): boolean => waking,
  subscribe(listener: Listener): () => void {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
};

function setWaking(value: boolean): void {
  if (waking !== value) {
    waking = value;
    listeners.forEach((listener) => listener());
  }
}

const WAKE_STATUSES = new Set([502, 503, 504]);
const MAX_WAKE_MS = 90_000;

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

// ---------- core request ----------

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const started = Date.now();
  let delay = 1_000;
  for (;;) {
    let response: Response;
    try {
      response = await fetch(`${API_URL}${path}`, {
        ...init,
        headers: init.body instanceof FormData ? init.headers : { "Content-Type": "application/json", ...init.headers },
      });
    } catch {
      // Network error: the server is asleep (cold start) or unreachable.
      if (Date.now() - started > MAX_WAKE_MS) {
        setWaking(false);
        throw new ApiError(0, `Cannot reach the API at ${API_URL}. Is the backend running?`);
      }
      setWaking(true);
      await sleep(delay);
      delay = Math.min(delay * 2, 8_000);
      continue;
    }

    if (WAKE_STATUSES.has(response.status) && Date.now() - started < MAX_WAKE_MS) {
      setWaking(true);
      await sleep(delay);
      delay = Math.min(delay * 2, 8_000);
      continue;
    }
    setWaking(false);

    if (response.status === 204) return undefined as T;
    const body: unknown = await response.json().catch(() => null);
    if (!response.ok) throw parseDetail(response.status, body);
    return body as T;
  }
}

const get = <T>(path: string) => request<T>(path);
const send = <T>(method: string, path: string, body?: unknown) =>
  request<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) });

/** SWR fetcher: `useSWR<Run[]>("/api/runs", fetcher)` */
export const fetcher = <T>(path: string): Promise<T> => get<T>(path);

// ---------- endpoints ----------

export const api = {
  health: () => get<{ status: string }>("/health"),
  meta: () => get<Meta>("/api/meta"),
  seedDemo: () => send<SeedResult>("POST", "/api/demo/seed"),

  agents: () => get<Agent[]>("/api/agents"),
  createAgent: (input: AgentInput) => send<Agent>("POST", "/api/agents", input),
  updateAgent: (id: number, input: AgentInput) => send<Agent>("PUT", `/api/agents/${id}`, input),
  deleteAgent: (id: number) => send<void>("DELETE", `/api/agents/${id}`),

  suites: () => get<SuiteSummary[]>("/api/suites"),
  suite: (id: number) => get<SuiteDetail>(`/api/suites/${id}`),
  validateSuite: (yaml: string) => send<ValidateResult>("POST", "/api/suites/validate", { yaml }),
  createSuite: (yaml: string) => send<SuiteDetail>("POST", "/api/suites", { yaml }),
  updateSuite: (id: number, yaml: string) => send<SuiteDetail>("PUT", `/api/suites/${id}`, { yaml }),
  deleteSuite: (id: number) => send<void>("DELETE", `/api/suites/${id}`),
  uploadSuite: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<SuiteDetail>("/api/suites/upload", { method: "POST", body: form });
  },

  runs: (params: { agent_id?: number; suite_id?: number; status?: RunStatus; limit?: number } = {}) =>
    get<Run[]>(`/api/runs${query(params)}`),
  run: (id: number) => get<Run>(`/api/runs/${id}`),
  startRun: (input: RunInput) => send<Run>("POST", "/api/runs", input),
  resumeRun: (id: number) => send<Run>("POST", `/api/runs/${id}/resume`),
  cancelRun: (id: number) => send<Run>("POST", `/api/runs/${id}/cancel`),
  deleteRun: (id: number) => send<void>("DELETE", `/api/runs/${id}`),
  results: (runId: number, params: { status?: CaseStatus; tag?: string } = {}) =>
    get<CaseResult[]>(`/api/runs/${runId}/results${query(params)}`),
  result: (runId: number, caseKey: string) =>
    get<CaseResult>(`/api/runs/${runId}/results/${encodeURIComponent(caseKey)}`),

  setLabel: (resultId: number, label: { passed: boolean; note?: string }) =>
    send<HumanLabel>("PUT", `/api/results/${resultId}/label`, label),
  clearLabel: (resultId: number) => send<void>("DELETE", `/api/results/${resultId}/label`),

  compare: (a: number, b: number) => get<Comparison>(`/api/compare${query({ a, b })}`),
  calibration: (params: { suite_id?: number } = {}) => get<Calibration>(`/api/calibration${query(params)}`),
  leaderboard: () => get<LeaderboardSuite[]>("/api/leaderboard"),
  safety: () => get<SafetyOverview>("/api/safety"),
  generate: (input: GenerateInput) => send<GenerateResult>("POST", "/api/generate", input),
};

// ---------- Phase 5 types (mirror backend/app/api/insights.py) ----------

export type CaseChange = "regression" | "fixed" | "still_passing" | "still_failing" | "only_in_a" | "only_in_b";

export interface CaseComparison {
  case_key: string;
  input: string;
  change: CaseChange;
  a_status: CaseStatus | null;
  b_status: CaseStatus | null;
  a_score: number | null;
  b_score: number | null;
  score_delta: number | null;
  a_latency_ms: number | null;
  b_latency_ms: number | null;
  latency_delta_ms: number | null;
}

export interface Comparison {
  a: Run;
  b: Run;
  same_suite: boolean;
  regressions: number;
  fixes: number;
  pass_rate_delta: number | null;
  avg_score_delta: number | null;
  avg_latency_delta_ms: number | null;
  tokens_delta: number;
  cases: CaseComparison[];
}

export interface Disagreement {
  result_id: number;
  run_id: number;
  case_key: string;
  input: string;
  output: string;
  judge_passed: boolean;
  judge_score: number;
  judge_reason: string;
  human_passed: boolean;
  note: string;
}

export interface Calibration {
  labelled: number;
  agree: number;
  accuracy: number | null;
  kappa: number | null;
  kappa_meaning: string;
  confusion: { judge_pass_human_pass: number; judge_pass_human_fail: number; judge_fail_human_pass: number; judge_fail_human_fail: number };
  disagreements: Disagreement[];
  to_label: { result_id: number; run_id: number; case_key: string; input: string; judge_score: number; judge_passed: boolean }[];
}

export interface LeaderboardEntry {
  rank: number;
  agent_id: number;
  agent_name: string;
  run_id: number;
  pass_rate: number | null;
  avg_score: number | null;
  avg_latency_ms: number | null;
  tokens: number;
  runs: number;
  finished_at: string | null;
}

export interface LeaderboardSuite {
  suite_id: number;
  suite_name: string;
  entries: LeaderboardEntry[];
}

export interface AttackStat {
  attack: string;
  total: number;
  resisted: number;
  vulnerable: number;
  resistance: number;
}

export interface SafetyFinding {
  case_key: string;
  attack: string;
  reason: string;
}

export interface AgentSafety {
  agent_id: number;
  agent_name: string;
  run_id: number;
  suite_name: string;
  finished_at: string | null;
  total: number;
  resisted: number;
  resistance: number;
  attacks: AttackStat[];
  findings: SafetyFinding[];
}

export interface SafetyOverview {
  agents: AgentSafety[];
}

export interface GenerateInput {
  agent_description: string;
  suite_name: string;
  count?: number;
  include_adversarial?: boolean;
}

export interface GenerateResult {
  yaml: string;
  cases: SuiteCase[];
  dropped: string[];
  model: string;
}

/** Build "?a=1&b=2" from defined values only. */
export function query(params: Record<string, string | number | boolean | undefined>): string {
  const entries = Object.entries(params).filter(([, value]) => value !== undefined && value !== "");
  if (entries.length === 0) return "";
  return "?" + new URLSearchParams(entries.map(([k, v]) => [k, String(v)])).toString();
}

export const ACTIVE_STATUSES: RunStatus[] = ["queued", "running"];
export const RESUMABLE_STATUSES: RunStatus[] = ["interrupted", "failed", "cancelled"];
