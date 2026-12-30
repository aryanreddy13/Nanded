// What the server answers. The phone app reads these types too, so both always expect the same.

export interface FcawResult {
  function: string; score: number; tier: string; label: string; contributions: Record<string, number>;
  policy_overrides?: string[]; withheld_signals?: number;
}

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
/** A government scheme that may fit the complaint, and what the citizen's answers mean. A recommendation; the office decides. */
export interface Scheme { id: string; label_kind: string; name: Record<Lang, string>; benefit: Record<Lang, string>; questions: Question[] }
export interface SchemeAnswer {
  result: "likely" | "check" | "unlikely"; reasons: Record<Lang, string>[]; tips: Record<Lang, string>[]; documents: Record<Lang, string>[];
  apply: Record<Lang, string>; link: string; phone: string | null;
}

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
export interface PolicyApplied { result: "applied" | "duplicate"; version: number; active: number; cases_changed: number; open_cases?: CaseChange[] }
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
/** What one policy update changed in one case: old and new. */
export interface CasePolicyChange { version: number; at: string; department: (Record<Lang, string> | null)[]; due_at: string[]; asks: Question[] }
/** An update as files with its version, or one that lies ready on the server. */
export type PolicySource = { version: number; files: File[] } | { supplied: string };

export interface PhotoSuggestion { category_id: string; label: string; confidence: number; label_kind: string }
export interface PhotoResult {
  status: "suggested" | "matches" | "unsure" | "no_match" | "skipped" | "unavailable";
  message: string; suggestions: PhotoSuggestion[]; label_kind: string;
}

export interface SubmitResult {
  grievance_id: string; status: string; case_token?: string; people?: number | null;
  /** The citizen has this complaint already: nothing new was made, and the words were added to it. */
  resubmission?: boolean; banner?: string | null; same?: SameMatch;
}

/** What anybody may know about an ordinary case that others can join. Nothing about who the people are. */
export interface CaseCard {
  grievance_id: string; people: number | null; people_text: string | null; problem: string; place: string; department: string;
  status: string; status_text: string; due_at: string; area_title: string | null;
}
export type SameChoice = "details" | "urgent" | "same" | "help" | "different";
export type UrgentReason = "danger" | "worse" | "near_site" | "other";
/** `mine`: a case of this citizen; `area`: one of other citizens nearby. Not `sure`: the citizen is asked. */
export interface SameMatch extends CaseCard { kind: "mine" | "area"; sure: boolean; choices: SameChoice[]; text: string }
export interface UpdateResult { id: number; grievance_id: string; urgent: boolean; why: string | null; emergency: boolean; reply_by: string | null; status: string; banner: string | null }
export interface JoinResult extends CaseCard { joined: boolean; first: boolean }
export interface OwnCaseResult { grievance_id: string; main_case_id: string; status: string; new: boolean; banner: string | null }
export interface CitizenUpdate {
  id: number; kind: "repeat" | "details" | "urgent"; reason: UrgentReason | null; text: string; language: string; at: string; from_follower: boolean; urgent: boolean; emergency: boolean;
  reply_by: string | null; late: boolean; answer: string | null; answered_at: string | null; answered_by: string | null; photos: number[];
}
export interface AreaIncident extends CaseCard { id: number; title: string; radius_m: number; started_at: string; centre: { lat: number; lon: number } | null }
export interface AreaPlace { centre: { lat: number; lon: number } | null; radius_m: number; max_radius_m: number }
export interface NearIncident extends CaseCard { area_id: number }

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
  /** `waiting`: sent to the department, which has not accepted it yet. */
  handover?: { waiting: boolean; ai_unsure: boolean; accepted_at: string | null; transfers: number; supervisor_decides: boolean };
  taluka: string | null; priority: string; priority_score: number | null; priority_floor_reason?: string | null; status: string; summary_en: string | null;
  sentiment: string | null; sensitive: boolean; emergency?: boolean;
  policy_reason: string | null; policy_summary?: string | null;
  policy_details?: { rule_id?: string | null; audit_summary?: string | null; raw_reason?: string | null; confidence?: number | null };
  confidence: { value: number | null; label: string }; submitted_at: string; due_at: string; closed_at?: string | null;
  original_status?: DeadlineStatus; rework?: { round: number; due_at: string } | null;
  delay?: { p_miss: number | null; label: string }; incident_id?: string | null; possible_duplicates?: string[]; open_alerts?: string[];
  /** Different citizens; null for a confidential case. */
  people?: number | null; urgent?: boolean; main_case_id?: string | null; link_kind?: "same" | "help" | "still" | null;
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
  people?: number | null;
  id: number; kind: string; grievance_id: string; reason: string; created_at: string;
  /** "info_requested" while a person waits for more; it still needs a decision. */
  state?: string; asked_by?: string | null; asked_at?: string | null;
  payload: Record<string, unknown>; grievance: { status: string; category_id: string | null; priority: string; sensitive: boolean; department_id?: string | null } | null;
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
  department_id: string; department_name?: string | null; taluka: string; arrivals_per_day: number; resolved_per_day: number; load: number; label: string;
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
/** One login: a department or the supervisor. */
export interface Account { account_id: string; login_id: string; name: string; supervisor: boolean }
/** A department a case can go to, with the kinds of problem it is responsible for there. `any_work`: it owns none, the case keeps its kind. */
export interface Place { department_id: string; name: string; has_it: boolean; any_work: boolean; works: { category_id: string; name: string; confidential: boolean }[] }
/** One line of the AI's ranking of departments; a recommendation. */
export interface Guess { department_id: string; department_name: string; category_id: string; work: string; score: number; parts?: Record<string, number>; reasons: string[]; profile?: string; weights_version?: number }
export interface CaseMove {
  id: number; from: string | null; from_name: string | null; to: string; to_name: string; from_category_id: string | null; to_category_id: string | null; reason: string; by: string; at: string;
  state: string; why: string | null; decided_by: string | null; decided_at: string | null; note: string | null;
}
/** Where the case is between departments. Everything after `supervisor_decides` only for who has a part in the case. */
export interface Handover {
  waiting: boolean; assigned_at: string | null; accepted_at: string | null; supervisor_decides: boolean;
  can?: ("accept" | "transfer" | "place")[]; final?: boolean; ai_unsure?: boolean; ranking?: Guess[]; transfers?: number; max_transfers?: number; accept_by?: string | null; original_due?: string; moves?: CaseMove[];
}
export type Verdict = "owner" | "part" | "not_ours";
export interface Assessment {
  department_id: string; name: string; question: string; asked_at: string; due_at: string; answered_at: string | null;
  verdict: Verdict | null; finding: string | null; evidence: string | null; action: string | null; after: string[];
}
export interface Assessments {
  asked: Assessment[];
  recommended: { primary: string | null; secondary: string[]; after: { department_id: string; waits_for: string[] }[]; disagreement: boolean; reason: string; label: string } | null;
}
/** What another department needs to answer: the words without names and numbers, never the whole case. */
export interface AssessmentRequest extends Assessment { people?: number | null; grievance_id: string; text: string; english: string | null; taluka: string | null; locality: string | null; emergency: boolean; submitted_at: string }
export interface DepartmentQuestion { id: number; question: string; asked_at: string; answered: boolean; answer?: string | null; answered_at?: string | null }
/** A complaint that waits for the supervisor's choice of a department. */
export interface Unidentified {
  people?: number | null;
  grievance_id: string; kind: "unidentified" | "transfer"; cause: string | null; reason: string; since: string; status: string; text: string; english: string | null; summary_en: string | null; language: string;
  taluka: string | null; locality: string | null; category_id: string | null; category_name: string | null; priority: string; urgency: string | null; emergency: boolean; confidential: boolean;
  submitted_at: string; due_at: string; department_id: string | null; department_name: string | null; guesses: Guess[]; label: string; confidence: number;
  asked: { department_id: string; category_id: string | null; reason: string; why: string; at: string } | null;
  first_response: FirstResponse | null; processing: CaseCheck[]; assessments: Assessments; asked_citizen: DepartmentQuestion[]; next_steps: string[];
}
export interface SecondaryWork { category_id: string; department_id?: string; description: string; after_primary: boolean }
export interface PlaceChoice { department_id: string; category_id?: string; note?: string; secondary?: SecondaryWork[]; feedback?: string; fits?: boolean; new_kind?: string }
export interface Proposal { kind: string; text: string; cases: string[]; count: number; label: string }
export interface NewTasks { latest: number; tasks: { id: number; kind: string; grievance_id: string; at: string }[] }
export interface CategoryRow { category_id: string; category: string; subcategory: string }
export interface Workload { department_id: string; department_name: string; open: number; max_load: number }

export type DeadlineStatus = "running" | "awaiting" | "met" | "rejected" | "missed";
/** The original deadline never changes; every reopening adds a rework deadline of its own. */
export interface Deadlines {
  original: { from: string; due_at: string; status: DeadlineStatus };
  rework: { round: number; from: string; due_at: string; days: number; status: DeadlineStatus }[];
}

/** One department's progress, as everybody with the case number sees it. */
export interface DepartmentProgress {
  number: number; department_name: Record<Lang, string>; status: string; primary: boolean; mandatory: boolean;
  completed_at: string | null; after: number[]; waiting_for: Record<Lang, string>[];
}
interface Waiting { id: string; department_id: string; department_name: Record<Lang, string>; status: string }
export interface TaskRow {
  id: string; grievance_id: string; number: number; category_id: string; work: string; department_id: string; department_name: Record<Lang, string>;
  officer_id: string | null; officer_name: string | null; description: string | null; status: string; mandatory: boolean; primary: boolean; version: number; /** "field_verification" checks a repair, "preventive_inspection" looks for a cause. */ kind?: string;
  created_at: string; due_at: string; overdue: boolean; started_at: string | null; completed_at: string | null;
  escalated_to: string | null; escalated_at: string | null; escalation_reason: string | null; case_status: string; priority: string; waiting_for: Waiting[];
}
export interface TaskTransferRow {
  id: number; from_department_id: string; to_department_id: string; from_officer_id: string | null; to_officer_id: string | null;
  reason: string; findings: string | null; finding?: string | null; progress: boolean; outcome: "moved" | "stopped" | "decided"; by: string; at: string;
}
export interface DepartmentTask extends TaskRow {
  wave: number; after: string[]; relevance: { score: number; parts: Record<string, number> } | null; policy_department: Record<Lang, string> | null;
  transfers: TaskTransferRow[]; can: ("start" | "complete" | "progress" | "transfer" | "edit" | "resolve")[];
  history: { kind: string; from: string | null; to: string | null; actor: string; by: string | null; note: string; progress: boolean; finding?: string | null; photo?: number | null; at: string }[];
}
export interface TaskBoard {
  grievance_id: string; case_status: string; department_id: string | null; tasks: DepartmentTask[]; open_mandatory: string[]; ready_to_close: boolean; can_plan: boolean;
  finding_kinds?: string[];
  departments: { department_id: string; name: string }[];
}
/** `left`: the department handed over its last part, so the case is no longer shown to it. */
export type TaskResult = TaskBoard & { outcome: string; repeated: boolean; left?: boolean };
export interface WorkOption { category_id: string; work: string; department_id: string; department_name: string; sla_days: number }
export interface SuggestedWork extends WorkOption { score: number; parts: Record<string, number>; primary: boolean; after: string[] }
export interface TaskSuggestion { departments: SuggestedWork[]; kinds: WorkOption[]; weights: Record<string, number>; label: string }
export interface PlannedTask { key: string; category_id: string; description: string; mandatory: boolean; after: string[] }

/** One of the checks that run side by side after the complaint is saved. `result` only for who may read the case. */
export interface CaseCheck {
  kind: "classification" | "priority" | "location" | "duplicates" | "assignment"; state: "queued" | "running" | "done" | "failed";
  attempts: number; queued_at: string; started_at: string | null; finished_at: string | null; error: string | null; result: Record<string, unknown> | null;
}
/** Until when a person has to answer the complaint. The automatic message does not count. */
export interface FirstResponse { due_at: string; responded_at: string | null; status: "waiting" | "answered" | "answered_late" | "missed" }

export interface GrievanceDetail {
  processing?: CaseCheck[] | null; first_response?: FirstResponse | null;
  handover?: Handover; asked_by_department?: DepartmentQuestion[];
  departments?: DepartmentProgress[];
  deadlines?: Deadlines;
  stage?: Stage;
  grievance_id: string; status: string; category_id: string | null; department_id: string | null; officer_id: string | null;
  taluka: string | null; description: string; summary_en: string | null; priority: string | null;
  priority_score: { value: number | null; label: string } | null; sensitive: boolean; needs_code?: boolean; submitted_at: string; due_at: string;
  history: { from: string | null; to: string; actor: string; by_supervisor?: boolean; at: string; note: string }[];
  policy_version?: number; policy_changes?: CasePolicyChange[]; department_name?: Record<Lang, string> | null; questions?: Question[];
  /** For officers: what the citizen answered; `current` is false when a newer policy no longer accepts the answer. */
  answers?: { field: string; question: string; answer: string | number; current: boolean }[] | null;
  evidence_mode?: "before_after" | "officer_note" | null;
  /** The citizen's choice; `details_requested`: whether the logged-in officer asked for the details and now sees them. */
  anonymous?: boolean; details_requested?: boolean | null;
  people?: number | null; link_kind?: "same" | "help" | "still" | null;
  /** The logged-in citizen: who reported it first, or somebody who follows it. */
  my_role?: "first" | "follower" | null;
  main_case?: { grievance_id: string; status: string; department_name: Record<Lang, string> | null; due_at: string; closed_with: boolean } | null;
  area_incident?: { id: number; title: string; radius_m: number; started_at: string } | null;
  citizen_updates?: CitizenUpdate[];
  followers?: { joined_at: string; language: string; words: string | null; needs_help: boolean; own_case_id: string | null }[];
  linked_cases?: { grievance_id: string; kind: "same" | "help" | "still"; status: string; emergency: boolean; locality: string | null }[];
}

/** What officers reported as done; `waiting` while the supervisor has to verify one. */
export interface ClosureReports {
  waiting: boolean;
  reports: { id: number; officer_id: string; department_name?: string | null; action_text: string; at: string; files: { id: number; taken_at: string | null; has_location: boolean; lat?: number | null; lon?: number | null }[] }[];
}

export interface ClosureResult {
  grievance_id: string; status: string; outcome: string; red_flags: string[]; reused: unknown[]; rule_id: string;
  verification_cycle_id?: number; verification_state?: string; verification_report?: Record<string, unknown>;
  photo_check?: { checked: number; failed: number; still_shows: string | null; confidence: number | null; label: string } | null;
}

/** What an officer may do now with a reported repair. */
export type VerificationAct = "inspect" | "outcome" | "approve" | "reject" | "more_evidence";
export interface VerificationCycleItem {
  id: number; number: number; state: string; result: string | null;
  opened_at: string; asked_at: string | null; reminders_sent: number;
  last_reminder_at: string | null; unresponsive_at: string | null; escalated_at: string | null; ended_at: string | null;
  policy_version: number | null;
  report: { id: number; officer_id: string | null; action_text: string; created_at: string } | null;
  evidence: { id: number; stage: string; url?: string | null; media_type: string | null; sha256: string | null; uploaded_at: string; width?: number | null; height?: number | null; photo_lat?: number | null; photo_lon?: number | null; photo_taken_at?: string | null; device?: string | null; software?: string | null }[];
  report_check: { result: string; next_action: string; findings: { code: string; result: string; evidence_id?: number | null }[]; comparison?: Record<string, unknown>; location?: string; time?: string; missing?: string[]; duplicates?: unknown[]; label?: string } | null;
  citizen_answer: { answer: string; reason: string; at: string } | null;
  field_verifications: { task_id: string; assigned_at: string; outcome: string | null; note: string; recorded_at: string | null; assigned_by?: string; recorded_by?: string | null }[];
  events: { kind: string; state: string; actor: string; note: string; at: string }[];
}
export interface VerificationView {
  grievance_id: string; status: string; latest_state: string | null; cycles: VerificationCycleItem[]; label: string;
  complaint?: { description: string | null; submitted_at: string; photos: string[] };
  can?: VerificationAct[]; inspectors?: { officer_id: string; name: string; department_id: string }[];
}
export interface VerificationQueueItem {
  people?: number | null;
  cycle_id: number; grievance_id: string; number: number; state: string; result: string | null;
  officer_id: string | null; priority: string | null; sensitive: boolean; opened_at: string; reminders_sent: number;
  can: VerificationAct[]; can_decide: boolean;
}
export interface OfficerOverview {
  officer: {
    officer_id: string; name: string; department_id: string; department_name: string;
    level: number; role: string; jurisdiction_talukas: string[]; /** Taluka Head of these: only then the map of departments is shown. */ head_of_talukas?: string[];
  };
  counts: {
    assigned_grievances: number; waiting_to_accept?: number; new_attention: number; pending_tasks: number;
    in_progress_tasks: number; blocked_tasks: number; overdue_tasks: number;
    awaiting_citizen_response: number; awaiting_verification: number; pending_inspections: number;
  };
  priority_queue: {
    kind: string; urgency: number; grievance_id: string; category_id: string | null;
    location: string | null; priority: string; status: string; due_at: string | null;
    action: string; department_id: string | null;
  }[];
  recent_activity: { grievance_id: string; to_status: string; actor: string; note: string; at: string }[];
}
export interface Ext06Hotspot {
  hotspot_id: string; category_id: string; department_id: string | null; taluka: string; locality: string;
  classification: string; report_count: number; distinct_incident_count: number; recurrence_count: number;
  post_repair_recurrences: number; previous_repairs: number; avg_interval_days: number | null;
  blast_radius_km: number; grievance_ids: string[]; policy_version: number; label: string;
}
export interface Ext06HotspotDetail extends Ext06Hotspot {
  blast_radius: {
    radius_km: number; missing_connectivity_data: boolean; /** How many cases of other departments are near; only for officers of one department. */ other_departments?: number;
    affected_cases: { grievance_id: string; department_id: string | null; distance_km: number; blast_score: number; basis: string; reason: string }[];
    affected_assets: { asset_id: string; name: string; kind: string; distance_km: number; connected: boolean }[];
  };
  graph: {
    nodes: { id: string; kind: string }[]; edges: { from: string; to: string; rel: string }[];
    hypotheses: { id: string; hypothesis: string; supporting_grievance_ids: string[]; missing_information: string[]; alternative_explanations: string[]; confidence_method: string }[];
  };
}
export interface Ext06Inspection {
  id: number; hotspot_id: string; root_cause: string; department_id: string;
  supporting_grievance_ids: string[]; suggested_scope: string; reason: string; status: string;
  task_id: string | null; decided_by: string | null; decision_note: string | null;
}
export interface SecurityEventRow {
  id: number; event_kind: string; category: string; grievance_id: string | null; task_id: string | null;
  source: string; attempted_action: string | null; blocked: boolean; reason: string;
  actor_id: string | null; actor_role: string | null; processing_continued: boolean; created_at: string;
}
export interface VerificationQueueData {
  disputed: VerificationQueueItem[]; flagged: VerificationQueueItem[]; insufficient: VerificationQueueItem[];
  pending_field: VerificationQueueItem[]; unresponsive: VerificationQueueItem[]; verification_required: VerificationQueueItem[];
  more_evidence: VerificationQueueItem[]; awaiting_citizen: VerificationQueueItem[];
  officer_stats: { officer_id: string; submitted: number; confirmed: number; rejected: number; flagged: number }[];
  label: string;
}

export interface MissedCallStart { session_id: string; status: string; language: string; prompt: string; prompt_audio_b64: string | null; reply_ref?: string }
export interface CallLanguage extends QuestionChoices, Partial<Said> { session_id: string; language: string; prompt: string; prompt_audio_b64: string | null }
export interface CallAnswer { text?: string; audio?: Blob; confirm?: boolean; not_listed?: boolean }
export interface CallTurn extends QuestionChoices {
  session_id: string; submitted: boolean; ready_to_confirm?: boolean; transcript?: string; reply_text: string;
  reply_ref?: string; draft_id?: string; emergency?: boolean; help?: Help | null;
  reply_audio_b64: string | null; grievance_id?: string; grievance_status?: string; case_token?: string | null;
  /** A case about the same problem was read out: the caller says same, I need help, or different. */
  same?: { kind: "mine" | "area"; grievance_id: string; people: number | null }; people?: number | null;
}
export interface CallStatus { grievance_id: string; grievance_status: string; status_text: string; status_audio_b64: string | null }

/** The Taluka Head's map of departments. Scores are recommendations; the server works everything out. */
export interface TalukaLink {
  id: string; type: "dependency" | "joint" | "shared" | "handoff" | "resource" | "history"; style: "solid" | "dashed" | "dotted"; a: string; b: string;
  departments: string[]; count: number; weight: number; strength: number | null; open: number; confirmed: number;
  from: string | null; to: string | null; both_ways: boolean; last_at: string | null;
}
export interface TalukaFactor { count: number; of: number; points: number }
export interface TalukaDepartment {
  department_id: string; name: string; score: number | null; orbit: "inner" | "middle" | "outer"; enough_data: boolean; incidents: number; needed: number; work: number;
  factors: Record<"involvement" | "shared" | "dependency" | "handoff", TalukaFactor>; active_cases: number; pending_tasks: number;
}
export interface TalukaMapData {
  departments: TalukaDepartment[]; links: TalukaLink[]; left_out: number; since: string; updated_at: string | null; weights: TalukaWeights; limits: { inner: number; middle: number };
  full_share: number; min_incidents: number; label: string; taluka: string | null; talukas: string[]; days: number; windows: number[];
}
export type TalukaWeights = Record<"involvement" | "shared" | "dependency" | "handoff", number>;
export interface TalukaCase { grievance_id: string; category: string | null; status: string; priority: string; taluka: string; locality: string | null; submitted_at: string; departments: string[] }
export interface TalukaTask { task_id: string; grievance_id: string; department_id: string; work: string | null; kind: string | null; status: string; due_at: string; waits_for: string[] }
export interface TalukaLinkDetail extends Omit<TalukaLink, "departments"> {
  why: string; departments: { department_id: string; name: string; part: string }[]; categories: { category_id: string; name: string | null; count: number }[];
  reports: number; incidents: number; solved: number; cases: TalukaCase[]; tasks: TalukaTask[];
  unresolved: { task_id: string; waits_for: string; grievance_id: string; from: string; to: string }[];
  handoffs: { from: string; to: string; count: number; last_at: string }[]; assets: { asset_id: string; name: string; kind: string; department_id: string; relation: string }[];
  past: { taluka: string; locality: string; categories: string[]; dates: string[] }[]; enough_data: boolean; label: string;
}
export interface TalukaDepartmentDetail extends Omit<TalukaDepartment, "pending_tasks"> {
  links: (TalukaLink & { other: string; other_name: string })[]; depends_on: TalukaCount[]; depended_on_by: TalukaCount[]; pending_tasks: TalukaTask[]; cases: TalukaCase[];
  hotspots: { hotspot_id: string; category: string | null; taluka: string; locality: string; classification: string; incidents: number; reports: number; last_at: string }[];
  recent: { grievance_id: string; task_id: string | null; status: string; at: string }[]; label: string;
}
export interface TalukaCount { department_id: string; name: string; count: number }

/** Extension 07: the priority that is worked out again while a case is open, and the levels a case is handed up. */
export type PriorityPart = "sla_violation" | "severity" | "public_impact" | "disputes" | "recurrence" | "hotspot" | "dependency_delay" | "escalations";
export interface PriorityScore {
  score: number; previous_score: number | null; level: string; priority: string; components: Record<PriorityPart, number>; weights: Record<PriorityPart, number>; points: number;
  trigger: string; reason: string; actor: string; user_id: string | null; policy_version: number | null; at: string; label: string;
}
export interface EscalationRow {
  people?: number | null;
  grievance_id: string; status: string; category_name: string | null; department_id: string | null; department_name: string | null; taluka: string; severity: string | null; priority: string;
  score: number | null; previous_score: number | null; components: Record<PriorityPart, number> | null; officer_id: string | null; officer_name: string | null; level: number; level_name: string;
  human_since: string | null; disputes: number; violations: number; escalations: number; round: number; due_at: string | null; due_kind: "original" | "rework" | "escalation" | null;
  original_due_at: string; overdue: boolean; submitted_at: string; waiting_for_citizen: boolean;
}
export type EscalationBucket = "critical" | "high" | "overdue" | "disputed" | "escalated" | "human";
export interface EscalationFilters { bucket?: EscalationBucket; department?: string; taluka?: string; severity?: string; priority?: string; officer?: string; level?: string }
export interface EscalationList {
  now: string; counts: Record<EscalationBucket, number>; total: number; cases: EscalationRow[]; weights: Record<PriorityPart, number>; limits: number[]; levels: { level: number; name: string }[];
  authority: string; label: string; options: { departments: { id: string; name: string | null }[]; talukas: string[]; officers: { id: string; name: string | null }[] };
}
export interface EscalationTrend { days: { day: string; average_score: number | null; cases: number; breaches: number }[]; label: string }
export interface EscalationView {
  grievance_id: string; level: number; level_name: string; officer_id: string | null; officer_name: string | null; accountable_id: string | null; due_at: string | null; authority: string;
  human_intervention: { since: string } | null; violations: number; escalations: number; disputes: number;
  owners: { officer_id: string | null; name: string | null; level: number; level_name: string; since: string | null; until: string | null }[];
  deadlines: { kind: "original" | "rework" | "escalation"; level: number | null; from: string; due_at: string; reason: string }[];
  owner_figures: { average_response_hours: number | null; overdue_cases: number; open_cases: number };
  events: { trigger: string; outcome: string; from_level: number; to_level: number; from_officer_id: string | null; to_officer_id: string | null; reason: string; missed_due_at: string | null;
    old_due_at: string | null; new_due_at: string | null; hours: number | null; policy_version: number | null; at: string }[];
  priority: PriorityScore | null; priority_history: PriorityScore[];
}
/** For the citizen: how far up the complaint is. No scores, no figures about officers. */
export interface Stage {
  level: "department" | "supervisor" | "authority"; reopened: number; escalated: number; expected_by: string | null;
  times: { at: string; what: "reopened" | "supervisor" | "authority" | "department" }[];
}
