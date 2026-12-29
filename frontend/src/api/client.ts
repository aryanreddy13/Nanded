import type { FcawResult } from "../components/FcawBars";

export type Lang = "mr" | "hi" | "en";

export interface PlaceOption { id: string; label: string; group?: string; also?: string }
export interface CategoryOption { category_id: string; label: string }
/** What the current question asks the citizen to choose from. */
export interface QuestionChoices {
  taluka_options?: PlaceOption[]; category_options?: CategoryOption[];
  allow_unverified_location?: boolean;
  category_guess?: CategoryOption | null;
}

/** Where the phone is. The server turns it into a taluka and forgets it; an emergency alert carries it. */
export interface Spot { lat: number; lon: number; accuracy_m?: number }
/** What came of an emergency alert; "off" when alerts are not set up on the server. */
export interface Help { state: "sent" | "failed" | "off" | "cancelled"; sent_to: string[]; has_location: boolean; alert_id?: number | null; cancelled?: boolean }
export type SosType = "Fire" | "Injury" | "Attack" | "Electric" | "Other";
export interface CasePhotoMeta { id: string; at: string; lat?: number | null; lon?: number | null; accuracy_m?: number | null; captured_at?: string | null }
/** Everything already said in a conversation, in another language. */
export interface Said {
  replies: Record<string, { text: string; audio_url: string }>;
  words: Record<string, string>; labels: Record<string, string>;
}

export interface Draft extends QuestionChoices {
  draft_id: string;
  language: string;
  description: string;
  missing_details: string[];
  follow_up: string | null;
  ready_to_confirm: boolean;
  shield: boolean;
  reply_text: string;
  reply_ref?: string;
  help?: Help | null;
  place_from_device?: boolean;
  place_text?: string;
  category_suggestion: { category_id: string; label: string; confidence: number; label_kind: string } | null;
  location: { taluka: string | null; locality: string | null };
  summary_en: string;
  sentiment: string;
  review_hint: string | null;
  transcript?: string | null;
  reply_audio_b64?: string | null;
  reply_audio_url?: string | null;
  latency_ms?: Record<string, number>;
  out_of_jurisdiction?: boolean;
  emergency?: boolean;
  emergency_banner?: string | null;
  /** What the policy in force still asks, for a form. */
  questions?: Question[];
}

/** One extra question of a policy, worded in every language. */
export interface Question {
  id: string; type: "text" | "integer" | "boolean" | "enum"; low: number | null; high: number | null;
  prompt: Record<Lang, string>; options: { value: string; label: Record<Lang, string> }[];
}
export type Answers = Record<string, string | number | boolean>;

export interface PolicyProblem { file: string; row: number | null; column: string | null; message: string }
interface FieldRule { field_id: string; prompt: string; type: string; low: number | null; high: number | null; options: string[] }
interface CaseChange { grievance_id: string; department: (string | null)[]; officer: (string | null)[]; due_at: string[]; asks: string[] }
export type PolicyChecked =
  | { result: "rejected"; version: number; active: number; problems: PolicyProblem[] }
  | { result: "duplicate"; version: number; active: number }
  | { result: "valid"; version: number; active: number; warnings: string[]; open_cases: CaseChange[]; open_cases_total: number; differences: {
      categories: { category_id: string; name: string; new: boolean; department: (string | null)[]; sla_days: (number | null)[]; rework_sla_days: (number | null)[]; fields_added: string[]; fields_removed: string[] }[];
      departments_added: string[]; departments_removed: string[]; fields_added: FieldRule[]; fields_removed: string[];
      fields_changed: { field_id: string; old: FieldRule; new: FieldRule }[]; local_rules: { added: number; removed: number; changed: number; total: number } } };
export interface PolicyApplied { result: "applied" | "duplicate"; version: number; active: number; cases_changed: number }
export interface PolicyOverview {
  domain: string; active: number; next: number; counts: { categories: number; departments: number; local_rules: number; fields: number };
  versions: { version: number; applied_by: string; applied_at: string; digest: string; summary: { cases_changed?: number }; active: boolean }[];
  attempts: { id: number; version: number; result: PolicyApplied["result"] | "rejected"; problems: PolicyProblem[]; by: string; at: string }[];
  supplied: { name: string; version: number; applied: boolean; broken_example: boolean }[];
  cache: { kind: string; reloads: number };
}
export interface PolicyVersionDetail {
  version: number; applied_by: string; applied_at: string; digest: string;
  categories: { category_id: string; name: string; department: string; sla_days: number; rework_sla_days: number; required_fields: string[] }[];
  local_rules: { category_id: string; taluka: string; department: string; sla_days: number; require_review: boolean }[];
  case_changes: (CaseChange & { by: string; at: string })[];
}
/** An update as files with its version, or one that lies ready on the server. */
export type PolicySource = { version: number; files: File[] } | { supplied: string };

export interface PhotoSuggestion { category_id: string; label: string; confidence: number; label_kind: string }
export interface PhotoResult {
  status: "suggested" | "matches" | "unsure" | "no_match" | "skipped" | "unavailable";
  message: string; suggestions: PhotoSuggestion[]; label_kind: string;
}

export interface SubmitResult { grievance_id: string; status: string; case_token?: string }

export interface SevakStatusCard {
  grievance_id: string;
  status: string;
  status_label: string;
  category?: string | null;
  department?: string | null;
  taluka?: string | null;
  due_at: string;
  rework_due_at?: string | null;
  sensitive: boolean;
  history: { to: string; status_label: string; at: string }[];
}

export interface SevakChatOut {
  reply: string;
  language: Lang;
  intent: string;
  actions: string[];
  carry_text?: string | null;
  grievance_id?: string | null;
  needs_token: boolean;
  token_invalid: boolean;
  status_restricted: boolean;
  emergency: boolean;
  fallback: boolean;
  status_card?: SevakStatusCard | null;
  demo_data: boolean;
}

export interface QueueRow {
  grievance_id: string; category_id: string | null; category_name?: string | null;
  department_id: string | null; department_name?: string | null; officer_id: string | null;
  taluka: string | null; priority: string; priority_score: number | null; priority_floor_reason?: string | null; status: string; summary_en: string | null;
  sentiment: string | null; sensitive: boolean; emergency?: boolean;
  policy_reason: string | null; policy_summary?: string | null;
  policy_details?: { rule_id?: string | null; audit_summary?: string | null; raw_reason?: string | null; confidence?: number | null };
  confidence: { value: number | null; label: string }; submitted_at: string; due_at: string; closed_at?: string | null;
  original_status?: DeadlineStatus; rework?: { round: number; due_at: string } | null;
  delay?: { p_miss: number | null; label: string }; incident_id?: string | null; possible_duplicates?: string[]; open_alerts?: string[];
}

export interface Precedent {
  id: string; category: string; taluka: string; complaint: string; resolution: string; outcome: string; similarity: number;
  resolution_days: number | null; citizen_feedback: string; label: string;
}
export interface CaseMessage {
  id: number; channel: string; to: string; template: string; body: string;
  delivered: boolean; failed?: boolean; attempts?: number; last_error?: string | null; at: string;
}

export interface AuditLogEntry {
  seq: number; hash: string; prev_hash: string; created_at: string;
  record: { actor: string; tool: string; record_id?: string; decision?: string; policy_rule?: string | null; reasoning_summary?: string; user_id?: string };
}

export interface ReviewItem {
  id: number; kind: string; grievance_id: string; reason: string; created_at: string;
  /** "info_requested" while a person waits for more; it still needs a decision. */
  state?: string; asked_by?: string | null; asked_at?: string | null;
  payload: Record<string, unknown>; grievance: { status: string; category_id: string | null; priority: string; sensitive: boolean; officer_id?: string | null } | null;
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
/** Who a case can be given to; `covered` is false when no officer works in its taluka. */
export interface Assignees { covered: boolean; officers: Omit<Workload, "department_id">[] }
export interface NewTasks { latest: number; tasks: { id: number; kind: "assigned" | "work_order"; grievance_id: string; at: string }[] }
export interface CategoryRow { category_id: string; category: string; subcategory: string }
export interface Workload { officer_id: string; name: string; department_id: string; level: number; open: number; max_load: number }

export type DeadlineStatus = "running" | "awaiting" | "met" | "rejected" | "missed";
/** The original deadline never changes; every reopening adds a rework deadline of its own. */
export interface Deadlines {
  original: { from: string; due_at: string; status: DeadlineStatus };
  rework: { round: number; from: string; due_at: string; days: number; status: DeadlineStatus }[];
}

export interface GrievanceDetail {
  deadlines?: Deadlines;
  grievance_id: string; status: string; category_id: string | null; department_id: string | null; officer_id: string | null;
  taluka: string | null; description: string; summary_en: string | null; priority: string | null;
  priority_score: { value: number | null; label: string } | null; sensitive: boolean; needs_code?: boolean; submitted_at: string; due_at: string;
  history: { from: string | null; to: string; actor: string; at: string; note: string }[];
  policy_version?: number; department_name?: Record<Lang, string> | null; questions?: Question[];
  /** For officers: what the citizen answered; `current` is false when a newer policy no longer accepts the answer. */
  answers?: { field: string; question: string; answer: string | number; current: boolean }[] | null;
  evidence_mode?: "before_after" | "officer_note" | null;
}

/** What officers reported as done; `waiting` while a senior officer has to verify one. */
export interface ClosureReports {
  waiting: boolean;
  reports: { id: number; officer_id: string; action_text: string; at: string; files: { id: number; taken_at: string | null; has_location: boolean; lat?: number | null; lon?: number | null }[] }[];
}

export interface ClosureResult {
  grievance_id: string; status: string; outcome: string; red_flags: string[]; reused: unknown[]; rule_id: string;
  photo_check?: { checked: number; failed: number; still_shows: string | null; confidence: number | null; label: string } | null;
}

export interface MissedCallStart { session_id: string; status: string; language: string; prompt: string; prompt_audio_b64: string | null; reply_ref?: string }
export interface CallLanguage extends QuestionChoices, Partial<Said> { session_id: string; language: string; prompt: string; prompt_audio_b64: string | null }
export interface CallAnswer { text?: string; audio?: Blob; confirm?: boolean; not_listed?: boolean }
export interface CallTurn extends QuestionChoices {
  session_id: string; submitted: boolean; ready_to_confirm?: boolean; transcript?: string; reply_text: string;
  reply_ref?: string; draft_id?: string; emergency?: boolean; help?: Help | null;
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

/** The citizen who proved their phone number. The number stays in this tab; the server only ever keeps its hash. */
export interface CitizenSession { token: string; expires_at: number; phone: string }
const CITIZEN_KEY = "nyaya.citizen";
const alive = (c: CitizenSession | null) => (c && c.expires_at * 1000 > Date.now() ? c : null);
let who = (() => { try { return alive(JSON.parse(sessionStorage.getItem(CITIZEN_KEY) ?? "null") as CitizenSession | null); } catch { return null; } })();
const watchers = new Set<() => void>();
function become(next: CitizenSession | null) {
  who = next;
  try { if (next) sessionStorage.setItem(CITIZEN_KEY, JSON.stringify(next)); else sessionStorage.removeItem(CITIZEN_KEY); } catch { /* storage blocked: lasts until reload */ }
  watchers.forEach((fn) => fn());
}
export const citizen = {
  get: () => alive(who),
  set: (c: CitizenSession) => become(c),
  clear: () => become(null),
  subscribe: (fn: () => void) => { watchers.add(fn); return () => { watchers.delete(fn); }; },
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
  const me = citizen.get();
  if (staff && current) headers.Authorization = `Bearer ${current.token}`;
  else if (!staff && me) headers.Authorization = `Bearer ${me.token}`;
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

function policyForm(from: PolicySource): RequestInit {
  if ("supplied" in from) return { method: "POST", body: form({ supplied: from.supplied }) };
  const body = form({ version: from.version });
  from.files.forEach((f) => body.append("files", f, f.name));
  return { method: "POST", body };
}

async function staffFile(path: string): Promise<Blob> {
  const res = await fetch(`${BASE}${path}`, { headers: current ? { Authorization: `Bearer ${current.token}` } : {} });
  if (!res.ok) throw new ApiError(res.status, null);
  return res.blob();
}

const STAFF: [RequestInit, true] = [{}, true];

export const api = {
  login: async (officer_id: string, password: string) => {
    const s = await call<OfficerSession>("/api/auth/login", post({ officer_id, password }));
    session.set(s);
    return s;
  },
  citizenConfig: () => call<{ enabled: boolean; demo?: boolean }>("/api/auth/citizen/config"),
  /** Text a one-time code to this number. */
  citizenCode: (phone: string) => call<{ sent: boolean }>("/api/auth/citizen/code", post({ phone })),
  /** Log in, if the code is the one that was sent. */
  citizenLogin: async (phone: string, code: string) => {
    const s = await call<{ token: string; expires_at: number }>("/api/auth/citizen", post({ phone, code }));
    citizen.set({ ...s, phone });
  },
  /** DEMO_MODE only: a made-up citizen, no code. */
  citizenDemo: async () => {
    const s = await call<{ token: string; expires_at: number }>("/api/auth/citizen/demo", { method: "POST" });
    citizen.set({ ...s, phone: "" });
  },
  remind: (id: string, b: { case_token?: string }) => call<{ sent: boolean }>(`/api/grievances/${encodeURIComponent(id)}/remind`, post(b)),
  draft: (b: { session_id: string; text: string; language: Lang; draft_id?: string; is_voice?: boolean } & Partial<Spot>) => call<Draft>("/api/intake/draft", post(b)),
  draftAudio: async (b: { session_id: string; audio: Blob; language?: Lang; draft_id?: string } & Partial<Spot>): Promise<Draft> => {
    const form = new FormData();
    form.append("session_id", b.session_id);
    if (b.language) form.append("language", b.language);
    if (b.draft_id) form.append("draft_id", b.draft_id);
    for (const k of ["lat", "lon", "accuracy_m"] as const) if (b[k] !== undefined) form.append(k, String(b[k]));
    form.append("audio", b.audio, "voice.wav");
    const res = await fetch(`${BASE}/api/intake/draft`, { method: "POST", body: form });
    const body = await res.json().catch(() => null);
    if (!res.ok) throw new ApiError(res.status, body?.detail ?? body);
    return body as Draft;
  },
  photo: (b: { session_id: string; photo: File; language: Lang; draft_id?: string; lat?: number; lon?: number; accuracy_m?: number; captured_at?: string }) => {
    const { photo, ...fields } = b;
    const body = form(fields);
    body.append("photo", photo, photo.name);
    return call<PhotoResult>("/api/intake/photo", { method: "POST", body });
  },
  /** The conversation so far in another language, for showing. The complaint itself does not change. */
  language: (b: { session_id: string; language: Lang; draft_id?: string; refs: string[] }) =>
    call<Said & { draft: Draft | null }>("/api/intake/language", post(b)),
  /** Alert the ambulance and police, or add details to the alert already sent. */
  emergency: (b: { session_id: string; draft_id: string; language: Lang; name?: string; phone?: string } & Partial<Spot>) =>
    call<Help>("/api/emergency", post(b)),
  sosSend: (b: { session_id: string; language: Lang } & Partial<Spot>) =>
    call<Help>("/api/emergency/sos", post(b)),
  sosUpdate: (b: { session_id: string; language: Lang; alert_id?: number | null; sos_type?: SosType | ""; name?: string; phone?: string; photo?: File } & Partial<Spot>) => {
    const { photo, ...fields } = b;
    if (!photo) return call<Help>("/api/emergency/sos/update", post(fields));
    const body = form({ ...fields, alert_id: fields.alert_id ?? undefined });
    body.append("photo", photo, photo.name);
    return call<Help>("/api/emergency/sos/update", { method: "POST", body });
  },
  sosCancel: (b: { session_id: string; alert_id?: number | null } & Partial<Spot>) =>
    call<Help>("/api/emergency/sos/cancel", post(b)),
  /** Answers to the policy's questions; none: only ask which are open now. */
  draftAnswers: (b: { session_id: string; draft_id: string; language: Lang; answers: Answers }) => call<Draft>("/api/intake/answers", post(b)),
  /** Answers a newer policy needs for a complaint already sent. */
  answer: (id: string, b: { phone?: string; case_token?: string; answers: Answers }) =>
    call<{ questions: Question[] }>(`/api/grievances/${encodeURIComponent(id)}/answers`, post(b)),
  policy: () => call<PolicyOverview>("/api/admin/policy", ...STAFF),
  policyVersion: (version: number) => call<PolicyVersionDetail>(`/api/admin/policy/versions/${version}`, ...STAFF),
  policyPreview: (from: PolicySource) => call<PolicyChecked>("/api/admin/policy/preview", policyForm(from), true),
  policyApply: (from: PolicySource) => call<PolicyApplied>("/api/admin/policy/apply", policyForm(from), true),
  submit: (b: { draft_id: string; confirm: true; phone?: string; allow_unverified_location?: boolean }) => call<SubmitResult>("/api/grievances", post(b)),
  /** With an officer login (staff), the answer also has the priority. */
  grievance: (id: string, staff = false) => call<GrievanceDetail>(`/api/grievances/${encodeURIComponent(id)}`, {}, staff),
  queue: () => call<QueueRow[]>("/api/grievances", ...STAFF),
  reviewQueue: (kind?: string) => call<ReviewItem[]>(`/api/review-queue${kind ? `?kind=${encodeURIComponent(kind)}` : ""}`, ...STAFF),
  decide: (id: number, b: { decision: "approve" | "reject" | "request_info"; note?: string; officer_id?: string; category_id?: string }) =>
    call<{ state: string }>(`/api/review/${id}/decision`, post(b), true),
  head: () => call<Head>("/api/audit-logs/head"),
  verify: () => call<Verify>("/api/audit-logs/verify"),
  auditLogs: (limit = 200) => call<AuditLogEntry[]>(`/api/audit-logs?limit=${limit}`, ...STAFF),
  workload: () => call<Workload[]>("/api/officers/workload", ...STAFF),
  assignees: (id: string, category?: string) =>
    call<Assignees>(`/api/grievances/${encodeURIComponent(id)}/assignees${category ? `?category_id=${encodeURIComponent(category)}` : ""}`, ...STAFF),
  assign: (id: string, b: { officer_id: string; category_id?: string }) =>
    call<{ officer_id: string; status: string }>(`/api/grievances/${encodeURIComponent(id)}/assign`, { method: "PATCH", body: JSON.stringify(b) }, true),
  newTasks: (after: number) => call<NewTasks>(`/api/officers/me/tasks?after=${after}`, ...STAFF),
  categories: () => call<CategoryRow[]>("/api/categories"),
  alerts: (open?: boolean) => call<AlertRow[]>(`/api/alerts${open === undefined ? "" : `?open=${open}`}`, ...STAFF),
  ackAlert: (id: number) => call<AlertRow>(`/api/alerts/${id}/ack`, { method: "POST" }, true),
  incidents: () => call<IncidentRow[]>("/api/incidents", ...STAFF),
  bottlenecks: () => call<Bottleneck[]>("/api/insights/bottlenecks", ...STAFF),
  fcaw: (id: string) => call<CaseFcaw>(`/api/grievances/${encodeURIComponent(id)}/fcaw`, ...STAFF),
  precedents: (id: string) => call<Precedent[]>(`/api/grievances/${encodeURIComponent(id)}/precedents`, ...STAFF),
  caseMessages: (id: string) => call<CaseMessage[]>(`/api/grievances/${encodeURIComponent(id)}/messages`, ...STAFF),
  traceUrl: (id: string) => call<{ url: string | null }>(`/api/grievances/${encodeURIComponent(id)}/trace`, ...STAFF),
  health: () => call<{ status: string; app: string; domain: string; photo_check?: boolean }>("/health"),
  switchDomain: (domain: string) => call<{ domain: string; categories: number }>(`/api/admin/config/switch?domain=${encodeURIComponent(domain)}`, { method: "POST" }, true),
  hotspots: (res = 7) => call<HotspotsResponse>(`/api/insights/hotspots?res=${res}`, ...STAFF),
  casePhotos: (id: string) => call<CasePhotoMeta[]>(`/api/grievances/${encodeURIComponent(id)}/photos`, ...STAFF),
  /** The file itself: it needs the officer login, so an <img> cannot load it by address. */
  casePhoto: (id: string, photo: string) => staffFile(`/api/grievances/${encodeURIComponent(id)}/photos/${encodeURIComponent(photo)}`),
  closureReports: (id: string) => call<ClosureReports>(`/api/grievances/${encodeURIComponent(id)}/closure-reports`, ...STAFF),
  evidence: (id: string, file: number) => staffFile(`/api/grievances/${encodeURIComponent(id)}/evidence/${file}`),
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
  callTurn: (id: string, b: CallAnswer & { language: Lang }) => {
    const { audio, ...fields } = b;
    const body = form(fields);
    if (audio) body.append("audio", audio, "voice.wav");
    return call<CallTurn>(`/api/ivr/callback/${encodeURIComponent(id)}/turn`, { method: "POST", body });
  },
  callLanguage: (id: string, language: Lang, refs: string[] = []) => call<CallLanguage>(`/api/ivr/callback/${encodeURIComponent(id)}/language`, post({ language, refs })),
  callStatus: (id: string) => call<CallStatus>(`/api/ivr/callback/${encodeURIComponent(id)}/status`),
  copilotReply: (id: string) => call<CopilotReply>(`/api/grievances/${encodeURIComponent(id)}/copilot-reply`, { method: "POST" }, true),
  /** Text the code that closes the case; `needed` is false when none is asked for. */
  confirmCode: (id: string, b: { phone?: string; case_token?: string }) =>
    call<{ needed: boolean }>(`/api/grievances/${encodeURIComponent(id)}/confirm/code`, post(b)),
  confirmResolution: (id: string, b: { phone?: string; case_token?: string; feedback?: string; otp?: string }) =>
    call<{ grievance_id: string; status: string }>(`/api/grievances/${encodeURIComponent(id)}/confirm`, post(b)),
  disputeResolution: (id: string, b: { phone?: string; case_token?: string; reason: string }) =>
    call<{ grievance_id: string; status: string }>(`/api/grievances/${encodeURIComponent(id)}/dispute`, post(b)),
  rootCauses: () => call<RootCauseRow[]>("/api/insights/root-causes", ...STAFF),
  rootCauseBrief: (id: string) => call<{ id: string; brief: string; label: string }>(`/api/insights/root-causes/${encodeURIComponent(id)}/brief`, ...STAFF),
  silentZones: () => call<SilentZoneRow[]>("/api/insights/silent-zones", ...STAFF),
  timeline: (step: "week" | "day" = "week") => call<TimelineBucket[]>(`/api/insights/timeline?step=${step}`, ...STAFF),
  sevakChat: (b: { session_id: string; message: string; language: Lang; grievance_id?: string; case_token?: string }) =>
    call<SevakChatOut>("/api/sevak/chat", post(b)),
};
