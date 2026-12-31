import { render, screen, within } from "@testing-library/react";
import { vi } from "vitest";
import { Queue } from "./Queue";
import * as client from "../../api/client";

test("Queue shows recommendation badge on scores", async () => {
  vi.spyOn(client.api, "queue").mockResolvedValue([
    { grievance_id: "NS-000001", category_id: "C001", department_id: "D001", officer_id: null, taluka: "Loha",
      priority: "HIGH", priority_score: 0.52, status: "HUMAN_REVIEW", summary_en: "Potholes", sentiment: "frustrated",
      sensitive: false, policy_reason: "RULE-12 confidence below 0.7", confidence: { value: 0.62, label: "recommendation" },
      submitted_at: "2026-12-01T10:00:00Z", due_at: "2026-12-06T10:00:00Z" },
  ]);
  render(<Queue onOpen={() => {}} />);
  expect(await screen.findByText("NS-000001")).toBeInTheDocument();
  expect(screen.getAllByText(/recommendation/i).length).toBeGreaterThan(0);
  expect(screen.getAllByText(/RULE-12/).length).toBeGreaterThan(0);
  expect(screen.getByText("0.62")).toBeInTheDocument();
});

test("Queue shows emergency badge and plain-language policy gate text", async () => {
  vi.spyOn(client.api, "queue").mockResolvedValue([
    {
      grievance_id: "NS-000099", category_id: "C001", category_name: "Roads / Potholes",
      department_id: "D001", department_name: "PWD", officer_id: null, taluka: "Loha",
      priority: "CRITICAL", priority_score: 0.91, status: "HUMAN_REVIEW", summary_en: "Chest pain at road",
      sentiment: "distressed", sensitive: false, emergency: true,
      policy_reason: "RULE-12 confidence below 0.7",
      policy_summary: "Needs human review: AI checks disagree on routing",
      policy_details: { rule_id: "RULE-12", audit_summary: "disagree", raw_reason: "RULE-12", confidence: 0.55 },
      confidence: { value: 0.55, label: "recommendation" },
      submitted_at: "2026-12-01T10:00:00Z", due_at: "2026-12-02T10:00:00Z",
    },
  ]);
  render(<Queue onOpen={() => {}} />);
  expect(await screen.findByText(/Emergency phrase detected - citizen shown 108\/112/)).toBeInTheDocument();
  expect(screen.getByText("Needs human review: AI checks disagree on routing")).toBeInTheDocument();
  expect(screen.getByText(/Roads \/ Potholes/)).toBeInTheDocument();
  expect(within(screen.getByRole("table")).getByText(/PWD/)).toBeInTheDocument();
});

test("Queue shows priority score and tooltip when level comes from category minimum", async () => {
  vi.spyOn(client.api, "queue").mockResolvedValue([
    {
      grievance_id: "NS-000010", category_id: "C001", category_name: "Roads / Potholes",
      department_id: "D001", department_name: "PWD", officer_id: null, taluka: "Loha",
      priority: "HIGH", priority_score: 0.44, priority_floor_reason: "level = category minimum HIGH",
      status: "ASSIGNED", summary_en: "Potholes", sentiment: "calm", sensitive: false,
      policy_reason: null, confidence: { value: 0.9, label: "recommendation" },
      submitted_at: "2026-12-01T10:00:00Z", due_at: "2026-12-06T10:00:00Z",
    },
  ]);
  render(<Queue onOpen={() => {}} />);
  const badge = await screen.findByTitle("level = category minimum HIGH");
  expect(badge).toHaveTextContent("High 0.44");
});

const reopened = (more: object): client.QueueRow => ({
  grievance_id: "NS-000007", category_id: "C001", department_id: "D001", officer_id: "D001-O2", taluka: "Loha", priority: "HIGH", priority_score: 0.5,
  status: "REOPENED", summary_en: "Potholes", sentiment: null, sensitive: false, policy_reason: null, confidence: { value: null, label: "recommendation" },
  submitted_at: "2026-01-01T10:00:00Z", due_at: "2026-01-06T10:00:00Z", rework: { round: 1, due_at: new Date(Date.now() + 50 * 36e5).toISOString() },
  original_status: "missed", ...more,
});

test("an overdue case still says so after it was reopened, next to the time left for the rework", async () => {
  vi.spyOn(client.api, "queue").mockResolvedValue([reopened({})]);
  render(<Queue onOpen={() => {}} />);
  expect(await screen.findByText("Rework due in 2d 2h")).toBeInTheDocument();
  expect(screen.getByText(/^Original overdue by/)).toHaveClass("text-red-600");
});

test("a reopened case closed late does not look as if it was on time", async () => {
  vi.spyOn(client.api, "queue").mockResolvedValue([reopened({ status: "CLOSED" })]);
  render(<Queue onOpen={() => {}} />);
  expect(await screen.findByText("Done, original deadline missed")).toBeInTheDocument();
});
