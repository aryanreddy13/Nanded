import Constants from "expo-constants";
import { File } from "expo-file-system";
import { Platform } from "react-native";
import { citizen } from "./citizen";
import type { Account } from "../../../frontend/src/api/types";
import { officer, type OfficerSession } from "./officer";
import type { JoinResult, NearIncident, OwnCaseResult, SameMatch, UpdateResult, UrgentReason, VerificationView } from "../../../frontend/src/api/types";
import type { CallbackInfo, CallbackState } from "../../../frontend/src/utils/callback";
import type { Lang } from "./i18n";

export interface PlaceOption { id: string; label: string; group?: string; also?: string }
export interface CategoryOption { category_id: string; label: string }
/** What the current question asks the citizen to choose from. */
export interface QuestionChoices {
  taluka_options?: PlaceOption[]; category_options?: CategoryOption[]; category_guess?: CategoryOption | null;
  allow_unverified_location?: boolean;
}
/** Where the phone is. The server turns it into a taluka and forgets it; an emergency alert carries it. */
export interface Spot { lat: number; lon: number; accuracy_m?: number }
/** What came of an emergency alert; "off" when alerts are not set up on the server. */
export interface Help { state: "sent" | "failed" | "off" | "cancelled"; sent_to: string[]; has_location: boolean; alert_id?: number | null; cancelled?: boolean }
/** Everything already said in a conversation, in another language. */
export interface Said { replies: Record<string, { text: string; audio_url: string }>; words: Record<string, string>; labels: Record<string, string> }
export interface Draft extends QuestionChoices {
  draft_id: string; language: string; description: string; missing_details: string[]; ready_to_confirm: boolean;
  questions?: Question[];
  shield: boolean; reply_text: string; category_suggestion: { category_id: string; label: string } | null;
  location: { taluka: string | null; locality: string | null }; review_hint: string | null;
  transcript?: string | null; reply_audio_url?: string | null; emergency?: boolean; emergency_banner?: string | null;
  reply_ref?: string; help?: Help | null; place_from_device?: boolean; place_text?: string;
}
export interface PhotoSuggestion { category_id: string; label: string; confidence: number }
export interface PhotoResult { status: string; message: string; suggestions: PhotoSuggestion[] }
export interface SubmitResult { grievance_id: string; status: string; case_token?: string; people?: number | null; resubmission?: boolean; banner?: string | null; same?: SameMatch }
/** One extra question of a policy, worded in every language. */
export interface Question {
  id: string; type: "text" | "integer" | "boolean" | "enum"; low: number | null; high: number | null;
  prompt: Record<Lang, string>; options: { value: string; label: Record<Lang, string> }[];
}
export type Answers = Record<string, string | number | boolean>;
/** A government scheme that may fit the complaint, and what the citizen's answers mean. A recommendation; the office decides. */
export interface Scheme { id: string; label_kind: string; name: Record<Lang, string>; benefit: Record<Lang, string>; questions: Question[] }
export interface SchemeAnswer {
  result: "likely" | "check" | "unlikely"; reasons: Record<Lang, string>[]; tips: Record<Lang, string>[]; documents: Record<Lang, string>[];
  apply: Record<Lang, string>; link: string; phone: string | null;
}
export type DeadlineStatus = "running" | "awaiting" | "met" | "rejected" | "missed";
/** How far up the complaint is; no scores. */
export interface Stage {
  level: "department" | "supervisor" | "authority"; reopened: number; escalated: number; expected_by: string | null;
  times: { at: string; what: "reopened" | "department" | "supervisor" | "authority" }[];
}
export interface Deadlines {
  original: { from: string; due_at: string; status: DeadlineStatus };
  rework: { round: number; from: string; due_at: string; days: number; status: DeadlineStatus }[];
}
/** One department's progress on the case. */
export interface DepartmentProgress {
  number: number; department_name: Record<Lang, string>; status: string; primary: boolean; mandatory: boolean;
  completed_at: string | null; after: number[]; waiting_for: Record<Lang, string>[];
}
/** What one policy update changed in the case: old and new. */
export interface PolicyChange { version: number; at: string; department: (Record<Lang, string> | null)[]; due_at: string[]; asks: Question[] }
export interface Grievance {
  /** How many different citizens reported this; null on a confidential case. */
  people?: number | null; my_role?: "first" | "follower" | null; link_kind?: "same" | "help" | "still" | null;
  main_case?: { grievance_id: string; status: string; closed_with: boolean } | null; area_incident?: { title: string } | null;
  first_response?: { due_at: string; responded_at: string | null; status: "waiting" | "answered" | "answered_late" | "missed" } | null;
  policy_changes?: PolicyChange[];
  departments?: DepartmentProgress[];
  deadlines?: Deadlines;
  stage?: Stage;
  handover?: { waiting: boolean; accepted_at: string | null; supervisor_decides: boolean };
  asked_by_department?: { id: number; question: string; answered: boolean }[];
  submitted_at?: string; department_name?: Record<Lang, string> | null; questions?: Question[];
  grievance_id: string; status: string; sensitive: boolean; needs_code?: boolean; due_at: string;
  history: { to: string; actor: string; by_supervisor?: boolean; at: string; note: string }[];
}
export interface SevakStatusCard {
  grievance_id: string; status: string; status_label: string;
  category?: string | null; department?: string | null; taluka?: string | null;
  due_at: string; rework_due_at?: string | null; sensitive: boolean;
  history: { to: string; status_label: string; at: string }[];
}
export interface SevakChatOut {
  reply: string; language: Lang; intent: string; actions: string[];
  carry_text?: string | null; grievance_id?: string | null;
  needs_token: boolean; token_invalid: boolean; status_restricted: boolean;
  emergency: boolean; fallback: boolean; status_card?: SevakStatusCard | null; demo_data: boolean;
}
export interface CallStart { session_id: string; prompt: string; prompt_audio_b64: string | null }
export interface CallTurn extends QuestionChoices {
  submitted: boolean; ready_to_confirm?: boolean; transcript?: string; reply_text: string; reply_audio_b64: string | null;
  reply_ref?: string; draft_id?: string; emergency?: boolean; help?: Help | null;
  grievance_id?: string; grievance_status?: string; case_token?: string | null;
  same?: { kind: "mine" | "area"; grievance_id: string; people: number | null }; people?: number | null;
}
export interface CallAnswer { text?: string; audio?: string; confirm?: boolean; not_listed?: boolean }
export type Proof = { phone?: string; case_token?: string };

/** The server: EXPO_PUBLIC_API_BASE, or port 8000 on the computer this app is loaded from. */
export function serverAddress(set: string | undefined, hostUri: string | null | undefined): string {
  if (set) return set.replace(/\/+$/, "");
  return `http://${hostUri?.split(":")[0] || "localhost"}:8000`;
}
export const BASE = serverAddress(process.env.EXPO_PUBLIC_API_BASE, Constants.expoConfig?.hostUri);

export class ApiError extends Error {
  /** Twilio's own number for what went wrong with a login code. */
  twilio?: number;
  /** What kind of refusal it is, where the app acts on it. */
  code?: string;
  constructor(public status: number, public detail: unknown) {
    const d = detail as { message?: string } | string | null;
    super(typeof d === "string" ? d : d?.message ?? "");
    this.code = (detail as { code?: string } | null)?.code;
    this.twilio = (detail as { twilio_code?: number } | null)?.twilio_code ?? undefined;
  }
}

type AuthMode = boolean | "none";

export async function call<T>(path: string, init: RequestInit = {}, staff: AuthMode = false): Promise<T> {
  const headers: Record<string, string> = init.body instanceof FormData ? {} : { "Content-Type": "application/json" };
  const token = staff === "none" ? undefined : staff ? officer.get()?.token : citizen.get()?.token;
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(`${BASE}${path}`, { ...init, headers: { ...headers, ...(init.headers as Record<string, string> | undefined) } });
  const body = await res.json().catch(() => null);
  if (staff === true && res.status === 401) officer.clear();
  if (!res.ok) throw new ApiError(res.status, body?.detail ?? body);
  return body as T;
}
export const post = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

type Fields = Record<string, string | number | boolean | undefined>;
/** Multipart body; `{ uri }` is a file on this phone, and empty values are left out.
 *  Expo's fetch takes a File, not React Native's {uri, name, type}. */
export async function upload(parts: [string, string | number | boolean | undefined | { uri: string }][]): Promise<RequestInit> {
  const f = new FormData();
  for (const [name, v] of parts) {
    if (v === undefined || v === "") continue;
    if (typeof v !== "object") f.append(name, String(v));
    else if (Platform.OS === "web") f.append(name, await (await fetch(v.uri)).blob(), "photo.jpg");
    else f.append(name, new File(v.uri) as unknown as Blob);
  }
  return { method: "POST", body: f };
}
const form = (fields: Fields, name?: string, uri?: string) => upload([...Object.entries(fields), ...(name && uri ? [[name, { uri }] as [string, { uri: string }]] : [])]);

export const path = encodeURIComponent;
interface Joining { phone?: string; draft_id?: string; session_id?: string; language: Lang }
interface Turn { session_id: string; language: Lang; draft_id?: string }

export const api = {
  health: () => call<{ photo_check?: boolean; domain?: string }>("/health", {}, "none"),
  citizenConfig: () => call<{ enabled: boolean; demo?: boolean }>("/api/auth/citizen/config", {}, "none"),
  /** Text a one-time code to this number. */
  citizenCode: (phone: string) => call<{ sent: boolean }>("/api/auth/citizen/code", post({ phone }), "none"),
  /** Log in, if the code is the one that was sent. */
  citizenLogin: async (phone: string, code: string) => citizen.set({ ...await call<{ token: string; expires_at: number }>("/api/auth/citizen", post({ phone, code }), "none"), phone }),
  /** DEMO_MODE only: a made-up citizen, no code. */
  citizenDemo: async () => citizen.set({ ...await call<{ token: string; expires_at: number }>("/api/auth/citizen/demo", { method: "POST" }, "none"), phone: "" }),
  callbackInfo: () => call<CallbackInfo>("/voice/callback/info"),
  callbackMine: () => call<CallbackState>("/voice/callback/mine"),
  callbackRequest: (phone: string, consent: boolean) => call<CallbackState>("/voice/callback/request", post({ phone, consent })),
  remind: (id: string, b: Proof) => call<{ sent: boolean }>(`/api/grievances/${path(id)}/remind`, post(b)),
  draft: (b: Turn & { text: string } & Partial<Spot>) => call<Draft>("/api/intake/draft", post(b)),
  draftAudio: async ({ audio, ...b }: Turn & { audio: string } & Partial<Spot>) => call<Draft>("/api/intake/draft", await form({ ...b }, "audio", audio)),
  photo: async ({ photo, ...b }: Turn & { photo: string; lat?: number; lon?: number; accuracy_m?: number; captured_at?: string }) =>
    call<PhotoResult>("/api/intake/photo", await form({ ...b }, "photo", photo)),
  /** The conversation so far in another language, for showing. The complaint itself does not change. */
  language: (b: Turn & { refs: string[] }) => call<Said & { draft: Draft | null }>("/api/intake/language", post(b)),
  /** Alert the ambulance and police, or add details to the alert already sent. */
  emergency: (b: { session_id: string; draft_id: string; language: Lang; name?: string; phone?: string } & Partial<Spot>) => call<Help>("/api/emergency", post(b)),
  /** Answers to the policy's questions; none: only ask which are open now. */
  draftAnswers: (b: { session_id: string; draft_id: string; language: Lang; answers: Answers }) => call<Draft>("/api/intake/answers", post(b)),
  /** A scheme that may fit a complaint just sent; null when there is none. */
  scheme: (b: { session_id: string; draft_id: string }) => call<{ scheme: Scheme | null }>("/api/schemes/suggest", post(b)),
  schemeCheck: (b: { session_id: string; draft_id: string; scheme_id: string; answers: Answers }) => call<SchemeAnswer>("/api/schemes/check", post(b)),
  answer: (id: string, b: Proof & { answers: Answers }) => call<{ questions: Question[] }>(`/api/grievances/${path(id)}/answers`, post(b)),
  submit: (b: { draft_id: string; confirm: true; phone?: string; allow_unverified_location?: boolean; anonymous?: boolean; idempotency_key?: string; different?: boolean }) =>
    call<SubmitResult>("/api/grievances", post(b)),
  /** Is there a case about the same problem: this citizen's own, or one of others nearby? */
  same: (b: { session_id: string; draft_id: string; language: Lang; phone?: string } & Partial<Spot>) => call<{ match: SameMatch | null; emergency_banner: string | null }>("/api/intake/same", post(b)),
  addUpdate: (id: string, b: Proof & { kind: "details" | "urgent"; reason?: UrgentReason; text: string; session_id?: string; language: Lang }) => call<UpdateResult>(`/api/grievances/${path(id)}/updates`, post(b)),
  join: (id: string, b: Joining) => call<JoinResult>(`/api/grievances/${path(id)}/join`, post(b)),
  helpMe: (id: string, b: Joining) => call<OwnCaseResult>(`/api/grievances/${path(id)}/help`, post(b)),
  still: (id: string, b: Joining) => call<OwnCaseResult>(`/api/grievances/${path(id)}/still`, post(b)),
  areaNear: (b: { language: Lang } & Partial<Spot>) => call<NearIncident[]>("/api/area-incidents/near", post(b)),
  tempSaveDraft: (draftId: string, payload: Record<string, unknown>, sessionToken: string, idempotencyKey?: string) =>
    call<{ status: string; draft_id: string; expires_in_s: number }>(`/api/temp/drafts/${path(draftId)}`, {
      method: "PUT",
      headers: { "X-Session-Id": sessionToken },
      body: JSON.stringify({ payload, idempotency_key: idempotencyKey }),
    }),
  tempGetDraft: (draftId: string, sessionToken: string) =>
    call<{ status: "draft" | "submitted"; draft_id: string; grievance_id?: string; payload?: Record<string, unknown>; newly_required_fields?: string[]; expires_in_s?: number }>(
      `/api/temp/drafts/${path(draftId)}`,
      { headers: { "X-Session-Id": sessionToken } },
    ),
  tempDeleteDraft: (draftId: string, sessionToken: string) =>
    call<{ deleted: boolean }>(`/api/temp/drafts/${path(draftId)}`, { method: "DELETE", headers: { "X-Session-Id": sessionToken } }),
  accounts: () => call<Account[]>("/api/accounts", {}, "none"),
  answerDepartment: (id: string, question: number, b: Proof & { answer: string }) => call<{ answered: boolean }>(`/api/grievances/${path(id)}/ask-citizen/${question}/answer`, post(b)),
  officerLogin: async (officer_id: string, password: string) => {
    const s = await call<OfficerSession>("/api/auth/login", post({ officer_id, password }), "none");
    officer.set(s);
    return s;
  },
  grievance: (id: string) => call<Grievance>(`/api/grievances/${path(id)}`),
  /** What the department reported as done, for the citizen of the case. */
  resolution: (id: string, b: Proof) => call<VerificationView>(`/api/grievances/${path(id)}/verification`, post(b)),
  confirmCode: (id: string, b: Proof) => call<{ needed: boolean }>(`/api/grievances/${path(id)}/confirm/code`, post(b)),
  confirmVerify: (id: string, b: Proof & { otp: string }) => call<{ verified: string }>(`/api/grievances/${path(id)}/confirm/verify`, post(b)),
  confirmFixed: (id: string, b: Proof & { verified?: string }) => call<{ status: string }>(`/api/grievances/${path(id)}/confirm`, post(b)),
  notFixed: (id: string, b: Proof & { reason: string; verified?: string }) => call<{ status: string }>(`/api/grievances/${path(id)}/dispute`, post(b)),
  missedCall: (phone: string, language: Lang) => call<CallStart>("/api/ivr/missed-call", post({ phone, language })),
  callTurn: async (id: string, language: Lang, { audio, ...b }: CallAnswer) =>
    call<CallTurn>(`/api/ivr/callback/${path(id)}/turn`, await form({ ...b, language }, "audio", audio)),
  callLanguage: (id: string, language: Lang, refs: string[]) =>
    call<QuestionChoices & CallStart & Partial<Said>>(`/api/ivr/callback/${path(id)}/language`, post({ language, refs })),
  callStatus: (id: string) => call<{ status_text: string; status_audio_b64: string | null }>(`/api/ivr/callback/${path(id)}/status`),
  sevakChat: (b: { session_id: string; message: string; language: Lang; grievance_id?: string; case_token?: string }) =>
    call<SevakChatOut>("/api/sevak/chat", post(b)),
};
