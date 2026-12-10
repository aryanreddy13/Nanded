import type { FcawResult } from "../components/FcawBars";

export type Lang = "mr" | "hi" | "en";

export interface Draft {
  draft_id: string;
  language: string;
  description: string;
  missing_details: string[];
  follow_up: string | null;
  ready_to_confirm: boolean;
  shield: boolean;
  reply_text: string;
  category_suggestion: { category_id: string; label: string; confidence: number; label_kind: string } | null;
  location: { taluka: string | null; locality: string | null };
  urgency: string;
  summary_en: string;
  sentiment: string;
  review_hint: string | null;
  transcript?: string | null;
  reply_audio_b64?: string | null;
  reply_audio_url?: string | null;
  latency_ms?: Record<string, number>;
  taluka_options?: { id: string; label: string }[];
  category_options?: { category_id: string; label: string }[];
  out_of_jurisdiction?: boolean;
  allow_unverified_location?: boolean;
  allow_human_review_submit?: boolean;
  emergency?: boolean;
  emergency_banner?: string | null;
}

export interface SubmitResult {
  grievance_id: string;
  status: string;
  case_token?: string;
  department?: string | null;
  eta_range?: [string, string];
}

export interface QueueRow {
  grievance_id: string; category_id: string | null; category_name?: string | null;
  department_id: string | null; department_name?: string | null; officer_id: string | null;
  taluka: string | null; priority: string; priority_score: number | null; priority_floor_reason?: string | null; status: string; summary_en: string | null;
  sentiment: string | null; sensitive: boolean; emergency?: boolean;
  policy_reason: string | null; policy_summary?: string | null;
  policy_details?: { rule_id?: string | null; audit_summary?: string | null; raw_reason?: string | null; confidence?: number | null };
  confidence: { value: number | null; label: string }; submitted_at: string; due_at: string; closed_at?: string | null;
}

export interface AuditLogEntry {
  seq: number; hash: string; prev_hash: string; created_at: string;
  record: { actor: string; tool: string; record_id?: string; decision?: string; policy_rule?: string | null; reasoning_summary?: string; user_id?: string };
}

export interface ReviewItem {
  id: number; kind: string; grievance_id: string; reason: string; created_at: string;
  payload: Record<string, unknown>; grievance: { status: string; category_id: string | null; priority: string; sensitive: boolean } | null;
}

export interface AlertRow {
  id: number; kind: string; grievance_id: string | null; checkpoint: string | null; tier: string; message: string;
  acknowledged_by: string | null; created_at: string;
}

export interface CadenceTier {
  tier: string; channels?: string[]; every_minutes?: number; times_per_day?: number;
  digest?: string; supervisor_sms?: boolean; until_ack?: boolean; working_hours_only?: boolean;
}

export interface CadencePolicy {
  working_hours: number[];
  mock_only: boolean;
  policy: string;
  tiers: CadenceTier[];
}

export interface IncidentRow {
  incident_id: string; grievance_ids: string[]; distinct_citizens: number; departments: string[];
  statuses: Record<string, string>; created_at: string; created_by: string;
}

export interface Bottleneck {
  department_id: string; taluka: string; arrivals_per_day: number; resolved_per_day: number; load: number; label: string;
}

export interface HotspotCell {
  cell: string; center: [number, number]; boundary: [number, number][]; taluka: string;
  count: number; open_count: number; incident_count: number; priority: string; top_category: string;
}

export interface HotspotsResponse {
  resolution: number;
  cells: HotspotCell[];
  taluka_summary: { taluka: string; center: [number, number] | null; count: number; open_count: number; sensitive_count: number }[];
}

export interface WhyCardData {
  grievance_id: string; language: string; department: string; routed_because: string;
  top_precedents: { id: string; category_id: string; resolution_days: number | null; outcome: string }[];
  eta_range: [string, string]; label: string;
}

export interface CopilotReply {
  grievance_id: string; language: string; draft_text: string; fallback: boolean; sent: boolean; label: string;
}

export interface RootCauseRow {
  id: string; asset_or_location: string; case_ids: string[]; distinct_citizens: number;
  recurrence: number; severity: number; departments_involved: string[]; fcaw: FcawResult;
}

export interface GraphNode {
  id: string;
  kind: "complaint" | "incident" | "asset" | "location" | "department";
  label: string;
  affected_citizens: number;
  sensitive?: boolean;
  priority?: string;
  status?: string;
  taluka?: string;
  department_id?: string;
  fcaw?: FcawResult | null;
  case_ids?: string[];
  departments_involved?: string[];
  recurrence?: number;
}

export interface GraphEdge { source: string; target: string; rel: string }

export interface GraphData {
  nodes: GraphNode[];
  edges: GraphEdge[];
  root_causes: RootCauseRow[];
  label: string;
}

export interface CalibrationMetricRow {
  function: string;
  train_test: string;
  positives: number;
  auc_before: number;
  auc_after: number;
  brier_before: number;
  brier_after: number;
  status: "adopted" | "rejected";
}

export interface FcawOverview {
  formula: string;
  tiers: Record<string, number>;
  active_profile: string;
  functions: string[];
  illustrative: Record<string, Record<string, number>>;
  calibrated: Record<string, Record<string, number>>;
  calibration_metrics: CalibrationMetricRow[];
  auditor_calibration: { n_correct: number; n_wrong: number } | null;
  label: string;
}

export interface FcawFunctionDetail {
  function: string;
  signals: Record<string, number>;
  weights: Record<string, number>;
  contributions: Record<string, number>;
  score: number | null;
  tier: string | null;
  policy_overrides: string[];
  dropped_signals: string[];
  explanation: string;
  label: string;
  withheld_signals: number;
}

export interface FcawCaseDetail {
  grievance_id: string;
  profile: "illustrative" | "calibrated";
  signals_cache: Record<string, number>;
  missing_signals: string[];
  withheld_signals: number;
  duplicate_partner: string | null;
  functions: Record<string, FcawFunctionDetail>;
  label: string;
}

export interface SilentZoneRow {
  taluka: string; observed: number; expected: number; ratio: number; flagged: boolean;
  response_gap_days: number; by_language: Record<string, number>;
}

export interface TimelineBucket {
  period: string; total: number; open: number; resolved: number;
  by_taluka: Record<string, number>; by_status: Record<string, number>;
}

export interface CaseFcaw {
  grievance_id: string; computed_signals: number; recomputed_signals: number;
  priority: FcawResult | null; delay_risk: FcawResult | null; routing_confidence: FcawResult | null;
  closure_risk: FcawResult | null; root_cause: FcawResult | null;
}

export interface Head { date: string; hash: string; seq: number }
export interface Verify { ok: boolean; checked: number; first_broken_seq: number | null }
export interface Workload { officer_id: string; name: string; department_id: string; level: number; open: number; max_load: number }

export interface CheckpointInfo {
  kind: string; percent: number; label: string; due_at: string; fired_at: string | null;
}

export interface CaseNotification {
  id: number; channel: string; recipient_ref: string; template: string; tier: string; body: string; at: string;
}

export interface CaseAlert {
  id: number; kind: string; checkpoint: string | null; tier: string; message: string; acknowledged_by: string | null; at: string;
}

export interface ClosureReportResult {
  grievance_id: string;
  status: string;
  outcome: string;
  red_flags: string[];
  flags: string[];
  location_source: string | null;
  rule_id: string;
  closure_risk: FcawResult;
}

export interface GrievanceDetail {
  grievance_id: string; status: string; category_id: string | null; department_id: string | null; officer_id: string | null;
  taluka: string | null; description: string; summary_en: string | null; priority: string;
  priority_score: { value: number | null; label: string }; sensitive: boolean; submitted_at: string; due_at: string;
  delay?: { p_miss: number | null; eta_low: string | null; eta_high: string | null; label: string };
  pending_closure_review?: boolean;
  checkpoints?: CheckpointInfo[];
  reminders_sent?: number;
  notifications?: CaseNotification[];
  alerts?: CaseAlert[];
  history: { from: string | null; to: string; actor: string; at: string; note: string }[];
}

export const BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? "http://localhost:8000";
const USER_KEY = "nyaya.userId";
const ROLE_KEY = "nyaya.userLevel";

export const userId = {
  get: (): string => {
    try { return localStorage.getItem(USER_KEY) ?? ""; } catch { return ""; }
  },
  set: (v: string) => {
    try { localStorage.setItem(USER_KEY, v.trim()); } catch { /* ignore */ }
  },
  getLevel: (): number => {
    try {
      const raw = localStorage.getItem(ROLE_KEY);
      return raw ? Number(raw) : 0;
    } catch { return 0; }
  },
  setLevel: (lvl: number) => {
    try { localStorage.setItem(ROLE_KEY, String(lvl)); } catch { /* ignore */ }
  },
};

export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) {
    const d = detail as { message?: unknown; rule_id?: unknown; reason?: unknown } | null;
    const msg = d?.rule_id && d?.reason ? `${d.rule_id}: ${d.reason}` : d?.message;
    super(typeof detail === "string" ? detail : typeof msg === "string" ? msg : JSON.stringify(detail));
  }
}

async function call<T>(path: string, init: RequestInit = {}, human = false): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (human) headers["X-User-Id"] = userId.get();  // demo auth only
  const res = await fetch(`${BASE}${path}`, { ...init, headers: { ...headers, ...(init.headers as object) } });
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, body?.detail ?? body);
  return body as T;
}

const post = (body: unknown) => ({ method: "POST", body: JSON.stringify(body) });

export const api = {
  draft: (b: { session_id: string; text: string; language: Lang; draft_id?: string; is_voice?: boolean }) => call<Draft>("/api/intake/draft", post(b)),
  draftAudio: async (b: { session_id: string; audio: Blob; language?: Lang; draft_id?: string }): Promise<Draft> => {
    const form = new FormData();
    form.append("session_id", b.session_id);
    if (b.language) form.append("language", b.language);
    if (b.draft_id) form.append("draft_id", b.draft_id);
    form.append("audio", b.audio, "voice.wav");
    const res = await fetch(`${BASE}/api/intake/draft`, { method: "POST", body: form });
    const body = await res.json().catch(() => null);
    if (!res.ok) throw new ApiError(res.status, body?.detail ?? body);
    return body as Draft;
  },
  submit: (b: { draft_id: string; confirm: true; phone?: string; allow_unverified_location?: boolean; allow_human_review?: boolean }) => call<SubmitResult>("/api/grievances", post(b)),
  grievance: (id: string) => call<GrievanceDetail>(`/api/grievances/${encodeURIComponent(id)}`),
  queue: () => call<QueueRow[]>("/api/grievances"),
  reviewQueue: (kind?: string) => call<ReviewItem[]>(`/api/review-queue${kind ? `?kind=${encodeURIComponent(kind)}` : ""}`),
  decide: (id: number, b: { decision: "approve" | "reject" | "request_info"; note?: string; officer_id?: string; approved_by?: string }) =>
    call<{ state: string }>(`/api/review/${id}/decision`, post(b), true),
  aiSuggest: (gid: string, action: "close" | "route" | "escalate" | "request_info" | "none" = "close") =>
    call<{ allowed: boolean; rule_id: string; note: string }>(
      `/api/review/${encodeURIComponent(gid)}/ai-suggest`,
      post({ action, confidence: 0.99, reasoning_summary: "Demo: AI auto-close proposal" }),
      true,
    ),
  head: () => call<Head>("/api/audit-logs/head"),
  verify: () => call<Verify>("/api/audit-logs/verify"),
  auditLogs: (limit = 200) => call<AuditLogEntry[]>(`/api/audit-logs?limit=${limit}`),
  workload: () => call<Workload[]>("/api/officers/workload"),
  alerts: (open?: boolean) => call<AlertRow[]>(`/api/alerts${open === undefined ? "" : `?open=${open}`}`),
  alertsCadence: () => call<CadencePolicy>("/api/alerts/cadence"),
  ackAlert: (id: number) => call<AlertRow>(`/api/alerts/${id}/ack`, { method: "POST" }, true),
  incidents: () => call<IncidentRow[]>("/api/incidents"),
  bottlenecks: () => call<Bottleneck[]>("/api/insights/bottlenecks"),
  fcaw: (id: string) => call<CaseFcaw>(`/api/grievances/${encodeURIComponent(id)}/fcaw`),
  health: () => call<{ status: string; app: string; domain: string; demo_mode?: boolean }>("/health"),
  switchDomain: (domain: string) => call<{ domain: string; categories: number }>(`/api/admin/config/switch?domain=${encodeURIComponent(domain)}`, { method: "POST" }, true),
  hotspots: (res = 7) => call<HotspotsResponse>(`/api/insights/hotspots?res=${res}`),
  why: (id: string) => call<WhyCardData>(`/api/grievances/${encodeURIComponent(id)}/why`),
  copilotReply: (id: string) => call<CopilotReply>(`/api/grievances/${encodeURIComponent(id)}/copilot-reply`, { method: "POST" }, true),
  submitClosureReport: async (
    id: string,
    b: { officer_id: string; action_text: string; file?: File | null; lat?: number; lon?: number },
  ): Promise<ClosureReportResult> => {
    const form = new FormData();
    form.append("officer_id", b.officer_id);
    form.append("action_text", b.action_text);
    if (b.lat != null) form.append("lat", String(b.lat));
    if (b.lon != null) form.append("lon", String(b.lon));
    if (b.file) form.append("files", b.file);
    const res = await fetch(`${BASE}/api/grievances/${encodeURIComponent(id)}/closure-report`, {
      method: "POST",
      headers: { "X-User-Id": userId.get() },
      body: form,
    });
    const body = await res.json().catch(() => null);
    if (!res.ok) throw new ApiError(res.status, body?.detail ?? body);
    return body as ClosureReportResult;
  },
  confirmResolution: (id: string, b: { phone?: string; case_token?: string; feedback?: string }) =>
    call<{ grievance_id: string; status: string }>(`/api/grievances/${encodeURIComponent(id)}/confirm`, post(b)),
  disputeResolution: (id: string, b: { phone?: string; case_token?: string; reason: string }) =>
    call<{ grievance_id: string; status: string }>(`/api/grievances/${encodeURIComponent(id)}/dispute`, post(b)),
  rootCauses: () => call<RootCauseRow[]>("/api/insights/root-causes"),
  rootCauseBrief: (id: string) => call<{ id: string; brief: string; label: string }>(`/api/insights/root-causes/${encodeURIComponent(id)}/brief`),
  graph: () => call<GraphData>("/api/insights/graph"),
  fcawOverview: () => call<FcawOverview>("/api/admin/fcaw/overview"),
  fcawCase: (id: string, profile: "illustrative" | "calibrated" = "illustrative") =>
    call<FcawCaseDetail>(`/api/admin/fcaw/case/${encodeURIComponent(id)}?profile=${profile}`),
  watchdogTick: (advanceHours?: number) =>
    call<{ reminders: number; workload_suggestions: number; escalations: number; checked: number; finalised: number; clock: string }>(
      "/api/admin/watchdog/tick", post(advanceHours ? { advance_hours: advanceHours } : {}), true
    ),
  demoReset: (clip?: number) =>
    call<{ ok: boolean; clip: number | null; grievances: number }>(
      `/api/admin/demo/reset${clip ? `?clip=${clip}` : ""}`, { method: "POST" }, true
    ),
  silentZones: () => call<SilentZoneRow[]>("/api/insights/silent-zones"),
  timeline: (step: "week" | "day" = "week") => call<TimelineBucket[]>(`/api/insights/timeline?step=${step}`),
};
