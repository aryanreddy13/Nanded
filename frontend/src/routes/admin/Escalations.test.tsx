import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import * as client from "../../api/client";
import type { EscalationList, EscalationRow, EscalationView, PriorityPart, PriorityScore } from "../../api/client";
import { CaseEscalation } from "./CaseEscalation";
import { Escalations } from "./Escalations";

const parts = (v: number) => Object.fromEntries(["sla_violation", "severity", "public_impact", "disputes", "recurrence", "hotspot", "dependency_delay", "escalations"].map((k) => [k, v])) as Record<PriorityPart, number>;
const weights = { ...parts(0.1), sla_violation: 0.25, severity: 0.2 };
const row = (id: string, more: Partial<EscalationRow> = {}): EscalationRow => ({
  grievance_id: id, status: "REOPENED", category_name: "Water / Leak", department_id: "D002", department_name: "Water", taluka: "Nanded", severity: "HIGH", priority: "HIGH", score: 61.5, previous_score: 40,
  components: parts(50), officer_id: "D002-O3", officer_name: "Senior", level: 2, level_name: "Department supervisor", human_since: null, disputes: 1, violations: 2, escalations: 1, round: 1,
  due_at: "2026-12-30T09:00:00Z", due_kind: "escalation", original_due_at: "2026-12-20T10:00:00Z", overdue: true, submitted_at: "2026-12-10T10:00:00Z", waiting_for_citizen: false, ...more });
const list: EscalationList = {
  now: "2026-12-30T10:00:00Z", counts: { critical: 1, high: 1, overdue: 2, disputed: 1, escalated: 2, human: 1 }, total: 2, cases: [row("NS-000001", { human_since: "2026-12-30T09:00:00Z", priority: "CRITICAL" }), row("NS-000002")], weights,
  limits: [25, 50, 75], levels: [{ level: 1, name: "Duty officer" }, { level: 2, name: "Department supervisor" }], authority: "District Collector's office", label: "recommendation",
  options: { departments: [{ id: "D002", name: "Water" }], talukas: ["Nanded"], officers: [{ id: "D002-O3", name: "Senior" }] },
};
const score = (s: number, previous: number | null): PriorityScore => ({ score: s, previous_score: previous, level: "High", priority: "HIGH", components: parts(50), weights, points: 0, trigger: "dispute", reason: "Citizen disputed", actor: "AI_SYSTEM", user_id: null, policy_version: 1, at: "2026-12-29T10:00:00Z", label: "recommendation" });
const view: EscalationView = {
  grievance_id: "NS-000002", level: 2, level_name: "Department supervisor", officer_id: "D002-O3", officer_name: "Senior", accountable_id: "D002-O3", due_at: "2026-12-31T10:00:00Z", authority: "District Collector's office",
  human_intervention: null, violations: 1, escalations: 1, disputes: 1, owners: [{ officer_id: "D002-O2", name: "First", level: 1, level_name: "Duty officer", since: "2026-12-20T10:00:00Z", until: "2026-12-29T10:00:00Z" }, { officer_id: "D002-O3", name: "Senior", level: 2, level_name: "Department supervisor", since: "2026-12-29T10:00:00Z", until: null }],
  deadlines: [{ kind: "original", level: 1, from: "2026-12-20T10:00:00Z", due_at: "2026-12-22T10:00:00Z", reason: "Policy" }, { kind: "escalation", level: 2, from: "2026-12-29T10:00:00Z", due_at: "2026-12-31T10:00:00Z", reason: "Dispute" }],
  owner_figures: { average_response_hours: 3.5, overdue_cases: 1, open_cases: 4 },
  events: [{ trigger: "dispute", outcome: "moved", from_level: 1, to_level: 2, from_officer_id: "D002-O2", to_officer_id: "D002-O3", reason: "x", missed_due_at: null, old_due_at: null, new_due_at: "2026-12-31T10:00:00Z", hours: 48, policy_version: 1, at: "2026-12-29T10:00:00Z" }],
  priority: score(61.5, 40), priority_history: [score(40, null), score(61.5, 40)],
};

beforeEach(() => {
  vi.spyOn(client.api, "escalations").mockResolvedValue(list);
  vi.spyOn(client.api, "escalationTrends").mockResolvedValue({ days: [{ day: "2026-12-29", average_score: 44, cases: 2, breaches: 1 }, { day: "2026-12-30", average_score: null, cases: 0, breaches: 0 }], label: "recommendation" });
});
afterEach(() => vi.restoreAllMocks());

test("shows level, countdown and human intervention, filters on the server and opens the case", async () => {
  const onOpen = vi.fn();
  render(<Escalations onOpen={onOpen} />);
  expect(await screen.findByText(/human intervention required, District Collector's office/)).toBeInTheDocument();
  expect(screen.getAllByText("1 h 0 min overdue")).toHaveLength(2);
  expect(screen.getByRole("img", { name: /Average priority score/ })).toBeInTheDocument();
  expect(screen.getByRole("img", { name: /Missed deadlines per day/ })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /Disputed/ }));
  await userEvent.selectOptions(await screen.findByLabelText("Level"), "2");
  expect(client.api.escalations).toHaveBeenLastCalledWith({ bucket: "disputed", level: "2" });
  await userEvent.click(await screen.findByRole("button", { name: "NS-000002" }));
  expect(onOpen).toHaveBeenCalledWith("NS-000002");
});

test("the case says how many points evidence took off, and why a level can be above its score", async () => {
  vi.spyOn(client.api, "escalation").mockResolvedValue({ ...view, priority_history: [score(40, null), { ...score(30, 40), points: 10 }, score(61.5, 30)] });
  render(<CaseEscalation id="NS-000002" version={0} supervisor={false} closed={false} onChanged={vi.fn()} />);
  expect(await screen.findByText(/Evidence recorded by a supervisor takes 10 points off/)).toBeInTheDocument();
  expect(screen.getByText(/The level can be higher than the score alone gives/)).toBeInTheDocument();
});

test("the case keeps every deadline, owner and score, and a supervisor lowers it only with evidence", async () => {
  vi.spyOn(client.api, "escalation").mockResolvedValue(view);
  const lower = vi.spyOn(client.api, "lowerPriority").mockResolvedValue(score(51.5, 61.5));
  const { rerender } = render(<CaseEscalation id="NS-000002" version={0} supervisor={false} closed={false} onChanged={vi.fn()} />);
  const box = await screen.findByRole("region", { name: "Priority and escalation" });
  expect(box).toHaveTextContent(/The citizen disputed the repair.*D002-O2 → D002-O3, level 1 to 2/);
  expect(box).toHaveTextContent(/Original deadline: 22 Dec 2026.*Deadline after escalation: 31 Dec 2026/);
  expect(box).toHaveTextContent(/First, duty officer.*Senior, department supervisor/);
  expect(box).toHaveTextContent("40 → 61.5");
  expect(within(box).queryByText(/Lower the priority/)).toBeNull();
  rerender(<CaseEscalation id="NS-000002" version={0} supervisor closed={false} onChanged={vi.fn()} />);
  await userEvent.click(screen.getByText("Lower the priority with evidence"));
  await userEvent.type(screen.getByLabelText("Points to take off"), "10");
  await userEvent.type(screen.getByLabelText("Reason"), "Water was restored for all homes");
  await userEvent.type(screen.getByLabelText(/Evidence/), "Report 12");
  await userEvent.click(screen.getByRole("button", { name: "Lower the priority" }));
  expect(lower).toHaveBeenCalledWith("NS-000002", { points: 10, reason: "Water was restored for all homes", evidence: "Report 12" });
});
