import { render, screen } from "@testing-library/react";
import { afterEach, vi } from "vitest";
import * as client from "../../api/client";
import { CaseMessages, Precedents, TraceLink } from "./CaseInsight";
import { Queue } from "./Queue";
import { Workload } from "./Workload";

afterEach(() => vi.restoreAllMocks());

test("similar past cases show how each was solved", async () => {
  vi.spyOn(client.api, "precedents").mockResolvedValue([
    { id: "H-1", category: "Roads / Potholes", taluka: "Loha", complaint: "Pothole near the market", resolution: "Filled with asphalt",
      outcome: "Resolved", similarity: 0.83, resolution_days: 4, citizen_feedback: "Satisfied", label: "recommendation" },
  ]);
  render(<Precedents id="NS-000001" />);
  expect(await screen.findByText("Filled with asphalt")).toBeInTheDocument();
  expect(screen.getByText(/83% similar/)).toBeInTheDocument();
  expect(screen.getByText(/4 days/)).toBeInTheDocument();
  expect(screen.getByText(/recommendation/i)).toBeInTheDocument();
});

test("messages list the citizen updates and the department webhook call", async () => {
  vi.spyOn(client.api, "caseMessages").mockResolvedValue([
    { id: 1, channel: "whatsapp", to: "Citizen", template: "citizen_registered", body: "Your complaint NS-000001 is registered.", delivered: true, failed: false, attempts: 1, at: "2026-12-01T10:00:00Z" },
    { id: 2, channel: "webhook", to: "MOCK-WEBHOOK-D001 (mock)", template: "work_order", body: '{"event": "WORK_ORDER"}', delivered: false, failed: true, attempts: 3, last_error: "RuntimeError: mock failure", at: "2026-12-01T10:01:00Z" },
  ]);
  render(<CaseMessages id="NS-000001" />);
  expect(await screen.findByText(/2 messages/i)).toBeInTheDocument();
  expect(screen.getByText(/delivered \(mock\)/i)).toBeInTheDocument();
  expect(screen.getByText(/delivery failed \(3\/3\)/i)).toBeInTheDocument();
  expect(screen.getByText("Your complaint NS-000001 is registered.")).toBeInTheDocument();
  expect(screen.getByText(/MOCK-WEBHOOK-D001/)).toBeInTheDocument();
});

test("the trace link appears only when there is a trace", async () => {
  const spy = vi.spyOn(client.api, "traceUrl").mockResolvedValue({ url: null });
  const { rerender } = render(<TraceLink id="A" />);
  await vi.waitFor(() => expect(spy).toHaveBeenCalled());
  expect(screen.queryByRole("link")).not.toBeInTheDocument();
  spy.mockResolvedValue({ url: "https://cloud.langfuse.com/trace/1" });
  rerender(<TraceLink id="B" />);
  expect(await screen.findByRole("link", { name: /agent trace/i })).toHaveAttribute("href", "https://cloud.langfuse.com/trace/1");
});

test("the queue shows late risk, tone, duplicate group and alerts", async () => {
  vi.spyOn(client.api, "queue").mockResolvedValue([
    { grievance_id: "NS-000001", category_id: "C001", department_id: "D001", officer_id: null, taluka: "Loha", priority: "HIGH", priority_score: 0.5,
      status: "ASSIGNED", summary_en: "Potholes", sentiment: "angry", sensitive: false, policy_reason: null, confidence: { value: 0.9, label: "recommendation" },
      submitted_at: new Date().toISOString(), due_at: new Date(Date.now() + 5 * 864e5).toISOString(), delay: { p_miss: 0.62, label: "recommendation" },
      incident_id: "INC-00001", possible_duplicates: ["NS-000002"], open_alerts: ["recurrence"] },
  ]);
  render(<Queue onOpen={() => {}} />);
  expect(await screen.findByText(/62% chance of missing the deadline/)).toBeInTheDocument();
  expect(screen.getByText(/Tone: angry/)).toBeInTheDocument();
  expect(screen.getByText(/INC-00001/)).toBeInTheDocument();
  expect(screen.getByText(/NS-000002/)).toBeInTheDocument();
  expect(screen.getByText(/keeps coming back/i)).toBeInTheDocument();
});

test("the officers page shows where work piles up", async () => {
  vi.spyOn(client.api, "workload").mockResolvedValue([{ officer_id: "D001-O1", name: "A", department_id: "D001", department_name: "Public Works Department", open: 1, max_load: 5 } as client.Workload]);
  vi.spyOn(client.api, "bottlenecks").mockResolvedValue([
    { department_id: "D001", taluka: "Loha", arrivals_per_day: 0.5, resolved_per_day: 0.1, load: 5, label: "recommendation" },
    { department_id: "D002", taluka: "Nanded", arrivals_per_day: 0.1, resolved_per_day: 0.2, load: 0.5, label: "recommendation" },
  ]);
  render(<Workload />);
  expect(await screen.findByText(/15 arrived, 3 resolved/)).toBeInTheDocument();
  expect(screen.getByRole("row", { name: /D001-O1.*Public Works Department/ })).toBeInTheDocument();
  expect(screen.queryByText("Nanded")).not.toBeInTheDocument(); // keeping up: not a bottleneck
});
