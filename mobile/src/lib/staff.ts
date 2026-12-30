import type {
  AlertRow, Assignees, AuditLogEntry, Bottleneck, CaseFcaw, CaseMessage, CasePhotoMeta, CategoryRow, ClosureReports, ClosureResult, CopilotReply, Ext06Hotspot, Ext06HotspotDetail,
  Ext06Inspection, GrievanceDetail, Head, HotspotsResponse, IncidentRow, NewTasks, OfficerOverview, PlannedTask, PolicyApplied, PolicyChecked, PolicyOverview, PolicyVersionDetail, Precedent,
  QueueRow, ReviewItem, RootCauseRow, SecurityEventRow, SilentZoneRow, TaskBoard, TaskResult, TaskRow, TaskSuggestion, TimelineBucket, Verify, VerificationQueueData, VerificationView,
  WhyCardData, Workload,
} from "../../../frontend/src/api/types";
import { call, path, post, upload } from "./api";

const get = <T,>(url: string) => call<T>(url, {}, true);
const send = <T,>(url: string, body: unknown, method = "POST") => call<T>(url, { ...post(body), method }, true);
const files = (name: string, uris: string[]) => uris.map((uri) => [name, { uri }] as [string, { uri: string }]);
const G = (id: string) => `/api/grievances/${path(id)}`;

export type Stage = "before" | "after";
export interface StagedPhoto { uri: string; stage: Stage }
/** An update as files with its version, or one that lies ready on the server. */
export type PolicySource = { version: number; files: { uri: string; name: string }[] } | { supplied: string };
const policyBody = (from: PolicySource) => ("supplied" in from ? upload([["supplied", from.supplied]]) : upload([["version", from.version], ...files("files", from.files.map((f) => f.uri))]));

/** Everything officers and supervisors ask the server; the same addresses and answers as the website. */
export const staff = {
  overview: () => get<OfficerOverview>("/api/officers/me/overview"),
  newTasks: (after: number) => get<NewTasks>(`/api/officers/me/tasks?after=${after}`),
  queue: () => get<QueueRow[]>("/api/grievances"),
  grievance: (id: string) => get<GrievanceDetail>(G(id)),
  casePhotos: (id: string) => get<CasePhotoMeta[]>(`${G(id)}/photos`),
  closureReports: (id: string) => get<ClosureReports>(`${G(id)}/closure-reports`),
  fcaw: (id: string) => get<CaseFcaw>(`${G(id)}/fcaw`),
  why: (id: string) => get<WhyCardData>(`${G(id)}/why?lang=en`),
  precedents: (id: string) => get<Precedent[]>(`${G(id)}/precedents`),
  messages: (id: string) => get<CaseMessage[]>(`${G(id)}/messages`),
  trace: (id: string) => get<{ url: string | null }>(`${G(id)}/trace`),
  copilotReply: (id: string) => send<CopilotReply>(`${G(id)}/copilot-reply`, {}),
  auditLogs: (limit = 200) => get<AuditLogEntry[]>(`/api/audit-logs?limit=${limit}`),
  head: () => get<Head>("/api/audit-logs/head"),
  verify: () => get<Verify>("/api/audit-logs/verify"),
  categories: () => get<CategoryRow[]>("/api/categories"),
  assignees: (id: string, category?: string) => get<Assignees>(`${G(id)}/assignees${category ? `?category_id=${path(category)}` : ""}`),
  assign: (id: string, b: { officer_id: string; category_id?: string }) => send<{ officer_id: string; status: string }>(`${G(id)}/assign`, b, "PATCH"),
  workOrder: (b: { grievance_id: string; officer_id: string; instructions: string }) => send<{ work_order_id: number }>("/api/work-orders", b),
  closureReport: async (id: string, { photos, ...b }: { officer_id: string; action_text: string; photos: StagedPhoto[]; taken_at?: string; lat?: number; lon?: number }) =>
    call<ClosureResult>(`${G(id)}/closure-report`, await upload([...Object.entries(b), ...photos.flatMap((p) => [["stages", p.stage], ["files", { uri: p.uri }]] as [string, string | { uri: string }][])]), true),
  reviewQueue: () => get<ReviewItem[]>("/api/review-queue"),
  decide: (id: number, b: { decision: "approve" | "reject" | "request_info"; officer_id?: string; category_id?: string }) => send<{ state: string }>(`/api/review/${id}/decision`, b),
  taskBoard: (id: string) => get<TaskBoard>(`${G(id)}/tasks`),
  taskSuggestion: (id: string) => get<TaskSuggestion>(`${G(id)}/tasks/suggestion`),
  planTasks: (id: string, b: { request_id: string; seen: number; tasks: PlannedTask[] }) => send<TaskResult>(`${G(id)}/tasks`, b),
  allTasks: () => get<(TaskRow & { transfers: number })[]>("/api/tasks"),
  taskAssignees: (id: string, department: string) => get<Assignees["officers"]>(`/api/tasks/${path(id)}/assignees?department_id=${path(department)}`),
  /** Every change names the version the officer saw and an id that stays the same when the request is sent again. */
  taskAction: (id: string, what: "status" | "progress" | "transfer" | "resolve", b: { request_id: string; version: number; [field: string]: unknown }) => send<TaskResult>(`/api/tasks/${path(id)}/${what}`, b),
  editTask: (id: string, b: { request_id: string; version: number; [field: string]: unknown }) => send<TaskResult>(`/api/tasks/${path(id)}`, b, "PATCH"),
  taskPhoto: async (id: string, { photo, ...b }: { request_id: string; version: number; note: string; photo: string }) =>
    call<TaskResult>(`/api/tasks/${path(id)}/evidence`, await upload([...Object.entries(b), ["file", { uri: photo }]]), true),
  verification: (id: string) => get<VerificationView>(`${G(id)}/verification`),
  verificationQueue: () => get<VerificationQueueData>("/api/verification/queue"),
  assignFieldVerification: (id: string, b: { officer_id: string; note: string }) => send<{ task_id: string }>(`${G(id)}/verification/field`, b),
  recordFieldOutcome: async (id: string, task: string, { photos, ...b }: { outcome: string; note: string; photos: string[] }) =>
    call<{ outcome: string }>(`${G(id)}/verification/field/${path(task)}/outcome`, await upload([...Object.entries(b), ...files("files", photos)]), true),
  decideVerification: (id: string, b: { decision: "approve" | "reject" | "request_more_evidence"; note: string }) => send<{ grievance_id: string; status: string; cycle_state: string }>(`${G(id)}/verification/decide`, b),
  hotspots: () => get<Ext06Hotspot[]>("/api/ext06/hotspots"),
  hotspot: (id: string) => get<Ext06HotspotDetail>(`/api/ext06/hotspots/${path(id)}`),
  inspections: () => get<Ext06Inspection[]>("/api/ext06/inspections"),
  decideInspection: (id: number, b: { decision: "approve" | "reject" | "request_more_info"; note: string }) => send<{ status: string; task_id: string | null }>(`/api/ext06/inspections/${id}/decide`, b),
  alerts: (open?: boolean) => get<AlertRow[]>(`/api/alerts${open === undefined ? "" : `?open=${open}`}`),
  ackAlert: (id: number) => send<AlertRow>(`/api/alerts/${id}/ack`, {}),
  incidents: () => get<IncidentRow[]>("/api/incidents"),
  workload: () => get<Workload[]>("/api/officers/workload"),
  bottlenecks: () => get<Bottleneck[]>("/api/insights/bottlenecks"),
  map: (res: number) => get<HotspotsResponse>(`/api/insights/hotspots?res=${res}`),
  rootCauses: () => get<RootCauseRow[]>("/api/insights/root-causes"),
  rootCauseBrief: (id: string) => get<{ brief: string }>(`/api/insights/root-causes/${path(id)}/brief`),
  silentZones: () => get<SilentZoneRow[]>("/api/insights/silent-zones"),
  timeline: () => get<TimelineBucket[]>("/api/insights/timeline?step=week"),
  securityEvents: (b: { grievance_id?: string; category?: string }) => {
    const q = Object.entries(b).filter(([, v]) => v).map(([k, v]) => `${k}=${path(v!)}`).join("&");
    return get<SecurityEventRow[]>(`/api/security/events${q ? `?${q}` : ""}`);
  },
  policy: () => get<PolicyOverview>("/api/admin/policy"),
  policyVersion: (v: number) => get<PolicyVersionDetail>(`/api/admin/policy/versions/${v}`),
  policyPreview: async (from: PolicySource) => call<PolicyChecked>("/api/admin/policy/preview", await policyBody(from), true),
  policyApply: async (from: PolicySource) => call<PolicyApplied>("/api/admin/policy/apply", await policyBody(from), true),
  switchDomain: (domain: string) => send<{ domain: string; categories: number }>(`/api/admin/config/switch?domain=${path(domain)}`, {}),
};
