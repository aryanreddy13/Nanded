import { act, fireEvent, screen, waitFor, within } from "@testing-library/react-native";
import OfficerScreen from "../src/app/officer";
import { officer } from "../src/lib/officer";
import { staff } from "../src/lib/staff";
import type { DepartmentTask, GrievanceDetail, OfficerOverview, TaskBoard, VerificationQueueData, VerificationView } from "../../frontend/src/api/types";
import { show } from "./helpers";

const overview: OfficerOverview = {
  officer: { officer_id: "D001-O1", name: "Asha", department_id: "D001", department_name: "Roads", level: 2, role: "Supervisor", jurisdiction_talukas: ["Loha"] },
  counts: { assigned_grievances: 4, new_attention: 1, pending_tasks: 0, in_progress_tasks: 0, blocked_tasks: 0, overdue_tasks: 0, awaiting_citizen_response: 0, awaiting_verification: 0, pending_inspections: 0 },
  priority_queue: [], recent_activity: [],
};
const g: GrievanceDetail = {
  grievance_id: "NS-000001", status: "IN_PROGRESS", category_id: "C001", department_id: "D001", officer_id: "D001-O2", taluka: "Loha", description: "Pothole near the bus stand", summary_en: null, priority: "HIGH",
  priority_score: { value: 0.5, label: "recommendation" }, sensitive: false, submitted_at: "2026-12-01T10:00:00Z", due_at: "2026-12-02T10:00:00Z", history: [],
};
const task: DepartmentTask = {
  id: "NS-000001-T1", grievance_id: "NS-000001", number: 1, category_id: "C001", work: "Repair", department_id: "D001", department_name: { en: "Roads", hi: "", mr: "" }, officer_id: "D001-O2", officer_name: "Ravi",
  description: "Fill the hole", status: "READY", mandatory: true, primary: true, version: 2, created_at: "2026-12-01T10:00:00Z", due_at: "2026-12-02T10:00:00Z", overdue: false, started_at: null, completed_at: null,
  escalated_to: null, escalated_at: null, escalation_reason: null, case_status: "IN_PROGRESS", priority: "HIGH", waiting_for: [], wave: 0, after: [], relevance: null, policy_department: null, transfers: [], can: ["start"], history: [],
};
const board: TaskBoard = { grievance_id: "NS-000001", case_status: "IN_PROGRESS", department_id: "D001", tasks: [task], open_mandatory: [task.id], ready_to_close: false, can_plan: false, departments: [] };
const view: VerificationView = {
  grievance_id: "NS-000001", status: "IN_PROGRESS", latest_state: null, label: "recommendation", can: ["reject"], inspectors: [],
  cycles: [{ id: 4, number: 1, state: "CITIZEN_UNRESPONSIVE", result: "FLAGGED", opened_at: "2026-12-10T10:00:00Z", asked_at: null, reminders_sent: 2, last_reminder_at: null, unresponsive_at: null, escalated_at: null, ended_at: null, policy_version: 1,
    report: { id: 1, officer_id: "D001-O2", action_text: "Filled the pothole", created_at: "2026-12-10T10:00:00Z" }, evidence: [], report_check: { result: "FLAGGED", next_action: "", findings: [{ code: "reused_evidence", result: "FLAGGED" }] },
    citizen_answer: null, field_verifications: [], events: [] }],
};
const none: VerificationQueueData = { disputed: [], flagged: [], insufficient: [], pending_field: [], unresponsive: [], verification_required: [], more_evidence: [], awaiting_citizen: [], officer_stats: [], label: "recommendation" };

const login = (id: string, level: number) => officer.set({ token: "tok", officer_id: id, name: "Asha", department_id: "D001", level });
beforeEach(() => {
  for (const k of Object.keys(staff) as (keyof typeof staff)[]) jest.spyOn(staff, k).mockRejectedValue(new Error("not set up") as never);
  jest.spyOn(staff, "overview").mockResolvedValue(overview);
  jest.spyOn(staff, "grievance").mockResolvedValue(g);
  jest.spyOn(staff, "taskBoard").mockResolvedValue(board);
  jest.spyOn(staff, "verification").mockResolvedValue(view);
  jest.spyOn(staff, "closureReports").mockResolvedValue({ waiting: false, reports: [] });
  jest.spyOn(staff, "queue").mockResolvedValue([]);
  jest.spyOn(staff, "newTasks").mockResolvedValue({ latest: 0, tasks: [] });
});
afterEach(async () => { await act(() => officer.clear()); jest.restoreAllMocks(); });

async function section(name: string) {
  await fireEvent.press(await screen.findByRole("button", { name: "Sections" }));
  await fireEvent.press(await screen.findByRole("menuitem", { name }));
}
async function openCase() {
  jest.mocked(staff.queue).mockResolvedValue([{ grievance_id: "NS-000001", category_id: "C001", category_name: "Potholes", department_id: "D001", officer_id: null, taluka: "Loha", priority: "HIGH", priority_score: 0.5, status: "IN_PROGRESS",
    summary_en: "A pothole", sentiment: null, sensitive: false, policy_reason: null, confidence: { value: null, label: "" }, submitted_at: "", due_at: "2026-12-02T10:00:00Z" }]);
  await section("Grievances");
  await fireEvent.press(await screen.findByRole("button", { name: "Open NS-000001" }));
  await screen.findByText("Pothole near the bus stand");
}

test("a supervisor finds every section of the website", async () => {
  login("D001-O1", 2);
  await show(<OfficerScreen />);
  await fireEvent.press(await screen.findByRole("button", { name: "Sections" }));
  for (const name of ["Overview", "Grievances", "Department tasks", "Hotspots & Inspections", "Alerts", "Review", "Verification", "Incidents", "Map", "Root causes", "Silent zones", "Time-lapse", "Officers", "Policy", "Security", "Audit ledger"])
    expect(await screen.findByRole("menuitem", { name })).toBeOnTheScreen();
});

test("an officer does not see the supervisor's sections", async () => {
  login("D001-O2", 1);
  await show(<OfficerScreen />);
  await fireEvent.press(await screen.findByRole("button", { name: "Sections" }));
  expect(await screen.findByRole("menuitem", { name: "Alerts" })).toBeOnTheScreen();
  expect(screen.queryByRole("menuitem", { name: "Policy" })).toBeNull();
});

test("a task offers only what the server allows, and starts with the version that was seen", async () => {
  login("D001-O2", 1);
  const start = jest.spyOn(staff, "taskAction").mockResolvedValue({ ...board, outcome: "IN_PROGRESS", repeated: false });
  await show(<OfficerScreen />);
  await openCase();
  expect(screen.queryByRole("button", { name: "Mark as completed" })).toBeNull();
  await fireEvent.press(await screen.findByRole("button", { name: "Start work" }));
  expect(await screen.findByText("The work has started.")).toBeOnTheScreen();
  expect(start).toHaveBeenCalledWith("NS-000001-T1", "status", { request_id: expect.any(String), version: 2, status: "IN_PROGRESS" });
});

test("a repair with findings is shown, and sent back only with a typed reason", async () => {
  login("D001-O1", 2);
  const decide = jest.spyOn(staff, "decideVerification").mockResolvedValue({ grievance_id: "NS-000001", status: "REOPENED", cycle_state: "SUPERVISOR_REJECTED" });
  await show(<OfficerScreen />);
  await openCase();
  expect(await screen.findByText("Reused evidence")).toBeOnTheScreen();
  expect(screen.queryByRole("button", { name: "Accept and close" })).toBeNull();
  await fireEvent.press(screen.getByRole("button", { name: "Not fixed, reopen" }));
  expect(screen.getByRole("button", { name: "Not fixed, reopen" })).toBeDisabled();
  await fireEvent.changeText(screen.getByLabelText("Your reason"), "The hole is still there");
  await fireEvent.press(screen.getByRole("button", { name: "Not fixed, reopen" }));
  expect(decide).toHaveBeenCalledWith("NS-000001", { decision: "reject", note: "The hole is still there" });
});

test("the officer of the case reports the repair", async () => {
  login("D001-O2", 1);
  jest.mocked(staff.verification).mockResolvedValue({ ...view, cycles: [], can: [] });
  const report = jest.spyOn(staff, "closureReport").mockResolvedValue({ grievance_id: "NS-000001", status: "PROVISIONALLY_CLOSED", outcome: "provisionally_closed", red_flags: [], reused: [], rule_id: "OK" });
  await show(<OfficerScreen />);
  await openCase();
  await fireEvent.changeText(await screen.findByLabelText("What was done"), "Filled the pothole");
  await fireEvent.press(screen.getByRole("button", { name: "Submit closure report" }));
  expect(report).toHaveBeenCalledWith("NS-000001", expect.objectContaining({ officer_id: "D001-O2", action_text: "Filled the pothole", photos: [] }));
  expect(await screen.findByText(/citizen can now confirm/)).toBeOnTheScreen();
});

test("the verification list shows each repair once, by what it waits for", async () => {
  login("D001-O1", 2);
  jest.spyOn(staff, "verificationQueue").mockResolvedValue({ ...none, unresponsive: [{ cycle_id: 1, grievance_id: "NS-000009", number: 1, state: "CITIZEN_UNRESPONSIVE", result: "PASS", officer_id: "D001-O2", priority: "HIGH", sensitive: false,
    opened_at: "2026-12-10T10:00:00Z", reminders_sent: 2, can: ["approve", "reject"], can_decide: true }] });
  await show(<OfficerScreen />);
  await section("Verification");
  expect(await screen.findByText("The citizen did not answer (1)")).toBeOnTheScreen();
  expect(screen.getAllByRole("button", { name: "Open NS-000009" })).toHaveLength(1);
  expect(screen.getByRole("button", { name: "Accept and close" })).toBeOnTheScreen();
});

test("a hotspot opens to its possible cause without crashing", async () => {
  login("D001-O1", 2);
  const spot = { hotspot_id: "HS-C003-Loha-Station_Road", category_id: "C003", department_id: "D002", taluka: "Loha", locality: "Station Road", classification: "recurring", report_count: 5, distinct_incident_count: 3, recurrence_count: 2,
    post_repair_recurrences: 2, previous_repairs: 2, avg_interval_days: 91.5, blast_radius_km: 1, grievance_ids: ["NS-1"], policy_version: 1, label: "recommendation" };
  jest.spyOn(staff, "hotspots").mockResolvedValue([spot]);
  jest.spyOn(staff, "inspections").mockResolvedValue([]);
  jest.spyOn(staff, "hotspot").mockResolvedValue({ ...spot, blast_radius: { radius_km: 1, affected_cases: [], affected_assets: [], missing_connectivity_data: true },
    graph: { nodes: [], edges: [], hypotheses: [{ id: "rc", hypothesis: "Possible recurring issue", supporting_grievance_ids: [], missing_information: ["the pipe network"], alternative_explanations: ["Heavy rain"], confidence_method: "" }] } });
  await show(<OfficerScreen />);
  await section("Hotspots & Inspections");
  await fireEvent.press(await screen.findByRole("button", { name: "Possible cause and surroundings" }));
  expect(await screen.findByText(/Possible recurring issue/)).toBeOnTheScreen();
  expect(screen.getByText(/Heavy rain/)).toBeOnTheScreen();
});

test("an alert is acknowledged", async () => {
  login("D001-O2", 1);
  jest.spyOn(staff, "alerts").mockResolvedValue([{ id: 3, kind: "sla", grievance_id: "NS-000001", checkpoint: null, tier: "High", message: "Deadline missed", acknowledged_by: null, created_at: "" }]);
  const ack = jest.spyOn(staff, "ackAlert").mockResolvedValue({} as never);
  await show(<OfficerScreen />);
  await section("Alerts");
  await fireEvent.press(await screen.findByRole("button", { name: "Acknowledge" }));
  expect(ack).toHaveBeenCalledWith(3);
});

test("a supervisor decides a review with an officer chosen", async () => {
  login("D001-O1", 2);
  jest.spyOn(staff, "reviewQueue").mockResolvedValue([{ id: 7, kind: "low_confidence", grievance_id: "NS-000001", reason: "AI confidence 0.61 below 0.7", created_at: "", payload: {}, grievance: { status: "HUMAN_REVIEW", category_id: "C001", priority: "HIGH", sensitive: false, officer_id: null } }]);
  jest.spyOn(staff, "assignees").mockResolvedValue({ covered: true, officers: [{ officer_id: "D001-O3", name: "Bina", level: 1, open: 0, max_load: 10 }] });
  const decide = jest.spyOn(staff, "decide").mockResolvedValue({ state: "approved" });
  await show(<OfficerScreen />);
  await section("Review");
  const go = await screen.findByRole("button", { name: "Approve and assign" });
  await waitFor(() => expect(go).toBeEnabled());
  await fireEvent.press(go);
  expect(decide).toHaveBeenCalledWith(7, { decision: "approve", officer_id: "D001-O3" });
});

test("new work is announced on every section", async () => {
  login("D001-O2", 1);
  jest.mocked(staff.newTasks).mockResolvedValue({ latest: 5, tasks: [{ id: 5, kind: "assigned", grievance_id: "NS-000001", at: "" }] });
  await show(<OfficerScreen />);
  const box = await screen.findByTestId("new-work");
  expect(within(box).getByText("New work for you")).toBeOnTheScreen();
});
