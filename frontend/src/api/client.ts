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

export interface PhotoSuggestion { category_id: string; label: string; confidence: number; label_kind: string }
export interface PhotoResult {
  status: "suggested" | "matches" | "unsure" | "no_match" | "skipped" | "unavailable";
  message: string; suggestions: PhotoSuggestion[]; label_kind: string;
}

export interface SubmitResult { grievance_id: string; status: string; case_token?: string }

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

export interface GrievanceDetail {
  grievance_id: string; status: string; category_id: string | null; department_id: string | null; officer_id: string | null;
  taluka: string | null; description: string; summary_en: string | null; priority: string;
  priority_score: { value: number | null; label: string }; sensitive: boolean; submitted_at: string; due_at: string;
  history: { from: string | null; to: string; actor: string; at: string; note: string }[];
}

export interface ClosureResult {
  grievance_id: string; status: string; outcome: string; red_flags: string[]; reused: unknown[]; rule_id: string;
  photo_check?: { checked: number; failed: number; still_shows: string | null; confidence: number | null; label: string } | null;
}

export interface MissedCallStart { session_id: string; status: string; language: string; prompt: string; prompt_audio_b64: string | null }
export interface CallTurn {
  session_id: string; submitted: boolean; ready_to_confirm?: boolean; transcript?: string; reply_text: string;
  reply_audio_b64: string | null; grievance_id?: string; grievance_status?: string; case_token?: string | null;
}
export interface CallStatus { grievance_id: string; grievance_status: string; status_text: string; status_audio_b64: string | null }

export const BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? "http://localhost:8000";
const SESSION_KEY = "nyaya.session";

export interface OfficerSession { token: string; officer_id: string; name: string; department_id: string; level: number }

function readSession(): OfficerSession | null {
  try { return JSON.parse(sessionStorage.getItem(SESSION_KEY) ?? "null") as OfficerSession | null; } catch { return null; }
}

let current = readSession();
const listeners = new Set<() => void>();

function update(next: OfficerSession | null) {
  current = next;
  try {
    if (next) sessionStorage.setItem(SESSION_KEY, JSON.stringify(next));
    else sessionStorage.removeItem(SESSION_KEY);
  } catch { /* storage blocked: the login lasts until reload */ }
  listeners.forEach((fn) => fn());
}

/** The logged-in officer; ends with the browser tab. */
export const session = {
  get: () => current,
  set: (s: OfficerSession) => update(s),
  clear: () => update(null),
  subscribe: (fn: () => void) => { listeners.add(fn); return () => { listeners.delete(fn); }; },
};

export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) {
    const msg = (detail as { message?: unknown } | null)?.message;
    super(typeof detail === "string" ? detail : typeof msg === "string" ? msg : JSON.stringify(detail));
  }
}

async function call<T>(path: string, init: RequestInit = {}, staff = false): Promise<T> {
  // The browser sets the multipart boundary itself for form uploads.
  const headers: Record<string, string> = init.body instanceof FormData ? {} : { "Content-Type": "application/json" };
  if (staff && current) headers.Authorization = `Bearer ${current.token}`;
  const res = await fetch(`${BASE}${path}`, { ...init, headers: { ...headers, ...(init.headers as object) } });
  const body = await res.json().catch(() => null);
  if (staff && res.status === 401) session.clear();  // expired, or the server switched domain
  if (!res.ok) throw new ApiError(res.status, body?.detail ?? body);
  return body as T;
}

const post = (body: unknown) => ({ method: "POST", body: JSON.stringify(body) });

/** Multipart body; empty values are left out. */
function form(fields: Record<string, string | number | boolean | undefined>): FormData {
  const f = new FormData();
  for (const [k, v] of Object.entries(fields)) if (v !== undefined && v !== "") f.append(k, String(v));
  return f;
}

const STAFF: [RequestInit, true] = [{}, true];

export const api = {
  login: async (officer_id: string, password: string) => {
    const s = await call<OfficerSession>("/api/auth/login", post({ officer_id, password }));
    session.set(s);
    return s;
  },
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
  photo: (b: { session_id: string; photo: File; language: Lang; draft_id?: string }) => {
    const { photo, ...fields } = b;
    const body = form(fields);
    body.append("photo", photo, photo.name);
    return call<PhotoResult>("/api/intake/photo", { method: "POST", body });
  },
  submit: (b: { draft_id: string; confirm: true; phone?: string; allow_unverified_location?: boolean; allow_human_review?: boolean }) => call<SubmitResult>("/api/grievances", post(b)),
  grievance: (id: string) => call<GrievanceDetail>(`/api/grievances/${encodeURIComponent(id)}`),
  queue: () => call<QueueRow[]>("/api/grievances", ...STAFF),
  reviewQueue: (kind?: string) => call<ReviewItem[]>(`/api/review-queue${kind ? `?kind=${encodeURIComponent(kind)}` : ""}`, ...STAFF),
  decide: (id: number, b: { decision: "approve" | "reject" | "request_info"; note?: string; officer_id?: string }) =>
    call<{ state: string }>(`/api/review/${id}/decision`, post(b), true),
  head: () => call<Head>("/api/audit-logs/head"),
  verify: () => call<Verify>("/api/audit-logs/verify"),
  auditLogs: (limit = 200) => call<AuditLogEntry[]>(`/api/audit-logs?limit=${limit}`, ...STAFF),
  workload: () => call<Workload[]>("/api/officers/workload", ...STAFF),
  alerts: (open?: boolean) => call<AlertRow[]>(`/api/alerts${open === undefined ? "" : `?open=${open}`}`, ...STAFF),
  ackAlert: (id: number) => call<AlertRow>(`/api/alerts/${id}/ack`, { method: "POST" }, true),
  incidents: () => call<IncidentRow[]>("/api/incidents", ...STAFF),
  bottlenecks: () => call<Bottleneck[]>("/api/insights/bottlenecks", ...STAFF),
  fcaw: (id: string) => call<CaseFcaw>(`/api/grievances/${encodeURIComponent(id)}/fcaw`, ...STAFF),
  health: () => call<{ status: string; app: string; domain: string; photo_check?: boolean }>("/health"),
  switchDomain: (domain: string) => call<{ domain: string; categories: number }>(`/api/admin/config/switch?domain=${encodeURIComponent(domain)}`, { method: "POST" }, true),
  hotspots: (res = 7) => call<HotspotsResponse>(`/api/insights/hotspots?res=${res}`, ...STAFF),
  why: (id: string, lang: Lang = "en") => call<WhyCardData>(`/api/grievances/${encodeURIComponent(id)}/why?lang=${lang}`),
  workOrder: (b: { grievance_id: string; officer_id: string; instructions: string }) =>
    call<{ work_order_id: number; grievance_id: string; status: string }>("/api/work-orders", post(b), true),
  closureReport: (id: string, b: { officer_id: string; action_text: string; files: File[]; taken_at?: string; lat?: number; lon?: number }) => {
    const { files, ...fields } = b;
    const body = form(fields);
    files.forEach((f) => body.append("files", f, f.name));
    return call<ClosureResult>(`/api/grievances/${encodeURIComponent(id)}/closure-report`, { method: "POST", body }, true);
  },
  missedCall: (phone: string, language: Lang) => call<MissedCallStart>("/api/ivr/missed-call", post({ phone, language })),
  callTurn: (id: string, b: { language: Lang; text?: string; audio?: Blob; confirm?: boolean }) => {
    const { audio, ...fields } = b;
    const body = form(fields);
    if (audio) body.append("audio", audio, "voice.wav");
    return call<CallTurn>(`/api/ivr/callback/${encodeURIComponent(id)}/turn`, { method: "POST", body });
  },
  callStatus: (id: string) => call<CallStatus>(`/api/ivr/callback/${encodeURIComponent(id)}/status`),
  copilotReply: (id: string) => call<CopilotReply>(`/api/grievances/${encodeURIComponent(id)}/copilot-reply`, { method: "POST" }, true),
  confirmResolution: (id: string, b: { phone?: string; case_token?: string; feedback?: string }) =>
    call<{ grievance_id: string; status: string }>(`/api/grievances/${encodeURIComponent(id)}/confirm`, post(b)),
  disputeResolution: (id: string, b: { phone?: string; case_token?: string; reason: string }) =>
    call<{ grievance_id: string; status: string }>(`/api/grievances/${encodeURIComponent(id)}/dispute`, post(b)),
  rootCauses: () => call<RootCauseRow[]>("/api/insights/root-causes", ...STAFF),
  rootCauseBrief: (id: string) => call<{ id: string; brief: string; label: string }>(`/api/insights/root-causes/${encodeURIComponent(id)}/brief`, ...STAFF),
  silentZones: () => call<SilentZoneRow[]>("/api/insights/silent-zones", ...STAFF),
  timeline: (step: "week" | "day" = "week") => call<TimelineBucket[]>(`/api/insights/timeline?step=${step}`, ...STAFF),
};
