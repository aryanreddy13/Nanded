import type {
  Lang, Scheme, SchemeAnswer, Spot, Help, SosType, CasePhotoMeta, Said, Draft, Question, Answers, PolicyChecked, PolicyApplied, PolicyOverview, PolicyVersionDetail, PolicySource, PhotoResult, SubmitResult, SevakChatOut, QueueRow, Precedent, CaseMessage, AuditLogEntry, ReviewItem, AlertRow, IncidentRow, Bottleneck, HotspotsResponse, WhyCardData, CopilotReply, RootCauseRow, SilentZoneRow, TimelineBucket, CaseFcaw, Head, Verify, Account, Place, PlaceChoice, Unidentified, Assessments, AssessmentRequest, Verdict, Proposal, NewTasks, CategoryRow, Workload, TaskRow, TaskBoard, TaskResult, TaskSuggestion, PlannedTask, GrievanceDetail, ClosureReports, ClosureResult, VerificationView, OfficerOverview, Ext06Hotspot, Ext06HotspotDetail, Ext06Inspection, SecurityEventRow, VerificationQueueData, MissedCallStart, CallLanguage, CallAnswer, CallTurn, CallStatus, TalukaMapData, TalukaLinkDetail, TalukaDepartmentDetail, EscalationList, EscalationFilters, EscalationTrend, EscalationView, PriorityScore, SameMatch, UrgentReason, UpdateResult, JoinResult, OwnCaseResult, AreaIncident, AreaPlace, NearIncident,
} from "./types";
import type { CallbackInfo, CallbackState } from "../utils/callback";
export type * from "./types";

export const BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? "http://127.0.0.1:8000";  // not "localhost": Windows tries IPv6 first and loses 0.2 s per connection
const SESSION_KEY = "nyaya.session";

export interface OfficerSession { token: string; officer_id: string; /** What the department types to log in. */ login_id?: string; name: string; department_id: string; level: number }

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

/** The logged-in department or supervisor; ends with the browser tab. */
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

function query(fields: Record<string, string | number | undefined>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(fields)) if (v !== undefined && v !== "") q.set(k, String(v));
  return q.size ? `?${q}` : "";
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
  /** Everybody who can log in, for the list on the login page. */
  accounts: () => call<Account[]>("/api/accounts"),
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
  remind: (id: string, b: { phone?: string; case_token?: string }) => call<{ sent: boolean }>(`/api/grievances/${encodeURIComponent(id)}/remind`, post(b)),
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
  /** A scheme that may fit a complaint just sent; null when there is none. */
  scheme: (b: { session_id: string; draft_id: string }) => call<{ scheme: Scheme | null }>("/api/schemes/suggest", post(b)),
  schemeCheck: (b: { session_id: string; draft_id: string; scheme_id: string; answers: Answers }) => call<SchemeAnswer>("/api/schemes/check", post(b)),
  /** Answers a newer policy needs for a complaint already sent. */
  answer: (id: string, b: { phone?: string; case_token?: string; answers: Answers }) =>
    call<{ questions: Question[] }>(`/api/grievances/${encodeURIComponent(id)}/answers`, post(b)),
  policy: () => call<PolicyOverview>("/api/admin/policy", ...STAFF),
  policyVersion: (version: number) => call<PolicyVersionDetail>(`/api/admin/policy/versions/${version}`, ...STAFF),
  policyPreview: (from: PolicySource) => call<PolicyChecked>("/api/admin/policy/preview", policyForm(from), true),
  policyApply: (from: PolicySource) => call<PolicyApplied>("/api/admin/policy/apply", policyForm(from), true),
  submit: (b: { draft_id: string; confirm: true; phone?: string; allow_unverified_location?: boolean; anonymous?: boolean; idempotency_key?: string; different?: boolean }) => call<SubmitResult>("/api/grievances", post(b)),
  /** With an officer login (staff), the answer also has the priority. */
  grievance: (id: string, staff = false) => call<GrievanceDetail>(`/api/grievances/${encodeURIComponent(id)}`, {}, staff),
  queue: (sort?: "people") => call<QueueRow[]>(`/api/grievances${sort ? `?sort=${sort}` : ""}`, ...STAFF),
  /** Before sending: does this citizen have a case for this problem, or did others nearby report it? */
  same: (b: { session_id: string; draft_id: string; language: Lang; phone?: string } & Partial<Spot>) => call<{ match: SameMatch | null; emergency_banner: string | null }>("/api/intake/same", post(b)),
  addUpdate: (id: string, b: { phone?: string; case_token?: string; kind: "details" | "urgent"; reason?: UrgentReason; text: string; session_id?: string; language: Lang }) =>
    call<UpdateResult>(`/api/grievances/${encodeURIComponent(id)}/updates`, post(b)),
  answerUpdate: (id: string, update: number, text: string) => call<{ id: number }>(`/api/grievances/${encodeURIComponent(id)}/updates/${update}/reply`, post({ text }), true),
  join: (id: string, b: { phone?: string; draft_id?: string; session_id?: string; text?: string; language: Lang }) => call<JoinResult>(`/api/grievances/${encodeURIComponent(id)}/join`, post(b)),
  helpMe: (id: string, b: { phone?: string; draft_id?: string; session_id?: string; text?: string; language: Lang }) => call<OwnCaseResult>(`/api/grievances/${encodeURIComponent(id)}/help`, post(b)),
  still: (id: string, b: { phone?: string; text?: string; language: Lang }) => call<OwnCaseResult>(`/api/grievances/${encodeURIComponent(id)}/still`, post(b)),
  areaNear: (b: { language: Lang; lat?: number; lon?: number; taluka?: string }) => call<NearIncident[]>("/api/area-incidents/near", post(b)),
  areaIncidents: () => call<AreaIncident[]>("/api/area-incidents", ...STAFF),
  areaOf: (id: string) => call<AreaPlace>(`/api/grievances/${encodeURIComponent(id)}/area`, ...STAFF),
  startArea: (b: { grievance_id: string; title: string; radius_m: number }) => call<{ id: number }>("/api/area-incidents", post(b), true),
  endArea: (id: number) => call<{ id: number }>(`/api/area-incidents/${id}/end`, post({}), true),
  reviewQueue: (kind?: string) => call<ReviewItem[]>(`/api/review-queue${kind ? `?kind=${encodeURIComponent(kind)}` : ""}`, ...STAFF),
  decide: (id: number, b: { decision: "approve" | "reject" | "request_info"; note?: string; department_id?: string; category_id?: string }) =>
    call<{ state: string }>(`/api/review/${id}/decision`, post(b), true),
  head: () => call<Head>("/api/audit-logs/head"),
  verify: () => call<Verify>("/api/audit-logs/verify"),
  auditLogs: (limit = 200) => call<AuditLogEntry[]>(`/api/audit-logs?limit=${limit}`, ...STAFF),
  workload: () => call<Workload[]>("/api/officers/workload", ...STAFF),
  places: (id: string) => call<Place[]>(`/api/grievances/${encodeURIComponent(id)}/places`, ...STAFF),
  /** The supervisor's choice of the department. */
  assign: (id: string, b: PlaceChoice) =>
    call<{ department_id: string; status: string }>(`/api/grievances/${encodeURIComponent(id)}/assign`, { method: "PATCH", body: JSON.stringify(b) }, true),
  accept: (id: string) => call<{ status: string }>(`/api/grievances/${encodeURIComponent(id)}/accept`, post({}), true),
  /** `state` "asked": the supervisor decides, because of `why`. */
  transfer: (id: string, b: { department_id: string; category_id?: string; reason: string }) =>
    call<{ state: string; why: string | null }>(`/api/grievances/${encodeURIComponent(id)}/transfer`, post(b), true),
  unidentified: () => call<Unidentified[]>("/api/unidentified", ...STAFF),
  askDepartments: (id: string, b: { department_ids: string[]; question: string }) => call<Assessments>(`/api/grievances/${encodeURIComponent(id)}/assessments`, post(b), true),
  assess: (id: string, b: { verdict: Verdict; finding: string; evidence?: string; action?: string; after?: string[] }) =>
    call<{ answered: boolean }>(`/api/grievances/${encodeURIComponent(id)}/assessments/answer`, post(b), true),
  assessmentRequests: () => call<AssessmentRequest[]>("/api/assessments", ...STAFF),
  askCitizen: (id: string, question: string) => call<{ id: number }>(`/api/grievances/${encodeURIComponent(id)}/ask-citizen`, post({ question }), true),
  answerDepartment: (id: string, question: number, b: { phone?: string; case_token?: string; answer: string }) =>
    call<{ answered: boolean }>(`/api/grievances/${encodeURIComponent(id)}/ask-citizen/${question}/answer`, post(b)),
  proposals: () => call<Proposal[]>("/api/learning/proposals", ...STAFF),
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
  taskBoard: (id: string) => call<TaskBoard>(`/api/grievances/${encodeURIComponent(id)}/tasks`, ...STAFF),
  taskSuggestion: (id: string) => call<TaskSuggestion>(`/api/grievances/${encodeURIComponent(id)}/tasks/suggestion`, ...STAFF),
  planTasks: (id: string, b: { request_id: string; seen: number; tasks: PlannedTask[] }) => call<TaskResult>(`/api/grievances/${encodeURIComponent(id)}/tasks`, post(b), true),
  allTasks: () => call<(TaskRow & { transfers: number })[]>("/api/tasks", ...STAFF),
  /** Every change names the version the officer saw and an id that stays the same when the request is sent again. */
  taskAction: (id: string, what: "status" | "progress" | "transfer" | "resolve", b: { request_id: string; version: number; [field: string]: unknown }) =>
    call<TaskResult>(`/api/tasks/${encodeURIComponent(id)}/${what}`, post(b), true),
  /** A photo from the spot; it counts as something new when nobody used it before. */
  taskPhoto: (id: string, b: { request_id: string; version: number; note: string; file: File }) => {
    const body = form({ request_id: b.request_id, version: b.version, note: b.note });
    body.append("file", b.file, b.file.name);
    return call<TaskResult>(`/api/tasks/${encodeURIComponent(id)}/evidence`, { method: "POST", body }, true);
  },
  taskPhotoFile: (id: string, photo: number) => staffFile(`/api/tasks/${encodeURIComponent(id)}/evidence/${photo}`),
  editTask: (id: string, b: { request_id: string; version: number; reason: string; [field: string]: unknown }) =>
    call<TaskResult>(`/api/tasks/${encodeURIComponent(id)}`, { ...post(b), method: "PATCH" }, true),
  why: (id: string, lang: Lang = "en") => call<WhyCardData>(`/api/grievances/${encodeURIComponent(id)}/why?lang=${lang}`),
  workOrder: (b: { grievance_id: string; officer_id?: string; instructions: string }) =>
    call<{ work_order_id: number; grievance_id: string; status: string }>("/api/work-orders", post(b), true),
  requestDetails: (id: string, reason: string) => call<{ details_requested: boolean }>(`/api/grievances/${encodeURIComponent(id)}/details-request`, post({ reason }), true),
  retryCheck: (id: string, kind: string) => call<void>(`/api/grievances/${encodeURIComponent(id)}/processing/${kind}/retry`, post({}), true),
  closureReport: (id: string, b: { officer_id: string; action_text: string; files: File[]; stages?: string[]; taken_at?: string; lat?: number; lon?: number }) => {
    const { files, stages, ...fields } = b;
    const body = form(fields);
    (stages ?? []).forEach((s) => body.append("stages", s));
    files.forEach((f) => body.append("files", f, f.name));
    return call<ClosureResult>(`/api/grievances/${encodeURIComponent(id)}/closure-report`, { method: "POST", body }, true);
  },
  verification: (id: string) => call<VerificationView>(`/api/grievances/${encodeURIComponent(id)}/verification`, ...STAFF),
  /** What the officer reported as done, for the citizen of the case. The proof travels in the body: addresses end up in logs. */
  resolution: (id: string, b: { phone?: string; case_token?: string }) => call<VerificationView>(`/api/grievances/${encodeURIComponent(id)}/verification`, post(b)),
  verificationQueue: () => call<VerificationQueueData>("/api/verification/queue", ...STAFF),
  officerOverview: () => call<OfficerOverview>("/api/officers/me/overview", ...STAFF),
  talukaMap: (scope: { taluka?: string; days?: number }) => call<TalukaMapData>(`/api/taluka/map${query(scope)}`, ...STAFF),
  talukaLink: (id: string, scope: { taluka?: string; days?: number }) => call<TalukaLinkDetail>(`/api/taluka/links/${encodeURIComponent(id)}${query(scope)}`, ...STAFF),
  talukaDepartment: (id: string, scope: { taluka?: string; days?: number }) => call<TalukaDepartmentDetail>(`/api/taluka/departments/${encodeURIComponent(id)}${query(scope)}`, ...STAFF),
  escalations: (filters: EscalationFilters) => call<EscalationList>(`/api/escalations${query({ ...filters })}`, ...STAFF),
  escalationTrends: (days: number) => call<EscalationTrend>(`/api/escalations/trends?days=${days}`, ...STAFF),
  escalation: (id: string) => call<EscalationView>(`/api/grievances/${encodeURIComponent(id)}/escalation`, ...STAFF),
  /** A supervisor's reason and evidence are the only way a priority score goes down. */
  lowerPriority: (id: string, b: { points: number; reason: string; evidence: string }) => call<PriorityScore>(`/api/grievances/${encodeURIComponent(id)}/priority`, post(b), true),
  ext06Hotspots: () => call<Ext06Hotspot[]>("/api/ext06/hotspots", ...STAFF),
  ext06Hotspot: (id: string) => call<Ext06HotspotDetail>(`/api/ext06/hotspots/${encodeURIComponent(id)}`, ...STAFF),
  ext06Inspections: () => call<Ext06Inspection[]>("/api/ext06/inspections", ...STAFF),
  decideExt06Inspection: (id: number, b: { decision: "approve" | "reject" | "request_more_info"; note?: string; modified_scope?: string }) =>
    call<{ id: number; status: string; task_id: string | null }>(`/api/ext06/inspections/${id}/decide`, post(b), true),
  securityEvents: (params?: { grievance_id?: string; category?: string; blocked?: boolean }) => {
    const qs = new URLSearchParams();
    if (params?.grievance_id) qs.set("grievance_id", params.grievance_id);
    if (params?.category) qs.set("category", params.category);
    if (params?.blocked !== undefined) qs.set("blocked", String(params.blocked));
    const q = qs.toString() ? `?${qs.toString()}` : "";
    return call<SecurityEventRow[]>(`/api/security/events${q}`, ...STAFF);
  },
  assignFieldVerification: (id: string, b: { officer_id: string; note?: string }) =>
    call<{ task_id: string; cycle_id: number; grievance_id: string }>(`/api/grievances/${encodeURIComponent(id)}/verification/field`, post(b), true),
  recordFieldOutcome: (id: string, taskId: string, b: { outcome: string; note: string; files?: File[] }) => {
    const { files, ...fields } = b;
    const body = form(fields);
    (files ?? []).forEach((f) => body.append("files", f, f.name));
    return call<{ task_id: string; outcome: string }>(`/api/grievances/${encodeURIComponent(id)}/verification/field/${encodeURIComponent(taskId)}/outcome`, { method: "POST", body }, true);
  },
  decideVerification: (id: string, b: { decision: "approve" | "reject" | "request_more_evidence"; note: string }) =>
    call<{ grievance_id: string; status: string; cycle_state: string }>(`/api/grievances/${encodeURIComponent(id)}/verification/decide`, post(b), true),
  callbackInfo: () => call<CallbackInfo>("/voice/callback/info"),
  callbackMine: () => call<CallbackState>("/voice/callback/mine"),
  callbackRequest: (phone: string, consent: boolean) => call<CallbackState>("/voice/callback/request", post({ phone, consent })),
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
  confirmVerify: (id: string, b: { phone?: string; case_token?: string; otp: string }) =>
    call<{ verified: string }>(`/api/grievances/${encodeURIComponent(id)}/confirm/verify`, post(b)),
  confirmResolution: (id: string, b: { phone?: string; case_token?: string; verified?: string }) =>
    call<{ grievance_id: string; status: string }>(`/api/grievances/${encodeURIComponent(id)}/confirm`, post(b)),
  tempSaveDraft: (draftId: string, payload: Record<string, unknown>, sessionToken: string, idempotencyKey?: string) =>
    call<{ status: string; draft_id: string; expires_in_s: number; policy_version: number }>(
      `/api/temp/drafts/${encodeURIComponent(draftId)}`,
      { method: "PUT", headers: { "Content-Type": "application/json", "X-Session-Id": sessionToken }, body: JSON.stringify({ payload, idempotency_key: idempotencyKey }) },
    ),
  tempGetDraft: (draftId: string, sessionToken: string) =>
    call<{ status: "draft" | "submitted"; draft_id: string; grievance_id?: string; payload?: Record<string, unknown>; newly_required_fields?: string[]; expires_in_s?: number }>(
      `/api/temp/drafts/${encodeURIComponent(draftId)}`,
      { headers: { "X-Session-Id": sessionToken } },
    ),
  disputeResolution: (id: string, b: { phone?: string; case_token?: string; reason: string; verified?: string }) =>
    call<{ grievance_id: string; status: string }>(`/api/grievances/${encodeURIComponent(id)}/dispute`, post(b)),
  rootCauses: () => call<RootCauseRow[]>("/api/insights/root-causes", ...STAFF),
  rootCauseBrief: (id: string) => call<{ id: string; brief: string; label: string }>(`/api/insights/root-causes/${encodeURIComponent(id)}/brief`, ...STAFF),
  silentZones: () => call<SilentZoneRow[]>("/api/insights/silent-zones", ...STAFF),
  timeline: (step: "week" | "day" = "week") => call<TimelineBucket[]>(`/api/insights/timeline?step=${step}`, ...STAFF),
  sevakChat: (b: { session_id: string; message: string; language: Lang; grievance_id?: string; case_token?: string }) =>
    call<SevakChatOut>("/api/sevak/chat", post(b)),
};
